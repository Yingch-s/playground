"""Compare the original report, fixed revisions, and two new runs. No model or browser required."""
import argparse
import base64
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

from bench_cases import CASES
from bench_stats import ARMS, KINDS, LABELS, REASONS, read, rows, summarize

BASE=Path(__file__).resolve().parent
BASELINE=BASE.parent/"docs"/"benchmark"/"results.json"
FIXTURE=BASE/"fixtures"/"games.json"


def require(condition,message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def assess(r,workflow=False):
    accepted=r["internal"]=="pass" if workflow else None
    def outcome(verdict):
        return {"pass":"passed","runner_failure":"runner","blocked":"blocked","fixable":"other"}[verdict]
    external=outcome(r["after"])
    reason="internal" if accepted is False and external=="passed" else external
    return {"accepted":accepted,"external":external,"paced_external":outcome(r["paced"]),
            "ok":reason=="passed","reason":reason,"source_sha256":r["sha256"],"revision":r["revision"]}


def replay_data(root,original):
    meta=read(root/"replay.json")
    require(meta["archive"]==digest(FIXTURE) and meta["baseline"]==digest(BASELINE)
            and meta["suite"]==original["suite"],"Different archive, baseline or suite")
    # Keep the replay's byte digest and also bind the canonical Git representation.
    meta["baseline_lf_sha256"]=sha256(BASELINE.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
    records=read(root/"records.json")
    candidates=read(FIXTURE)["candidates"]
    require(len(records)==len(candidates)==47,"Incomplete replay")
    groups={}
    for r,game in zip(records,candidates):
        require(all(r[k]==game[k] for k in ("name","arm","revision","sha256","before","before_internal"))
                and sha256(game["source"].encode()).hexdigest()==r["sha256"],"Reordered or edited input")
        require(r["after"] in ("pass","fixable","blocked","runner_failure") and
                r["paced"] in ("pass","fixable","blocked","runner_failure"),"Unexpected verdict")
        group=groups.setdefault((r["name"],r["arm"]),[])
        require(r["revision"]==len(group),"Missing revision")
        group.append(r)
    results=[]
    avoided={"names":[],"repairs":0,"tokens":0}
    for row in original["rows"]:
        name=row["name"]
        direct,graph=groups[name,"direct"],groups[name,"graph"]
        # Always grade the original final script, including rejected final scripts.
        scored={"direct":assess(direct[0]),"planned":assess(graph[0]),"workflow":assess(graph[-1],True)}
        for arm in ARMS:
            require(row[arm]["source_sha256"]==scored[arm]["source_sha256"],"Candidate substitution")
        # A separate stop-at-first-pass diagnostic never chooses a revision by its external score.
        stop=next((r for r in graph if r["internal"]=="pass"),graph[-1])
        if len(graph)>1 and stop["revision"]==0 and stop["internal"]=="pass":
            avoided["names"].append(name)
            avoided["repairs"]+=row["workflow"]["repairs"]
            avoided["tokens"]+=row["workflow"]["repair_tokens"]
        results.append({**{k:row[k] for k in ("name","kind","level","brief")},**scored,"first":assess(stop,True)})
    visual=Counter(r["visual"].get("status","unmeasured") for r in records)
    warnings=Counter(f["kind"] for r in records for f in r["visual"].get("findings",[]))
    changes=[f"{r['name']}/{r['revision']}" for r in records if r.get("internal")!=r["before_internal"]]
    return {"meta":meta,"records":records,"changes":changes,"avoided":avoided,"visual":visual,
            "warnings":warnings,"first_pass":sum(r["first"]["ok"] for r in results)},results


def stage(label,items,measured=True):
    summary={}
    for key in ARMS:
        values=[r[key] for r in items]
        summary[key]={"strict":sum(v["ok"] for v in values),
                      "external":sum(v["external"]=="passed" for v in values),
                      "paced":sum(v["accepted"] is not False and v["paced_external"]=="passed" for v in values)}
    return {"label":label,"counts":summary,"rows":items,"usage":summarize(items) if measured else None}


def compare(root,samples):
    original=read(BASELINE)
    replay,corrected=replay_data(root,original)
    panels=[stage("原实验",original["rows"]),stage("冻结复测",corrected,False)]
    result={"model":original["model"],"suite":original["suite"],"replay":replay,"panels":panels}
    if samples:
        require(len(samples)==2 and samples[0].resolve()!=samples[1].resolve(),"Need two separate rounds")
        for i,path in enumerate(samples):
            cfg=read(path/"manifest.json")
            require(cfg["model"]==original["model"] and cfg["cases"]==original["suite"] and
                    cfg["ids"]==[c.name for c in CASES] and cfg["parallel"]==original["parallel"],
                    "Unpaired trial or changed setup")
            require(result.setdefault("sample_engine",cfg["engine"])==cfg["engine"],"Changed engine between rounds")
            panels.append(stage("独立采样 "+("A" if i==0 else "B"),rows(path,timing=True)))
        a,b=[p["rows"] for p in panels[-2:]]
        require(a!=b,"Duplicate round")
        result["pooled"]=summarize(a+b)
        result["stability"]={k:dict(Counter(str(int(x[k]["ok"])+int(y[k]["ok"])) for x,y in zip(a,b))) for k in ARMS}
    return result


def examples(root,data):
    # Only the three inspected screenshots from the original benchmark are eligible.
    result=[]
    for name,arm,frame,kind,note in [
        ("stones","graph","start","small","底部的方向键提示在窄屏上偏小，可放大或并入主提示。"),
        ("post","direct","loss","contrast","失败弹窗压暗了背景信箱。前景提示仍然清晰。"),
        ("tide","direct","loss","overlap","结算弹窗覆盖背景读数。前景文字可读，两个绘制区域相交不一定影响游玩。")]:
        item=next(r for r in data["replay"]["records"] if (r["name"],r["arm"],r["revision"])==(name,arm,0))
        finding=next((f for f in item["visual"].get("findings",[]) if f["kind"]==kind and f["frame"]==frame),None)
        folder=root/name/arm/"judge"/"0"
        if not finding or not (folder/"result.json").is_file():
            continue
        report=read(folder/"result.json")
        image=folder/(frame+".png")
        require(digest(image)==report["frames"][frame]["sha256"] and report["source_hash"]==item["sha256"],
                "Example evidence mismatch")
        result.append({"name":name,"finding":finding,"note":note,"png":base64.b64encode(image.read_bytes()).decode()})
    return result


def export(data,out,images=()):
    require(not (out/"results.json").exists(),"Choose a directory separate from the baseline")
    out.mkdir(exist_ok=True,parents=True)
    (out/"comparison.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    with (out/"scores.csv").open("w",encoding="utf-8-sig",newline="") as f:
        fields=["round","name","arm","ok","external","accepted","paced_external","revision",
                "ms","tokens","repair_tokens","source_sha256"]
        table=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
        table.writeheader()
        for panel in data["panels"]:
            for row in panel["rows"]:
                for arm in ARMS:
                    table.writerow(dict(round=panel["label"],name=row["name"],arm=arm,**row[arm]))
    template=(BASE/"compare_template.html").read_text(encoding="utf8")
    payload=json.dumps({**data,"images":images,"kinds":KINDS,"arms":ARMS,"labels":LABELS,"reasons":REASONS},
                       ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    (out/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf8")
    for p in data["panels"]:
        print(p["label"],p["counts"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--samples",nargs=2,type=Path)
    args=parser.parse_args()
    data=compare(args.replay,args.samples)
    export(data,args.output,examples(args.replay,data))
