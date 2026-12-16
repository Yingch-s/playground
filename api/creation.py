"""Private assets, observable creation jobs and explicit publication of verified versions."""
import hashlib
import io
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image, ImageOps
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from quota import check_admission
from policy import flagged
from auth import protect_mutations, require_user, session_hash
from presentation import creator_detail
from services import COVERS, cancel_active, BUCKET, CONTENT_ORIGIN, connect, digest, read_object, store

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
UPLOAD_LIMIT = 5 * 1024 * 1024
TYPES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}


def normalize(data, mime):
    try:
        with Image.open(io.BytesIO(data), formats=[TYPES[mime]]) as im:
            if im.width * im.height > 12_000_000 or getattr(im, "n_frames", 1) != 1:
                raise ValueError
            im = ImageOps.exif_transpose(im).convert("RGBA")
            im.thumbnail((640,640), Image.Resampling.LANCZOS)
            im.info.clear()
            if not im.getbbox():
                raise ValueError
            buf = io.BytesIO()
            im.save(buf, "PNG")
            return buf.getvalue()
    except (KeyError, OSError, ValueError, Image.DecompressionBombError, SyntaxError, EOFError):
        raise HTTPException(422,"请使用有效的静态 PNG、JPEG 或 WebP 图片，最多 1200 万像素。") from None


def check_text(*fields):
    if flagged(*fields):
        raise HTTPException(422,"请移除站外链接、敏感信息索取或不适宜的内容。")


def save_image(owner, data, mime):
    png = normalize(data, mime)
    spec = {"sha256": digest(png), "type": "image/png", "size": len(png)}
    asset = uuid4()
    key = f"uploads/{owner}/{asset}.png"
    objects = store()
    with connect() as db:
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",(owner,))
        if db.execute("""SELECT count(*) AS n FROM assets WHERE owner_id=%s
                      AND created_at>now()-interval '1 day'""",(owner,)).fetchone()["n"]>=30:
            raise HTTPException(429,"24 小时最多上传 30 张图片。")
        db.execute("INSERT INTO assets(id,owner_id,object_key,spec) VALUES (%s,%s,%s,%s)",
                   (asset,owner,key,Jsonb(spec)))
        try:
            objects.put_object(BUCKET, key, io.BytesIO(png), len(png), content_type="image/png")
            read_object(objects,key,spec)
        except Exception:
            raise HTTPException(503,"图片保存失败，请稍后重试。") from None
    return {"id": asset, "size":len(png)}


@router.post("/assets", status_code=201)
async def upload(request: Request, user=Depends(require_user)):
    mime = request.headers.get("content-type","").split(";")[0].lower()
    if mime not in TYPES:
        raise HTTPException(415, "请选择 PNG、JPEG 或 WebP 图片。")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > UPLOAD_LIMIT:
            raise HTTPException(413, "图片不能超过 5 MB。")
        raw.extend(chunk)
    return await run_in_threadpool(save_image, user["id"], bytes(raw), mime)


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    prompt: str = Field(min_length=1, max_length=600, pattern=r"^[^\x00]*$")
    request_id: UUID
    asset_id: UUID | None = None
    retry_of: UUID | None = None
    base_job_id: UUID | None = None
    is_edit: bool = False


@router.post("/jobs", status_code=202)
def submit(data: Submission, user=Depends(require_user)):
    with connect() as db:
        return enqueue(db,user["id"],data)


