"""Access to the current creator's private idea and the platform overview."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from auth import protect_admin_mutations, protect_mutations, require_maintainer, require_user
from services import connect

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(protect_admin_mutations)])


class Idea(BaseModel):
    base_updated_at: datetime | None = None
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(max_length=600, pattern=r"^[^\x00]*$")


@router.get("/create")
def workspace(user=Depends(require_user)):
    with connect() as db:
        draft = db.execute("SELECT prompt, updated_at FROM idea_drafts WHERE user_id=%s",
                           (user["id"],)).fetchone()
    return {"user": user, "draft": draft}


@router.put("/create/draft")
def save_draft(idea: Idea, user=Depends(require_user)):
    with connect() as db:
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",(user["id"],))
        if "base_updated_at" in idea.model_fields_set:
            previous = db.execute("SELECT prompt,updated_at FROM idea_drafts WHERE user_id=%s",
                                  (user["id"],)).fetchone()
            if previous and previous["prompt"] == idea.prompt:
                return previous
            if (previous or {}).get("updated_at") != idea.base_updated_at:
                raise HTTPException(409,"另一页面保存了不同的创意。请选择要保留的文字。")
        return db.execute("""
            INSERT INTO idea_drafts(user_id, prompt) VALUES (%s,%s)
            ON CONFLICT (user_id) DO UPDATE SET prompt=EXCLUDED.prompt, updated_at=now()
            RETURNING prompt, updated_at
        """, (user["id"], idea.prompt)).fetchone()


@admin_router.get("/admin/overview")
def overview(user=Depends(require_maintainer)):
    with connect() as db:
        stats = db.execute("""
            SELECT (SELECT count(*) FROM users) AS accounts,
                   (SELECT count(*) FROM published_games) AS published,
                   (SELECT count(*) FROM game_versions) AS versions
        """).fetchone()
    return {"user": user, "stats": stats}
