"""Re-evaluate immutable scripts and plans. Run in a credential-free, offline grader."""
import argparse
from pathlib import Path

from bench_check import grade
from bench_stats import read, paced
from bench_cases import CASES
from benchmark import manifest, digest
from rules import checks, actions
from run import save
from bench_motion import RULER
from verify import sha, validate, bundle, sandbox


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inventory(root, baseline):
    meta = read(root / "manifest.json")
    engine = manifest(CASES, meta["model"])
    require(meta["cases"] in (baseline["suite"],baseline.get("original_suite")) and
            meta["engine"] == baseline["engine"] and meta["model"] == baseline["model"] and
            meta["ids"] == engine["ids"] and engine["cases"] == baseline["suite"], "Suite mismatch")
    require(meta["ids"] == [row["name"] for row in baseline["rows"]], "Incomplete baseline")
    for case,row in zip(CASES,baseline["rows"]):
        require(row["brief"] == case.brief, "Edited brief")
        for arm in ("direct","graph"):
            folder = root/case.name/arm
            trial = read(folder/"done.json")
            require(trial["arm"] == arm and trial["name"] == case.name, "Incorrect pair")
            spec = None
            if arm == "graph":
                spec = read(folder/"spec.json")
                desk,touch = checks(spec)
                require(read(folder/"tests.json") == {"desktop":desk,"touch":touch}, "Changed internal paths")
            final = row["direct" if arm=="direct" else "workflow"]
            for rev in range(final["revision"]+1):
                src = (folder/str(rev)/"game.js").read_bytes()
                h = sha(src)
                if rev == 0:
                    require(row["direct" if arm=="direct" else "planned"]["source_sha256"]==h,"Edited initial")
                if rev == final["revision"]:
                    require(final["source_sha256"] == h, "Edited final")
                prev = read(folder/"judge"/str(rev)/"result.json")
                require(prev["source_hash"] == h, "External checks mismatch")
                if case.name == "reef" and meta["cases"]!=baseline["suite"]:
                    prev = read(root/"amendment"/case.name/arm/"judge"/str(rev)/"result.json")
                    require(prev["source_hash"]==h, "Erratum mismatch")
                internal = read(folder/str(rev)/"checks.json") if spec else None
                if internal:
                    require(internal["source_hash"] == h, "Internal checks mismatch")
                yield case,arm,rev,src.decode(),spec,prev,internal


FIELDS=("win_path","loss_path","touch_win_path","touch_loss_path","win_score","loss_score","charge_frames")


def freeze_archive(root,baseline,dest):
    """Only game source, assertion inputs and prior verdicts. No logs or model messages."""
    candidates=[]
    for case,arm,rev,source,spec,prev,internal in inventory(root,baseline):
        candidates.append({"name":case.name,"arm":arm,"revision":rev,"source":source,
            "sha256":sha(source.encode()),"before":prev["verdict"],
            "before_internal":internal["verdict"] if internal else None,
            "spec":{k:spec[k] for k in FIELDS} if spec else None})
    require(len(candidates)==len(list(root.glob("*/*/[012]/game.js"))), "Untracked revision")
    require(not dest.exists(),"Refusing to replace frozen inputs")
    save(dest,{"suite":baseline["suite"],"engine":baseline["engine"],"candidates":candidates})


