"""Measure editing against frozen public games without exposing private prompts or credentials."""
import argparse
from datetime import datetime, timezone
import difflib
import os
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
import subprocess

from PIL import Image, ImageChops

from agents import generate
from cases import PROBES, TOUCH
from edit_cases import BASES,COLORS,PROMPTS,ROOT,base,steps,oracle
from gateway import LabError,Responses
from run import read,save
from verify import validate,sha

OUT=ROOT/"artifacts"/"edit-eval"
FROZEN=ROOT/"docs"/"editing"/"cases.json"
LIMIT=3


def identity():
    items=[]
    for case,brief in PROMPTS.items():
        game=case.split("-")[0]
        source,metadata=base(game)
        positive=oracle(case,source)
        items.append(dict(id=case,brief=brief,base_sha256=BASES[game],plan=plan(case,metadata),
            positive_sha256=sha(positive.encode()),desktop=steps(case)[0],touch=steps(case)[1]))
    return {"schema":1,"rounds":2,"request_limit":LIMIT,"tasks":items}


def plan(case,metadata):
    return {"title":metadata["title"],"original_goal":metadata["description"],
            "original_controls":metadata["controls"],"change":PROMPTS[case],
            "preserve":"Except for this edit, retain existing layout, interactions, scoring, art and all rules."}


def candidate(client,case):
    name=case.split("-")[0]
    original,meta=base(name)
    return generate(client,PROMPTS[case],plan(case,meta),previous=original,editing=True)


class Broken:
    def __init__(self,solution):
        self.usage=[]
        self.solution=solution
        self.retries=[]

    def ask(self,role,*args):
        self.usage.append({"node":role})
        return ["{", '{"edits":[{"before":"ABSENT","after":"new"}]}', self.solution][len(self.usage)-1]

    def on_patch_retry(self,reason,fallback):
        self.retries.append([reason,fallback])


def inspect(case,folder,source):
    name,kind=case.split("-")
    original,_=base(name)
    folder.mkdir(exist_ok=True,parents=True)
    PROBES[case],TOUCH[case]=steps(case)
    report=validate(case,folder,source)
    findings=report.get("issues",[])
    signals=[s["label"] for s in report.get("observations",[]) if "label" in s]
    observed={"verdict":report["verdict"],"signals":signals,"visual":report.get("visual",{}).get("status"),
              "source_hash":sha(source.encode()),"changed_lines":sum(s.startswith(("+ ","- ")) for s in
                    difflib.ndiff(original.splitlines(),source.splitlines()))}
    if report["verdict"]=="runner_failure":
        return {**observed,"category":"environment","pass":False}
    if report["verdict"]!="pass":
        target={"input":("keys ","badkeys "),"difficulty":("touch ","win ","uplimit ","before ","over "),
                "rule":("touch ","win ","keys ","over ","before ","loss ")}.get(kind,())
        category="intent" if findings and all(f.startswith(target) for f in findings) else "regression"
        if report["verdict"]=="blocked":
            category="blocked"
        observed["failed_signals"]=sorted(set(f.split(" ")[0] for f in findings if f.split(" ")[0] in signals))
        return {**observed,"category":category,"pass":False}
    if kind=="color":
        # Baseline and edited frames have the same fixed time, fonts and device size.
        target=OUT/"controls"/case/"start.png"
        with Image.open(folder/"start.png") as image, Image.open(target) as expected:
            difference=ImageChops.difference(image.convert("RGB"),expected.convert("RGB")).convert("L")
            changed=sum(difference.histogram()[12:])
        observed["different_pixels"]=changed
        if changed>300 or COLORS[name][1] not in source.lower():
            return {**observed,"category":"intent","pass":False}
    if source==original:
        return {**observed,"category":"unchanged","pass":False}
    return {**observed,"pass":True,"category":"ok"}


def runner_guard():
    files=["runner.cjs","observe.cjs"]
    command=["docker","run","--rm","--pull=never","--network","none","--entrypoint","sha256sum",
             "playground-agent-runner:lab",*["/lab/"+f for f in files]]
    lines=subprocess.check_output(command).decode().splitlines()
    if [s.split()[0] for s in lines]!=[sha((ROOT/"agent_lab/sandbox"/f).read_bytes()) for f in files]:
        raise RuntimeError("sandbox image is stale, rebuild before measuring")


