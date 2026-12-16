"""Small Responses client. The browser and subprocesses never receive a model key."""
import http.client
import json
import os
import socket
import select
import time
from pathlib import Path
from dataclasses import dataclass

from context_window import Budget, BudgetExceeded, wire
from agent_tools import MAX_ROUNDS, ToolBox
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


def response_error(value, status=None):
    """Map provider failures without exposing prompts, response bodies or endpoint details."""
    if isinstance(value, dict):
        details = value.get("response") or value
        if isinstance(details, dict):
            # A large partial "output" can precede the error in a streaming event.
            value = {k: details.get(k) for k in ("status", "type", "code", "incomplete_details", "error", "message")}
    text = wire(value).lower()[:8192]
    if status == 413 or any(needle in text for needle in (
            "context_length_exceeded", "maximum context length", "context window exceeded",
            "context window of", "input_too_long", "too many input tokens", "context too long",
            "input exceeds the context window", "上下文长度超", "超过最大上下文")):
        return "model_context_limit"
    if "max_output_tokens" in text and "incomplete" in text:
        return "model_output_limit"
    if status in (400, 422) and any(k in text for k in ("tools", "tool_choice", "parallel_tool_calls",
                                                        "function_call", "reasoning.encrypted_content")):
        return "model_tools_unsupported"
    return f"model_http_{status}" if status else "model_incomplete"


@dataclass
class Turn:
    text: str
    tokens: dict
    model: str | None
    items: list


def decode_turn(raw, content_type):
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
                raise LabError(response_error(item))
            if kind == "response.completed":
                terminal = item["response"]
    else:
        terminal = json.loads(raw)
    if not terminal:
        raise LabError("model_not_completed")
    if terminal.get("status") != "completed":
        raise LabError(response_error(terminal))
    output = terminal.get("output") or []
    answer = "".join(p["text"] for out in output if out.get("type") == "message"
                     for p in out.get("content", []) if p.get("type") == "output_text") or "".join(deltas)
    if not answer.strip() and not any(item.get("type") == "function_call" for item in output):
        raise LabError("model_empty_output")
    usage = terminal.get("usage") or {}
    tokens = {k: usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")
              if type(usage.get(k)) is int}
    return Turn(answer.strip(), tokens, terminal.get("model"), output)


def decode(raw, content_type):
    """Plain text caller. Tool turns belong only in a scoped conversation."""
    turn = decode_turn(raw, content_type)
    if any(item.get("type") == "function_call" for item in turn.items):
        raise LabError("model_unexpected_tool")
    return turn.text, turn.tokens, turn.model


def configured_window():
    value = os.getenv("PLAYGROUND_CONTEXT_TOKENS", "32768")
    try:
        window = int(value)
    except ValueError:
        raise LabError("model_config_invalid") from None
    if not 16384 <= window <= 1048576:
        raise LabError("model_config_invalid")
    return window


