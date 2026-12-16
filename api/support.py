"""Private help requests, separate from public game reports and credential recovery."""
import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from auth import current_user, limit_attempts, protect_admin_mutations, protect_mutations, require_maintainer, require_user
from roles import actor_lock
from services import connect

router=APIRouter(prefix="/api/support", dependencies=[Depends(protect_mutations)])
admin_router=APIRouter(prefix="/api/admin/support", dependencies=[Depends(protect_admin_mutations)])
VISIBLE = "id, category, message, created_at, answered_at, reply"


class Receipt(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    receipt: str = Field(pattern="^[a-f0-9]{48}$")

    def key(self):
        return hashlib.sha256(self.receipt.encode()).digest()


class Ticket(Receipt):
    category: Literal["access","credits","publishing","privacy","closure","other"]
    message: str = Field(min_length=4,max_length=800,pattern=r"^[^\x00]*$")


class Answer(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    reply: str = Field(min_length=2,max_length=800,pattern=r"^[^\x00]*$")


@router.post("/send",status_code=201)
def submit(data:Ticket, request:Request, user=Depends(current_user)):
    owner=user["id"] if user else None
    expected=request.headers.get("x-playground-account")
    if expected and expected!=str(owner):
        raise HTTPException(401,"登录状态已变化，请重新登录后提交。")
    if not owner and data.category=="closure":
        raise HTTPException(401,"请先登录要注销的账号。")
    limit_attempts(request,str(owner),group="support:",per_address=5 if owner else 20,per_client=50)
    with connect() as db:
        row=db.execute("""INSERT INTO support_tickets(owner_id,receipt_hash,category,message)
                 VALUES(%s,%s,%s,%s) ON CONFLICT (receipt_hash) DO NOTHING RETURNING id""",
                 (owner,data.key(),data.category,data.message)).fetchone()
        if not row:
            row=db.execute("""SELECT id FROM support_tickets WHERE receipt_hash=%s
                    AND owner_id IS NOT DISTINCT FROM %s AND category=%s AND message=%s""",
                    (data.key(),owner,data.category,data.message)).fetchone()
        if not row:
            raise HTTPException(409,"这份反馈已经提交，请刷新页面。")
        return row


@router.post("/status")
def lookup(data:Receipt, request:Request):
    limit_attempts(request,"guest",group="receipt:",per_address=60)
    with connect() as db:
        row=db.execute(f"SELECT {VISIBLE} FROM support_tickets WHERE owner_id IS NULL AND receipt_hash=%s",
                       (data.key(),)).fetchone()
    if not row:
        raise HTTPException(404,"没有找到这条游客反馈，请检查查询码。")
    return row


@router.get("/mine")
def mine(user=Depends(require_user)):
    with connect() as db:
        return db.execute(f"""SELECT {VISIBLE} FROM support_tickets WHERE owner_id=%s
                          ORDER BY created_at DESC LIMIT 50""",(user["id"],)).fetchall()


@admin_router.get("")
def inbox(user=Depends(require_maintainer)):
    with connect() as db:
        actor_lock(db,user)
        return db.execute(f"""SELECT {VISIBLE}, owner_id,
            (SELECT display_name FROM users WHERE id=owner_id) AS author
            FROM support_tickets
            ORDER BY (answered_at IS NOT NULL),
            CASE WHEN answered_at IS NULL THEN created_at END ASC, answered_at DESC LIMIT 150""").fetchall()


@admin_router.post("/{ticket_id}/answer")
def answer(ticket_id:UUID, data:Answer, user=Depends(require_maintainer)):
    with connect() as db:
        actor_lock(db,user)
        result=db.execute("""UPDATE support_tickets SET answered_at=now(),answered_by=%s,reply=%s
                WHERE id=%s AND answered_at IS NULL RETURNING owner_id""",
                (user["id"],data.reply,ticket_id)).fetchone()
        if not result:
            raise HTTPException(409,"这条反馈已处理或不存在，请刷新。")
        db.execute("""INSERT INTO maintenance_log(actor,action,reason,target_user_id)
            VALUES(%s,'support',%s,%s)""",(user["id"],"已回复反馈 "+str(ticket_id)[:8],result["owner_id"]))
    return {"ok":True}