def controls():
    runner_guard()
    config=identity()
    if FROZEN.exists() and read(FROZEN)!=config:
        raise RuntimeError("frozen case manifest changed")
    if not FROZEN.exists():
        raise RuntimeError("missing frozen case manifest")
    for case in PROMPTS:
        source,_=base(case.split("-")[0])
        folder=OUT/"controls"/case
        client=Broken(oracle(case,source))
        edited=candidate(client,case)
        assert client.retries==[["json",False],["patch_context_not_unique",True]]
        assert edited==client.solution
        result=inspect(case,folder,edited)
        negative=inspect(case,OUT/"negative"/case,source)
        result["unchanged"]=negative["category"]
        result["caught"]=not negative["pass"] and negative["category"] not in ("unchanged","environment")
        result["fixture_recovery"]=len(client.usage)==3
        save(folder/"checks.json",result)
        print(case,result["category"],result.get("failed_signals",[]),"original:",negative["category"],result["caught"],flush=True)
    verify_controls()


def verify_controls():
    if read(FROZEN)!=identity():
        raise RuntimeError("suite mismatch")
    for item in read(FROZEN)["tasks"]:
        check=read(OUT/"controls"/item["id"]/"checks.json")
        if not (check["pass"] and check["fixture_recovery"] and check["caught"] and
                check["source_hash"]==item["positive_sha256"]):
            raise RuntimeError("control did not pass "+item["id"])


def export():
    public=[]
    deltas={}
    for folder in sorted((OUT/"samples").glob("*/*")):
        target=folder/"result.json"
        if not target.exists():
            continue
        row=read(target)
        safe={k:row[k] for k in ("case","round","requests","ms","reported_tokens","tokens","route","grade","retries","attempts")}
        public.append(safe)
        if safe["grade"].get("pass"):
            name=row["case"].split("-")[0]
            original=base(name)[0].splitlines(keepends=True)
            rendered=(folder/"game.js").read_text("utf8")
            assert sha(rendered.encode())==safe["grade"]["source_hash"]
            updated=rendered.splitlines(keepends=True)
            deltas[safe["grade"]["source_hash"]]=[[a,b,"".join(updated[c:d])]
                 for op,a,b,c,d in difflib.SequenceMatcher(None,original,updated,autojunk=False).get_opcodes()
                 if op!="equal"]
    if len(public)!=len(PROMPTS)*2 or len({(r["round"],r["case"]) for r in public})!=24:
        raise RuntimeError("incomplete sample set")
    path=OUT/"report"
    path.mkdir(parents=True,exist_ok=True)
    save(path/"results.json",public)
    save(path/"changes.json",deltas)
    save(path/"fingerprint.json",read(OUT/"fingerprint.json"))
    import csv
    with (path/"results.csv").open("w",encoding="utf8",newline="") as f:
        out=csv.writer(f)
        out.writerow(["round","case","route","category","requests","ms","tokens","sha256"])
        for row in public:
            grade=row["grade"]
            out.writerow([row["round"],row["case"],row["route"],grade["category"],row["requests"],
                          row["ms"],row["tokens"],grade.get("source_hash")])
    print("Exported",len(public),"samples,",sum(r["requests"] for r in public),"requests")


def reconstruct(case,deltas):
    source=base(case.split("-")[0])[0].splitlines(keepends=True)
    for a,b,lines in reversed(deltas):
        assert 0<=a<=b<=len(source)
        source[a:b]=[lines]
    return "".join(source)


def replay():
    """Recheck archived, accepted changes on the current local runner without any external call."""
    runner_guard()
    assert read(FROZEN)==identity()
    rows=read(FROZEN.parent/"results.json")
    deltas=read(FROZEN.parent/"changes.json")
    failures=[]
    for item in rows:
        case=item["case"]
        if not item["grade"].get("pass"):
            continue
        target=item["grade"]["source_hash"]
        source=reconstruct(case,deltas[target])
        assert sha(source.encode())==target
        if case.endswith("-color"):
            reference=OUT/"controls"/case
            if not (reference/"start.png").is_file():
                fixture=oracle(case,base(case.split("-")[0])[0])
                assert inspect(case,reference,fixture)["pass"]
        result=inspect(case,OUT/"replay"/str(item["round"])/case,source)
        print("replay",item["round"],case,result["category"],flush=True)
        if not result["pass"]:
            failures.append((item["round"],case))
    if failures:
        raise RuntimeError("Replay failed "+str(failures))


