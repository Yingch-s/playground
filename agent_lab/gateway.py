"""Small Responses client. The browser and subprocesses never receive a model key."""
import http.client
import json
import os
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "artifacts" / "agent-lab"
MODEL_CONFIG = ROOT.parent / ".env.model.local"
MAX_BODY = 4_000_000
MAX_MODEL_CALLS = 6


class LabError(Exception):
    """Only controlled, non-sensitive error codes may be exposed to a job."""


def credentials(allow_http_for):
    names = ("PLAYGROUND_MODEL_BASE_URL", "PLAYGROUND_MODEL", "PLAYGROUND_MODEL_API_KEY")
    values = {k: os.environ.get(k, "").strip() for k in names}
    if not any(values.values()) and MODEL_CONFIG.is_file():
        for line in MODEL_CONFIG.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() in values:
                values[k.strip()] = v.strip().strip("\"'")
    base, model, key = [values[n] for n in names]
    try:
        url = urlsplit(base)
        _ = url.port
    except ValueError:
        raise LabError("model_config_invalid") from None
    if (not model or not key or not url.hostname or url.username is not None
            or url.query or url.fragment or url.scheme not in ("http", "https")):
        raise LabError("model_config_invalid")
    strict = os.environ.get("PLAYGROUND_REQUIRE_HTTPS", "0").strip().lower() not in ("0","off","false")
    if url.scheme == "http" and (strict or allow_http_for != base):
        raise LabError("plaintext_requires_explicit_endpoint")
    return url, model, key


def transport():
    """Only a mode can be exported to the site. No network or inference request is made."""
    try:
        url, _, _ = credentials(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
    except LabError as exc:
        return "blocked" if str(exc) == "plaintext_requires_explicit_endpoint" else "unconfigured"
    return "https" if url.scheme == "https" else "demo_http"


def decode(raw, content_type):
    terminal, deltas = None, []
    if "text/event-stream" in content_type:
        for event in raw.decode().replace("\r\n", "\n").split("\n\n"):
            data = "\n".join(s[5:].lstrip() for s in event.splitlines() if s.startswith("data:"))
            if not data or data == "[DONE]":
                continue
            item = json.loads(data)
            kind = item.get("type")
            if kind == "response.output_text.delta":
                deltas.append(item["delta"])
            if kind in ("response.failed", "response.incomplete", "error"):
                raise LabError("model_incomplete")
            if kind == "response.completed":
                terminal = item["response"]
    else:
        terminal = json.loads(raw)
    if not terminal or terminal.get("status") != "completed":
        raise LabError("model_not_completed")
    answer = "".join(p["text"] for out in terminal.get("output", []) if out.get("type") == "message"
                     for p in out.get("content", []) if p.get("type") == "output_text") or "".join(deltas)
    if not answer.strip():
        raise LabError("model_empty_output")
    usage = terminal.get("usage") or {}
    return answer.strip(), {k: usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")
                            if type(usage.get(k)) is int}, terminal.get("model")


class Responses:
    def __init__(self, allow_http_for):
        self.url, self.model, self._key = credentials(allow_http_for)
        self.usage = []
        self.on_retry = None
        self.reserve = None
        self.on_finish = None
        self._socket = None
        self._stopped = False

    def interrupt(self):
        """Wake up a blocked read after losing the job. Upstream billing may still apply."""
        self._stopped = True
        active = self._socket
        if active is not None:
            try:
                active.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # another thread closed the socket

    def ask(self, role, instructions, data):
        try:
            return self._request(role,instructions,data)
        except LabError as exc:
            if str(exc) not in ("model_http_502","model_http_503","model_http_504") or len(self.usage)>=MAX_MODEL_CALLS:
                raise
            if self.on_retry:
                self.on_retry()
            time.sleep(2)
            return self._request(role,instructions,data)

    def _request(self, role, instructions, data):
        if len(self.usage) >= MAX_MODEL_CALLS:
            raise LabError("model_request_budget")
        start = time.monotonic()
        if self._stopped:
            raise LabError("lease_lost")
        payload = json.dumps({"model": self.model, "store": False, "stream": True,
                              "instructions": instructions,
                              "input": [{"role": "user", "content": [{"type": "input_text",
                                  "text": json.dumps(data, ensure_ascii=False)}]}]}, ensure_ascii=False).encode()
        conn_type = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        conn = conn_type(self.url.hostname, self.url.port, timeout=120)
        if self.reserve:
            self.reserve()
        record = {"node": role}
        self.usage.append(record)
        try:
            conn.request("POST", self.url.path.rstrip("/") + "/responses", payload,
                         {"Content-Type": "application/json", "Accept": "text/event-stream, application/json",
                          "Authorization": "Bearer " + self._key})
            self._socket = conn.sock
            if self._stopped:
                raise LabError("lease_lost")
            reply = conn.getresponse()
            record["http"] = reply.status
            if reply.status != 200:
                raise LabError(f"model_http_{reply.status}")
            body = bytearray()
            while block := reply.read1(65536):
                body.extend(block)
                if len(body) > MAX_BODY or time.monotonic() - start > 180:
                    raise LabError("model_response_limit")
            text, tokens, name = decode(body, reply.getheader("Content-Type", "").lower())
            record.update(tokens)
            record["model_matches"] = name == self.model if name else None
            if self._key in text:
                raise LabError("credential_in_output")
            record["ok"] = True
            return text
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
            raise LabError("model_transport_or_format") from None
        finally:
            self._socket = None
            conn.close()
            record["ms"] = round((time.monotonic() - start) * 1000)
            if self.on_finish:
                self.on_finish(record)