def enqueue(db,owner,data,*,sponsored=False):
    db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (owner,))
    if data.retry_of:
        original = db.execute("""SELECT * FROM generation_jobs WHERE id=%s AND owner_id=%s
               AND status IN ('failed','cancelled') AND prompt=%s AND asset_id IS NOT DISTINCT FROM %s""",
               (data.retry_of,owner,data.prompt,data.asset_id)).fetchone()
        if not original or (data.base_job_id and data.base_job_id!=original["base_job_id"]):
            raise HTTPException(404,"未找到可重试任务。")
        data.base_job_id=original["base_job_id"]
        data.is_edit=original["is_edit"]
    if data.is_edit and not data.base_job_id:
        raise HTTPException(422,"请先选择要修改的版本。")
    if data.is_edit:
        parent=db.execute("SELECT asset_id FROM generation_jobs WHERE id=%s AND owner_id=%s",
                          (data.base_job_id,owner)).fetchone()
        if not parent or (data.asset_id and data.asset_id!=parent["asset_id"]):
            raise HTTPException(404,"找不到修改来源或素材。")
        data.asset_id=parent["asset_id"]
    prev = db.execute("SELECT * FROM generation_jobs WHERE owner_id=%s AND request_id=%s",
                      (owner,data.request_id)).fetchone()
    if prev:
        if any(prev[k]!=getattr(data,k) for k in ("prompt","asset_id","retry_of","base_job_id","is_edit")):
            raise HTTPException(409,"请求编号已使用，请重新提交。")
        return {"id":prev["id"]}
    check_text(data.prompt)
    if data.base_job_id:
        verified(db,data.base_job_id,owner)
    if data.asset_id and not db.execute("SELECT id FROM assets WHERE id=%s AND owner_id=%s",
                                       (data.asset_id,owner)).fetchone():
        raise HTTPException(404,"找不到这张图片。")
    if db.execute("SELECT id FROM generation_jobs WHERE owner_id=%s AND status IN ('pending','running')",
                  (owner,)).fetchone():
        raise HTTPException(409,"还有一个任务正在生成，请在作品中查看。")
    # Completed drafts are already charged to the daily allocation. Limit repeated
    # failures and cancellations separately so a larger allocation remains usable.
    if db.execute("""SELECT count(*) AS n FROM generation_jobs WHERE owner_id=%s
                   AND status IN ('failed','cancelled')
                   AND created_at>now()-interval '1 hour'""",(owner,)).fetchone()["n"]>=10:
        raise HTTPException(429,"过去一小时已有 10 次失败或取消，请稍后重试。")
    upload_only=bool(data.retry_of and original["error_code"]=="upload_failed"
                     and original["evidence"]
                     and {"bundle","revision","cover","manifest"}<=original["evidence"].keys())
    mode="upload" if upload_only else "support" if sponsored else "standard"
    check_admission(db,owner,mode)
    result=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,asset_id,retry_of,base_job_id,is_edit,billing_mode)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (owner,data.request_id,data.prompt,data.asset_id,data.retry_of,data.base_job_id,data.is_edit,mode)).fetchone()
    db.execute("""INSERT INTO task_credits(job_id,owner_id,state) VALUES (%s,%s,%s)""",
               (result["id"],owner,"held" if mode=="standard" else "exempt"))
    return result


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: UUID, user=Depends(require_user)):
    with connect() as db:
        result=cancel_active(db,job_id,user["id"])
        if not result:
            result=db.execute("SELECT id,status FROM generation_jobs WHERE id=%s AND owner_id=%s",
                              (job_id,user["id"])).fetchone()
            if not result:
                raise HTTPException(404,"任务不存在。")
            if result["status"]!="cancelled":
                raise HTTPException(409,"任务已经结束。")
        return result


