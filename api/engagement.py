"""Low-stakes, versioned session counters. Never used for credits, scores or authorization."""
import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, UUID4

from auth import protect_admin_mutations, current_user,protect_mutations,require_maintainer,require_user
from roles import actor_lock
from services import connect
from sharing import grant_hash

router=APIRouter(prefix="/api",dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(protect_admin_mutations)])


class GameRef(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    game_id:str=Field(pattern=r"^[a-z0-9-]{1,64}$")


class Visit(GameRef):
    version:str=Field(pattern=r"^[a-z0-9-]{1,64}$")
    visit:UUID4
    access:str|None=Field(default=None,pattern=r"^[A-Za-z0-9_-]{43}$")
    device:Literal["touch","desktop"]
    source:Literal["discover","next","recent","direct","link"]
    events:set[Literal["open","loaded","ready","start","complete","replay","next","failed"]]=Field(min_length=1,max_length=8)
    feedback:Literal["fun","unclear","hard","stuck"]|None=None


def check_path(events,feedback):
    if ("open" not in events or "ready" in events and "loaded" not in events
        or events.intersection({"start","complete","replay"}) and "ready" not in events
        or "next" in events and "complete" not in events
        or feedback and "ready" not in events and "failed" not in events):
        raise HTTPException(422,"游玩记录缺少前置步骤。")


@router.post("/play/events")
def events(data:Visit,user=Depends(current_user)):
    check_path(data.events,data.feedback)
    key=hashlib.sha256((data.game_id+"/"+data.version+"/"+data.visit.hex).encode()).digest()
    args=(data.game_id,data.version,key)
    with connect() as db:
        row=db.execute("""SELECT g.owner_id,g.visibility,v.metadata->>'signals' AS signals
              FROM games g JOIN game_versions v ON (v.game_id,v.id)=(g.id,g.published_version_id)
              WHERE g.id=%s AND v.id=%s AND g.status='published' AND NOT v.quarantined AND
                (g.visibility='public' OR EXISTS (SELECT 1 FROM active_link_visits t
                  WHERE t.id=g.id AND t.version=v.id AND t.grant_hash=%s)) FOR SHARE OF g""",
              (*args[:2],grant_hash(data.access or ""))).fetchone()
        if not row:
            raise HTTPException(404,"这个版本已停止收集反馈。")
        if user and (user["role"]=="maintainer" or user["id"]==row["owner_id"]):
            return {"recorded":False}
        # Serialize the first insert per visit without collecting IP addresses or cross-game IDs.
        db.execute("SELECT pg_advisory_xact_lock(%s)",(int.from_bytes(key[:8],"big",signed=True),))
        prior=db.execute("""SELECT feedback,created_at<now()-interval '2 hours' AS expired
               FROM play_sessions WHERE game_id=%s AND version_id=%s AND session_hash=%s""",args).fetchone()
        if not prior:
            db.execute("SELECT pg_advisory_xact_lock(712409)")
            rate=db.execute("""SELECT count(*) AS total,count(*) FILTER(WHERE game_id=%s) AS game
                           FROM play_sessions WHERE created_at>now()-interval '1 minute'""",(data.game_id,)).fetchone()
            if rate["total"]>=900 or rate["game"]>=240:
                raise HTTPException(429,"反馈过于频繁，请稍后再试。")
        elif prior["expired"]:
            raise HTTPException(409,"此次游玩已结束，请刷新后重试。")
        elif data.feedback and prior["feedback"] and prior["feedback"]!=data.feedback:
            raise HTTPException(409,"这次游玩已提交过反馈。")
        names=["loaded","ready","start","complete","replay","next","failed"]
        flags=[event in data.events for event in names]
        if row["signals"]!="2":
            flags[2]=False
        source="link" if row["visibility"]=="link" else ("direct" if data.source=="link" else data.source)
        db.execute("""INSERT INTO play_sessions AS p(game_id,version_id,session_hash,device,source,
               loaded,ready,started,completed,replayed,continued,failed,feedback)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(game_id,version_id,session_hash) DO UPDATE SET
               loaded=p.loaded OR excluded.loaded,ready=p.ready OR excluded.ready,
               started=p.started OR excluded.started,completed=p.completed OR excluded.completed,
               replayed=p.replayed OR excluded.replayed,continued=p.continued OR excluded.continued,
               failed=p.failed OR excluded.failed,feedback=coalesce(p.feedback,excluded.feedback)
               WHERE (excluded.loaded AND NOT p.loaded) OR (excluded.ready AND NOT p.ready)
                  OR (excluded.started AND NOT p.started) OR (excluded.completed AND NOT p.completed)
                  OR (excluded.replayed AND NOT p.replayed) OR (excluded.continued AND NOT p.continued)
                  OR (p.feedback IS NULL AND excluded.feedback IS NOT NULL) OR (excluded.failed AND NOT p.failed)""",
               (*args,data.device,source,*flags,data.feedback))
        return {"recorded":True}


def summary(db,game):
    # Each union-free grouping counts unique, version-scoped visits. NULL signals mean an old runtime.
    return db.execute("""SELECT v.id AS version,v.created_at,v.released_at,
           (SELECT count(*) FROM game_versions old WHERE old.game_id=v.game_id AND
             (old.created_at,old.id)<=(v.created_at,v.id)) AS version_number,
           (v.id=g.published_version_id AND g.status='published') AS live,
           count(p.session_hash) AS opened,count(*) FILTER(WHERE p.loaded) AS loaded,
           count(*) FILTER(WHERE p.ready) AS ready,count(*) FILTER(WHERE p.failed) AS failed,
           CASE WHEN v.metadata->>'signals'='2' THEN count(*) FILTER(WHERE p.started) END AS started,
           count(*) FILTER(WHERE p.completed) AS completed,count(*) FILTER(WHERE p.replayed) AS replayed,
           count(*) FILTER(WHERE p.continued) AS continued,
           count(*) FILTER(WHERE p.device='touch') AS touch,count(*) FILTER(WHERE p.device='desktop') AS desktop,
           count(*) FILTER(WHERE p.source='discover') AS discover,count(*) FILTER(WHERE p.source='link') AS link,
           count(*) FILTER(WHERE p.source='recent') AS recent,count(*) FILTER(WHERE p.source='next') AS recommended,
           count(*) FILTER(WHERE p.source='direct') AS direct,
           count(*) FILTER(WHERE p.feedback='fun') AS fun,count(*) FILTER(WHERE p.feedback='unclear') AS unclear,
           count(*) FILTER(WHERE p.feedback='hard') AS hard,count(*) FILTER(WHERE p.feedback='stuck') AS stuck
        FROM game_versions v JOIN games g ON g.id=v.game_id
        LEFT JOIN play_sessions p ON (p.game_id,p.version_id)=(v.game_id,v.id)
        WHERE v.game_id=%s AND (v.released_at IS NOT NULL OR v.id=g.published_version_id)
        GROUP BY v.id,v.game_id,g.published_version_id,g.status ORDER BY v.created_at DESC""",(game,)).fetchall()


@router.post("/audience")
def audience(data:GameRef,user=Depends(require_user)):
    with connect() as db:
        if not db.execute("SELECT 1 FROM games WHERE id=%s AND owner_id=%s",
                    (data.game_id,user["id"])).fetchone():
            raise HTTPException(404,"作品不存在。")
        return summary(db,data.game_id)


@admin_router.post("/admin/audience")
def managed_audience(data:GameRef,user=Depends(require_maintainer)):
    with connect() as db:
        return summary(db,data.game_id)


class Feature(GameRef):
    version:str=Field(pattern=r"^[a-z0-9-]{1,64}$")
    rank:int|None=Field(ge=1,le=3)
    expected:str|None=Field(default=None,pattern=r"^[a-z0-9-]{1,64}$")
    reason:str=Field(min_length=2,max_length=180,pattern=r"^[^\x00]*$")


@admin_router.post("/admin/feature")
def feature(data:Feature,user=Depends(require_maintainer)):
    with connect() as db:
        actor_lock(db,user)
        db.execute("SELECT pg_advisory_xact_lock(712410)")
        g=db.execute("""SELECT g.id,g.featured_rank FROM games g JOIN published_games p ON p.id=g.id
                WHERE p.id=%s AND p.version=%s AND (g.owner_id IS NULL OR EXISTS(
                 SELECT 1 FROM publication_requests r WHERE r.game_id=g.id AND r.version_id=p.version
                 AND r.status='approved' AND r.snapshot->>'visibility'='public')) FOR UPDATE OF g""",
                (data.game_id,data.version)).fetchone()
        if not g:
            raise HTTPException(409,"仅能选择已审核的当前公开版本或平台样例。")
        old=db.execute("SELECT id FROM games WHERE featured_rank=%s FOR UPDATE",(data.rank,)).fetchone()
        if (old and old["id"])!=data.expected or (not data.rank and not g["featured_rank"]):
            raise HTTPException(409,"精选位置已变化，请刷新后重试。")
        if old:
            db.execute("UPDATE games SET featured_rank=NULL WHERE id=%s",(old["id"],))
        db.execute("UPDATE games SET featured_rank=%s WHERE id=%s",(data.rank,data.game_id))
        note=("精选第 "+str(data.rank)+" 位" if data.rank else "移出精选")
        if old and old["id"]!=data.game_id:
            note+=" · 替换 "+old["id"]
        db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id)
                     VALUES(%s,'feature',%s,%s,%s)""",
                     (user["id"],note+" · "+data.reason,data.game_id,data.version))
    return {"ok":True}
