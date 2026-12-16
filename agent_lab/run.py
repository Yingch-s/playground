"""Standalone generation and validation graph. Application services are not imported."""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from typing import TypedDict

for k in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
    os.environ[k] = "false"

from langgraph.graph import START, END, StateGraph
from gateway import DATA, LabError, Responses
from edit_policy import color_only, compare_palette, constrain, same_code
from agents import generate, plan, Spec, OpenSpec, MAX_SCRIPT_BYTES
from cases import BRIEFS, PROBES, TOUCH, probes


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class State(TypedDict, total=False):
    spec: dict
    source: str
    attempt: int
    report: dict
    status: str


def graph(client, case, brief, folder, log, draft_only=False, *, sprite=None, started=None, base=None, entry="planner", checkpoint=None):
    baseline_ready = False
    check_color = bool(base and color_only(brief, base["design"].get("win_score")))

    def scope(report=None):
        if hasattr(client, "scope"):
            client.scope = {**(base or {}), "sprite": bool(sprite), "visual": (report or {}).get("visual")}
    scope()

    def planner(s):
        target = folder / "spec.json"
        schema = OpenSpec if case == "custom" else Spec
        spec = schema.model_validate(read(target)).model_dump() if target.exists() else plan(client, brief, case == "custom", base=base)
        save(target, spec)
        if case != "custom":
            desk, touch = probes(case, spec)
            save(folder / "tests.json", {"desktop":desk, "touch":touch})
        return {"spec": spec}

    def review(s):
        spec = constrain(s["spec"], brief, base)
        if base and hasattr(client, "trace"):
            protected = sum(1 for key in spec if spec[key] != s["spec"].get(key))
            client.trace("constraints", {"protected": protected, "palette": check_color})
        save(folder / "spec.json", spec)
        desk, touch = probes(case, spec)
        save(folder / "tests.json", {"desktop": desk, "touch": touch})
        return {"spec": spec}

    def edit(s):
        src = generate(client, brief, s["spec"], base["source"], sprite=bool(sprite), editing=True)
        if src == base["source"]:
            raise LabError("edit_unchanged")
        return {"source": src}

    def implement(s):
        path = folder / "0" / "game.js"
        if path.exists():
            return {"source": path.read_text(encoding="utf8")}
        return {"source": generate(client, brief, s["spec"], sprite=bool(sprite))}

    def package(s):
        path = folder / str(s["attempt"])
        path.mkdir(exist_ok=True)
        source = s["source"]
        if base and same_code(base["source"], source):
            raise LabError("edit_unchanged")
        if len(source.encode()) > MAX_SCRIPT_BYTES or "\x00" in source:
            raise LabError("source_size")
        target = path / "game.js"
        if target.exists() and target.read_text(encoding="utf8") != source:
            raise LabError("immutable_revision")
        target.write_bytes(source.encode())
        return {"status": "draft"}

    def verify(s):
        nonlocal baseline_ready
        from verify import validate
        path = folder / str(s["attempt"])
        params = {"sprite":sprite} if sprite else {}
        report = validate(case, path, s["source"], s["spec"], **params)
        if check_color and report["verdict"] == "pass":
            reference = folder / "selected-base"
            if not baseline_ready:
                reference.mkdir(exist_ok=True)
                if not base["design"].get("win_path") or not base["design"].get("loss_path"):
                    raise LabError("edit_reference_missing")
                original = validate(case, reference, base["source"], base["design"], **params)
                if original["verdict"] != "pass":
                    reason = "isolated_runner_failed" if original["verdict"] == "runner_failure" else "edit_reference_missing"
                    raise LabError(reason)
                baseline_ready = True
            metric = compare_palette(reference, path, brief)
            report["palette"] = metric
            if hasattr(client, "trace"):
                client.trace("palette", metric)
            if not metric["visible"]:
                report["issues"].append("No visible change toward the requested color in matched frames. "
                                        "Fix the requested color only. Preserve the original controls and score.")
                report.update(verdict="fixable", category="candidate")
        review = path / "review.json"
        if review.exists() and report["verdict"] in ("pass","fixable"):
            item = read(review)
            if item["source_hash"] != report["source_hash"]:
                raise LabError("review_mismatch")
            report["issues"].append("Screenshot inspection: " + item["finding"])
            report["verdict"] = "fixable"
        save(path / "checks.json", report)
        return {"report": report}

    def route(s):
        r = s["report"]
        if r["source_hash"] != hashlib.sha256(s["source"].encode()).hexdigest():
            return "fail"
        if r["verdict"] == "pass":
            return "accept"
        if r["verdict"] == "fixable" and s["attempt"] < 2:
            return "repair"
        return "fail"

    def repair(s):
        nxt = s["attempt"] + 1
        target = folder / str(nxt) / "game.js"
        scope(s["report"])
        source = target.read_text(encoding="utf8") if target.exists() else generate(
            client, brief, s["spec"], s["source"], s["report"]["issues"][:7], sprite=bool(sprite))
        if source == s["source"]:
            raise LabError("repair_unchanged")
        return {"attempt": nxt, "source": source}

    def accept(s):
        return {"status": "verified"}

    def fail(s):
        return {"status": "failed"}

    edges = {"planner": "review" if case == "custom" else "implement",
             "review": "edit" if base else "implement", "implement":"package",
             "edit":"package", "package":"verify", "repair":"package"}

    def track(fn):
        def step(s):
            t = time.monotonic()
            count = len(client.usage)
            name = fn.__name__
            if started:
                started(name, s["attempt"])
            print(f"{case} [{s['attempt']}] {name}", flush=True)
            try:
                value = fn(s)
            except Exception:
                if started:
                    log({"step":name,"revision":s["attempt"],"ms":round((time.monotonic()-t)*1000),
                         "calls":client.usage[count:],"failed":True})
                raise
            info = {"step": name, "revision": s["attempt"], "ms": round((time.monotonic()-t)*1000),
                    "calls": client.usage[count:]}
            if checkpoint and name not in ("accept","fail"):
                state = {**s, **value}
                target = route(state) if name=="verify" else edges[name]
                checkpoint(info, target, state)
            else:
                log(info)
            return value
        return step

    g = StateGraph(State)
    for f in (planner, review, edit, implement, package, verify, repair, accept, fail):
        g.add_node(f.__name__, track(f))
    g.add_edge(START, entry)
    for name, target in edges.items():
        g.add_edge(name, target)
    g.add_conditional_edges("verify", route, ["repair", "accept", "fail"])
    g.add_edge("accept", END)
    g.add_edge("fail", END)
    return g.compile(interrupt_before=["verify"] if draft_only else [])


