"""Metering proxy for OpenRouter models (ledger, provider pin, runaway guard).

Claude Code talks the Anthropic Messages API to this proxy; the proxy forwards
to OpenRouter with the real key, pins one provider, and writes one ledger row
per request. Streams are passed through chunk by chunk and read on the way
(message_start / content_block_start / message_delta) for ids, tool_use ids
and usage. Only usage and ids are stored, never bodies.

Costs: during the run the guard prices usage with the endpoint's list prices
(alert / stop). After the run ``finalize()`` asks OpenRouter's generation
endpoint for the billed cost and the provider that actually served each
request; those are the ledger's numbers (cost_basis "provider_billed").

The jail holds a per-run placeholder key; a request without it is refused, so
nothing else on the node can spend through the proxy.
"""

from __future__ import annotations

import http.client
import json
import os
import secrets
import ssl
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from agent.capture.store import now

UPSTREAM = "https://openrouter.ai/api"
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
        "trailers", "transfer-encoding", "upgrade", "host", "content-length",
        "accept-encoding", "x-api-key", "authorization"}


class _Usage:
    """Reads an Anthropic-format SSE stream (or a JSON body) for the ledger."""

    def __init__(self):
        self.message_id = None
        self.model = None
        self.usage: dict = {}
        self.tool_use_ids: list[str] = []
        self.stop_reason = None
        self._buf = b""

    def feed_sse(self, chunk: bytes) -> None:
        self._buf += chunk
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            if line.startswith(b"data:"):
                try:
                    self._event(json.loads(line[5:].strip() or b"null"))
                except ValueError:
                    continue

    def feed_json(self, body: bytes) -> None:
        try:
            msg = json.loads(body)
        except ValueError:
            return
        if isinstance(msg, dict):
            self._event({"type": "message_start", "message": msg})
            for block in msg.get("content") or ():
                self._event({"type": "content_block_start", "content_block": block})

    def _event(self, event) -> None:
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "message_start":
            msg = event.get("message") or {}
            self.message_id = msg.get("id") or self.message_id
            self.model = msg.get("model") or self.model
            self.usage.update({k: v for k, v in (msg.get("usage") or {}).items() if v is not None})
            self.stop_reason = msg.get("stop_reason") or self.stop_reason
        elif kind == "content_block_start":
            block = event.get("content_block") or {}
            if block.get("type") == "tool_use":
                self.tool_use_ids.append(block.get("id"))
        elif kind == "message_delta":
            # message_delta carries cumulative usage (output, sometimes input)
            self.usage.update({k: v for k, v in (event.get("usage") or {}).items() if v is not None})
            self.stop_reason = (event.get("delta") or {}).get("stop_reason") or self.stop_reason


