"""Author-managed, revocable invitations. Never reuse a draft or review grant."""
import hashlib
import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field

from auth import require_user,protect_mutations
from services import connect,CONTENT_ORIGIN


router=APIRouter(prefix="/api/shares",dependencies=[Depends(protect_mutations)])


class Change(BaseModel):
    model_config=ConfigDict(extra="forbid")
    job_id: UUID
    action: Literal["create","rotate","revoke"]
    observed: UUID|None


class Resolve(BaseModel):
    token: str=Field(pattern=r"^[A-Za-z0-9_-]{43}$")


def grant_hash(token):
    return hashlib.sha256(token.encode()).digest()


@router.post("/manage")
def manage(data:Change,user=Depends(require_user)):
    with connect() as db:
        row=db.execute("""SELECT g.id,g.published_version_id FROM games g
               JOIN generation_jobs j ON (j.game_id,j.version_id,j.owner_id)=(g.id,g.published_version_id,g.owner_id)
               JOIN released_versions r ON r.id=g.id
               WHERE j.id=%s AND j.owner_id=%s AND j.status='succeeded' AND g.visibility='link'
               AND EXISTS(SELECT 1 FROM publication_requests p WHERE p.game_id=g.id
                   AND p.version_id=g.published_version_id AND p.status='approved' AND p.snapshot->>'visibility'='link')
               FOR UPDATE OF g""",(data.job_id,user["id"])).fetchone()
        if not row:
            raise HTTPException(404,"请从已审核通过的仅链接版本管理分享。")
        game=row["id"]
        current=db.execute("SELECT id FROM share_links WHERE game_id=%s FOR UPDATE",(game,)).fetchone()
        if (current and current["id"])!=data.observed or (data.action=="create")!= (not current):
            raise HTTPException(409,"链接已经变化，请刷新后操作。")
        if current:
            db.execute("DELETE FROM share_links WHERE game_id=%s",(game,))
        token,link_id=None,None
        if data.action!="revoke":
            token=secrets.token_urlsafe(32)
            link_id=db.execute("""INSERT INTO share_links(game_id,link_hash) VALUES(%s,%s) RETURNING id""",
                               (game,grant_hash(token))).fetchone()["id"]
        reason={"create":"作者生成分享链接","rotate":"作者更换分享链接","revoke":"作者撤销分享链接"}
        db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id,job_id)
                      VALUES (%s,'share',%s,%s,%s,%s)""",
                   (user["id"],reason[data.action],game,row["published_version_id"],data.job_id))
        return {"link_id":link_id,"token":token}


@router.post("/resolve")
def resolve(data:Resolve):
    token=secrets.token_urlsafe(32)
    with connect() as db:
        row=db.execute("""SELECT l.id AS link_id,r.id,r.version,r.title,r.author,r.description,r.tags,
                       r.controls,r.published_at,r.prefix
                       FROM released_versions r JOIN share_links l ON r.id=l.game_id
                       WHERE l.link_hash=%s AND r.visibility='link' FOR SHARE OF l""",
                       (grant_hash(data.token),)).fetchone()
        if not row:
            raise HTTPException(404,"分享已失效，请联系作者获取新链接。")
        db.execute("DELETE FROM share_visits WHERE expires_at<=now()")
        db.execute("""INSERT INTO share_visits(grant_hash,link_id,version_id) VALUES(%s,%s,%s)""",
                   (grant_hash(token),row.pop("link_id"),row["version"]))
        base=CONTENT_ORIGIN+"/shared/"+token+"/"+row.pop("prefix")
        return {**row,"access":token,"cover":base+"cover.png","manifest":base+"manifest.json"}
