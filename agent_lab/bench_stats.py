"""Compute paired outcomes from persisted trials. Export only a small allowlist of fields."""
from collections import Counter
import dataclasses
import hashlib
import json
import math
import re
from statistics import mean, median

from bench_cases import CASES


ARMS=("direct","planned","workflow")
LABELS=("直接生成","策划后生成","验证与修复")
KINDS={"tap":"点按","hold":"蓄力","drag":"拖动","keys":"键盘","swipe":"滑动"}
LEVELS={"easy":"基础","medium":"进阶","hard":"复杂"}
REASONS={
    "passed":"通过","model":"模型请求失败","planning":"策划格式或路径","blocked":"静态检查拦截",
    "score":"计分偏差","phase":"胜负或交互不符","runtime":"脚本或加载错误","visual":"画面检查未通过",
    "repair":"修复补丁失败","internal":"内部验证未通过","runner":"执行器异常",
    "timeout":"任务超时","missing":"未生成可测脚本","interrupted":"执行中断",
    "other":"其他失败","limit":"代码大小或格式限制",
}


def paced(path):
    """Secondary timing diagnostic. Preserve all explicit waits and leave the main score untouched."""
    result=[]
    for a,b in zip(path,path[1:]+[["end"]]):
        result.append(a)
        if (a[0] in ("click","press") and a!=["press","KeyR"] and b[0] in ("click","press","check")
            and not (b[0]=="check" and b[1].endswith("reset"))):
            result.append(["wait",1])
    return result


def read(path):
    return json.loads(path.read_bytes())


def safe_error(error):
    if not error:
        return None
    if error.startswith("model_"):
        return "model"
    if error.startswith(("repair_","patch_")):
        return "repair"
    return {"spec_invalid":"planning","source_size":"limit","job_timeout":"timeout",
            "interrupted":"interrupted","isolated_runner_failed":"runner","browser_timeout":"runner"}.get(error,"other")


def outcome(report):
    if report is None:
        return "missing",None
    status=report["verdict"]
    if status=="pass":
        return "passed",None
    if status=="blocked":
        return "blocked",None
    if status=="runner_failure":
        return "runner",None
    for msg in report["issues"]:
        if any(word in msg for word in (" JS "," console ","no ready","Timeout","Missing function","resource ")):
            return "runtime",None
        match=re.fullmatch(r"(touch_)?(loss|win|start|reset|edge\d) (phase|score) expected (.{1,16}) observed (.{1,16})",msg)
        if match:
            mobile,label,key,expected,actual=match.groups()
            allowed=r'-?\d{1,7}(?:\.\d{1,4})?|"(?:won|lost|ready|playing)"|undefined|null'
            if all(re.fullmatch(allowed,n) for n in (expected,actual)):
                return key,{"device":"touch" if mobile else "desktop","check":label,
                            "expected":expected.strip('"'),"observed":actual.strip('"')}
        if any(word in msg for word in ("blank frame","no change","terminal frames")):
            return "visual",None
    return "other",None


def summary_of_calls(calls):
    known=[c["total_tokens"] for c in calls if type(c.get("total_tokens")) is int]
    return {"calls":len(calls),"tokens":sum(known) if len(known)==len(calls) and known else None,
            "reported_tokens":sum(known),"missing_usage":len(calls)-len(known),
            "unmatched_model":sum(c.get("model_matches") is False for c in calls),
            "model_ms":sum(c.get("ms",0) for c in calls)}


def assessment(folder,rev,kind="judge"):
    src=folder/str(rev)/"game.js"
    if not src.is_file():
        return None,None
    data=src.read_bytes()
    report=read(folder/kind/str(rev)/"result.json")
    if report["source_hash"]!=hashlib.sha256(data).hexdigest():
        raise ValueError("Stale grading report")
    return report,report["source_hash"]


