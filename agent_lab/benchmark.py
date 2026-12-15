"""Generate paired trials. Private work goes to the named worker volume, never the game catalog."""
import argparse
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from agents import generate
from bench_cases import CASES
from gateway import DATA, LabError, Responses
from run import graph, read, save


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def trial_folder(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",name):
        raise ValueError("invalid run name")
    return DATA/"bench"/name


def manifest(cases,model):
    files=["agents.py","rules.py","run.py","gateway.py","cases.py","verify.py","visual.py","runtime/index.html","runtime/runtime.js",
           "sandbox/runner.cjs","sandbox/observe.cjs","sandbox/package-lock.json"]
    return {"protocol":1,"ids":[c.name for c in cases],"cases":digest([dataclasses.asdict(c) for c in cases]),
            "engine":digest([hashlib.sha256((Path(__file__).parent/f).read_bytes()).hexdigest() for f in files]),
            "model":model}


def deadline(signum,frame):
    raise LabError("job_timeout")


def trial(root,case,arm):
    folder=root/case.name/arm
    if (folder/"done.json").exists():
        return
    if (root/"pause").exists():
        return
    folder.mkdir(parents=True,exist_ok=False)
    print("begin",case.name,arm,flush=True)
    client=Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
    result={"name":case.name,"arm":arm,"steps":[],"error":None,"status":"failed"}
    def step(data):
        result["steps"].append(data)
        save(folder/"progress.json",result)
    start=time.monotonic()
    signal.signal(signal.SIGALRM,deadline)
    signal.alarm(480)
    try:
        if arm=="direct":
            source=generate(client,case.brief,{})
            if len(source.encode())>80000 or "\x00" in source:
                raise LabError("source_size")
            (folder/"0").mkdir()
            (folder/"0"/"game.js").write_bytes(source.encode())
            result["status"]="draft"
        else:
            state=graph(client,"custom",case.brief,folder,step,started=lambda *_:None).invoke({"attempt":0})
            result.update(status=state["status"],revision=state["attempt"])
    except Exception as exc:
        reason=str(exc) if isinstance(exc,LabError) else type(exc).__name__
        result["error"]=reason
        if reason in {"model_http_401","model_http_403","model_http_429","credential_in_output"}:
            (root/"pause").touch()
    finally:
        signal.alarm(0)
    result.update(ms=round((time.monotonic()-start)*1000),calls=client.usage)
    save(folder/"done.json",result)
    print("done",case.name,arm,result["status"],result["error"],result["ms"],len(client.usage),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--count",type=int,default=6,choices=range(1,len(CASES)+1))
    p.add_argument("--parallel",type=int,choices=range(1,5),default=2)
    p.add_argument("--live",action="store_true",help="authorize actual generation requests")
    p.add_argument("--resume",action="store_true",help="reuse completed pairs in this run")
    args=p.parse_args()
    cases=CASES[:args.count]
    print(f"{len(cases)} briefs, {len(cases)*2} independent drafts, at most two repair rounds per planned draft.")
    if not args.live:
        return
    root=trial_folder(args.name)
    config=manifest(cases,Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR")).model)
    if args.resume:
        old=read(root/"manifest.json")
        if any(old.get(k)!=v for k,v in config.items()) or old["parallel"]!=args.parallel:
            raise SystemExit("Run settings changed. Use a new name.")
        (root/"pause").unlink(missing_ok=True)
    else:
        root.mkdir(parents=True,exist_ok=False)
        save(root/"manifest.json",{**config,"parallel":args.parallel})
    jobs=[]
    for i,c in enumerate(cases):
        for arm in (("direct","graph") if i%2==0 else ("graph","direct")):
            folder=root/c.name/arm
            if folder.exists() and not (folder/"done.json").exists():
                # No silent re-billing or selective reruns. An interrupted trial remains a failure.
                partial=read(folder/"progress.json") if (folder/"progress.json").exists() else {"steps":[]}
                partial.update(name=c.name,arm=arm,error="interrupted",status="failed",ms=None,
                               calls=[call for s in partial["steps"] for call in s["calls"]])
                save(folder/"done.json",partial)
            jobs.append((c,arm))
    with ProcessPoolExecutor(max_workers=args.parallel) as pool:
        for future in as_completed([pool.submit(trial,root,c,arm) for c,arm in jobs]):
            future.result()
    if (root/"pause").exists():
        raise SystemExit("Paused after provider rejection. See completed trials.")


if __name__=="__main__":
    main()
