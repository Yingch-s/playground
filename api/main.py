from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import auth
import engagement
import creation
import maintenance
import lifecycle
import quota
import reviews
import sharing
import support
import workspace
from services import CONTENT_ORIGIN, CONTENT_PORT, ORIGINS, connect

auth.check_registration_config()
app = FastAPI(title="Playground")
app.include_router(auth.router)
app.include_router(engagement.router)
app.include_router(workspace.router)
app.include_router(creation.router)
app.include_router(maintenance.router)
app.include_router(lifecycle.router)
app.include_router(reviews.router)
app.include_router(quota.router)
app.include_router(sharing.router)
app.include_router(support.router)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    size = request.headers.get("content-length", "0")
    limit = creation.UPLOAD_LIMIT if request.url.path == "/api/assets" else 8192
    if not size.isascii() or not size.isdigit() or len(size) > 7 or int(size) > limit:
        return JSONResponse({"detail": "请求体过大。"}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default validation details may include submitted secrets.
    return JSONResponse({"detail": "提交内容有误，请检查后重试。"}, status_code=422)


SELECT_GAME = """
    SELECT id, title, author, description, tags, controls, published_at, version, featured_rank,
           portfolio, author_avatar, artwork, revision,
           '/' || prefix || 'cover.png' AS cover,
           '/' || prefix || 'manifest.json' AS manifest
    FROM discovery_cards
"""


def catalog_entry(row):
    # The catalog may use a lighter rendition without changing the versioned package.
    rev = row.pop("revision")
    if CONTENT_ORIGIN.startswith("https://") or row["artwork"]:
        row["cover"] = f"/covers/{row['id']}/{row['version']}.webp?r={rev}"
    row["share_cover"] = f"/covers/{row['id']}/{row['version']}.png?r={rev}"
    return {**row,"site_origin":ORIGINS[0]}


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT id FROM published_games LIMIT 1")
    return {"ok": True}


@app.get("/games")
def games():
    with connect() as db:
        items = db.execute(SELECT_GAME + " ORDER BY published_at DESC, id").fetchall()
    return {"games": [catalog_entry(row) for row in items], "content_port": CONTENT_PORT, "content_origin": CONTENT_ORIGIN}


@app.get("/creators/{portfolio}")
def creator(portfolio: UUID):
    with connect() as db:
        profile = db.execute("""SELECT portfolio_id AS id, display_name, avatar FROM users
            WHERE portfolio_enabled AND portfolio_id=%s AND role='creator'""",(portfolio,)).fetchone()
        if not profile:
            raise HTTPException(404, "这个作品集暂未公开。")
        rows = db.execute(SELECT_GAME + " WHERE portfolio=%s ORDER BY published_at DESC, id", (portfolio,)).fetchall()
        return {"creator":profile,"games":[catalog_entry(row) for row in rows],"content_origin":CONTENT_ORIGIN}


@app.get("/games/{game_id}")
def game(game_id: str):
    with connect() as db:
        row = db.execute(SELECT_GAME + " WHERE id = %s", (game_id,)).fetchone()
    if not row:
        raise HTTPException(404, "游戏未发布或已下架")
    return {"game": catalog_entry(row), "content_port": CONTENT_PORT, "content_origin": CONTENT_ORIGIN}