def entry(folder,arm,retime=False):
    trial=read(folder/"done.json")
    graph=arm!="direct"
    if trial["arm"]!=("graph" if graph else "direct") or trial["name"]!=folder.parent.name:
        raise ValueError("Incorrect arm")
    steps=trial["steps"]
    # A verification failure can interrupt the graph after a good first draft.
    revisions=[i for i in range(3) if (folder/str(i)/"game.js").is_file()]
    rev=max(revisions,default=0) if arm=="workflow" else 0
    report,source_hash=assessment(folder,rev)
    external,example=outcome(report)
    retimed=external
    if retime and report:
        retimed=outcome(assessment(folder,rev,"paced")[0])[0]
    elapsed=trial["ms"]
    calls=trial["calls"]
    error=safe_error(trial["error"])
    accepted=None
    if arm=="workflow":
        accepted=trial["status"]=="verified"
        if accepted:
            internal=read(folder/str(rev)/"checks.json")
            if trial["revision"]!=rev or internal["source_hash"]!=source_hash or internal["verdict"]!="pass":
                raise ValueError("Approval is not bound to this revision")
    elif arm=="planned" and report is not None:
        first=next(i for i,s in enumerate(steps) if s["step"]=="package" and not s.get("failed"))
        elapsed=sum(s["ms"] for s in steps[:first+1])
        calls=[c for s in steps[:first+1] for c in s["calls"]]
        error=None
    if error:
        reason=error
    elif accepted is False:
        reason="internal" if external=="passed" else external
    else:
        reason=external
    if reason=="passed" and (report is None or accepted is False):
        raise ValueError("A pass requires a graded candidate")
    repair_calls=[c for s in steps if s["step"]=="repair" for c in s["calls"]] if arm=="workflow" else []
    return {"ok":reason=="passed","reason":reason,"check":example,"external":external,
            "ms":elapsed,"load_ms":(report or {}).get("readyMs",{}).get("live"),
            "judge_ms":(report or {}).get("elapsed_ms"),"source_sha256":source_hash,
            "accepted":accepted,"paced_external":retimed,"revision":rev if report else None,
            "repair_tokens":summary_of_calls(repair_calls)["reported_tokens"],
            "repairs":sum(s["step"]=="repair" for s in steps) if arm=="workflow" else 0,
            **summary_of_calls(calls)}


def rows(root,*,partial=False,timing=False):
    config=read(root/"manifest.json")
    suite=[dataclasses.asdict(c) for c in CASES[:len(config["ids"])]]
    if hashlib.sha256(json.dumps(suite,ensure_ascii=False,sort_keys=True).encode()).hexdigest()!=config["cases"]:
        raise ValueError("Dataset fingerprint mismatch")
    if not config["ids"] or config["ids"]!=[c.name for c in CASES[:len(config["ids"])]]:
        raise ValueError("Mismatched suite")
    result=[]
    for case in CASES[:len(config["ids"])]:
        folder=root/case.name
        try:
            changed=timing and any(paced(path)!=path for path in (case.desktop,case.touch))
            arms={a:entry(folder/("direct" if a=="direct" else "graph"),a,changed) for a in ARMS}
        except FileNotFoundError:
            if partial:
                continue
            raise ValueError(f"Missing results for {case.name}") from None
        result.append({"name":case.name,"kind":case.kind,"level":case.level,"brief":case.brief,**arms})
    return result


def distribution(values):
    ordered=sorted(v for v in values if v is not None)
    if not ordered:
        return {"n":0,"mean":None,"p50":None,"p95":None}
    return {"n":len(ordered),"mean":round(mean(ordered),2),"p50":median(ordered),
            "p95":ordered[math.ceil(.95*len(ordered))-1]}


def summarize(data):
    if not data:
        raise ValueError("No completed pairs")
    stats={}
    for arm in ARMS:
        items=[r[arm] for r in data]
        stats[arm]={"pass":sum(a["ok"] for a in items),"n":len(data),
             "external_pass":sum(a["external"]=="passed" for a in items),
             "repair_tokens":sum(a["repair_tokens"] for a in items),
             "repair_attempts":sum(a["repairs"] for a in items),
             "paced":sum(a["accepted"] is not False and a["paced_external"]=="passed" for a in items),
             "reasons":dict(Counter(a["reason"] for a in items if not a["ok"])),
             **{field:distribution(a[field] for a in items) for field in ("ms","load_ms","tokens","judge_ms")},
             **{field:sum(a[field] for a in items) for field in ("calls","reported_tokens","missing_usage","unmatched_model")}}
    before_after=Counter((r["planned"]["ok"],r["workflow"]["ok"]) for r in data)
    stats["pairs"]={
        "retained":before_after[True,True],"rescued":before_after[False,True],
        "regressed":before_after[True,False],"both_failed":before_after[False,False],
        "plan_gains":sum(not r["direct"]["ok"] and r["planned"]["ok"] for r in data),
        "plan_losses":sum(r["direct"]["ok"] and not r["planned"]["ok"] for r in data),
        "attempted":sum(r["workflow"]["repairs"]>0 for r in data),
        "repair_pass":sum(r["workflow"]["repairs"]>0 and r["workflow"]["ok"] for r in data),
        "accepted":sum(r["workflow"]["accepted"] is True for r in data),
        "false_pass":sum(r["workflow"]["accepted"] is True and r["workflow"]["external"] not in
                         ("passed","runner","missing") for r in data),
        "rejected_but_passed":sum(r["workflow"]["accepted"] is False and r["workflow"]["external"]=="passed" for r in data)}
    stats["actual"]={field:sum(stats[a][field] for a in ("direct","workflow"))
                     for field in ("calls","reported_tokens","missing_usage","unmatched_model")}
    return stats
