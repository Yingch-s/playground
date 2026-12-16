"""Version-scoped moderation, object integrity and retry actions."""
from base64 import b64encode
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from auth import protect_admin_mutations, protect_mutations, require_maintainer, require_user
from creation import Submission, check_text, enqueue
from roles import actor_lock, change_role
from sharing import grant_hash
from services import ORIGINS, EDIT_ERRORS, connect, read_object, store

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(protect_admin_mutations)])


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    game_id: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    version: str = Field(pattern=r"^[a-z0-9-]{1,64}$")


class Report(Target):
    reason: str = Field(min_length=2,max_length=240,pattern=r"^[^\x00]*$")


class VisitorReport(Report):
    access: str | None = Field(default=None,pattern=r"^[A-Za-z0-9_-]{43}$")


class Decision(Report):
    action: Literal["quarantine","release","withdraw","restore","redraft","metadata","keep"]
    revision: int = Field(ge=0)
    report_id: UUID | None = None
    title: str | None = Field(default=None,min_length=1,max_length=40,pattern=r"^[^\x00]*$")
    description: str | None = Field(default=None,min_length=1,max_length=200,pattern=r"^[^\x00]*$")
    tag: str | None = Field(default=None,min_length=1,max_length=12,pattern=r"^[^\x00]*$")


class Retry(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    job_id: UUID
    reason: str = Field(min_length=2,max_length=240,pattern=r"^[^\x00]*$")


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    target: UUID
    role: Literal["creator","maintainer"]
    reason: str = Field(min_length=2,max_length=160,pattern=r"^[^\x00]*$")


@admin_router.post("/admin/role")
def set_role(data:RoleChange, user=Depends(require_maintainer)):
    with connect() as db:
        return change_role(db,data.target,data.role,data.reason,user["id"])


def conflict():
    raise HTTPException(409,"状态已变更或操作不适用，请刷新维护台。")


def audit(db,user,action,reason,*,game=None,version=None,job=None,new=None,report=None):
    db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id,job_id,new_job_id,report_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(user["id"],action,reason,game,version,job,new,report))


@router.post("/reports",status_code=201)
def report(data:VisitorReport,user=Depends(require_user)):
    with connect() as db:
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",(user["id"],))
        if not db.execute("""SELECT id FROM games g WHERE id=%s AND published_version_id=%s
                           AND status='published' AND (visibility='public' OR EXISTS(SELECT 1 FROM active_link_visits t
                             WHERE t.id=g.id AND t.version=g.published_version_id AND t.grant_hash=%s))
                           FOR SHARE""",(data.game_id,data.version,grant_hash(data.access or ""))).fetchone():
            raise HTTPException(404,"当前版本已不可见。")
        if db.execute("""SELECT count(*) AS n FROM reports WHERE reporter=%s
                       AND created_at>now()-interval '1 hour'""",(user["id"],)).fetchone()["n"]>=10:
            raise HTTPException(429,"提交过于频繁，请稍后再试。")
        item=db.execute("""INSERT INTO reports(reporter,game_id,version_id,reason) VALUES (%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING RETURNING id""",
                        (user["id"],data.game_id,data.version,data.reason)).fetchone()
        if not item:
            raise HTTPException(409,"已收到你对这个版本的举报。")
        return item


