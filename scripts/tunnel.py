"""Start, inspect or stop the isolated Playground demo using two Quick Tunnels."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".secrets"
CONFIG = PRIVATE / "demo.env"
INVITE = PRIVATE / "demo-invite.txt"
LINKS = {"site-link": "PLAYGROUND_WEB_ORIGIN", "game-link": "PLAYGROUND_GAME_ORIGIN"}
PROJECT = "playground-demo"
URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "compose.yaml", "-f", "compose.tunnel.yaml"]


def execute(args, *, env=None, capture=False):
    result = subprocess.run(args, cwd=ROOT, env=env, check=True, text=True, encoding="utf-8",
                            errors="replace", stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.STDOUT if capture else None)
    return result.stdout


def private_write(path, data):
    with open(path, "x", encoding="ascii", newline="\n", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write(data)


def settings():
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if not CONFIG.exists():
        volumes = execute(["docker", "volume", "ls", "--filter",
                           "label=com.docker.compose.project=" + PROJECT, "-q"], capture=True)
        if volumes.strip():
            raise SystemExit("Demo volumes already exist. Restore .secrets/demo.env before starting.")
        private_write(CONFIG, "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) +
                      "\nMINIO_ROOT_USER=demo" + secrets.token_hex(8) +
                      "\nMINIO_ROOT_PASSWORD=" + secrets.token_urlsafe(32) + "\n")
    if not INVITE.exists():
        private_write(INVITE, secrets.token_urlsafe(18) + "\n")
    values = dict(line.split("=", 1) for line in CONFIG.read_text("ascii").splitlines())
    if set(values) != {"POSTGRES_PASSWORD", "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD"}:
        raise SystemExit("Unexpected demo storage configuration")
    values["PLAYGROUND_INVITE"] = INVITE.read_text("ascii").strip()
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]{20,80}", value) for value in values.values()):
        raise SystemExit("Invalid demo configuration")
    return {**os.environ, **values}


def origins(timeout):
    deadline = time.monotonic() + timeout
    while True:
        result = {}
        for service, key in LINKS.items():
            container = f"{PROJECT}-{service}-1"
            state = json.loads(execute(["docker", "inspect", "--format", "{{json .State}}", container],
                                       capture=True))
            if not state["Running"]:
                raise SystemExit(f"{service} has stopped. Run start to reconnect.")
            logs = execute(["docker", "logs", "--since", state["StartedAt"], container], capture=True)
            urls = URL.findall(logs)
            if urls and "Registered tunnel connection" in logs:
                result[key] = urls[-1]
        if len(set(result.values())) == 2:
            return result
        if time.monotonic() >= deadline:
            raise SystemExit("Waiting for Cloudflare timed out. Check the two connector logs and retry start.")
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "status", "stop"))
    parser.add_argument("--build", action="store_true", help="rebuild after code changes")
    args = parser.parse_args()
    if args.action == "stop":
        execute(COMPOSE + ["down"])
        print("Demo stopped. Volumes and local secrets retained.")
        return
    if args.action == "start":
        env = settings()
        if args.build:
            execute(COMPOSE + ["build"], env=env)
        execute(COMPOSE + ["up", "-d", "--no-deps", *LINKS], env=env)
        public = origins(90)
        env.update(public)
        execute(COMPOSE + ["up", "-d", "--wait", "--wait-timeout", "180"], env=env)
    else:
        public = origins(0)
    for service in ("web", "api", "content", "worker", "runner", *LINKS):
        ident = execute(COMPOSE + ["ps", "-q", service], capture=True).strip()
        if not ident:
            raise SystemExit(f"{service} is unavailable. Run start to restore the demo.")
    current = execute(COMPOSE + ["exec", "-T", "api", "python", "-c",
                       "from services import ORIGINS, CONTENT_ORIGIN; print(*ORIGINS, CONTENT_ORIGIN)"],
                      capture=True).split()
    if current != list(public.values()):
        raise SystemExit("Tunnel URLs changed. Run start to update both origins.")
    print("Playground", public["PLAYGROUND_WEB_ORIGIN"])
    print("Game assets", public["PLAYGROUND_GAME_ORIGIN"])
    print("Local registration invite", INVITE)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Docker command failed ({exc.returncode}). Check Docker and demo status.") from None
