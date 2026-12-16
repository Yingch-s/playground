"""User draft credits and the platform request budget are independent ledgers."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from auth import protect_admin_mutations, protect_mutations, require_maintainer, require_user
from roles import actor_lock
from services import connect

router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(protect_admin_mutations)])


class Update(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    revision: int = Field(ge=0)
    reason: str = Field(min_length=2,max_length=160,pattern=r"^[^\x00]*$")
    paused: bool


class Limits(Update):
    target: UUID
    daily_limit: int | None = Field(ge=0,le=10000)
    delta: int = Field(default=0,ge=-10000,le=10000)


class Policy(Update):
    default_daily: int | None = Field(ge=0,le=10000)
    model_limit: int | None = Field(ge=0,le=1000000)
    azure_usd: Decimal | None = Field(default=None,ge=0,max_digits=10,decimal_places=2)
    azure_expiry: date | None = None


def balance(db,owner):
    row=db.execute("SELECT * FROM account_balance WHERE id=%s",(owner,)).fetchone()
    if not row:
        raise HTTPException(404,"找不到账号。")
    return row


def policy(db, *, exclusive=False):
    return db.execute("""SELECT default_daily,model_limit,paused,revision,azure_usd,azure_expiry,
        azure_checked_at,quota_day() AS day,(quota_day()+1)::timestamp AT TIME ZONE 'Asia/Shanghai' AS reset_at
        FROM generation_policy FOR """ + ("UPDATE" if exclusive else "SHARE")).fetchone()


def platform_block(db,settings):
    if settings["paused"]:
        return "平台暂时停止生成，仍可查看和发布已有作品。"
    if settings["model_limit"] is not None and db.execute(
            "SELECT count(*) AS n FROM model_usage WHERE day=quota_day()").fetchone()["n"]>=settings["model_limit"]:
        return "平台今日生成已达上限，北京时间零点恢复。"
    return ""


def check_admission(db,owner,mode):
    # The caller holds the owner lock through job creation. The worker separately budgets each call.
    if mode=="upload":
        return
    settings=policy(db)
    block=platform_block(db,settings)
    if block:
        raise HTTPException(429,block)
    account=balance(db,owner)
    if account["paused"]:
        raise HTTPException(403,"账号生成已暂停，仍可查看和发布已有作品。")
    if mode=="standard" and account["remaining"]==0:
        raise HTTPException(429,"今日剩余次数不足，失败或取消会退回所占次数。每天北京时间零点重置。")


def statement(db,owner):
    tasks=db.execute("""SELECT t.job_id,t.day,t.state,t.reserved_at,t.settled_at,j.status,j.billing_mode,
                    j.is_edit,j.retry_of,j.version_id,v.metadata->>'title' AS title
                  FROM task_credits t JOIN generation_jobs j ON j.id=t.job_id
                  LEFT JOIN game_versions v ON (v.game_id,v.id)=(j.game_id,j.version_id)
                  WHERE t.owner_id=%s ORDER BY t.reserved_at DESC LIMIT 50""",(owner,)).fetchall()
    changes=db.execute("""SELECT day,created_at,delta,previous->'remaining' AS before,updated->'remaining' AS after,
              updated->'allocation' AS allocation,updated->'paused' AS paused
              FROM quota_changes WHERE owner_id=%s ORDER BY created_at DESC LIMIT 30""",(owner,)).fetchall()
    return dict(account=balance(db,owner),tasks=tasks,changes=changes)


def health(db):
    rows=db.execute("""SELECT transport,count(*) AS workers,max(checked_at) AS checked_at
                FROM worker_status WHERE checked_at>now()-interval '75 seconds'
                GROUP BY transport ORDER BY transport""").fetchall()
    return {"modes":[r["transport"] for r in rows],
            "workers":sum(r["workers"] for r in rows),
            "checked_at":max((r["checked_at"] for r in rows),default=None)}


@router.get("/quota")
def quota(user=Depends(require_user)):
    with connect() as db:
        settings=policy(db)
        return {**statement(db,user["id"]),"reset_at":settings["reset_at"],"block":platform_block(db,settings),
                "unencrypted":"demo_http" in health(db)["modes"]}


@admin_router.get("/admin/budget")
def budget(user=Depends(require_maintainer)):
    with connect() as db:
        settings=policy(db)
        usage=db.execute("""SELECT count(*) AS requests,count(*) FILTER(WHERE m.ok=false) AS failed,
             count(*) FILTER(WHERE m.finished_at IS NULL AND j.status='running'
                AND j.lease_until>now()) AS running,
             count(*) FILTER(WHERE m.finished_at IS NULL AND (j.status<>'running' OR
                j.lease_until IS NULL OR j.lease_until<=now())) AS unconfirmed,
             count(*) FILTER(WHERE m.total_tokens IS NULL) AS unknown_tokens,
             sum(m.total_tokens) AS tokens,count(*) FILTER(WHERE j.billing_mode='support') AS support
             FROM model_usage m JOIN generation_jobs j ON j.id=m.job_id WHERE m.day=quota_day()""").fetchone()
        usage["stale_holds"]=db.execute("""SELECT count(*) AS n FROM task_credits t
               JOIN generation_jobs j ON j.id=t.job_id WHERE t.state='held' AND
                (j.status NOT IN ('pending','running') OR
                 (j.status='running' AND j.lease_until<now()-interval '2 minutes') OR
                 (j.status='pending' AND j.created_at<now()-interval '15 minutes'))""").fetchone()["n"]
        accounts=db.execute("""SELECT a.*,u.id=%s AS own,left(u.email,1)||'***@'||split_part(u.email,'@',2) AS hint
                FROM account_balance a JOIN users u ON u.id=a.id ORDER BY u.created_at DESC""",
                (user["id"],)).fetchall()
        recent=db.execute("""SELECT actor,owner_id,created_at,delta,reason,previous,updated FROM quota_changes
                        ORDER BY created_at DESC LIMIT 50""").fetchall()
        return dict(settings=settings,usage=usage,accounts=accounts,recent=recent,health=health(db))


class Target(BaseModel):
    target: UUID


@admin_router.post("/admin/statement")
def admin_statement(data:Target,user=Depends(require_maintainer)):
    with connect() as db:
        return statement(db,data.target)


def record(db,data,actor,previous,updated):
    target=getattr(data,"target",None)
    delta=getattr(data,"delta",0)
    db.execute("""INSERT INTO quota_changes(request_id,actor,owner_id,delta,reason,payload,previous,updated)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
               (data.request_id,actor,target,delta,data.reason,Jsonb(data.model_dump(mode="json")),
                Jsonb(previous),Jsonb(updated)))
    db.execute("""INSERT INTO maintenance_log(actor,action,reason,target_user_id) VALUES(%s,%s,%s,%s)""",
               (actor,"quota" if target else "budget",data.reason,target))
    return {"ok":True}


