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

from auth import protect_mutations, require_user, session_hash
from services import BUCKET, CONTENT_ORIGIN, connect, digest, read_object, store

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


def save_image(owner, data, mime):
    png = normalize(data, mime)
    spec = {"sha256": digest(png), "type": "image/png", "size": len(png)}
    asset = uuid4()
    key = f"uploads/{owner}/{asset}.png"
    objects = store()
    try:
        objects.put_object(BUCKET, key, io.BytesIO(png), len(png), content_type="image/png")
        read_object(objects,key,spec)
    except Exception:
        raise HTTPException(503,"图片保存失败，请稍后重试。") from None
    with connect() as db:
        db.execute("INSERT INTO assets(id,owner_id,object_key,spec) VALUES (%s,%s,%s,%s)",
                   (asset,owner,key,Jsonb(spec)))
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


@router.post("/jobs", status_code=202)
def submit(data: Submission, user=Depends(require_user)):
    owner = user["id"]
    with connect() as db:
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (owner,))
        prev = db.execute("SELECT * FROM generation_jobs WHERE owner_id=%s AND request_id=%s",
                          (owner,data.request_id)).fetchone()
        if prev:
            if (prev["prompt"],prev["asset_id"],prev["retry_of"]) != (data.prompt,data.asset_id,data.retry_of):
                raise HTTPException(409,"请求编号已使用，请重新提交。")
            return {"id":prev["id"]}
        if db.execute("SELECT id FROM generation_jobs WHERE owner_id=%s AND status IN ('pending','running')",
                      (owner,)).fetchone():
            raise HTTPException(409,"还有一个任务正在生成，请在作品中查看。")
        if data.asset_id and not db.execute("SELECT id FROM assets WHERE id=%s AND owner_id=%s",
                                            (data.asset_id,owner)).fetchone():
            raise HTTPException(404,"找不到这张图片。")
        if data.retry_of and not db.execute("""
            SELECT id FROM generation_jobs WHERE id=%s AND owner_id=%s AND status='failed'
            AND prompt=%s AND asset_id IS NOT DISTINCT FROM %s
        """, (data.retry_of,owner,data.prompt,data.asset_id)).fetchone():
            raise HTTPException(404,"未找到可重试任务。")
        return db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,asset_id,retry_of)
            VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (owner,data.request_id,data.prompt,data.asset_id,data.retry_of)).fetchone()


@router.get("/jobs")
def library(user=Depends(require_user)):
    with connect() as db:
        return db.execute("""
           SELECT j.id,j.prompt,j.status,j.created_at,j.step,j.game_id,g.status AS publication,g.title
           FROM generation_jobs j LEFT JOIN games g ON g.id=j.game_id
           WHERE j.owner_id=%s ORDER BY j.created_at DESC LIMIT 50
        """,(user["id"],)).fetchall()


@router.get("/jobs/{job_id}")
def job(job_id: UUID,user=Depends(require_user)):
    with connect() as db:
        item = db.execute("""
            SELECT j.id,j.prompt,j.status,j.created_at,j.started_at,j.completed_at,j.events,j.step,
                   j.asset_id,j.retry_of,j.error,j.version_id,j.game_id,g.status AS publication,
                   g.title,g.description,g.controls,v.prefix
            FROM generation_jobs j LEFT JOIN games g ON g.id=j.game_id
            LEFT JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
            WHERE j.id=%s AND j.owner_id=%s
        """,(job_id,user["id"])).fetchone()
    if not item:
        raise HTTPException(404,"任务不存在。")
    return item


def verified(db, job_id, owner):
    row=db.execute("""
        SELECT j.game_id,j.version_id,j.evidence,g.status,g.published_version_id,v.prefix,v.files
        FROM generation_jobs j JOIN games g ON g.id=j.game_id AND g.owner_id=j.owner_id
        JOIN game_versions v ON (j.game_id,j.version_id)=(v.game_id,v.id)
        WHERE j.id=%s AND j.owner_id=%s AND j.status='succeeded' FOR UPDATE OF g
    """,(job_id,owner)).fetchone()
    if not row:
        raise HTTPException(404,"找不到已通过验证的版本。")
    if (row["status"]=="withdrawn" or row["evidence"].get("manifest")!=row["files"]["manifest.json"]["sha256"]
            or row["evidence"].get("verdict")!="pass"):
        raise HTTPException(409,"该版本暂不可用。")
    return row


@router.post("/jobs/{job_id}/preview")
def preview(job_id:UUID, request:Request, user=Depends(require_user)):
    token=secrets.token_urlsafe(32)
    with connect() as db:
        row=verified(db,job_id,user["id"])
        db.execute("DELETE FROM preview_grants WHERE expires_at<=now()")
        db.execute("""INSERT INTO preview_grants VALUES(%s,%s,%s,%s,now()+interval '30 minutes')""",
                   (hashlib.sha256(token.encode()).digest(),session_hash(request),row["game_id"],row["version_id"]))
    return {"manifest":f"{CONTENT_ORIGIN}/preview/{token}/{row['prefix']}manifest.json"}


class Publication(BaseModel):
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
        if row["status"]=="draft":
            if not db.execute("""SELECT 1 FROM preview_grants WHERE session_hash=%s AND game_id=%s
                AND version_id=%s AND expires_at>now()""",
                (session_hash(request),row["game_id"],data.version)).fetchone():
                raise HTTPException(409,"请先刷新并试玩当前版本。")
            try:
                objects=store()
                for name, spec in row["files"].items():
                    read_object(objects,row["prefix"]+name,spec)
            except Exception:
                raise HTTPException(503,"版本文件缺失或损坏，发布未完成。") from None
            db.execute("""UPDATE games SET title=%s,description=%s,tags=%s,status='published',
                published_at=now(),published_version_id=%s WHERE id=%s""",
                (data.title,data.description,[data.tag],data.version,row["game_id"]))
        elif row["published_version_id"]!=data.version:
            raise HTTPException(409,"该作品已有其他发布版本。")
    return {"game_id":row["game_id"],"version":row["version_id"]}
