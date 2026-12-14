"""Serve only the files of the version that is currently public."""
import logging

from fastapi import FastAPI, HTTPException, Response
from minio.error import S3Error
from urllib3.exceptions import HTTPError

from services import BUCKET, CONTENT_PORT, ORIGINS, connect, read_object, store

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
objects = store()
logger = logging.getLogger("uvicorn.error")


@app.middleware("http")
async def headers(request, call_next):
    response = await call_next(request)
    # The sandboxed game has an opaque origin. These bytes are public and credential-free.
    response.headers.update({
        "Access-Control-Allow-Origin": "*",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
    })
    return response


@app.get("/health")
def health():
    if not objects.bucket_exists(BUCKET):
        raise HTTPException(503)
    return {"ok": True}


@app.get("/games/{game_id}/{version}/{path:path}")
def asset(game_id: str, version: str, path: str):
    with connect() as db:
        row = db.execute(
            "SELECT prefix, files FROM published_games WHERE id = %s AND version = %s",
            (game_id, version),
        ).fetchone()
    if not row or path not in row["files"]:
        raise HTTPException(404, "版本或文件未发布")
    spec = row["files"][path]
    key = row["prefix"] + path
    try:
        body = read_object(objects, key, spec)
    except (S3Error, ValueError, HTTPError, OSError) as exc:
        logger.warning("asset unavailable key=%s reason=%s", key, getattr(exc, "code", type(exc).__name__))
        raise HTTPException(502, "游戏文件缺失或校验失败") from exc
    root = f"http://127.0.0.1:{CONTENT_PORT}/{row['prefix']}"
    policy = (
        f"default-src 'none'; sandbox allow-scripts; frame-ancestors {' '.join(ORIGINS)}; "
        f"base-uri 'none'; form-action 'none'; script-src {root}; "
        f"img-src {root} data: blob:; connect-src {root}; style-src 'unsafe-inline'"
    )
    return Response(body, media_type=spec["type"], headers={"Content-Security-Policy": policy})
