"""Separate controls: real repairs of three deliberately mutated games and crash recovery."""
import argparse
from dataclasses import dataclass
import json
import multiprocessing
import os
from pathlib import Path
import time
from unittest.mock import patch
from uuid import uuid4

from agents import OpenSpec
from benchmark import trial_folder
from bench_stats import summary_of_calls
from gateway import LabError, Responses
import jobs
from run import graph, read, save
from verify import sha, validate
import worker


@dataclass
class Fault:
    name: str
    rule: str
    target: str
    change: str
    points: int
    win: list
    lose: list
    charge: list | None = None

    def design(self):
        return OpenSpec(title=self.name,goal=self.rule,controls="无开始菜单，按玩法直接操作",
            rules=[self.rule,"错误操作立即失败，最初和失败路径得分均为零"],
            checks=["获胜分数与条件吻合","错误输入失败后重开"],art="保留原画风与场景",
            win_path=self.win,loss_path=self.lose,win_score=self.points,
            loss_score=0,charge_frames=self.charge).model_dump()

    def script(self):
        folder=Path("/examples")/self.name
        source=(folder/"game.js").read_bytes()
        if sha(source)!=read(folder/"manifest.json")["files"]["game.js"]["sha256"]:
            raise ValueError("Unexpected sample")
        text=source.decode()
        if text.count(self.target)!=1:
            raise ValueError("Mutation not applicable")
        return text,text.replace(self.target,self.change)


FAULTS=[
    Fault("moon-garden","从左到右点五朵花，每朵加1分，获胜得5分。","if(score===5){","if(score===5){score+=1;",5,
          [["click",160*x,350] for x in range(1,6)],[["click",320,350]]),
    Fault("star-post","按2、1、3的顺序点选明信片，每次加1分，点错即失败。",
          "const order = [2, 1, 3];","const order = [1, 2, 3];",3,
          [["click",x,280] for x in (480,200,760)],[["click",200,280]]),
    Fault("moon-bay","按住画面蓄力，松开滑行60帧。第45帧到第75帧包含两端，获胜得3分，其他帧失败。",
          "chargeFrames>=LO","chargeFrames>LO",3,
          [["down",480,200],["wait",60],["up"],["wait",80]],
          [["down",480,200],["wait",27],["up"],["wait",80]],[45,75])
]


def repairs(root):
    root.mkdir(exist_ok=False,parents=True)
    records=[]
    for fault in FAULTS:
        folder=root/fault.name
        folder.mkdir()
        original,wrong=fault.script()
        sprite=(Path("/examples/star-post/assets/player.png").read_bytes() if fault.name=="star-post" else None)
        control=validate("custom",folder,original,fault.design(),sprite=sprite)
        if control["verdict"]!="pass":
            raise ValueError("Control game did not pass")
        client=Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
        start=time.monotonic()
        good=False
        try:
            final=graph(client,"custom",fault.rule,folder,lambda _:None,entry="package",sprite=sprite).invoke(
                {"attempt":0,"spec":fault.design(),"source":wrong})
            good=final["status"]=="verified"
        except LabError as exc:
            if str(exc) in {"model_http_401","model_http_403","model_http_429"}:
                raise
        reports=[read(f) for f in sorted(folder.glob("*/checks.json"))]
        caught=bool(reports and reports[0]["verdict"]=="fixable")
        row={"name":fault.name,"detected":caught,"fixed":caught and good and len(reports)>1,
             "revisions":len(reports),"ms":round((time.monotonic()-start)*1000),
             "hashes":[r["source_hash"] for r in reports],**summary_of_calls(client.usage)}
        records.append(row)
        save(root/"repairs.json",records)
        print(fault.name,row["detected"],row["fixed"],row["calls"],flush=True)


# A fixed model lets us repeat process failures without external requests or implicit billing.
CUTS=["planner","review","implement","package","verify","repair","first_object"]


