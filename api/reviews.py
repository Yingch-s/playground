"""Moderated releases. Author drafts and public version pointers stay independent."""
import hashlib
import json
import re
import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from auth import protect_admin_mutations, protect_mutations, require_maintainer, require_user, session_hash
from roles import actor_lock
from creation import check_text, verified
from services import COVERS, CONTENT_ORIGIN, connect, read_object, store

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(protect_admin_mutations)])


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Fields):
    author: str = Field(min_length=2, max_length=24, pattern=r"^[\p{L}\p{N} _·-]+$")


class ProfileChange(Profile):
    avatar: int | None = Field(default=None, strict=True, ge=0, le=6)
    portfolio_enabled: StrictBool | None = None


class Artwork(Fields):
    frame: Literal["live","start","win"] = "live"
    x: int = Field(default=50, ge=0, le=100, strict=True)
    y: int = Field(default=50, ge=0, le=100, strict=True)
    zoom: int = Field(default=100, ge=100, le=180, strict=True)


class Submission(Profile):
    artwork: Artwork | None = None
    portfolio: StrictBool = False
    request_id: UUID
    policy_revision: int | None = Field(default=None, ge=0)
    title: str = Field(min_length=1, max_length=40, pattern=r"^[^\x00]*$")
    description: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00]*$")
    tag: str = Field(min_length=1, max_length=12, pattern=r"^[^\x00]*$")
    controls: str = Field(min_length=2, max_length=240, pattern=r"^[^\x00]*$")
    version: str = Field(pattern=r"^[0-9a-f]{20}$")
    revision: int = Field(ge=0)
    visibility: Literal["public","link"] = "public"


class Decision(Fields):
    action: Literal["approve", "reject"]
    reason: str = Field(default="", max_length=240, pattern=r"^[^\x00]*$")
    note: str = Field(default="", max_length=240, pattern=r"^[^\x00]*$")


class PolicyChange(Fields):
    reason: str = Field(default="",max_length=160,pattern=r"^[^\x00]*$")
    automatic: StrictBool
    revision: int = Field(ge=0)


@admin_router.post("/admin/review-policy")
def set_review_policy(data:PolicyChange, user=Depends(require_maintainer)):
    with connect() as db:
        actor_lock(db,user)
        policy=db.execute("""SELECT enabled_by IS NOT NULL AS automatic,revision
                             FROM publication_policy WHERE singleton FOR UPDATE""").fetchone()
        if policy["revision"]!=data.revision:
            raise HTTPException(409,"审批方式已变更，请刷新后重新确认。")
        if policy["automatic"]==data.automatic:
            return policy
        result=db.execute("""UPDATE publication_policy SET enabled_by=%s,revision=revision+1
                    WHERE singleton RETURNING enabled_by IS NOT NULL AS automatic,revision""",
                    (user["id"] if data.automatic else None,)).fetchone()
        action="人工审核 → 自动审批" if data.automatic else "自动审批 → 人工审核"
        if data.reason:
            action += " · "+data.reason
        db.execute("""INSERT INTO maintenance_log(actor,action,reason)
                      VALUES (%s,'review_policy',%s)""",
                   (user["id"], f"{action} · 规则 {result['revision']}"))
        return result


