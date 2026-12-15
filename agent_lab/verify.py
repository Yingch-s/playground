"""Grade one exact candidate offline. No host JavaScript execution or shared filesystem."""
import base64
import hashlib
import io
import json
import os
import time
from pathlib import Path
import re
import subprocess
import uuid

from PIL import Image

from cases import probes
from gateway import ROOT, LabError
from visual import inspect_frame, review

PROFILE = ROOT.parent / "artifacts" / "lab-seccomp.json"
PROFILE_HASH = "cc3e61cabda6bbc1e53e54d27ba4d55a9d3be829b6dd1a596f4a7b31b1cc7849"
ENGINE = ROOT.parent / "api" / "engine" / "node_modules" / "phaser"
DENY = re.compile(
    r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|importScripts|import|require|postMessage|"
    r"navigator|window|document|globalThis|indexedDB|sessionStorage|localStorage|Worker|"
    r"Function|eval|WebAssembly|setInterval|setTimeout|requestAnimationFrame|__labClock|"
    r"constructor|__proto__|location|parent|self|process)\b|https?://")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bundle(source, sprite=None):
    js = (ENGINE / "dist/phaser.min.js").read_bytes()
    if sha(js) != "e92ddef111ba42e92d316979c732311757093688ea1810591cb7aa2858eba7a7":
        raise LabError("phaser_digest")
    files = {
        "phaser.min.js": js.decode(),
        "phaser-LICENSE.txt": (ENGINE / "LICENSE.md").read_bytes().decode(),
        "index.html": (ROOT / "runtime/index.html").read_text(encoding="utf8"),
        "runtime.js": (ROOT / "runtime/runtime.js").read_text(encoding="utf8"),
        "game.js": source,
    }
    if sprite:
        files["assets/player.png"] = base64.b64encode(sprite).decode("ascii")
        files["index.html"] = files["index.html"].replace("<body>", '<body><img crossorigin="anonymous" id="art" src="assets/player.png" hidden alt="">')
        files["runtime.js"] = files["runtime.js"].replace("game=createGame();", 'game=createGame(document.getElementById("art"));').replace(
            "  new Phaser.Game(", '  function boot(){ new Phaser.Game(').replace(
            "scene:{create:init,update}});", 'scene:{create:init,update}}); }\n  document.getElementById("art").decode().then(boot,()=>notify("error"));')
    return files


def raw_file(name, text):
    return base64.b64decode(text, validate=True) if name.endswith(".png") else text.encode()


def package_digest(files):
    items = {k: sha(raw_file(k,v)) for k, v in files.items()}
    return sha(json.dumps(items, sort_keys=True).encode())


def sandbox(payload, *, review=False):
    if not review and os.getenv("PLAYGROUND_EXCHANGE"):
        root = Path(os.environ["PLAYGROUND_EXCHANGE"])
        base = root / uuid.uuid4().hex
        request, result = base.with_suffix(".request"), base.with_suffix(".result")
        base.write_bytes(json.dumps(payload, ensure_ascii=False).encode())
        base.replace(request)
        try:
            deadline = time.monotonic() + 48
            while time.monotonic() < deadline:
                if result.exists():
                    if result.is_symlink() or result.stat().st_size > 28_000_000:
                        raise LabError("runner_response_limit")
                    value = json.loads(result.read_bytes())
                    if not value or not isinstance(value,dict):
                        raise LabError("isolated_runner_failed")
                    return value
                time.sleep(.25)
            raise LabError("browser_timeout")
        finally:
            request.unlink(missing_ok=True)
            result.unlink(missing_ok=True)
    if not PROFILE.is_file() or sha(PROFILE.read_bytes().replace(b"\r\n", b"\n").rstrip()+b"\n") != PROFILE_HASH:
        raise LabError("missing_or_incorrect_browser_profile")
    name = "pg-lab-" + uuid.uuid4().hex
    cmd = ["docker", "run", "--pull=never", "--name", name, "--rm", "-i", "--init",
           "--network", "none", "--read-only", "--user", "1000:1000", "--cap-drop", "ALL",
           "--cap-add", "SYS_CHROOT", "--security-opt", "no-new-privileges", "--security-opt",
           "seccomp="+str(PROFILE), "--pids-limit", "128", "--memory", "1g", "--cpus", "2",
           "--shm-size=128m", "--tmpfs", "/tmp:size=192m,mode=1777", "-e", "HOME=/tmp",
           "--entrypoint", "node", "playground-agent-runner:lab",
           "/lab/review-test.cjs" if review else "/lab/runner.cjs"]
    data = payload if review else json.dumps(payload, ensure_ascii=False).encode()
    try:
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=65 if review else 45)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "stop", "--time", "1", name], capture_output=True, timeout=8)
        raise LabError("browser_timeout") from None
    if p.returncode or len(p.stdout) > 28_000_000:
        raise LabError("isolated_review_failed" if review else "isolated_runner_failed")
    return json.loads(p.stdout)


