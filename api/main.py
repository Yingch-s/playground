from fastapi import FastAPI, HTTPException

from services import CONTENT_PORT, connect

app = FastAPI(title="Playground")
SELECT_GAME = """
    SELECT id, title, author, description, tags, controls, published_at, version,
           '/' || prefix || 'cover.png' AS cover,
           '/' || prefix || 'manifest.json' AS manifest
    FROM published_games
"""


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT id FROM published_games LIMIT 1")
    return {"ok": True}


@app.get("/games")
def games():
    with connect() as db:
        items = db.execute(SELECT_GAME + " ORDER BY published_at DESC, id").fetchall()
    return {"games": items, "content_port": CONTENT_PORT}


@app.get("/games/{game_id}")
def game(game_id: str):
    with connect() as db:
        row = db.execute(SELECT_GAME + " WHERE id = %s", (game_id,)).fetchone()
    if not row:
        raise HTTPException(404, "游戏未发布或已下架")
    return {"game": row, "content_port": CONTENT_PORT}