def repeated(db,data,actor):
    old=db.execute("SELECT actor,payload FROM quota_changes WHERE request_id=%s",(data.request_id,)).fetchone()
    if old and (old["actor"]!=actor or old["payload"]!=data.model_dump(mode="json")):
        raise HTTPException(409,"操作编号已使用，请刷新后重试。")
    return bool(old)


def summary(account):
    return {k:account[k] for k in ("allocation","adjustment","daily_limit","paused","held","spent","remaining")}


@admin_router.post("/admin/limits")
def set_limits(data:Limits,user=Depends(require_maintainer)):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(712405)")
        actor_lock(db,user)
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",(data.target,))
        policy(db)
        if repeated(db,data,user["id"]):
            return {"ok":True}
        row=balance(db,data.target)
        if data.revision!=row["revision"]:
            raise HTTPException(409,"该账号额度已变化，请刷新。")
        db.execute("""UPDATE users SET daily_limit=%s,generation_paused=%s,limit_revision=limit_revision+1
                      WHERE id=%s""",(data.daily_limit,data.paused,data.target))
        updated=summary(balance(db,data.target))
        updated["adjustment"]+=data.delta
        if updated["allocation"] is None and data.delta:
            raise HTTPException(409,"请先设置每日次数，再调整今日余量。")
        if updated["allocation"] is not None:
            remaining=updated["allocation"]+updated["adjustment"]-updated["spent"]-updated["held"]
            if remaining<0 and data.delta<0:
                raise HTTPException(409,"扣减超过可用次数，已结算或预占的次数不能扣减。")
            updated["remaining"]=max(0,remaining)
        return record(db,data,user["id"],summary(row),updated)


def policy_fields(row):
    return {k:row[k] for k in ("default_daily","model_limit","paused")} | {
        k:str(row[k]) if row[k] is not None else None for k in ("azure_usd","azure_expiry","azure_checked_at")}


@admin_router.post("/admin/policy")
def set_policy(data:Policy,user=Depends(require_maintainer)):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(712405)")
        actor_lock(db,user)
        row=policy(db,exclusive=True)
        if repeated(db,data,user["id"]):
            return {"ok":True}
        if data.revision!=row["revision"]:
            raise HTTPException(409,"平台配置已变化，请刷新。")
        if ("azure_usd" in data.model_fields_set)!=("azure_expiry" in data.model_fields_set):
            raise HTTPException(422,"请同时填写 Azure 余额和到期日期。")
        if "azure_usd" in data.model_fields_set:
            if (data.azure_usd is None)!=(data.azure_expiry is None):
                raise HTTPException(422,"请同时填写 Azure 余额和到期日期。")
            db.execute("UPDATE generation_policy SET azure_usd=%s,azure_expiry=%s,azure_checked_at=now()",
                       (data.azure_usd,data.azure_expiry))
        db.execute("""UPDATE generation_policy SET default_daily=%s,model_limit=%s,paused=%s,
                    revision=revision+1""",(data.default_daily,data.model_limit,data.paused))
        return record(db,data,user["id"],policy_fields(row),policy_fields(policy(db)))
