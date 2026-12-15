"""Private assets, observable creation jobs and explicit publication of verified versions."""
import hashlib
import io
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, ImageOps
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from policy import flagged
from auth import protect_mutations, require_user, session_hash
from services import cancel_active, BUCKET, CONTENT_ORIGIN, EDIT_ERRORS, connect, digest, read_object, store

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


def enqueue(db,owner,data):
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
    if db.execute("""SELECT count(*) AS n FROM generation_jobs WHERE owner_id=%s
                   AND created_at>now()-interval '1 hour'""",(owner,)).fetchone()["n"]>=10:
        raise HTTPException(429,"每个账号每小时最多发起 10 次生成，含重试。")
    return db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,asset_id,retry_of,base_job_id,is_edit)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (owner,data.request_id,data.prompt,data.asset_id,data.retry_of,data.base_job_id,data.is_edit)).fetchone()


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
    SELECT j.id,j.prompt,j.status,j.created_at,j.step,j.game_id,j.duration,j.tokens,j.version_id,
           j.base_job_id,j.is_edit,j.retry_of,j.completed_at,j.queue_position,v.metadata->>'title' AS title,
           CASE WHEN v.quarantined THEN 'quarantined' WHEN g.status='withdrawn' THEN 'withdrawn'
           WHEN g.published_version_id=j.version_id THEN 'published' WHEN v.released_at IS NOT NULL
           THEN 'history' WHEN v.id IS NOT NULL THEN 'draft' END AS publication
    FROM job_activity j LEFT JOIN games g ON g.id=j.game_id
    LEFT JOIN game_versions v ON (v.game_id,v.id)=(j.game_id,j.version_id)
"""


@router.get("/jobs")
def library(user=Depends(require_user)):
    with connect() as db:
        return db.execute(SUMMARY+" WHERE j.owner_id=%s ORDER BY j.created_at DESC LIMIT 50",
                          (user["id"],)).fetchall()


@router.get("/jobs/{job_id}")
def job(job_id: UUID,user=Depends(require_user)):
    with connect() as db:
        item=db.execute(SUMMARY+" WHERE j.id=%s AND j.owner_id=%s",(job_id,user["id"])).fetchone()
        if not item:
            raise HTTPException(404,"任务不存在。")
        item.update(db.execute("""SELECT j.started_at,j.events,j.asset_id,j.error,j.error_code,j.evidence->'visual' AS visual,
            v.metadata->>'description' AS description,v.metadata->>'controls' AS controls,
            v.metadata->'tags'->>0 AS tag,v.prefix,g.published_version_id,g.revision
            FROM generation_jobs j LEFT JOIN games g ON g.id=j.game_id
            LEFT JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
            WHERE j.id=%s AND j.owner_id=%s""",(job_id,user["id"])).fetchone())
        item["error"] = EDIT_ERRORS.get(item["error_code"], item["error"])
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
        return item


def verified(db, job_id, owner):
    row=db.execute("""
        SELECT j.game_id,j.version_id,j.evidence,g.status,g.published_version_id,g.revision,v.prefix,v.files,v.quarantined,v.metadata
        FROM generation_jobs j JOIN games g ON g.id=j.game_id AND g.owner_id=j.owner_id
        JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
        WHERE j.id=%s AND j.owner_id=%s AND j.status='succeeded' FOR UPDATE OF g
    """,(job_id,owner)).fetchone()
    if not row:
        raise HTTPException(404,"找不到已通过验证的版本。")
    if (row["quarantined"] or row["status"]=="withdrawn" or row["evidence"].get("manifest")!=row["files"]["manifest.json"]["sha256"]
            or row["evidence"].get("verdict")!="pass"):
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
        row=verified(db,job_id,user["id"])
        if row["version_id"] != data.version:
            raise HTTPException(409,"版本已变化，请重新试玩。")
        check_text(data.title,data.description,data.tag)
        if row["published_version_id"]!=data.version:
            if data.revision!=row["revision"]:
                raise HTTPException(409,"公开版本已变更，请刷新后再确认发布。")
            if not db.execute("""SELECT 1 FROM preview_grants WHERE session_hash=%s AND game_id=%s
                AND version_id=%s AND expires_at>now() AND revision=%s""",
                (session_hash(request),row["game_id"],data.version,data.revision)).fetchone():
                raise HTTPException(409,"请先刷新并试玩当前版本。")
            try:
                objects=store()
                for name, spec in row["files"].items():
                    read_object(objects,row["prefix"]+name,spec)
            except Exception:
                raise HTTPException(503,"版本文件缺失或损坏，发布未完成。") from None
            metadata={**row["metadata"],"title":data.title,"description":data.description,"tags":[data.tag]}
            db.execute("""UPDATE game_versions SET metadata=%s,released_at=now()
                        WHERE game_id=%s AND id=%s""",(Jsonb(metadata),row["game_id"],data.version))
            db.execute("""UPDATE games SET title=%s,description=%s,tags=%s,controls=%s,status='published',
                published_at=now(),published_version_id=%s,revision=revision+1 WHERE id=%s""",
                (data.title,data.description,[data.tag],metadata["controls"],data.version,row["game_id"]))
    return {"game_id":row["game_id"],"version":row["version_id"]}