def validate(case, path, source, spec=None, *, sprite=None):
    summary = {"source_hash": sha(source.encode()), "verdict": "blocked", "issues": []}
    denied = DENY.search(source)
    if denied and ("//" in source or "/*" in source):
        # Only a successful parse can discard comments. Still inspect strings and all executable code.
        try:
            scan=sandbox({"scan":source})
        except LabError as exc:
            summary.update(verdict="runner_failure",category="environment",issues=[str(exc)])
            return summary
        if scan.get("source_hash")!=summary["source_hash"]:
            raise LabError("runner_digest_mismatch")
        if isinstance(scan.get("code"),str):
            denied=DENY.search(scan["code"])
    if denied:
        summary["issues"].append("prohibited API: "+denied[0])
        return summary
    if not re.search(r"\bfunction\s+createGame\s*\(", source):
        summary.update(verdict="fixable", issues=["Missing function createGame()"])
        return summary
    files = bundle(source, sprite)
    desktop, touch = probes(case, spec)
    # A failed browser transport is not evidence that the candidate needs rewriting.
    try:
        report = sandbox({"files": files, "desktop": desktop, "touch": touch})
    except LabError as exc:
        if str(exc) not in {"isolated_runner_failed","browser_timeout","runner_response_limit"}:
            raise
        summary.update(verdict="runner_failure",issues=[str(exc)],category="environment")
        return summary
    if report["source_hash"] != summary["source_hash"]:
        raise LabError("runner_digest_mismatch")
    summary["bundle_hash"] = package_digest(files)
    images = report.pop("shots")
    boxes = report.pop("textBoxes",{})
    summary.update(report)
    issues = summary["issues"]
    if sprite and ("assets/player.png" not in report["resources"] or not report.get("spriteDrawn")):
        issues.append("Must call c.drawImage(sprite,x,y,w,h) in ready and gameplay with a visible uploaded sprite")
    labels = [a[1] for a in desktop + touch if a[0] == "check"] + ["live"]
    if set(images) != set(labels) or report["ready"] != 3:
        issues.append("missing browser evidence")
    if not {"index.html","runtime.js","game.js","phaser.min.js"}.issubset(report["resources"]):
        issues.append("incomplete resource load")
    stats, layout = {}, {}
    for label in labels:
        if label not in images:
            continue
        data = base64.b64decode(images[label], validate=True)
        with Image.open(io.BytesIO(data)) as im:
            if im.format != "PNG" or im.size != ((640,360) if label.startswith("touch") else (960,540)):
                raise LabError("unexpected_image")
            colors = im.getcolors(1_000_000)
            total = im.width*im.height
            layout[label] = inspect_frame(im, boxes.get(label, []))
            stats[label] = {"colors":len(colors), "dominant_pct":round(max(n for n,_ in colors)*100/total,1),
                            "sha256":sha(data)}
        if len(colors) < 10 or stats[label]["dominant_pct"] > 98:
            issues.append(label+" almost blank frame")
        (path / (label+".png")).write_bytes(data)
    if images.get("start")==images.get("win") or (case=="custom" and images.get("win")==images.get("loss")):
        issues.append("no change in rendered pixels")
    if case == "harbor" and report["ready"]==3:
        pos = {o["label"]: o.get("boatX") for o in report["observations"]}
        keys = ["start","coasting","win","short","long"]
        if not all(type(pos.get(k)) in (int,float) for k in keys) or not (
            pos["start"] < pos["coasting"] < pos["win"] and pos["short"] < pos["win"] < pos["long"]):
            issues.append("boatX must show momentum and three distinct stopping positions")
    summary["frames"] = stats
    summary["visual"] = review(layout)
    if "forbidden network" in issues:
        summary.update(verdict="blocked", category="policy")
    elif report.get("driverErrors"):
        summary.update(verdict="runner_failure", category="environment")
        issues[:0] = report["driverErrors"]
    elif issues:
        summary.update(verdict="fixable", category="candidate")
    else:
        summary.update(verdict="pass", category="ok")
    return summary
