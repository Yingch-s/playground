"""Lease-fenced state transitions. The private volume holds snapshots, PostgreSQL commits their pointers."""
import json
import threading
from contextlib import contextmanager
from uuid import UUID

from psycopg.types.json import Jsonb
from gateway import DATA, LabError, MAX_MODEL_CALLS
from services import connect, digest
from run import save

# All writers require a live lease for this specific execution, even before a replacement is elected.
OWNER = "id=%s AND status='running' AND run_id=%s AND lease_until>clock_timestamp()"


def claim(db):
    return db.execute("""WITH candidate AS (
        SELECT id,status FROM generation_jobs WHERE status='pending'
           OR (status='running' AND (lease_until IS NULL OR lease_until<=now()))
        ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1)
        UPDATE generation_jobs j SET status='running',run_id=gen_random_uuid(),
        step=CASE WHEN c.status='pending' THEN 'planner' ELSE 'resume' END,
        lease_until=now()+interval '30 seconds',started_at=coalesce(j.started_at,now())
        FROM candidate c WHERE j.id=c.id
        RETURNING j.*,c.status='running' AS resumed,
           ceil(extract(epoch FROM now()-coalesce(j.started_at,now())))::int AS elapsed""").fetchone()


def change(job, fields, args=(), *, condition=""):
    with connect() as db:
        count=db.execute("UPDATE generation_jobs SET "+fields+" WHERE "+OWNER+condition,
                         (*args,job["id"],job["run_id"])).rowcount
        if not count:
            raise LabError("lease_lost")


@contextmanager
def heartbeat(job):
    stop=threading.Event()
    on_lost=None
    def register(callback):
        nonlocal on_lost
        on_lost=callback
    def renew():
        while not stop.wait(8):
            try:
                change(job,"lease_until=now()+interval '30 seconds'")
            except LabError as exc:
                if on_lost and str(exc)=="lease_lost" and not stop.is_set():
                    on_lost()
                return
            except Exception:
                return  # no more writes after expiry, the next worker can reclaim this job
    thread=threading.Thread(target=renew,daemon=True)
    thread.start()
    try:
        yield register
    finally:
        stop.set()
        thread.join(timeout=1)


def event(job, step, message, elapsed=0, tokens=0, attempt=0, checkpoint=None, metrics=None):
    item={"step":step,"message":message[:240],"ms":elapsed,"tokens":tokens,"revision":attempt}
    if metrics:
        item["metrics"] = metrics
    change(job,"events=events || %s,checkpoint=coalesce(%s,checkpoint)",
           (Jsonb([item]),Jsonb(checkpoint) if checkpoint else None))


def _reserve_call(job):
    # One short lock serializes all worker admissions, never the network call itself.
    with connect() as db:
        rules=db.execute("SELECT model_limit,paused FROM generation_policy FOR UPDATE").fetchone()
        row=db.execute("UPDATE generation_jobs SET model_calls=model_calls+1 WHERE "+OWNER+
            " AND model_calls=%s AND model_calls<%s RETURNING model_calls,billing_mode",
            (job["id"],job["run_id"],job["model_calls"],MAX_MODEL_CALLS)).fetchone()
        if not row:
            raise LabError("lease_lost")
        if row["billing_mode"]=="upload":
            raise LabError("recovery_missing")
        if rules["paused"]:
            raise LabError("platform_paused")
        if rules["model_limit"] is not None:
            n=db.execute("SELECT count(*) AS n FROM model_usage WHERE day=quota_day()").fetchone()["n"]
            if n>=rules["model_limit"]:
                raise LabError("platform_budget")
        db.execute("INSERT INTO model_usage(job_id,ordinal) VALUES (%s,%s)",(job["id"],row["model_calls"]))


def finish_call(job,record):
    # Record the already dispatched call even if the user cancelled. No late job updates.
    def number(name):
        value=record.get(name)
        return value if type(value) is int and 0<=value<2**31 else None
    with connect() as db:
        db.execute("""UPDATE model_usage SET finished_at=clock_timestamp(),node=%s,ok=%s,http_status=%s,
            elapsed_ms=%s,input_tokens=%s,output_tokens=%s,total_tokens=%s
            WHERE job_id=%s AND ordinal=%s AND finished_at IS NULL""",
            (record["node"][:40],bool(record.get("ok")),number("http"),number("ms"),
             number("input_tokens"),number("output_tokens"),number("total_tokens"),job["id"],job["model_calls"]))


def reserve(job):
    if job["model_calls"]>=MAX_MODEL_CALLS:
        raise LabError("model_request_budget")
    _reserve_call(job)
    job["model_calls"]+=1


def folder_for(job_id, run):
    root=DATA/job_id.hex
    return root/UUID(str(run)).hex if run else root


def fingerprint(job, sprite, base):
    data=[2,str(job["id"]),str(job["owner_id"]),str(job["base_job_id"]),job["is_edit"],
          job["prompt"],digest(sprite or b""),digest(base["source"].encode()) if base else None]
    if base:
        # Bind a resumed edit to the same branch memory and validation contract as its source.
        data.append(digest(json.dumps([base.get("design"), base.get("history")], sort_keys=True).encode()))
    return digest(json.dumps(data).encode())


def snapshot(job,folder,contract,target,state):
    # New name for each transition. A crash before the DB commit leaves only an unreferenced file.
    name=f"{target}-{state['attempt']}.json"
    save(folder/name,{"state":state,"contract":contract,"next":target})
    return {"run":job["run_id"].hex,"next":target,"revision":state["attempt"],
            "sha256":digest((folder/name).read_bytes())}


def restore(job,folder,contract):
    cp=job["checkpoint"]
    if not cp:
        return "planner",{"attempt":0}
    try:
        origin=folder_for(job["id"],cp["run"])
        target,rev=cp["next"],cp["revision"]
        if target not in {"review","implement","edit","package","verify","repair","accept","fail"} or rev not in (0,1,2):
            raise LabError("invalid_checkpoint")
        raw=(origin/f"{target}-{rev}.json").read_bytes()
        if digest(raw)!=cp["sha256"]:
            raise LabError("invalid_checkpoint")
        saved=json.loads(raw)
        state=saved["state"]
        if saved["contract"]!=contract or saved["next"]!=target or state["attempt"]!=rev:
            raise LabError("invalid_checkpoint")
        save(folder/"spec.json",state["spec"])
        path=folder/str(rev)
        path.mkdir(exist_ok=True)
        if target in {"verify","repair","accept"}:
            source=state["source"].encode()
            (path/"game.js").write_bytes(source)
            if target!="verify":
                report=state["report"]
                if report["source_hash"]!=digest(source):
                    raise LabError("invalid_checkpoint")
                save(path/"checks.json",report)
            if target=="accept":
                cover=(origin/str(rev)/"live.png").read_bytes()
                if digest(cover)!=report["frames"]["live"]["sha256"]:
                    raise LabError("invalid_checkpoint")
                (path/"live.png").write_bytes(cover)
        return target,state
    except (OSError,ValueError,KeyError,TypeError):
        raise LabError("invalid_checkpoint") from None