@admin_router.get("/admin/desk")
def desk(user=Depends(require_maintainer)):
    with connect() as db:
        review_policy=db.execute("""SELECT enabled_by IS NOT NULL AS automatic,revision
                                 FROM publication_policy WHERE singleton""").fetchone()
        stats=db.execute("""SELECT count(*) AS total,
                 count(*) FILTER(WHERE status='running' OR status='pending') AS active,
                 count(*) FILTER(WHERE status='failed') AS failed,
                 count(*) FILTER(WHERE status='succeeded') AS success,
                 round(avg(duration) FILTER(WHERE status='succeeded')) AS seconds,
                 sum(tokens) AS tokens,(SELECT count(*) FROM published_games) AS published,
                 (SELECT count(*) FROM reports WHERE resolved_at IS NULL) AS open,
                 (SELECT count(*) FROM support_tickets WHERE answered_at IS NULL) AS unanswered,
                 (SELECT count(*) FROM publication_requests WHERE status='pending') AS awaiting,
                 (SELECT count(*) FROM game_versions WHERE quarantined) AS isolated,
                 (SELECT count(*) FROM users WHERE role='creator') AS creators,
                 (SELECT count(*) FROM users WHERE role='maintainer') AS maintainers,
                 (SELECT count(*) FROM game_versions) AS versions
                 FROM job_activity WHERE step<>'restore'""").fetchone()
        # Empty buckets still appear. All counters follow the same day as the quota ledger.
        trend=db.execute("""WITH buckets AS (
                SELECT quota_day()-n AS d FROM generate_series(0,6) n),
            ranges AS (
                SELECT d::timestamp AS start, interval '1 day' AS span, 'week' AS period FROM buckets
                UNION ALL
                SELECT quota_day()+n*interval '2 hours', interval '2 hours','today'
                FROM generate_series(0,11) n)
            SELECT r.period, to_char(r.start,'MM-DD HH24:MI') AS bucket, count(j.id) AS total,
                count(*) FILTER(WHERE j.status='succeeded') AS succeeded,
                count(*) FILTER(WHERE j.status='failed') AS failed
            FROM ranges r LEFT JOIN generation_jobs j
                ON j.step<>'restore' AND j.created_at >= r.start AT TIME ZONE 'Asia/Shanghai'
               AND j.created_at < (r.start+r.span) AT TIME ZONE 'Asia/Shanghai'
            GROUP BY r.period,r.start ORDER BY r.start""").fetchall()
        jobs=db.execute("""SELECT j.id,j.status,j.step,j.duration,j.created_at,j.completed_at,j.tokens,
                j.error,j.error_code,j.retry_of,j.base_job_id,j.game_id,j.version_id,
                coalesce(j.evidence ? 'files',false) AS candidate,
                COALESCE(v.prefix,j.evidence->>'prefix') AS prefix,v.metadata->>'title' AS title,
                j.evidence->>'verdict' AS verdict, j.evidence->>'revision' AS repairs,
                (SELECT r.id FROM generation_jobs r WHERE r.retry_of=j.id ORDER BY created_at DESC LIMIT 1) AS retried,
                (SELECT jsonb_agg(e-'message' ORDER BY n) FROM jsonb_array_elements(j.events)
                WITH ORDINALITY t(e,n)) AS events
                FROM job_activity j LEFT JOIN game_versions v ON v.game_id=j.game_id AND v.id=j.version_id
                ORDER BY j.created_at DESC LIMIT 200""").fetchall()
        featured=db.execute("""SELECT id,title,featured_rank FROM published_games WHERE featured_rank IS NOT NULL
                     ORDER BY featured_rank""").fetchall()
        versions=db.execute("""SELECT v.game_id,v.id AS version,v.created_at,v.prefix,v.quarantined,
                 g.revision+g.moderation_changes AS revision,g.status,g.visibility,g.featured_rank,g.owner_id IS NOT NULL AS owned,
                 g.published_version_id,coalesce(v.metadata->>'title',g.title) AS title,
                 coalesce(v.metadata->>'description',g.description) AS description,g.author,
                 coalesce(v.metadata->'tags'->>0,g.tags[1]) AS tag,v.released_at,
                 (SELECT count(*) FROM jsonb_object_keys(v.files)) AS objects
                 FROM game_versions v JOIN games g ON v.game_id=g.id ORDER BY v.created_at DESC""").fetchall()
        reports=db.execute("""SELECT r.id,r.game_id,r.version_id AS version,r.reason,r.created_at,
                 r.resolved_at,r.resolution,v.metadata->>'title' AS title
                 FROM reports r JOIN game_versions v ON v.game_id=r.game_id AND v.id=r.version_id
                 ORDER BY (r.resolved_at IS NULL) DESC,r.created_at DESC""").fetchall()
        logs=db.execute("""SELECT left(actor::text,8) AS actor,action,reason,game_id,version_id,
                job_id,new_job_id,report_id,target_user_id,created_at FROM maintenance_log ORDER BY id DESC LIMIT 200""").fetchall()
    for job in jobs:
        job["error"] = EDIT_ERRORS.get(job["error_code"], job["error"])
    return dict(stats=stats,jobs=jobs,versions=versions,reports=reports,logs=logs,featured=featured,
                operator={"id":user["id"],"name":user["display_name"]},site=ORIGINS[0],
                review_policy=review_policy,
                trend={period:[r for r in trend if r["period"]==period] for period in ("week","today")})


def lookup(db,target,lock=False):
    row=db.execute("""SELECT g.status,g.owner_id,g.published_version_id,g.revision+g.moderation_changes AS revision,v.quarantined,v.files,v.prefix,v.metadata
                   FROM games g JOIN game_versions v ON g.id=v.game_id WHERE g.id=%s AND v.id=%s"""
                   +(" FOR UPDATE OF g,v" if lock else ""),(target.game_id,target.version)).fetchone()
    if not row:
        raise HTTPException(404,"版本不存在。")
    return row