class MeteringProxy:
    def __init__(self, ledger_dir: Path, real_key: str, model: str, provider: str | None,
                 prices: dict | None, alert_usd: float, stop_usd: float,
                 on_stop: Callable[[str], None] | None = None, upstream: str = UPSTREAM):
        self.dir = Path(ledger_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.raw_log = self.dir / "proxy_requests.jsonl"
        self.real_key = real_key
        self.model = model
        self.provider = provider
        self.prices = prices or {}
        self.alert_usd, self.stop_usd = alert_usd, stop_usd
        self.on_stop = on_stop
        self.upstream = urlsplit(upstream)
        self.token = "sk-agenticdi-run-" + secrets.token_hex(16)
        self.estimated_usd = 0.0
        self.alerted = False
        self.stopped: str | None = None
        self.n_requests = 0
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self.port: int | None = None

    # ---- lifecycle --------------------------------------------------------
    def start(self, host: str = "127.0.0.1") -> str:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):   # keep stderr quiet
                pass

            def do_POST(self):
                proxy._handle(self, "POST")

            def do_GET(self):
                proxy._handle(self, "GET")

        self._server = ThreadingHTTPServer((host, 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, name="metering-proxy",
                         daemon=True).start()
        return self.base_url

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    # ---- one request ------------------------------------------------------
    def _price(self, usage: dict) -> float:
        p = self.prices
        return ((usage.get("input_tokens") or 0) * p.get("prompt", 0)
                + (usage.get("output_tokens") or 0) * p.get("completion", 0)
                + (usage.get("cache_read_input_tokens") or 0) * p.get("input_cache_read", 0)
                + (usage.get("cache_creation_input_tokens") or 0)
                * p.get("input_cache_write", p.get("prompt", 0)))

    def _refuse(self, h, status: int, message: str) -> None:
        body = json.dumps({"type": "error", "error": {"type": "proxy_error",
                                                      "message": message}}).encode()
        h.send_response(status)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    def _handle(self, h: BaseHTTPRequestHandler, method: str) -> None:
        sent = h.headers.get("x-api-key") or (h.headers.get("authorization") or "").removeprefix("Bearer ").strip()
        if sent != self.token:
            return self._refuse(h, 403, "unknown key")
        length = int(h.headers.get("content-length") or 0)
        body = h.rfile.read(length) if length else b""
        # CC calls /v1/messages?beta=true: compare the path without its query
        is_messages = method == "POST" and urlsplit(h.path).path.rstrip("/").endswith("/v1/messages")
        requested = None
        if is_messages:
            if self.stopped:
                return self._refuse(h, 429, f"run stopped by the runaway guard: {self.stopped}")
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                requested = payload.get("model")
                if self.provider:
                    # one provider per run: CC cannot send provider routing itself
                    payload["provider"] = {"order": [self.provider], "allow_fallbacks": False}
                body = json.dumps(payload).encode()
        headers = {k: v for k, v in h.headers.items() if k.lower() not in _HOP}
        headers["x-api-key"] = self.real_key
        headers["authorization"] = f"Bearer {self.real_key}"
        headers["accept-encoding"] = "identity"
        headers["content-length"] = str(len(body))
        t_start, started = now(), time.monotonic()
        conn_cls = (http.client.HTTPSConnection if self.upstream.scheme == "https"
                    else http.client.HTTPConnection)
        kwargs = {"context": ssl.create_default_context()} if self.upstream.scheme == "https" else {}
        conn = conn_cls(self.upstream.hostname, self.upstream.port, timeout=900, **kwargs)
        usage = _Usage()

        def record(status, error, generation_id, error_body=None):
            # before the response completes: CC never continues past a
            # request the ledger does not hold yet
            if is_messages:
                self._record(requested, usage, status, error, generation_id, t_start,
                             round((time.monotonic() - started) * 1000), error_body)

        try:
            conn.request(method, self.upstream.path.rstrip("/") + h.path, body=body, headers=headers)
            resp = conn.getresponse()
            streaming = "text/event-stream" in (resp.getheader("content-type") or "")
            generation_id = resp.getheader("x-generation-id")
            h.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in _HOP:
                    h.send_header(k, v)
            if streaming:
                h.send_header("transfer-encoding", "chunked")
                h.end_headers()
                head = b""
                while chunk := resp.read1(65536):
                    usage.feed_sse(chunk)
                    if resp.status >= 400 and len(head) < 2048:
                        head += chunk
                    h.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    h.wfile.flush()
                record(resp.status, None, generation_id, head[:2048] or None)
                h.wfile.write(b"0\r\n\r\n")
            else:
                data = resp.read()
                usage.feed_json(data)
                record(resp.status, None, generation_id,
                       data[:2048] if resp.status >= 400 else None)
                h.send_header("content-length", str(len(data)))
                h.end_headers()
                h.wfile.write(data)
        except OSError as exc:
            error = f"{type(exc).__name__}: {exc}"
            record(None, error, None)
            try:
                self._refuse(h, 502, f"upstream: {error}")
            except OSError:
                pass
        finally:
            conn.close()

    def _record(self, requested, usage: _Usage, status, error, generation_id,
                t_start, latency_ms, error_body: bytes | None = None) -> None:
        cost = self._price(usage.usage)
        with self._lock:
            self.n_requests += 1
            self.estimated_usd += cost
            row = {"n": self.n_requests, "t_start": t_start, "t_end": now(),
                   "latency_ms": latency_ms, "status": status, "error": error,
                   # the provider's own words on a failed request (no bodies otherwise)
                   "error_body": error_body.decode(errors="replace") if error_body else None,
                   "generation_id": generation_id, "message_id": usage.message_id,
                   "model_requested": requested, "model": usage.model,
                   "usage": usage.usage, "tool_use_ids": usage.tool_use_ids,
                   "stop_reason": usage.stop_reason, "estimated_usd": round(cost, 8),
                   "estimated_total_usd": round(self.estimated_usd, 6)}
            with open(self.raw_log, "a") as f:
                f.write(json.dumps(row) + "\n")
                f.flush()
                os.fsync(f.fileno())
            if not self.alerted and self.estimated_usd >= self.alert_usd:
                self.alerted = True
                self._guard_event("alert")
            if not self.stopped and self.estimated_usd >= self.stop_usd:
                self.stopped = f"estimated ${self.estimated_usd:.2f} >= stop ${self.stop_usd:.2f}"
                self._guard_event("stop")
                if self.on_stop:
                    self.on_stop(self.stopped)

    def _guard_event(self, kind: str) -> None:
        with open(self.dir / "guard.jsonl", "a") as f:
            f.write(json.dumps({"t": now(), "event": kind,
                                "estimated_usd": round(self.estimated_usd, 4),
                                "alert_usd": self.alert_usd, "stop_usd": self.stop_usd}) + "\n")

    # ---- after the run ----------------------------------------------------
    def finalize(self, lookup: Callable[[str], dict | None] | None = None) -> list[dict]:
        """Ledger rows (requests.jsonl format) with billed cost and served
        provider from OpenRouter's generation endpoint where available."""
        lookup = lookup or (lambda gid: fetch_generation(gid, self.real_key))
        rows = []
        if not self.raw_log.is_file():
            return rows
        for line in self.raw_log.read_text().splitlines():
            r = json.loads(line)
            u = r["usage"]
            gid = r["generation_id"] or r["message_id"]
            gen = lookup(gid) if gid and r["status"] == 200 else None
            rows.append({
                "request_id": gid or f"proxy-{r['n']}", "via": "proxy", "channel": "harness",
                "t_start": r["t_start"], "t_end": r["t_end"], "latency_ms": r["latency_ms"],
                "model_requested": r["model_requested"], "model": (gen or {}).get("model") or r["model"],
                "provider": (gen or {}).get("provider_name"),
                "provider_pinned": self.provider,
                "tokens_in": u.get("input_tokens"), "cache_read": u.get("cache_read_input_tokens"),
                "cache_write": u.get("cache_creation_input_tokens"),
                "tokens_out": u.get("output_tokens"),
                "thinking_tokens": (gen or {}).get("native_tokens_reasoning"),
                "cost_usd": (gen or {}).get("total_cost", r["estimated_usd"] if gen is None else None),
                "cost_basis": "provider_billed" if gen else "list_price_estimate",
                "tool_use_ids": r["tool_use_ids"], "during_tool_use_id": None, "agent_id": None,
                "status": r["status"], "error": r["error"] or r.get("error_body"),
                "retry_of": None,
                "source": {"file": self.raw_log.name, "n": r["n"]},
            })
        return rows


def fetch_generation(generation_id: str, key: str, retries: int = 5) -> dict | None:
    """OpenRouter's record of one generation (billed cost, served provider)."""
    for attempt in range(retries):
        req = urllib.request.Request(
            f"https://openrouter.ai/api/v1/generation?id={generation_id}",
            headers={"Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return (json.load(resp) or {}).get("data")
        except Exception:  # noqa: BLE001 - stats can lag a few seconds; accounting only
            time.sleep(1 + attempt)
    return None


def endpoint_prices(model: str, provider: str | None) -> dict | None:
    """List prices of the pinned endpoint, for the live guard estimate."""
    try:
        with urllib.request.urlopen(f"https://openrouter.ai/api/v1/models/{model}/endpoints",
                                    timeout=30) as resp:
            endpoints = json.load(resp)["data"]["endpoints"]
    except Exception:  # noqa: BLE001
        return None
    # the exact tag first: "openai" is the standard tier, "openai/flex" is not
    ranked = sorted(endpoints, key=lambda e: (e.get("tag") != provider, e.get("tag") or ""))
    for e in ranked:
        if provider is None or e.get("tag") == provider \
                or (e.get("tag") or "").split("/")[0] == provider:
            return {k: float(v) for k, v in (e.get("pricing") or {}).items()
                    if k in ("prompt", "completion", "input_cache_read", "input_cache_write")
                    and v not in (None, "")}
    return None
