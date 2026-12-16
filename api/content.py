"""Public versions and time-limited, session-bound preview grants."""
import hashlib
import io
import logging
from functools import lru_cache
from pathlib import Path


from fastapi import FastAPI, HTTPException, Response
from minio.error import S3Error
from PIL import Image, ImageOps
from services import COVERS
from starlette.middleware.gzip import GZipMiddleware
from urllib3.exceptions import HTTPError

from services import ADMIN_ORIGIN, BUCKET, CONTENT_ORIGIN, ORIGINS, connect, read_object, store

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
objects = store()
PHASER_SHA="e92ddef111ba42e92d316979c732311757093688ea1810591cb7aa2858eba7a7"
ENGINE_PATH=f"/engine/{PHASER_SHA}/phaser.min.js"
logger = logging.getLogger("uvicorn.error")
if CONTENT_ORIGIN.startswith("https://"):
    app.add_middleware(GZipMiddleware, minimum_size=1200, compresslevel=5)


@app.middleware("http")
async def headers(request, call_next):
    response = await call_next(request)
    # The iframe has an opaque origin. Private reads require a valid URL grant, never cookies.
    response.headers.update({
        "Access-Control-Allow-Origin": "*",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
    })
    if request.url.path==ENGINE_PATH and response.status_code==200:
        response.headers["Cache-Control"]="public, max-age=31536000, immutable"
        response.headers["Timing-Allow-Origin"]="*"
    return response


@lru_cache(maxsize=1)
def trusted_library():
    content=(Path(__file__).resolve().parent/"sample"/"phaser.min.js").read_bytes()
    if hashlib.sha256(content).hexdigest()!=PHASER_SHA:
        raise HTTPException(503,"引擎校验失败。")
    return content


@app.get(ENGINE_PATH)
def engine():
    return Response(trusted_library(),media_type="application/javascript",
                    headers={"Content-Security-Policy":"default-src 'none'; sandbox"})


@app.get("/health")
def health():
    if not objects.bucket_exists(BUCKET):
        raise HTTPException(503)
    return {"ok": True}


def published(game_id, version):
    with connect() as db:
        return db.execute(
            "SELECT prefix, files, artwork FROM discovery_cards WHERE id = %s AND version = %s",
            (game_id, version),
        ).fetchone()


@lru_cache(maxsize=32)
def thumbnail(key, digest, size, x=50, y=50, zoom=100, share=False):
    body = read_object(objects, key, {"size": size, "sha256": digest})
    with Image.open(io.BytesIO(body), formats=["PNG"]) as image:
        if image.width*image.height > 4_000_000:
            raise ValueError
        focus = x/100, y/100
        if zoom > 100:
            w,h = image.width*100/zoom,image.height*100/zoom
            left,top = (image.width-w)*focus[0],(image.height-h)*focus[1]
            image=image.crop((round(left),round(top),round(left+w),round(top+h)))
        output = io.BytesIO()
        if share:
            ImageOps.fit(image,(1200,630),method=Image.Resampling.LANCZOS,centering=focus).save(output,"PNG")
        else:
            image.thumbnail((960, 540), Image.Resampling.LANCZOS)
            image.save(output, format="WEBP", quality=78)
        return output.getvalue()


@app.get("/covers/{game_id}/{version}.png")
def social_image(game_id: str, version: str):
    return cover_response(game_id,version,True)


@app.get("/covers/{game_id}/{version}.webp")
def cover(game_id: str, version: str):
    return cover_response(game_id,version,False)


def cover_response(game_id,version,share):
    # Recheck publication before every read, including cached and social previews.
    row = published(game_id, version)
    art = (row or {}).get("artwork") or {}
    name = COVERS.get(art.get("frame","live"))
    if not row or name not in row["files"]:
        raise HTTPException(404, "版本或文件未发布")
    spec = row["files"][name]
    try:
        preview = thumbnail(row["prefix"] + name, spec["sha256"], spec["size"],
                            art.get("x",50),art.get("y",50),art.get("zoom",100),share)
    except (S3Error, ValueError, HTTPError, OSError) as exc:
        raise HTTPException(502, "封面暂时不可用") from exc
    return Response(preview, media_type="image/png" if share else "image/webp")


@app.get("/games/{game_id}/{version}/{path:path}")
def asset(game_id: str, version: str, path: str):
    return serve(published(game_id, version), path, CONTENT_ORIGIN + "/")