def inspect_files(row):
    client=store()
    files=[]
    cover=None
    for name,spec in sorted(row["files"].items()):
        try:
            body=read_object(client,row["prefix"]+name,spec)
            state="ok"
            if name=="cover.png" and len(body)<=4*1024*1024 and body.startswith(b"\x89PNG\r\n\x1a\n"):
                cover=b64encode(body).decode()
        except ValueError:
            state="damaged"
        except Exception as exc:
            state="missing" if getattr(exc,"code","")=="NoSuchKey" else "unavailable"
        files.append(dict(name=name,size=spec["size"],hash=spec["sha256"],state=state))
    return {"files":files,"cover":cover,"healthy":bool(files) and all(f["state"]=="ok" for f in files)}


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID


@admin_router.post("/admin/candidate")
def inspect_candidate(data:Candidate,user=Depends(require_maintainer)):
    with connect() as db:
        row=db.execute("""SELECT evidence->>'prefix' AS prefix,evidence->'files' AS files
                    FROM generation_jobs WHERE id=%s AND status='failed' AND step='upload'
                    AND evidence ? 'files'""",(data.job_id,)).fetchone()
    if not row:
        raise HTTPException(404,"该任务没有可核验的候选包。")
    return inspect_files(row)


@admin_router.post("/admin/inspect")
def inspect(data:Target,user=Depends(require_maintainer)):
    with connect() as db:
        version=lookup(db,data)
    return inspect_files(version)


@admin_router.post("/admin/retry",status_code=202)
def retry(data:Retry,user=Depends(require_maintainer)):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(712405)")
        actor_lock(db,user)
        job=db.execute("""SELECT owner_id,prompt,asset_id FROM generation_jobs
                        WHERE id=%s AND status='failed' FOR UPDATE""",(data.job_id,)).fetchone()
        if not job:
            raise HTTPException(404,"未找到失败任务。")
        if db.execute("SELECT 1 FROM generation_jobs WHERE retry_of=%s",(data.job_id,)).fetchone():
            raise HTTPException(409,"已有重试记录，请查看最新任务。")
        if job["owner_id"]==user["id"]:
            raise HTTPException(403,"个人任务请从工作室重试。")
        if db.execute("""SELECT count(*) AS n FROM maintenance_log WHERE actor=%s AND action='retry'
                   AND (created_at AT TIME ZONE 'Asia/Shanghai')::date=quota_day()""",
                   (user["id"],)).fetchone()["n"]>=3:
            raise HTTPException(429,"每位管理员每天最多代为重试 3 次。")
        result=enqueue(db,job["owner_id"],Submission(request_id=uuid4(),prompt=job["prompt"],
                       asset_id=job["asset_id"],retry_of=data.job_id),sponsored=True)
        audit(db,user,"retry",data.reason,job=data.job_id,new=result["id"])
        return result