def run(case, job, resume, draft_only, client, idea=None):
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,55}", job):
        raise LabError("invalid_job_id")
    folder = DATA / job
    if case == "custom" and resume and not idea:
        idea = read(folder / "brief.json")["brief"]
    brief = idea if case == "custom" else BRIEFS[case]
    if not brief or not brief.strip() or len(brief) > 600 or (case != "custom" and idea):
        raise LabError("invalid_idea")
    fingerprint = hashlib.sha256(json.dumps([brief, PROBES.get(case), TOUCH.get(case)]).encode()).hexdigest()
    if resume:
        meta = read(folder / "job.json")
        if meta["case"] != case or meta["contract"] != fingerprint:
            raise LabError("input_changed")
        if meta["status"] == "verified":
            raise LabError("already_verified")
    else:
        folder.mkdir(parents=True, exist_ok=False)
        meta = {"case": case, "contract": fingerprint, "model": client.model, "events": []}
        save(folder / "brief.json", {"brief": brief})
    meta.update(status="running")
    meta.pop("error", None)
    def log(event):
        if event:
            meta["events"].append(event)
        save(folder / "job.json", meta)
    log(None)
    try:
        final = graph(client, case, brief, folder, log, draft_only).invoke({"attempt": 0})
        meta.update(status=final["status"], revision=final["attempt"])
    except Exception as exc:
        meta.update(status="failed", error=str(exc) if isinstance(exc, LabError) else type(exc).__name__)
        raise
    finally:
        log(None)
    print(f"{job} {meta['status']}, revision={meta['revision']}", flush=True)
    return meta["status"] != "failed"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=[*BRIEFS, "custom"])
    ap.add_argument("--idea", help="public, non-sensitive brief for a new game")
    ap.add_argument("job")
    ap.add_argument("--draft-only", action="store_true", help="pause before validation")
    ap.add_argument("--resume", action="store_true", help="reuse the frozen spec and source files")
    ap.add_argument("--allow-http-for", metavar="EXACT_BASE_URL")
    args = ap.parse_args()
    try:
        return 0 if run(args.case, args.job, args.resume, args.draft_only, Responses(args.allow_http_for), args.idea) else 1
    except Exception as exc:
        print("Stopped:", str(exc) if isinstance(exc, LabError) else type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