def execute_attempt(job,cut):
    fault=FAULTS[0]
    original,mutated=fault.script()
    class Fixture:
        def __init__(self,*_):
            pass
        def ask(self,role,*_):
            self.reserve()
            self.usage.append({"node":role})
            if role=="plan":
                return json.dumps(fault.design())
            if role=="implement":
                return mutated if job["prompt"].endswith("repair") else original
            if role=="repair":
                return json.dumps({"edits":[{"before":fault.change,"after":fault.target}]})
            raise AssertionError(role)
    def emit(active,step,*args,**kwargs):
        jobs.event(active,step,*args,**kwargs)
        if cut==step:
            os._exit(81)
    real_read=worker.read_object
    def first_object(*args):
        data=real_read(*args)
        if cut=="first_object":
            os._exit(81)
        return data
    with patch.object(worker,"Responses",Fixture),patch.object(worker,"event",emit), \
         patch.object(worker,"read_object",first_object),jobs.heartbeat(job):
        worker.execute(job)


def recovery(root):
    if os.environ.get("PGDATABASE")!="bench_recovery" or os.getenv("PLAYGROUND_MODEL_API_KEY"):
        raise SystemExit("Requires the dedicated recovery stack with model credentials removed")
    root.mkdir(exist_ok=False,parents=True)
    ctx=multiprocessing.get_context("spawn")
    with jobs.connect() as db:
        db.autocommit=True
        if db.execute("SELECT count(*) AS n FROM generation_jobs").fetchone()["n"]:
            raise SystemExit("Use a fresh recovery project")
        active={}
        for i,cut in enumerate(CUTS):
            uid=db.execute("""INSERT INTO users(email,password_hash,display_name)
                VALUES(%s,'disabled','Regression') RETURNING id""",(f"trial-{i}@example.invalid",)).fetchone()["id"]
            db.execute("INSERT INTO generation_jobs(owner_id,request_id,prompt) VALUES (%s,%s,%s)",
                       (uid,uuid4(),FAULTS[0].rule+" "+cut))
            j=jobs.claim(db)
            if j["owner_id"]!=uid:
                raise ValueError("Unexpected queue order")
            proc=ctx.Process(target=execute_attempt,args=(j,cut))
            proc.start()
            proc.join(timeout=75)
            if proc.exitcode is None:
                proc.kill()
                proc.join()
            if proc.exitcode!=81:
                raise RuntimeError("Crash injection failed")
            active[j["id"]]=(cut,time.monotonic(),j["run_id"])
            print("interrupted",cut,flush=True)
        results=[]
        end=time.monotonic()+170
        while active:
            if time.monotonic()>end:
                raise TimeoutError("Worker reclaim timeout")
            job=jobs.claim(db)
            if not job:
                time.sleep(.5)
                continue
            cut,started,old=active.pop(job["id"])
            if not job["resumed"] or job["run_id"]==old:
                raise ValueError("Reclaimed wrong execution")
            proc=ctx.Process(target=execute_attempt,args=(job,None))
            proc.start()
            proc.join(timeout=75)
            if proc.exitcode is None:
                proc.kill()
                proc.join()
            row=db.execute("""SELECT j.status,j.model_calls,j.events,j.evidence,
                (SELECT count(*) FROM game_versions WHERE game_id=j.game_id) AS versions
                FROM generation_jobs j WHERE id=%s""",(job["id"],)).fetchone()
            events=[e["step"] for e in row["events"]]
            ok=(proc.exitcode==0 and row["status"]=="succeeded" and row["versions"]==1
                and row["model_calls"]==(3 if cut=="repair" else 2) and events.count("resume")==1
                and events.count("upload")==1 and row["evidence"]["verdict"]=="pass")
            results.append({"cut":cut,"ok":ok,"ms":round((time.monotonic()-started)*1000),
                            "model_calls":row["model_calls"],"versions":row["versions"],"events":events})
            save(root/"recovery.json",results)
            print("resumed",cut,ok,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live-repairs",action="store_true")
    mode.add_argument("--recovery",action="store_true")
    args=p.parse_args()
    if args.recovery:
        recovery(trial_folder(args.name)/"recovery")
    else:
        repairs(trial_folder(args.name)/"faults")