@app.get("/preview/{grant}/games/{game_id}/{version}/{path:path}")
def preview(grant: str, game_id: str, version: str, path: str):
    with connect() as db:
        row = db.execute("""
            SELECT v.prefix, v.files FROM preview_grants p
            JOIN sessions s ON s.token_hash=p.session_hash AND s.scope='player'
            JOIN games g ON g.id=p.game_id AND g.owner_id=s.user_id
            JOIN game_versions v ON (v.game_id,v.id)=(p.game_id,p.version_id)
            WHERE p.grant_hash=%s AND p.game_id=%s AND p.version_id=%s
              AND p.expires_at>now() AND s.expires_at>now() AND g.status<>'withdrawn' AND NOT v.quarantined AND g.revision=p.revision
        """, (hashlib.sha256(grant.encode()).digest(),game_id,version)).fetchone()
    response = serve(row, path, f"{CONTENT_ORIGIN}/preview/{grant}/")
    if path == "index.html":
        with connect() as db:
            db.execute("UPDATE preview_grants SET opened_at=now() WHERE grant_hash=%s",
                       (hashlib.sha256(grant.encode()).digest(),))
    return response


@app.get("/review/{grant}/games/{game_id}/{version}/{path:path}")
def review(grant: str, game_id: str, version: str, path: str):
    key = hashlib.sha256(grant.encode()).digest()
    with connect() as db:
        row = db.execute("""
            SELECT v.prefix,v.files FROM review_grants p
            JOIN sessions s ON s.token_hash=p.session_hash AND s.scope='admin'
            JOIN users u ON u.id=s.user_id AND u.role='maintainer'
            JOIN publication_requests r ON r.id=p.review_id AND r.status='pending' AND r.owner_id<>u.id
            JOIN games g ON g.id=r.game_id AND g.owner_id=r.owner_id AND g.revision=r.revision
            JOIN game_versions v ON (v.game_id,v.id)=(r.game_id,r.version_id)
            WHERE p.grant_hash=%s AND r.game_id=%s AND r.version_id=%s
              AND p.expires_at>now() AND s.expires_at>now() AND g.status<>'withdrawn' AND NOT v.quarantined
              AND v.files->'manifest.json'->>'sha256'=r.manifest_sha
              AND v.files->'cover.png'->>'sha256'=r.cover_sha
        """,(key,game_id,version)).fetchone()
    if not ADMIN_ORIGIN:
        raise HTTPException(404,"审核站未配置。")
    response = serve(row,path,f"{CONTENT_ORIGIN}/review/{grant}/",review=True)
    if path == "index.html":
        with connect() as db:
            db.execute("UPDATE review_grants SET opened_at=now() WHERE grant_hash=%s",(key,))
    return response


@app.get("/shared/{grant}/games/{game_id}/{version}/{path:path}")
def shared(grant:str,game_id:str,version:str,path:str):
    with connect() as db:
        row=db.execute("""SELECT prefix,files FROM active_link_visits
                      WHERE grant_hash=%s AND id=%s AND version=%s""",
                      (hashlib.sha256(grant.encode()).digest(),game_id,version)).fetchone()
    return serve(row,path,f"{CONTENT_ORIGIN}/shared/{grant}/")


def serve(row, path, origin, *, review=False):
    if not row or path not in row["files"]:
        raise HTTPException(404, "版本或文件未发布")
    spec = row["files"][path]
    key = row["prefix"] + path
    try:
        body = read_object(objects, key, spec)
    except (S3Error, ValueError, HTTPError, OSError) as exc:
        logger.warning("asset unavailable key=%s reason=%s", key, getattr(exc, "code", type(exc).__name__))
        raise HTTPException(502, "游戏文件缺失或校验失败") from exc
    # Only the pinned library may be transferred into the sandbox by the parent. The inline
    # source is restricted to this specific digest. Legacy pages retain the original CSP.
    standard=row["files"].get("phaser.min.js",{}).get("sha256")==PHASER_SHA
    engine_source=" 'sha256-6S3e8RG6QuktMWl5xzIxF1cJNojqGBBZHLeqKFjrp6c='" if standard else ""
    root = origin + row["prefix"]
    ancestors=ADMIN_ORIGIN if review else " ".join(ORIGINS)
    policy = (
        f"default-src 'none'; sandbox allow-scripts; frame-ancestors {ancestors}; "
        f"base-uri 'none'; form-action 'none'; script-src {root}{engine_source}; "
        f"img-src {root} data: blob:; connect-src {root}; style-src 'unsafe-inline'"
    )
    return Response(body, media_type=spec["type"], headers={"Content-Security-Policy": policy})
