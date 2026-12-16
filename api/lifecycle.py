"""Author actions on a work are serialized with publication and moderation."""
from io import BytesIO
import json
import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from auth import limit_attempts, protect_mutations, require_user
from creation import verified
from services import BUCKET, connect, digest, read_object, store

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["archive","unarchive","unpublish","restore"]
    revision: int = Field(ge=0)
    request_id: UUID


def clone_version(db, owner, job_id, request_id):
    source = verified(db,job_id,owner)
    game, original = source["game_id"], source["version_id"]
    storage = store()
    written = []
    try:
        specs = dict(source["files"])
        spec = specs.pop("manifest.json")
        manifest = json.loads(read_object(storage,source["prefix"]+"manifest.json",spec))
        if (manifest.get("files")!=specs or manifest.get("game")!=game or
                manifest.pop("version",None)!=original or manifest.get("entry")!="index.html"
                or not {"game.js","cover.png","index.html"}.issubset(specs)):
            raise ValueError
        # A new manifest gives the draft an independent identity. Every executable,
        # asset and cover is preserved byte for byte from the verified version.
        manifest["edition"]=secrets.token_hex(16)
        def encode(data):
            return json.dumps(data,sort_keys=True,ensure_ascii=False).encode()
        version = digest(encode(manifest))[:20]
        prefix = f"games/{game}/{version}/"
        payload = encode({**manifest,"version":version})
        files = {**specs,"manifest.json":{**spec,"size":len(payload),"sha256":digest(payload)}}
        evidence = {**source["evidence"],"manifest":digest(payload)}
        db.execute("""INSERT INTO game_versions(game_id,id,prefix,files,metadata,restore_root)
            SELECT game_id,%s,%s,%s,metadata,coalesce(restore_root,id) FROM game_versions
              WHERE game_id=%s AND id=%s""",(version,prefix,Jsonb(files),game,original))
        for name,obj in files.items():
            key=prefix+name
            body = payload if name=="manifest.json" else read_object(storage,source["prefix"]+name,obj)
            storage.put_object(BUCKET,key,BytesIO(body),len(body),content_type=obj["type"])
            written.append(key)
            read_object(storage,key,obj)
        entry={"step":"restore","message":"从已验证版本另存为草稿","ms":0,"revision":0,"tokens":0}
        draft=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,asset_id,base_job_id,
                  status,step,game_id,version_id,evidence,events,started_at,completed_at)
                SELECT owner_id,%s,prompt,asset_id,id,'succeeded','restore',game_id,%s,%s,%s,now(),clock_timestamp()
                FROM generation_jobs WHERE id=%s RETURNING id""",
                (request_id,version,Jsonb(evidence),Jsonb([entry]),job_id)).fetchone()
        db.execute("INSERT INTO task_credits(job_id,owner_id,state) VALUES(%s,%s,'exempt')",
                   (draft["id"],owner))
        db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id,job_id,new_job_id)
                     VALUES(%s,'copy_version','作者从历史版本创建草稿',%s,%s,%s,%s)""",
                   (owner,game,original,job_id,draft["id"]))
        return draft
    except Exception:
        # Never delete the approved source or any pre-existing object.
        for key in written:
            try:
                storage.remove_object(BUCKET,key)
            except Exception:
                pass
        raise HTTPException(409,"未能完整复制这个版本，原作没有变化。请稍后重试。") from None


def stop_sharing(db,game):
    db.execute("""UPDATE publication_requests SET status='cancelled',decided_at=now()
                WHERE game_id=%s AND status='pending'""",(game,))
    db.execute("""DELETE FROM review_grants WHERE review_id IN
                (SELECT id FROM publication_requests WHERE game_id=%s)""",(game,))
    db.execute("DELETE FROM share_links WHERE game_id=%s",(game,))
    db.execute("DELETE FROM preview_grants WHERE game_id=%s",(game,))
    db.execute("""UPDATE games SET status='draft',published_at=NULL,published_version_id=NULL,
                portfolio_linked=false,featured_rank=NULL,revision=revision+1 WHERE id=%s""",(game,))


@router.post("/jobs/{job_id}/manage")
def manage(job_id:UUID, data:Action, request:Request, user=Depends(require_user)):
    owner = user["id"]
    if data.action=="restore":
        limit_attempts(request,str(owner),group="restore:")
    with connect() as db:
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",(owner,))
        row=db.execute("""SELECT g.id,g.revision,g.status,g.archived,g.published_version_id,j.version_id
              FROM generation_jobs j JOIN games g ON g.id=j.game_id AND g.owner_id=j.owner_id
              WHERE j.owner_id=%s AND j.id=%s AND j.status='succeeded' FOR UPDATE OF g""",
              (owner,job_id)).fetchone()
        if not row:
            raise HTTPException(404,"作品不存在或无法访问。")
        if data.action=="restore":
            prior=db.execute("""SELECT id,base_job_id,step FROM generation_jobs
                WHERE owner_id=%s AND request_id=%s""",(owner,data.request_id)).fetchone()
            if prior:
                if prior["base_job_id"]!=job_id or prior["step"]!="restore":
                    raise HTTPException(409,"这个请求已处理，请刷新后重试。")
                return {"id":prior["id"]}
        if row["revision"]!=data.revision:
            raise HTTPException(409,"作品状态已变化，请刷新后再操作。")
        if data.action=="restore":
            return clone_version(db,owner,job_id,data.request_id)
        if data.action=="unpublish":
            if row["status"]!="published" or row["published_version_id"]!=row["version_id"]:
                raise HTTPException(409,"请从当前发布版本停止分享。")
            stop_sharing(db,row["id"])
            reason="作者停止发布并撤销分享"
        else:
            archive=data.action=="archive"
            if archive==row["archived"]:
                return {"ok":True}
            db.execute("UPDATE games SET archived=%s WHERE id=%s",(archive,row["id"]))
            reason="作者归档作品" if archive else "作者移出归档"
        db.execute("""INSERT INTO maintenance_log(actor,action,reason,game_id,version_id,job_id)
                      VALUES(%s,%s,%s,%s,%s,%s)""",
                   (owner,data.action,reason,row["id"],row["version_id"],job_id))
        return {"ok":True}