def log(db, actor, action, row, reason):
    db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id,job_id)
                VALUES (%s,%s,%s,%s,%s,%s)""",
               (actor, action, reason, row["game_id"], row["version_id"], row["job_id"]))


def validate_name(name):
    if (not 2 <= len(name) <= 24 or not re.fullmatch(r"[\w ·-]+", name)
            or not any(c.isalnum() for c in name)):
        raise HTTPException(422, "请使用 2 至 24 个文字、数字、空格或连接符，至少包含一个文字或数字。")
    check_text(name)


@router.put("/profile")
def profile(data: ProfileChange, user=Depends(require_user)):
    validate_name(data.author)
    with connect() as db:
        return db.execute("""UPDATE users SET display_name=%s, nickname_confirmed=true,
                          avatar=COALESCE(%s,avatar), portfolio_enabled=COALESCE(%s,portfolio_enabled)
                          WHERE id=%s AND role='creator'
                          RETURNING display_name, avatar, portfolio_enabled""",
                          (data.author,data.avatar,data.portfolio_enabled,user["id"])).fetchone()


@router.get("/inbox")
def inbox(user=Depends(require_user)):
    with connect() as db:
        return db.execute("""SELECT id,job_id,status,snapshot->>'title' AS title,reason,decided_at,auto_revision
          FROM publication_requests WHERE owner_id=%s AND seen_at IS NULL
          AND status IN ('approved','rejected','outdated') ORDER BY decided_at DESC LIMIT 30""",
          (user["id"],)).fetchall()


@router.post("/inbox/{review_id}/read")
def mark_seen(review_id:UUID, user=Depends(require_user)):
    with connect() as db:
        db.execute("""UPDATE publication_requests SET seen_at=now() WHERE owner_id=%s AND id=%s
                    AND decided_at IS NOT NULL""", (user["id"],review_id))
    return {"ok":True}


def check_package(row):
    """Verify object bytes and manifest membership, including the submitted cover."""
    try:
        objects = store()
        files = row["files"]
        required = {"manifest.json","index.html","game.js","cover.png"}
        if (not required.issubset(files) or row["manifest_sha"] != files["manifest.json"]["sha256"]
                or row["cover_sha"] != files["cover.png"]["sha256"]):
            raise ValueError
        manifest = json.loads(read_object(objects, row["prefix"]+"manifest.json",files["manifest.json"]))
        if (manifest["game"] != row["game_id"] or manifest["version"] != row["version_id"]
                or manifest["entry"] != "index.html"
                or manifest["files"] != {k:v for k,v in files.items() if k != "manifest.json"}):
            raise ValueError
        for name,spec in manifest["files"].items():
            read_object(objects, row["prefix"]+name, spec)
    except Exception:
        raise HTTPException(409,"暂时无法确认游戏文件完整，请稍后重试。") from None


@router.post("/jobs/{job_id}/review",status_code=201)
def submit(job_id:UUID, data:Submission, request:Request, user=Depends(require_user)):
    owner = user["id"]
    validate_name(data.author)
    check_text(data.title, data.description, data.tag, data.controls)
    snapshot = data.model_dump(exclude={"version","revision","request_id","policy_revision"}, exclude_none=True)
    if not data.portfolio:
        snapshot.pop("portfolio",None)
    with connect() as db:
        profile=db.execute("SELECT portfolio_enabled FROM users WHERE id=%s FOR UPDATE",(owner,)).fetchone()
        previous=db.execute("""SELECT id,job_id,version_id,revision,snapshot,status FROM publication_requests
            WHERE owner_id=%s AND request_id=%s""",(owner,data.request_id)).fetchone()
        if previous:
            if (previous["job_id"],previous["version_id"],previous["revision"],previous["snapshot"]) != (
                    job_id,data.version,data.revision,snapshot):
                raise HTTPException(409,"请求编号已用于其他内容。")
            return {"id":previous["id"],"status":previous["status"]}
        row=verified(db,job_id,owner)
        if data.portfolio and (data.visibility!="public" or not profile["portfolio_enabled"]):
            raise HTTPException(409,"在账号设置中开启作品集后，可关联公开展示的作品。")
        if data.artwork and COVERS[data.artwork.frame] not in row["files"]:
            raise HTTPException(409,"这张封面暂不可用，请重新选择。")
        if row["version_id"]!=data.version or row["revision"]!=data.revision:
            raise HTTPException(409,"作品已变化，请刷新并重新试玩。")
        if db.execute("SELECT 1 FROM publication_requests WHERE game_id=%s AND status='pending'",
                      (row["game_id"],)).fetchone():
            raise HTTPException(409,"这个作品已有待审版本，可在作品页撤回后重新提交。")
        if not db.execute("SELECT 1 FROM users WHERE role='maintainer' AND id<>%s LIMIT 1",(owner,)).fetchone():
            raise HTTPException(409,"发布服务暂时不可用。草稿已保留，请稍后再试或联系平台。")
        if not db.execute("""SELECT 1 FROM preview_grants WHERE session_hash=%s AND game_id=%s
                AND version_id=%s AND expires_at>now() AND revision=%s AND opened_at IS NOT NULL""",
                (session_hash(request),row["game_id"],data.version,data.revision)).fetchone():
            raise HTTPException(409,"请先在当前页面试玩这个版本。")
        # Serialize a mode change against the publication transaction. The policy owner
        # cannot use automatic review to publish their own work.
        policy=db.execute("""SELECT p.revision,u.id AS operator FROM publication_policy p
            LEFT JOIN users u ON u.id=p.enabled_by AND u.role='maintainer'
            WHERE p.singleton FOR SHARE OF p""").fetchone()
        if data.policy_revision is not None and data.policy_revision!=policy["revision"]:
            raise HTTPException(409,"审批方式已改变，请刷新页面后确认发布范围。")
        automatic=policy["operator"] is not None and policy["operator"]!=owner
        row.update(job_id=job_id,snapshot=snapshot,manifest_sha=row["evidence"]["manifest"],
                   cover_sha=row["files"].get("cover.png",{}).get("sha256"))
        if not row["cover_sha"]:
            raise HTTPException(409,"暂时无法读取游戏封面，请稍后重试。")
        if not automatic:
            check_package(row)
        result=db.execute("""INSERT INTO publication_requests
           (owner_id,request_id,job_id,game_id,version_id,revision,manifest_sha,cover_sha,snapshot)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,status""",
           (owner,data.request_id,job_id,row["game_id"],data.version,data.revision,
            row["manifest_sha"],row["cover_sha"],Jsonb(snapshot))).fetchone()
        log(db,owner,"submit",row,"提交发布审核")
        if automatic:
            # The same verified bytes, public fields and visibility rules apply to both modes.
            # Failure rolls back the submission, publication pointer, audit and notification.
            publish_approved(db,row)
            result=db.execute("""UPDATE publication_requests SET status='approved',
                   decided_at=now(),auto_revision=%s
                   WHERE id=%s AND status='pending' RETURNING id,status""",
                   (policy["revision"],result["id"])).fetchone()
            log(db,policy["operator"],"auto_approved",row,f"按规则 {policy['revision']} 自动批准发布")
        return result


@admin_router.get("/admin/reviews")
def queue(user=Depends(require_maintainer)):
    with connect() as db:
        return db.execute("""SELECT r.id,r.job_id,r.game_id,r.version_id,r.status,r.created_at,r.decided_at,
            r.reason,r.internal_note,r.legacy,r.auto_revision,r.snapshot,r.cover_sha,r.manifest_sha,
            r.owner_id=%s AS own,g.published_version_id AS live_version,
            CASE WHEN g.published_version_id IS NOT NULL THEN
             jsonb_build_object('title',g.title,'description',g.description,'tag',g.tags[1],
               'author',g.author,'controls',g.controls,'visibility',g.visibility) END AS live,
            j.evidence->'visual'->>'status' AS visual,j.evidence->>'verdict' AS verdict,
            j.asset_id IS NOT NULL AS has_asset
            FROM publication_requests r JOIN games g ON g.id=r.game_id
            JOIN generation_jobs j ON j.id=r.job_id
            ORDER BY (r.status='pending') DESC, CASE WHEN r.status='pending' THEN r.created_at END ASC,
                     r.decided_at DESC LIMIT 300""",(user["id"],)).fetchall()


def pending(db,review_id,user,*,author=False):
    base=db.execute("SELECT game_id,owner_id FROM publication_requests WHERE id=%s",(review_id,)).fetchone()
    if not base or (author and base["owner_id"]!=user["id"]):
        raise HTTPException(404,"未找到审核单。")
    if not author:
        actor_lock(db,user)
        if base["owner_id"]==user["id"]:
            raise HTTPException(403,"请由另一位管理员审核你的作品。")
    # Lock the game first, in the same order as moderation and resubmission.
    db.execute("SELECT id FROM games WHERE id=%s FOR UPDATE",(base["game_id"],))
    row=db.execute("""SELECT r.*,v.files,v.prefix,v.metadata,v.quarantined,g.status AS game_status,
            g.revision AS current_revision,g.owner_id AS game_owner,j.evidence->>'manifest' AS verified_hash,
            j.evidence->>'verdict' AS verdict
        FROM publication_requests r JOIN games g ON g.id=r.game_id
        JOIN game_versions v ON (v.game_id,v.id)=(r.game_id,r.version_id)
        JOIN generation_jobs j ON j.id=r.job_id AND j.status='succeeded'
          AND (j.game_id,j.version_id,j.owner_id)=(r.game_id,r.version_id,r.owner_id)
        WHERE r.id=%s FOR UPDATE OF r,v""",(review_id,)).fetchone()
    if not row or row["status"]!="pending":
        raise HTTPException(409,"审核单已处理或失效，请刷新查看。")
    return row


def ensure_current(row):
    if (row["game_status"]=="withdrawn" or row["quarantined"]
           or row["current_revision"]!=row["revision"] or row["game_owner"]!=row["owner_id"]
           or row["verified_hash"]!=row["manifest_sha"] or row["verdict"]!="pass"):
        raise HTTPException(409,"该版本或公开状态已变化，不能继续审核。")


@router.post("/reviews/{review_id}/withdraw")
def withdraw(review_id:UUID,user=Depends(require_user)):
    with connect() as db:
        row=pending(db,review_id,user,author=True)
        if row["legacy"]:
            raise HTTPException(409,"存量公开作品需完成补审。")
        db.execute("UPDATE publication_requests SET status='cancelled',decided_at=now() WHERE id=%s",
                   (review_id,))
        db.execute("DELETE FROM review_grants WHERE review_id=%s",(review_id,))
        log(db,user["id"],"cancel_review",row,"作者撤回审核")
    return {"status":"cancelled"}


@admin_router.post("/admin/reviews/{review_id}/preview")
def inspect(review_id:UUID, request:Request,user=Depends(require_maintainer)):
    token=secrets.token_urlsafe(32)
    with connect() as db:
        row=pending(db,review_id,user)
        ensure_current(row)
        check_package(row)
        db.execute("DELETE FROM review_grants WHERE expires_at<=now()")
        db.execute("""INSERT INTO review_grants(grant_hash,review_id,session_hash,expires_at)
                    VALUES (%s,%s,%s,now()+interval '15 minutes')""",
                   (hashlib.sha256(token.encode()).digest(),review_id,session_hash(request,admin=True)))
    return {"manifest": f"{CONTENT_ORIGIN}/review/{token}/{row['prefix']}manifest.json"}


def publish_approved(db, row):
    s=row["snapshot"]
    check_text(s["title"],s["author"],s["description"],s["tag"],s["controls"])
    validate_name(s["author"])
    check_package(row)
    art=s.get("artwork") or {}
    if COVERS.get(art.get("frame","live")) not in row["files"]:
        raise HTTPException(409,"所选封面不可用。")
    metadata={**row["metadata"],"title":s["title"],"author":s["author"],
              "description":s["description"],"tags":[s["tag"]],"controls":s["controls"],"artwork":art}
    db.execute("""UPDATE game_versions SET metadata=%s,released_at=now()
              WHERE game_id=%s AND id=%s""",(Jsonb(metadata),row["game_id"],row["version_id"]))
    db.execute("""UPDATE games SET title=%s,author=%s,description=%s,tags=%s,controls=%s,visibility=%s,
              portfolio_linked=%s,artwork=%s,featured_rank=CASE WHEN %s='public' THEN featured_rank ELSE NULL END,
              status='published',published_at=now(),published_version_id=%s,revision=revision+1 WHERE id=%s""",
              (s["title"],s["author"],s["description"],[s["tag"]],s["controls"],s["visibility"],
               bool(s.get("portfolio") and s["visibility"]=="public"),Jsonb(art),
               s["visibility"],row["version_id"],row["game_id"]))
    if s["visibility"]=="public":
        db.execute("DELETE FROM share_links WHERE game_id=%s",(row["game_id"],))
    db.execute("DELETE FROM preview_grants WHERE game_id=%s",(row["game_id"],))


@admin_router.post("/admin/reviews/{review_id}/decision")
def decide(review_id:UUID, data:Decision, request:Request, user=Depends(require_maintainer)):
    if data.action=="reject" and len(data.reason)<2:
        raise HTTPException(422,"请填写作者可以据此修改的退回原因。")
    with connect() as db:
        row=pending(db,review_id,user)
        if data.action=="approve":
            ensure_current(row)
            if not db.execute("""SELECT 1 FROM review_grants WHERE review_id=%s AND session_hash=%s
              AND expires_at>now() AND opened_at IS NOT NULL""",(review_id,session_hash(request,admin=True))).fetchone():
                raise HTTPException(409,"请先在当前会话打开待审版本试玩。")
            publish_approved(db,row)
            state="approved"
        else:
            state="rejected"
            if row["legacy"]:
                db.execute("""UPDATE games SET status='draft',published_version_id=NULL,published_at=NULL,
                    featured_rank=NULL,revision=revision+1 WHERE id=%s""",(row["game_id"],))
                db.execute("DELETE FROM share_links WHERE game_id=%s",(row["game_id"],))
        db.execute("""UPDATE publication_requests SET status=%s,reviewer_id=%s,reason=%s,internal_note=%s,
                    decided_at=now() WHERE id=%s""",(state,user["id"],data.reason,data.note,review_id))
        db.execute("DELETE FROM review_grants WHERE review_id=%s",(review_id,))
        log(db,user["id"],state,row,data.reason or "同意发布")
    return {"status":state,"game_id":row["game_id"],"version":row["version_id"]}