SUMMARY="""
    SELECT j.id,j.prompt,j.status,j.created_at,j.step,j.game_id,j.duration,j.version_id,
           (SELECT count(*) FROM game_versions old WHERE old.game_id=v.game_id AND
             (old.created_at,old.id)<=(v.created_at,v.id)) AS version_number,
           coalesce(g.archived,false) AS archived,g.revision,
           j.base_job_id,j.is_edit,j.retry_of,j.completed_at,j.queue_position,v.metadata->>'title' AS title,
           coalesce(j.game_id,b.game_id) AS work_id,g.visibility,g.title AS live_title,
           (SELECT l.id FROM share_links l WHERE l.game_id=j.game_id AND g.published_version_id=j.version_id) AS link_id,
           g.published_version_id AS live_version,v.released_at,
           coalesce((SELECT count(*) FROM play_sessions p WHERE p.game_id=j.game_id
             AND p.version_id=j.version_id AND p.feedback IS NOT NULL),0) AS feedback_count,
           credit.state AS credit_state,credit.day AS credit_day,
           coalesce(j.error_code='upload_failed' AND j.evidence ?& array['bundle','revision','cover','manifest'],false) AS retry_upload,
           (SELECT jsonb_build_object('id',r.id,'status',r.status,'created_at',r.created_at,
            'decided_at',r.decided_at,'reason',r.reason,'snapshot',r.snapshot,'legacy',r.legacy,
            'auto_revision',r.auto_revision)
            FROM publication_requests r WHERE r.game_id=j.game_id AND r.version_id=j.version_id
            ORDER BY r.created_at DESC LIMIT 1) AS review,
           (SELECT r.job_id FROM publication_requests r WHERE r.game_id=j.game_id AND r.status='pending') AS pending_job,
           CASE WHEN v.quarantined THEN 'quarantined' WHEN g.status='withdrawn' THEN 'withdrawn'
           WHEN g.published_version_id=j.version_id THEN 'published' WHEN v.released_at IS NOT NULL
           THEN 'history' WHEN v.id IS NOT NULL THEN 'draft' END AS publication
    FROM job_activity j LEFT JOIN task_credits credit ON credit.job_id=j.id LEFT JOIN generation_jobs b ON b.id=j.base_job_id AND b.owner_id=j.owner_id LEFT JOIN games g ON g.id=j.game_id
    LEFT JOIN game_versions v ON (v.game_id,v.id)=(j.game_id,j.version_id)
"""


@router.get("/jobs")
def library(user=Depends(require_user)):
    with connect() as db:
        return db.execute(SUMMARY+" WHERE j.owner_id=%s ORDER BY j.created_at DESC,j.id DESC",
                          (user["id"],)).fetchall()


@router.get("/jobs/{job_id}/cover")
def private_cover(job_id:UUID,user=Depends(require_user)):
    with connect() as db:
        v=db.execute("""SELECT v.prefix,v.files->'cover.png' AS cover
                   FROM generation_jobs j JOIN game_versions v ON (v.game_id,v.id)=(j.game_id,j.version_id)
                   JOIN games g ON g.id=j.game_id AND g.owner_id=j.owner_id
                   WHERE j.id=%s AND j.owner_id=%s AND j.status='succeeded'
                     AND g.status<>'withdrawn' AND NOT v.quarantined""",(job_id,user["id"])).fetchone()
    if not v or not v["cover"]:
        raise HTTPException(404,"封面不可用。")
    try:
        body=read_object(store(),v["prefix"]+"cover.png",v["cover"])
        with Image.open(io.BytesIO(body)) as im:
            if im.width*im.height>4000000:
                raise ValueError
            im.thumbnail((420,236))
            output=io.BytesIO()
            im.convert("RGB").save(output,"WEBP",quality=80)
    except Exception:
        raise HTTPException(502,"暂时无法读取封面。") from None
    return Response(output.getvalue(),media_type="image/webp",headers={"X-Content-Type-Options":"nosniff"})