def archive_trials(root,baseline):
    archive=read(root)
    require(archive["suite"]==baseline["suite"]==manifest(CASES,baseline["model"])["cases"]
            and archive["engine"]==baseline["engine"],"Different benchmark")
    require([c.name for c in CASES]==[r["name"] for r in baseline["rows"]],"Incomplete cases")
    items=iter(archive["candidates"])
    for case,row in zip(CASES,baseline["rows"]):
        for arm in ("direct","graph"):
            first=row["direct" if arm=="direct" else "planned"]
            last=row["direct" if arm=="direct" else "workflow"]
            initial=None
            for rev in range(last["revision"]+1):
                item=next(items,None)
                require(item and (item["name"],item["arm"],item["revision"])==(case.name,arm,rev),"Unpaired revision")
                h=sha(item["source"].encode())
                require(h==item["sha256"] and (rev!=0 or h==first["source_sha256"]) and
                        (rev!=last["revision"] or h==last["source_sha256"]), "Source hash mismatch")
                spec=item["spec"]
                require(bool(spec)==(arm=="graph"),"Missing plan")
                if spec:
                    require(set(spec)==set(FIELDS) and (rev==0 or initial==spec),"Changed internal path")
                    initial=spec
                    for key in FIELDS[:4]:
                        if spec[key]:
                            actions(spec[key],touch=key.startswith("touch"))
                internal={"verdict":item["before_internal"]} if spec else None
                yield case,arm,rev,item["source"],spec,{"verdict":item["before"]},internal
    require(next(items,None) is None,"Extra revision")


def calibrate():
    """Measure exact in-game deltas, including the two sides of each disputed boundary."""
    path=[]
    for distance in (79,80,81,119,120,121):
        path.extend([["swipe",120,360,120+distance,360-distance,12],
                     ["check",str(distance),{}],["press","KeyR"]])
    data=sandbox({"files":bundle(RULER),"desktop":path,"touch":path})
    require(not data.get("driverErrors") and not data["issues"] and len(data["observations"])==12,
            "Calibration run failed")
    result={}
    for axis,items in (("desktop",data["observations"][:6]),("touch",data["observations"][6:])):
        result[axis]={item["label"]:[item["score"],-item["power"]] for item in items}
        require(all(result[axis].get(str(n))==[n,n] for n in (79,80,81,119,120,121)),
                "Unexpected logical displacement")
    return result


def replay(root, baseline_file, output):
    baseline = read(baseline_file)
    trials = list(archive_trials(root, baseline))
    config = {"engine":manifest(CASES,baseline["model"])["engine"],"previous":baseline["engine"],
              "suite":baseline["suite"],"baseline":sha(baseline_file.read_bytes()),
              "archive":sha(root.read_bytes()),"displacement":calibrate(),
              "inputs":digest([[c.name,a,i,sha(src.encode()),spec] for c,a,i,src,spec,_,_ in trials])}
    output.mkdir(exist_ok=True, parents=True)
    location = output/"replay.json"
    if location.exists():
        require(read(location)==config, "Use a new directory for a changed evaluator or input set")
    save(location,config)
    records=[]
    for case,arm,rev,source,spec,prev,internal in trials:
        folder = output/case.name/arm
        record = {"name":case.name,"arm":arm,"revision":rev,"sha256":sha(source.encode()),
                  "before":prev["verdict"],"before_internal":internal["verdict"] if internal else None}
        if spec:
            directory=folder/"internal"/str(rev)
            directory.mkdir(exist_ok=True,parents=True)
            result=directory/"checks.json"
            if not result.exists():
                save(result,validate("custom",directory,source,spec))
            after=read(result)
            require(after["source_hash"]==record["sha256"],"Stale checks")
            record.update(internal=after["verdict"],plan_sha256=digest(spec))
            print("internal",case.name,rev,record["before_internal"],"->",record["internal"],flush=True)
        for retimed in (False,True):
            if retimed and not any(paced(p)!=p for p in (case.desktop,case.touch)):
                record["paced"]=record["after"]
                continue
            grade(output,case,arm,rev,source,retimed)
            path=folder/("paced" if retimed else "judge")/str(rev)/"result.json"
            report=read(path)
            require(report["source_hash"]==record["sha256"], "Stale judge")
            if retimed:
                record["paced"]=report["verdict"]
            else:
                record.update(after=report["verdict"], visual=report.get("visual",{}))
        records.append(record)
        save(output/"records.json",records)
    print("Frozen replays completed:",len(records))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("source","baseline","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--freeze",action="store_true",help="Prepare immutable data from a private run")
    args=parser.parse_args()
    if args.freeze:
        freeze_archive(args.source,read(args.baseline),args.output)
    else:
        replay(args.source,args.baseline,args.output)