@admin_router.post("/admin/actions")
def decide(data:Decision,user=Depends(require_maintainer)):
    game,version,action=data.game_id,data.version,data.action
    with connect() as db:
        actor_lock(db,user)
        row=lookup(db,data,True)
        if row["owner_id"] is not None and action=="metadata":
            raise HTTPException(409,"用户作品的公开资料需要由作者重新送审。")
        if row["owner_id"] is not None and action=="restore":
            if row["owner_id"]==user["id"] or not db.execute("""SELECT 1 FROM publication_requests r
                 JOIN games g ON g.id=r.game_id JOIN game_versions v ON (v.game_id,v.id)=(g.id,r.version_id)
                 WHERE r.game_id=%s AND r.version_id=%s AND r.status='approved' AND r.owner_id=g.owner_id
                  AND r.manifest_sha=v.files->'manifest.json'->>'sha256'
                  AND r.cover_sha=v.files->'cover.png'->>'sha256'
                  AND coalesce(r.snapshot->'artwork','{}'::jsonb)=g.artwork
                  AND coalesce((r.snapshot->>'portfolio')::boolean,false)=g.portfolio_linked
                  AND (r.snapshot-'artwork'-'portfolio')=jsonb_build_object('title',g.title,'author',g.author,'description',g.description,
                        'tag',g.tags[1],'controls',g.controls,'visibility',g.visibility)""",(game,version)).fetchone():
                raise HTTPException(409,"只能由独立管理员恢复已审核且资料未变化的版本。")
        if row["revision"]!=data.revision:
            conflict()
        current=row["published_version_id"]==version
        if data.report_id:
            if action not in ("keep","withdraw","quarantine") or not db.execute(
                """UPDATE reports SET resolved_at=now(),resolution=%s WHERE id=%s AND game_id=%s
                AND version_id=%s AND resolved_at IS NULL RETURNING id""",
                (action,data.report_id,game,version)).fetchone():
                conflict()
        if action in ("restore","release") and not inspect_files(row)["healthy"]:
            raise HTTPException(409,"文件缺失、损坏或不可读取，不能恢复。")
        if action=="keep":
            if not data.report_id:
                conflict()
        elif action in ("quarantine","release"):
            isolate=action=="quarantine"
            if row["quarantined"]==isolate:
                conflict()
            # A restored copy has identical executable bytes. Isolate the complete
            # family so a copy cannot bypass a decision on its source.
            family=db.execute("""UPDATE game_versions v SET quarantined=%s
                       WHERE v.game_id=%s AND coalesce(v.restore_root,v.id)=(
                         SELECT coalesce(restore_root,id) FROM game_versions WHERE game_id=%s AND id=%s)
                       RETURNING id""",(isolate,game,game,version)).fetchall()
            affected=[v["id"] for v in family]
            current=row["published_version_id"] in affected
            db.execute("DELETE FROM preview_grants WHERE game_id=%s AND version_id=ANY(%s)",(game,affected))
            if isolate and current:
                db.execute("UPDATE games SET status='withdrawn' WHERE id=%s",(game,))
        elif action in ("withdraw","restore"):
            withdraw=action=="withdraw"
            if (not current or row["status"]!=("published" if withdraw else "withdrawn")
                    or (not withdraw and row["quarantined"])):
                conflict()
            db.execute("UPDATE games SET status=%s WHERE id=%s",("withdrawn" if withdraw else "published",game))
            db.execute("DELETE FROM preview_grants WHERE game_id=%s",(game,))
        elif action=="redraft":
            if not current or row["status"]!="withdrawn" or not row["owner_id"] or row["quarantined"]:
                conflict()
            if row["owner_id"]==user["id"]:
                raise HTTPException(403,"请由另一位管理员处理自己的作品。")
            db.execute("""UPDATE games SET status='draft',published_version_id=NULL,published_at=NULL,
                        featured_rank=NULL WHERE id=%s""",(game,))
            db.execute("DELETE FROM share_links WHERE game_id=%s",(game,))
        elif action=="metadata":
            if not (data.title and data.description and data.tag):
                raise HTTPException(422,"请填写标题、简介与标签。")
            check_text(data.title,data.description,data.tag)
            meta={**row["metadata"],"title":data.title,"description":data.description,
                  "tags":[data.tag,*row["metadata"].get("tags",[])[1:]]}
            db.execute("UPDATE game_versions SET metadata=%s WHERE game_id=%s AND id=%s",
                       (Jsonb(meta),game,version))
            if current or not row["published_version_id"]:
                db.execute("UPDATE games SET title=%s,description=%s,tags=%s WHERE id=%s",
                           (data.title,data.description,meta["tags"],game))
        # Isolating an unrelated draft must not abandon a pending review of the live version.
        affects_game = current or action not in ("quarantine","release")
        if action!="keep" and not affects_game:
            db.execute("UPDATE games SET moderation_changes=moderation_changes+1 WHERE id=%s",(game,))
            db.execute("""UPDATE publication_requests SET status='outdated',decided_at=now(),
                       reason='本次送审版本已隔离，请联系管理员。'
                       WHERE game_id=%s AND version_id=ANY(%s) AND status='pending'""",(game,affected))
            db.execute("""DELETE FROM review_grants WHERE review_id IN
                       (SELECT id FROM publication_requests WHERE game_id=%s AND version_id=ANY(%s))""",(game,affected))
        elif action!="keep":
            db.execute("""UPDATE publication_requests SET status='outdated',decided_at=now(),
                   reason='作品状态已变更，原审核单失效。请确认后重新提交。'
                   WHERE game_id=%s AND status='pending'""",(game,))
            db.execute("""DELETE FROM review_grants WHERE review_id IN
                       (SELECT id FROM publication_requests WHERE game_id=%s)""",(game,))
            if action=="withdraw" or (action=="quarantine" and current):
                db.execute("DELETE FROM share_links WHERE game_id=%s",(game,))
                db.execute("UPDATE games SET featured_rank=NULL WHERE id=%s",(game,))
            db.execute("UPDATE games SET revision=revision+1 WHERE id=%s",(game,))
        audit(db,user,action,data.reason,game=game,version=version,report=data.report_id)
        return {"ok":True}
