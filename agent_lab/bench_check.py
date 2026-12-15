"""Hold-out grading. No prompts, model access, DB or application server needed."""
import argparse
import time
from pathlib import Path

from bench_cases import CASES
from bench_stats import outcome, paced
from benchmark import manifest, trial_folder
from cases import PROBES, TOUCH
from gateway import LabError
from run import read, save
from verify import validate, sha


def grade(root,case,arm,rev,source,timing=False):
    desktop,touch=case.desktop,case.touch
    if timing:
        desktop,touch=paced(desktop),paced(touch)
        if (desktop,touch)==(case.desktop,case.touch):
            return
    folder=root/case.name/arm/("paced" if timing else "judge")/str(rev)
    output=folder/"result.json"
    content=sha(source.encode())
    if output.exists():
        if read(output)["source_hash"]!=content:
            raise ValueError("Candidate changed since assessment")
        return
    folder.mkdir(exist_ok=True,parents=True)
    # This process only runs hold-out cases. Use the static benchmark path, never the generated plan.
    key="benchmark_"+case.name
    PROBES[key]=desktop
    TOUCH[key]=touch
    started=time.monotonic()
    try:
        report=validate(key,folder,source)
        frames=report.get("frames",{})
        if report["verdict"]=="pass" and frames["win"]["sha256"]==frames["loss"]["sha256"]:
            report["verdict"]="fixable"
            report["issues"].append("unchanged terminal frames")
    except LabError as exc:
        report={"source_hash":content,"issues":[str(exc)],"verdict":"runner_failure"}
    finally:
        del PROBES[key],TOUCH[key]
    report["elapsed_ms"]=round((time.monotonic()-started)*1000)
    save(output,report)
    print("graded",case.name,arm,rev,report["verdict"],flush=True)


def dataset(root):
    config=read(root/"manifest.json")
    cases=CASES[:len(config["ids"])]
    expected=manifest(cases,config["model"])
    if any(config.get(key)!=value for key,value in expected.items()):
        raise ValueError("The original briefs, grading paths and engine are required")
    return cases


def poll(root,timing=False):
    count=0
    cases=dataset(root)
    for case in cases:
        for arm in ("direct","graph"):
            folder=root/case.name/arm
            if not (folder/"done.json").is_file():
                count+=1
                continue
            trial=read(folder/"done.json")
            if (trial["name"],trial["arm"])!=(case.name,arm):
                raise ValueError("Trial identity mismatch")
            for rev in range(3):
                source=folder/str(rev)/"game.js"
                if source.exists():
                    grade(root,case,arm,rev,source.read_bytes().decode(),timing)
    return count


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--follow",action="store_true")
    p.add_argument("--paced",action="store_true",help="secondary replay for discrete inputs")
    p.add_argument("--probe",type=Path,help="Run the named case once on a fixed script, outside all scored runs")
    args=p.parse_args()
    if args.probe:
        case=next((c for c in CASES if c.name==args.name),None)
        if not case or args.follow or args.paced:
            p.error("Use an existing case without follow or paced")
        source=args.probe.read_bytes().decode()
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=trial_folder("probe").parents[1]) as directory:
            grade(Path(directory),case,"direct",0,source)
            report=read(Path(directory)/case.name/"direct"/"judge"/"0"/"result.json")
            print(report["source_hash"],report["verdict"],outcome(report),flush=True)
        return
    root=trial_folder(args.name)
    while remaining:=poll(root,args.paced):
        if not args.follow or (root/"pause").exists():
            print("Outstanding trials:",remaining)
            return
        time.sleep(4)
    print("All trials graded.")


if __name__=="__main__":
    main()
