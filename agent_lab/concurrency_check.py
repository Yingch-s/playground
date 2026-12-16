"""Race three independent worker processes on an isolated queue, using fixed model replies."""
import multiprocessing as mp
import os
import time
from uuid import uuid4

import jobs
from bench_diagnostics import execute_attempt, FAULTS
from gateway import LabError
from services import cancel_active, store, read_object

WORKERS = 3
COUNT = 9


def require(ok, msg):
    if not ok:
        raise AssertionError(msg)


def consume(start, claimed, output):
    with jobs.connect() as db:
        db.autocommit=True
        start.wait(timeout=30)
        first=True
        while job:=jobs.claim(db):
            output.put((job["id"],job["run_id"],os.getpid()))
            if first:
                claimed.wait(timeout=30)
                first=False
            execute_attempt(job,None)


def cancel_during_planning(db,owner):
    """A loopback HTTP server holds a response until the heartbeat sees cancellation."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Event,Thread
    from unittest.mock import patch
    from urllib.parse import urlsplit
    import worker

    identity=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt)
                      VALUES (%s,%s,%s) RETURNING id""",(owner,uuid4(),FAULTS[0].rule)).fetchone()["id"]
    db.execute("INSERT INTO task_credits(job_id,owner_id,state) VALUES(%s,%s,'held')",(identity,owner))
    waiting,release=Event(),Event()
    class SlowReply(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            waiting.set()
            release.wait(30)

    task=jobs.claim(db)
    require(task["id"]==identity,"unexpected active task")
    with HTTPServer(("127.0.0.1",0),SlowReply) as server:
        url=urlsplit(f"http://127.0.0.1:{server.server_port}/v1")
        errors=[]
        def run():
            try:
                with jobs.heartbeat(task) as register:
                    worker.execute(task,register)
            except LabError as exc:
                errors.append(str(exc))
        listener=Thread(target=server.handle_request,daemon=True)
        reader=Thread(target=run,daemon=True)
        with patch("gateway.credentials",return_value=(url,"test","no-credential")):
            listener.start()
            reader.start()
            try:
                require(waiting.wait(5),"local model request not received")
                before=db.execute("SELECT events FROM generation_jobs WHERE id=%s",(identity,)).fetchone()["events"]
                require([e["step"] for e in before]==["context"] and
                        before[0]["metrics"]["node"]=="plan" and
                        0 < before[0]["metrics"]["after"] <= before[0]["metrics"]["limit"],
                        "expected bounded planning context before dispatch")
                started=time.monotonic()
                require(cancel_active(db,identity,owner),"cancel in-flight model call")
                reader.join(timeout=14)
                require(not reader.is_alive() and len(errors)==1,"model read was not interrupted")
                elapsed=time.monotonic()-started
            finally:
                release.set()
                listener.join(2)
                reader.join(2)
    row=db.execute("SELECT status,model_calls,events FROM generation_jobs WHERE id=%s",(identity,)).fetchone()
    require(row["status"]=="cancelled" and row["model_calls"]==1 and
            row["events"][:-1]==before and row["events"][-1]["step"]=="cancelled","late model event")
    usage=db.execute("""SELECT node,ok,finished_at FROM model_usage
                     WHERE job_id=%s AND ordinal=1""",(identity,)).fetchone()
    require(usage and usage["node"]=="plan" and usage["ok"] is False and usage["finished_at"] is not None,
            "cancelled request not accounted for")
    return elapsed


def main():
    if os.getenv("PGDATABASE")!="bench_recovery" or os.getenv("PLAYGROUND_MODEL_API_KEY"):
        raise SystemExit("Use an isolated recovery project without credentials")
    ctx=mp.get_context("spawn")
    clock=time.monotonic()
    with jobs.connect() as db:
        db.autocommit=True
        require(not db.execute("SELECT 1 FROM generation_jobs LIMIT 1").fetchone(),"Use a fresh queue")
        tasks=[]
        for i in range(COUNT+2):
            uid=db.execute("""INSERT INTO users(email,password_hash,display_name)
                VALUES(%s,'disabled','Queue') RETURNING id""",(f"worker-{i}@example.invalid",)).fetchone()["id"]
            task=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,created_at)
                VALUES (%s,%s,%s,date_trunc('day',now())) RETURNING id,owner_id""",
                (uid,uuid4(),FAULTS[0].rule)).fetchone()
            db.execute("INSERT INTO task_credits(job_id,owner_id,state) VALUES(%s,%s,'held')",(task["id"],uid))
            tasks.append(task)
        tasks.sort(key=lambda t:t["id"])  # deliberate ties
        def positions():
            return db.execute("""SELECT id,queue_position FROM job_activity
                      WHERE status='pending' ORDER BY queue_position""").fetchall()
        def check_order():
            require(positions()==[dict(id=t["id"],queue_position=i+1) for i,t in enumerate(tasks)],"queue positions")
        check_order()
        pending=tasks.pop(1)
        require(cancel_active(db,pending["id"],pending["owner_id"]),"cancel pending")
        check_order()
        running=tasks.pop(0)
        stale=jobs.claim(db)
        require(stale["id"]==running["id"],"queue order")
        # Interrupt an actual upload after the first successful readback.
        import worker
        from unittest.mock import patch
        original=worker.read_object
        uploads=[]
        def stop(*args):
            result=original(*args)
            uploads.append(True)
            require(cancel_active(db,running["id"],running["owner_id"]),"cancel running")
            return result
        with patch.object(worker,"read_object",stop):
            try:
                execute_attempt(stale,None)
                raise AssertionError("stale upload accepted")
            except LabError as exc:
                require(str(exc)=="lease_lost","unexpected upload failure")
        require(len(uploads)==1,"upload did not stop")
        for action in (jobs.reserve,lambda j: jobs.event(j,"done","stale")):
            try:
                action(stale)
                raise AssertionError("stale mutation accepted")
            except LabError as exc:
                require(str(exc)=="lease_lost","unexpected error")
        check_order()
        require(not db.execute("SELECT 1 FROM games WHERE owner_id=%s",(running["owner_id"],)).fetchone(),
                "cancelled game persisted")
        # One expired run must be reclaimed exactly once while new jobs are also eligible.
        expired=jobs.claim(db)
        db.execute("UPDATE generation_jobs SET lease_until=now()-interval '1 second' WHERE id=%s",(expired["id"],))
        start,claimed,output=ctx.Barrier(WORKERS),ctx.Barrier(WORKERS),ctx.Queue()
        pool=[ctx.Process(target=consume,args=(start,claimed,output)) for _ in range(WORKERS)]
        for proc in pool:
            proc.start()
        try:
            end=time.monotonic()+200
            for proc in pool:
                proc.join(max(0,end-time.monotonic()))
                require(proc.exitcode==0,"consumer failed or timed out")
        finally:
            for proc in pool:
                if proc.is_alive():
                    proc.kill()
                    proc.join()
        claims=[output.get(timeout=3) for _ in range(COUNT)]
        require(output.empty() and {j for j,_,_ in claims}=={t["id"] for t in tasks},"missed or duplicate claims")
        require(len({p for _,_,p in claims})==WORKERS,"no contention")
        require(expired["run_id"] not in {r for _,r,_ in claims},"stale run reused")
        require(jobs.claim(db) is None,"queue not drained")
        client=store()
        for jid,run,_ in claims:
            row=db.execute("""SELECT j.*,v.prefix,v.files,(SELECT count(*) FROM game_versions vv
                    WHERE vv.game_id=j.game_id) AS versions FROM generation_jobs j JOIN game_versions v
                    ON (j.game_id,j.version_id)=(v.game_id,v.id) WHERE j.id=%s""",(jid,)).fetchone()
            require(row and row["status"]=="succeeded" and row["versions"]==1 and row["run_id"]==run,"bad commit")
            require(row["model_calls"]==2 and row["evidence"]["visual"]["texts"]>0,"missing execution evidence")
            require(sum(e["step"]=="upload" for e in row["events"])==1,"duplicate upload")
            for name,spec in row["files"].items():
                read_object(client,row["prefix"]+name,spec)
        elapsed=cancel_during_planning(db,pending["owner_id"])
        require(db.execute("""SELECT count(*) AS n FROM generation_jobs WHERE status='cancelled'
                    AND run_id IS NULL AND game_id IS NULL AND version_id IS NULL""").fetchone()["n"]==3,"cancel lost")
        settled={r["state"]:r["n"] for r in db.execute("SELECT state,count(*) AS n FROM task_credits GROUP BY state")}
        require(settled=={"spent":COUNT,"released":3},"cancelled or reclaimed job misbilled")
        print(f"credits={COUNT} released=3 held=0 workers={WORKERS} succeeded={COUNT} duplicate_claims=0 cancelled=3 reclaimed=1 abort_seconds={elapsed:.1f} "
              f"seconds={time.monotonic()-clock:.1f}",flush=True)


if __name__=="__main__":
    main()