class Responses:
    def __init__(self, allow_http_for):
        self.url, self.model, self._key = credentials(allow_http_for)
        self.usage = []
        self.on_retry = None
        self.reserve = None
        self.on_finish = None
        self.on_trace = None
        self.scope = {}
        self.window = configured_window()
        self.tools_enabled = os.getenv("PLAYGROUND_AGENT_TOOLS", "auto").strip().lower() not in ("0","false","off")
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

    def _trace(self, kind, **details):
        if self.on_trace:
            self.on_trace(kind, details)

    def ask(self, role, instructions, data):
        # A conversation belongs to exactly one step, one source and one run.
        tools = ToolBox(role, data, self.scope)
        budget = Budget(self.window, role)
        can_use_tools = self.tools_enabled and bool(tools.names)
        trail, memo, seen_ids = [], [], set()
        smaller = None
        compacted = False
        while True:
            if self._stopped:
                raise LabError("lease_lost")
            if len(self.usage) >= MAX_MODEL_CALLS:
                raise LabError("model_request_budget")
            allow = can_use_tools and len(memo) < MAX_ROUNDS and len(self.usage) + 1 < MAX_MODEL_CALLS
            declarations = tools.declarations() if allow else []
            view = data if not compacted else {**data, "retrieved_evidence": memo}
            try:
                body, stats = budget.fit(self.model, role, instructions, view, tools.index,
                                         declarations, trail, retry_limit=smaller)
            except BudgetExceeded:
                if trail:
                    # A fresh turn carries the bounded tool results, not unmatched protocol items.
                    trail, compacted, can_use_tools = [], True, False
                    continue
                if declarations:
                    can_use_tools = False
                    continue
                self._trace("overflow", node=role, limit=smaller or budget.limit)
                raise LabError("model_context_limit") from None

            if compacted:
                stats["folded"] = True
            self._trace("context", **stats)
            try:
                reply = self._send(role, body)
            except LabError as exc:
                if str(exc) == "model_tools_unsupported" and (declarations or trail):
                    self.tools_enabled = can_use_tools = False
                    trail, compacted = [], bool(memo)
                    self._trace("tool_fallback", node=role)
                    continue
                if str(exc) == "model_context_limit" and smaller is None and len(self.usage) < MAX_MODEL_CALLS:
                    # Retry at most once after a remote refusal, with a strictly smaller body.
                    smaller = max(1, len(body) * 2 // 3)
                    trail, compacted, can_use_tools = [], bool(memo), False
                    self._trace("overflow", node=role, limit=smaller)
                    continue
                raise

            if isinstance(reply, str):  # text-only model adapters
                return reply
            calls = [item for item in reply.items if item.get("type") == "function_call"]
            if not calls:
                return reply.text
            if not declarations or len(calls) != 1:
                raise LabError("model_unexpected_tool")
            call = calls[0]
            name, ident = call.get("name"), call.get("call_id")
            if (not isinstance(name, str) or not isinstance(ident, str) or not 1 <= len(ident) <= 160
                    or ident in seen_ids or not isinstance(call.get("arguments"), str)):
                raise LabError("model_tool_protocol")
            seen_ids.add(ident)
            if self._stopped:
                raise LabError("lease_lost")
            result = tools.run(name, call["arguments"])
            safe_name = name if name in tools.names else "unknown"
            ok = not result.startswith('{"error":')
            self._trace("tool", node=role, name=safe_name, ok=ok, size=len(result.encode()))
            memo.append({"name": safe_name, "result": json.loads(result)})
            # Carry the provider's matching reasoning items only in memory for this turn.
            trail.extend(item for item in reply.items if item.get("type") in ("reasoning", "function_call"))
            trail.append({"type": "function_call_output", "call_id": ident, "output": result})
            if not ok:
                can_use_tools = False

    def _send(self, role, body):
        try:
            return self._request(role, body)
        except LabError as exc:
            if str(exc) not in ("model_http_502","model_http_503","model_http_504") or len(self.usage)>=MAX_MODEL_CALLS:
                raise
            if self.on_retry:
                self.on_retry()
            time.sleep(2)
            return self._request(role, body)

    def _request(self, role, payload):
        if len(self.usage) >= MAX_MODEL_CALLS:
            raise LabError("model_request_budget")
        start = time.monotonic()
        if self._stopped:
            raise LabError("lease_lost")
        conn_type = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        conn = conn_type(self.url.hostname, self.url.port, timeout=120)
        if self.reserve:
            self.reserve()
        record = {"node": role}
        self.usage.append(record)
        try:
            conn.connect()
            self._socket = conn.sock
            if self._stopped:
                raise LabError("lease_lost")
            conn.request("POST", self.url.path.rstrip("/") + "/responses", payload,
                         {"Content-Type": "application/json", "Accept": "text/event-stream, application/json",
                          "Authorization": "Bearer " + self._key})
            if self._stopped:
                raise LabError("lease_lost")
            if os.name == "nt":
                # Winsock may keep http.client's makefile reader blocked after shutdown().
                # Wait for the first byte in short intervals so a lost lease wakes it promptly.
                while not self._stopped and not select.select([conn.sock], [], [], 0.15)[0]:
                    if time.monotonic() - start > 120:
                        raise TimeoutError
                if self._stopped:
                    raise LabError("lease_lost")
            reply = conn.getresponse()
            record["http"] = reply.status
            if reply.status != 200:
                if reply.status in (400, 413, 422):
                    raise LabError(response_error(reply.read(8192).decode("utf8", "ignore"), reply.status))
                raise LabError(f"model_http_{reply.status}")
            body = bytearray()
            while block := reply.read1(65536):
                body.extend(block)
                if len(body) > MAX_BODY or time.monotonic() - start > 180:
                    raise LabError("model_response_limit")
            turn = decode_turn(body, reply.getheader("Content-Type", "").lower())
            record.update(turn.tokens)
            record["model_matches"] = turn.model == self.model if turn.model else None
            if self._key in turn.text or self._key in wire(turn.items):
                raise LabError("credential_in_output")
            record["ok"] = True
            return turn
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
            raise LabError("model_transport_or_format") from None
        finally:
            self._socket = None
            conn.close()
            record["ms"] = round((time.monotonic() - start) * 1000)
            if self.on_finish:
                self.on_finish(record)