@router.get("/jobs/{job_id}")
def job(job_id: UUID,user=Depends(require_user)):
    with connect() as db:
        item=db.execute(SUMMARY+" WHERE j.id=%s AND j.owner_id=%s",(job_id,user["id"])).fetchone()
        if not item:
            raise HTTPException(404,"任务不存在。")
        item.update(db.execute("""SELECT j.started_at,j.events,j.asset_id,j.error_code,j.evidence->'visual' AS visual,
            v.metadata->>'description' AS description,v.metadata->>'controls' AS controls,
            v.metadata->'tags'->>0 AS tag,g.published_version_id,g.revision,v.files AS private_files,
            v.metadata->>'author' AS version_author,v.metadata->'artwork' AS artwork,
            (SELECT display_name FROM users WHERE id=j.owner_id) AS nickname,
            (SELECT revision FROM publication_policy WHERE singleton) AS policy_revision,
            EXISTS(SELECT 1 FROM publication_policy p JOIN users u ON u.id=p.enabled_by
                   WHERE u.role='maintainer' AND u.id<>j.owner_id) AS auto_approval,
            (SELECT EXISTS(SELECT 1 FROM users WHERE role='maintainer' AND id<>j.owner_id)) AS can_submit
            FROM generation_jobs j LEFT JOIN games g ON g.id=j.game_id
            LEFT JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
            WHERE j.id=%s AND j.owner_id=%s""",(job_id,user["id"])).fetchone())
        item["history"]=db.execute(SUMMARY+""" WHERE j.game_id=%s AND j.owner_id=%s
                   ORDER BY j.created_at DESC""",(item["game_id"],user["id"])).fetchall()
        item["conversation"]=db.execute("""
            WITH RECURSIVE turns AS (
                SELECT id,base_job_id,is_edit,prompt,version_id,status,0 AS depth
                FROM generation_jobs WHERE id=%s AND owner_id=%s
                UNION ALL
                SELECT j.id,j.base_job_id,j.is_edit,j.prompt,j.version_id,j.status,t.depth+1
                FROM turns t JOIN generation_jobs j ON j.id=t.base_job_id
                WHERE t.is_edit AND j.owner_id=%s AND t.depth<30
            )
            SELECT id,prompt,version_id,status FROM turns WHERE depth>0 ORDER BY depth DESC""",
            (job_id,user["id"],user["id"])).fetchall()
        files=item.pop("private_files") or {}
        item["covers"]=[frame for frame,name in COVERS.items() if name in files]
        return creator_detail(item)


def verified(db, job_id, owner):
    row=db.execute("""
        SELECT j.game_id,j.version_id,j.evidence,g.status,g.published_version_id,g.revision,v.prefix,v.files,v.quarantined,v.metadata
        FROM generation_jobs j JOIN games g ON g.id=j.game_id AND g.owner_id=j.owner_id
        JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
        WHERE j.id=%s AND j.owner_id=%s AND j.status='succeeded' FOR UPDATE OF g
    """,(job_id,owner)).fetchone()
    if not row:
        raise HTTPException(404,"找不到已通过验证的版本。")
    manifest=row["files"].get("manifest.json",{}).get("sha256")
    if (row["quarantined"] or row["status"]=="withdrawn" or not manifest or not row["evidence"]
            or row["evidence"].get("manifest")!=manifest or row["evidence"].get("verdict")!="pass"):
        raise HTTPException(409,"该版本暂不可用。")
    return row


@router.post("/jobs/{job_id}/preview")
def preview(job_id:UUID, request:Request, user=Depends(require_user)):
    token=secrets.token_urlsafe(32)
    with connect() as db:
        row=verified(db,job_id,user["id"])
        db.execute("DELETE FROM preview_grants WHERE expires_at<=now()")
        db.execute("""INSERT INTO preview_grants(grant_hash,session_hash,game_id,version_id,expires_at,revision)
                   VALUES(%s,%s,%s,%s,now()+interval '30 minutes',%s)""",
                   (hashlib.sha256(token.encode()).digest(),session_hash(request),row["game_id"],row["version_id"],row["revision"]))
    return {"manifest":f"{CONTENT_ORIGIN}/preview/{token}/{row['prefix']}manifest.json"}


class Publication(BaseModel):
    revision: int = Field(default=0,ge=0)
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    title: str = Field(min_length=1,max_length=40,pattern=r"^[^\x00]*$")
    description: str = Field(min_length=1,max_length=200,pattern=r"^[^\x00]*$")
    tag: str = Field(min_length=1,max_length=12,pattern=r"^[^\x00]*$")
    version: str = Field(pattern=r"^[0-9a-f]{20}$")


@router.post("/jobs/{job_id}/publish")
def publish(job_id:UUID, data:Publication, request:Request, user=Depends(require_user)):
    with connect() as db:
        verified(db,job_id,user["id"])
        raise HTTPException(409,"发布流程已更新，请刷新页面后提交审核。")