class Measured(Responses):
    def __init__(self,folder):
        super().__init__(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
        self.folder=folder
        self.retries=[]
        self.reserve=self.guard

    def guard(self):
        if len(self.usage)>=LIMIT:
            raise LabError("sample_budget")
        # One durable marker per actual call. A process interruption cannot spend the budget again.
        (self.folder/("request-"+str(len(self.usage)+1))).touch(exist_ok=False)

    def on_patch_retry(self,reason,fallback):
        self.retries.append({"code":reason,"fallback":fallback})

    def ask(self,role,*args):
        if len(self.usage)>=LIMIT:
            raise LabError("sample_budget")
        return super().ask(role,*args)


def grade_file(folder):
    row=read(folder/"calls.json")
    if (folder/"game.js").exists():
        try:
            grade=inspect(row["case"],folder,(folder/"game.js").read_text("utf8"))
        except LabError:
            grade={"category":"environment","pass":False}
    else:
        grade={"category":row.get("error","interrupted"),"pass":False}
    row["grade"]=grade
    save(folder/"result.json",row)
    print("graded",row["round"],row["case"],grade["category"],flush=True)


def live():
    runner_guard()
    verify_controls()
    destination=OUT/"samples"
    destination.mkdir(exist_ok=True,parents=True)
    paths=["agents.py","edit_cases.py","gateway.py","verify.py","runtime/index.html","runtime/runtime.js","sandbox/runner.cjs","sandbox/observe.cjs"]
    hashes={p:sha((ROOT/"agent_lab"/p).read_bytes()) for p in paths}
    hashes["suite"]=sha(FROZEN.read_bytes())
    manifest=OUT/"fingerprint.json"
    if manifest.exists() and hashes!=read(manifest):
        raise RuntimeError("frozen files changed")
    save(manifest,hashes)
    tasks=[]
    with ThreadPoolExecutor(max_workers=1) as verifier:
        for rnd in [1,2]:
            for case in PROMPTS:
                folder=destination/str(rnd)/case
                if (folder/"result.json").exists():
                    continue
                if (folder/"calls.json").exists():
                    tasks.append(verifier.submit(grade_file,folder))
                    continue
                if folder.exists():
                    raise RuntimeError("interrupted attempt recorded, do not resample "+str(rnd)+"/"+case)
                client=Measured(folder)
                folder.mkdir(parents=True)
                started=datetime.now(timezone.utc)
                before=time.perf_counter()
                err=None
                try:
                    source=candidate(client,case)
                    (folder/"game.js").write_text(source,encoding="utf8",newline="\n")
                except LabError as exc:
                    err=str(exc)
                calls=client.usage
                assert len(calls)<=LIMIT
                reported=sum(c.get("total_tokens",0) for c in calls)
                route=("no_output" if err else "source" if calls[-1]["node"]=="edit_source"
                       else "corrected" if client.retries else "retry" if len(calls)>1 else "first")
                row=dict(case=case,round=rnd,started=started.isoformat(),error=err,requests=len(calls),
                         ms=round((time.perf_counter()-before)*1000),route=route,retries=client.retries,
                         tokens=reported if all("total_tokens" in c for c in calls) else None,
                         reported_tokens=reported,attempts=calls)
                save(folder/"calls.json",row)
                print("attempt",rnd,case,route,len(calls),err or "ok",flush=True)
                tasks.append(verifier.submit(grade_file,folder))
                if err in ("model_http_401","model_http_403","model_http_429","credential_in_output"):
                    raise RuntimeError("stop after provider refusal")
        for task in tasks:
            task.result()
    export()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",nargs="?",choices=["controls","sample","export","replay"],default="controls")
    args=parser.parse_args()
    {"controls":controls,"sample":live,"export":export,"replay":replay}[args.mode]()
