"""Local OpenRouter forwarding proxy for teacher clients we cannot modify.

ADL's OpenAI client sends requests without a provider pin, and default
routing can bill well above list price. ADL's CLI already accepts
--api-base-url, which the broker controls — so we interpose localhost and
inject the provider block.

Design constraints:
  * Key hygiene: the proxy NEVER sees a key of its own — it forwards the
    client's Authorization header verbatim and stores nothing.
  * Localhost only, ephemeral port, one proxy per broker lifetime.
  * Only POST .../chat/completions bodies are touched (provider block added
    when absent); every other body passes through byte-for-byte. The
    request TARGET is normalized once (_split_target) and the normalized
    form is what both the policy and the forwarder use — fragment and
    ";params" dropped, query kept.
  * The teacher LLM cache slots into _forward(), keyed on the request body.

TWO ROLES, ONE CLASS. The harness-side teacher instance (the labeling
broker) keeps FULL access — chat is its whole purpose. The AGENT-FACING
instance the runner starts is a different thing: it hands the sandboxed
agent an OPENAI_BASE_URL so it can embed records without ever holding a
key. That instance is restricted to EMBEDDINGS, and a chat request from the
agent is refused with a message it can act on. ``allow`` is the policy;
default = everything, so the teacher path is untouched.

It also PRICES what it forwards: OpenAI usage blocks give the token counts,
EMBEDDING_USD_PER_M / CHAT_USD_PER_M the rates, and the runner copies the
totals into metadata's embeddings_proxy block. An instance that holds the
harness key prices EVERY kind it forwards, because nothing else ledgers
that traffic; an instance forwarding the caller's key prices only
embeddings, because the broker already ledgers its chat. A model no table
names is counted and reported unpriced, never valued at zero by
implication. Cache hits never cost, so they are counted separately and
never priced.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Bust the cross-run cache deliberately when semantics change (teacher
# prompt templates ride in the request body, so template edits self-bust;
# this salt is for everything else).
CACHE_VERSION = "v1"

# Same value as config.OPENROUTER_DEEPSEEK_PROVIDER_PIN, kept here rather
# than imported: this module stays stdlib-only so the proxy adds no failure
# surface to broker startup.
PROVIDER_PIN = {"order": ["DeepInfra", "Novita"], "allow_fallbacks": False}

# OpenAI embedding list prices, USD per 1M tokens.
EMBEDDING_USD_PER_M = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
    "text-embedding-ada-002": 0.10,
}

# OpenAI chat list prices — (input, output) USD per 1M tokens.
# WHO PAYS decides whether a kind is priced here:
#   * this instance holds the key (override_auth) -> every kind it forwards
#     is our bill, so every kind is priced. Nothing else ledgers it.
#   * it forwards the CALLER's key (the harness-side teacher instances) ->
#     the broker already prices that call from ADL's own token counts, so
#     chat is counted here and deliberately not priced; pricing it twice
#     would double-count one provider bill.
# A model this table does not name is counted, reported in
# stats["unpriced_models"], and never valued at zero by implication.
CHAT_USD_PER_M = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
}

# The endpoint kinds a policy can name. "other" is everything else the
# upstream serves (/models, /moderations, a future /responses): a
# restricted policy must refuse it too, or "pass unknown paths through"
# becomes the hole the policy exists to close.
ENDPOINT_KINDS = ("chat", "embeddings", "other")
ALL_ENDPOINTS = frozenset(ENDPOINT_KINDS)

# The canonical spellings of the two named endpoints. A RESTRICTED
# instance matches them EXACTLY: under a suffix test "/responses/embeddings"
# is the embeddings API, and the point of a policy is that only the endpoint
# it names is reachable. The unrestricted teacher instances keep the
# permissive suffix match they always had — they allow every kind anyway,
# so there the classification only decides who gets the provider pin.
ENDPOINT_PATHS = {
    "chat": ("/chat/completions", "/v1/chat/completions"),
    "embeddings": ("/embeddings", "/v1/embeddings"),
}

# 403 + an OpenAI-shaped error body: the openai-python client raises
# PermissionDeniedError and surfaces `error.message` verbatim, so whatever
# the agent runs (its own client, curl, a PyDI stage) shows it this text.
REFUSED_STATUS = 403
REFUSED_CODE = "endpoint_not_permitted"

# Written for a SANDBOXED reader with no other route out: say it is
# permanent, say what the endpoint does serve, and say where labels come
# from — otherwise the agent burns its budget retrying or hunting for
# another base URL (there is none).


# "other" is deliberately absent: it is the bucket for everything the
# upstream serves that we do not name, so it has no noun to offer a client.
_ENDPOINT_NOUNS = {"chat": "the chat completions API",
                   "embeddings": "the embeddings API"}


def _serves(allow) -> str:
    """What the policy DOES serve, in the refusal's own words.

    Derived from the policy rather than hardcoded, so a refusal never
    names the API it just denied.
    """
    named = [_ENDPOINT_NOUNS[k] for k in sorted(allow) if k in _ENDPOINT_NOUNS]
    if not named:
        return "serving no API to the agent"
    if len(named) == 1:
        return f"restricted to {named[0]}"
    return "restricted to " + ", ".join(named[:-1]) + f" and {named[-1]}"


def refusal_message(kind: str, hint: str = "",
                    allow=("embeddings",)) -> str:
    what = {"chat": "Chat completions are",
            "embeddings": "Embeddings are"}.get(kind, f"{kind} endpoints are")
    text = (
        f"AgenticDI harness: {what} not available to the agent in this "
        f"episode. This OpenAI endpoint is a harness-side proxy "
        f"{_serves(allow)}; the key you hold is a placeholder and there "
        "is no other network route out of this sandbox, so retrying, "
        "switching model, or setting a different OPENAI_BASE_URL will not "
        "work. Do not spend actions on it — solve this step with the tools "
        "in your workspace instead."
    )
    return f"{text} {hint}".strip() if hint else text


# The hint the runner passes for settings that ship the labeling broker.
BROKER_HINT = (
    "For entity-matching labels, file a request with the labeling broker "
    "(work/adl/requests/) — the teacher LLM runs harness-side and returns "
    "labels to work/adl/responses/."
)

_STATS_LOCK = threading.Lock()

# per-kind ledger shape (mirrored into stats["by_kind"][kind])
_EMPTY_KIND = {"forwarded": 0, "cache_hits": 0, "refused": 0, "errors": 0,
               "prompt_tokens": 0, "total_tokens": 0, "usd": 0.0}


def _new_stats(allow=ALL_ENDPOINTS) -> dict:
    return {"forwarded": 0, "pinned": 0, "errors": 0, "cache_hits": 0,
            "client_gone": 0, "refused": 0,
            "prompt_tokens": 0, "total_tokens": 0, "spend_usd": 0.0,
            "unpriced_calls": 0,
            # Models this instance forwarded ON OUR OWN KEY without a price:
            # an anomaly a run should surface rather than
            # average away. Empty on the teacher instances, which forward
            # the caller's key and are ledgered by the broker.
            "unpriced_models": [],
            # the policy itself, so an archived block says what was allowed
            "allow": sorted(allow),
            "refused_paths": [],
            "by_kind": {}}


_HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate",
               "proxy-authorization", "te", "trailers",
               "transfer-encoding", "upgrade", "host", "content-length",
               "accept-encoding"}


class _Handler(BaseHTTPRequestHandler):
    upstream: str = "https://openrouter.ai/api/v1"
    cache_dir: Path | None = None
    # provider pinning only makes sense on OpenRouter upstreams —
    # api.openai.com rejects chat calls that carry a 'provider' block
    pin_enabled: bool = True
    # Endpoint policy. The default is everything (the harness-side teacher
    # instance); the agent-facing instance is constructed with
    # allow={"embeddings"}.
    allow: frozenset = ALL_ENDPOINTS
    # appended to the refusal text (e.g. "file a request with the broker")
    refusal_hint: str = ""
    # Set only on a KEY-HOLDING instance (see TeacherProxy.__init__). It is
    # also the accounting question "is this traffic our bill?" — declared
    # here rather than reached for with getattr so both readers see it.
    override_auth: str | None = None
    # class-level counters the broker can read for observability
    stats = _new_stats()

    def log_message(self, *args):  # silence default stderr chatter
        pass

    # ------------------------------------------------- endpoint policy
    @staticmethod
    def _split_target(path: str) -> tuple[str, str]:
        """A request target as (path, query), the way a SERVER must read
        it — the single normalization both halves of the policy use.

        The fragment goes first, and ";params" with it. urllib never
        writes a "#..." on the wire, so a classifier that kept the
        fragment while the forwarder sent the raw self.path would disagree
        with itself: "/chat/completions#/embeddings" would read as
        EMBEDDINGS and arrive upstream as /v1/chat/completions — chat on
        the real harness key, priced at $0 (http.client puts those
        characters on the wire verbatim where urllib/requests/httpx strip
        them client-side).
        Trailing slashes go too: /embeddings/ is not its own endpoint.
        """
        raw = path.split("#", 1)[0]
        clean, sep, query = raw.partition("?")
        clean = clean.split(";", 1)[0].rstrip("/") or "/"
        return clean, sep + query

    def _target(self) -> str:
        """What actually goes on the wire: the normalized path with its
        query preserved. NEVER self.path — see _split_target."""
        clean, query = self._split_target(self.path)
        return clean + query

    @classmethod
    def _endpoint_kind(cls, path: str) -> str:
        """Which policy bucket a request target falls in."""
        clean, _ = cls._split_target(path)
        restricted = cls.allow != ALL_ENDPOINTS
        for kind, spellings in ENDPOINT_PATHS.items():
            if clean in spellings:
                return kind
            if not restricted and clean.endswith(spellings[0]):
                return kind
        return "other"

    def _permitted(self, kind: str) -> bool:
        return kind in self.allow

    def _refuse(self, kind: str) -> None:
        """Refuse in the shape an OpenAI client surfaces to its caller, and
        leave one line in the harness log naming the offending path — the
        run's record of an agent that tried to buy chat on our key."""
        payload = json.dumps({"error": {
            "message": refusal_message(kind, self.refusal_hint, self.allow),
            "type": "invalid_request_error",
            "param": None,
            "code": REFUSED_CODE,
        }}).encode("utf-8")
        self._count("refused", kind)
        self._note_refusal()
        self._deliver(REFUSED_STATUS,
                      [("Content-Type", "application/json")], payload)

    def _note_refusal(self) -> None:
        """Record the path (first few, for the archive) and log ONCE per
        run — a client in a retry loop would otherwise write thousands of
        identical lines into the run log.

        The write is INSIDE the lock, with the decision that authorises it:
        `first` and the append share one critical section, so a second
        thread already sees a non-empty list and cannot log twice."""
        stats = type(self).stats
        with _STATS_LOCK:
            paths = stats.setdefault("refused_paths", [])
            first = not paths
            if self.path not in paths and len(paths) < 5:
                paths.append(self.path)
            if first:
                sys.stderr.write(
                    f"[agenticdi-proxy] refused {self.path} — policy allows "
                    f"{sorted(self.allow)} (further refusals counted, not "
                    f"logged)\n")
                sys.stderr.flush()

    # ------------------------------------------------------- accounting
    def _bump(self, field: str, n: int = 1, kind: str | None = None) -> None:
        """The ONE way a counter moves: under _STATS_LOCK.
        ThreadingHTTPServer serves concurrent ADL workers, and a bare
        ``stats[f] += 1`` is a read-modify-write that drops counts."""
        stats = type(self).stats
        with _STATS_LOCK:
            stats[field] = stats.get(field, 0) + n
            if kind is not None:
                per = stats.setdefault("by_kind", {}).setdefault(
                    kind, dict(_EMPTY_KIND))
                per[field] = per.get(field, 0) + n

    def _count(self, field: str, kind: str, n: int = 1) -> None:
        """One counter bump, mirrored into the per-kind ledger."""
        self._bump(field, n, kind=kind)

    def _price(self, kind: str, model: str, usage: dict) -> float | None:
        """USD for one forwarded response, or None when this instance does
        not price that call — see CHAT_USD_PER_M for who pays what.

        None is "unpriced", which the caller counts and (on our own key)
        names. It is never 0.0 by another route: a zero that means "not our
        bill" and a zero that means "we do not know the rate" are different
        facts, and decision C exists because they were once the same.
        """
        # vendor-prefixed spellings ("openai/text-embedding-3-small") and
        # OpenAI's dated aliases both resolve to the base model name
        base = model.rsplit("/", 1)[-1]
        if kind == "embeddings":
            rate = EMBEDDING_USD_PER_M.get(base)
            total = int(usage.get("total_tokens") or 0) or int(
                usage.get("prompt_tokens") or 0)
            return None if rate is None else total / 1e6 * rate
        if kind == "chat" and self.override_auth:
            rates = CHAT_USD_PER_M.get(base)
            if rates is None:
                return None
            prompt = int(usage.get("prompt_tokens") or 0)
            completion = int(usage.get("completion_tokens") or 0)
            if not completion:
                # no split reported: put the remainder on the OUTPUT rate,
                # the conservative direction for a figure that exists to
                # make an anomaly visible
                completion = max(int(usage.get("total_tokens") or 0) - prompt,
                                 0)
            return prompt / 1e6 * rates[0] + completion / 1e6 * rates[1]
        return None

    def _account(self, kind: str, payload: bytes, body: bytes | None) -> None:
        """Token counts and USD for one FORWARDED response. Cache hits never
        reach here — a hit costs nothing and pricing it would invent spend
        that no provider ever billed."""
        try:
            parsed = json.loads(payload.decode("utf-8"))
            usage = parsed.get("usage") or {}
        except (ValueError, UnicodeDecodeError, AttributeError):
            return
        if not isinstance(usage, dict):
            return
        prompt = int(usage.get("prompt_tokens") or 0)
        total = int(usage.get("total_tokens") or 0) or prompt
        if not (prompt or total):
            return
        model = str(parsed.get("model") or "")
        if not model and body:
            try:
                model = str(json.loads(body.decode("utf-8")).get("model") or "")
            except (ValueError, UnicodeDecodeError, AttributeError):
                model = ""
        priced = self._price(kind, model, usage)
        usd = priced or 0.0
        stats = type(self).stats
        with _STATS_LOCK:
            stats["prompt_tokens"] = stats.get("prompt_tokens", 0) + prompt
            stats["total_tokens"] = stats.get("total_tokens", 0) + total
            stats["spend_usd"] = round(
                stats.get("spend_usd", 0.0) + usd, 8)
            if priced is None:
                stats["unpriced_calls"] = stats.get("unpriced_calls", 0) + 1
                if self.override_auth:
                    # unpriced traffic on OUR key: name the model, so the
                    # archive says what we could not value
                    seen = stats.setdefault("unpriced_models", [])
                    label = model or "(unnamed)"
                    if label not in seen and len(seen) < 10:
                        seen.append(label)
            per = stats.setdefault("by_kind", {}).setdefault(
                kind, dict(_EMPTY_KIND))
            per["prompt_tokens"] += prompt
            per["total_tokens"] += total
            per["usd"] = round(per["usd"] + usd, 8)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(length) if length else b""
        kind = self._endpoint_kind(self.path)
        if not self._permitted(kind):
            self._refuse(kind)
            return
        cache_key = None
        if kind == "chat" and self.pin_enabled:
            body = self._pin(body)
        # Both cacheable; embeddings are never pinned (OpenAI upstream has
        # no provider routing). Regenerated embeddings are not
        # deterministic, which reorders ADL's candidate prompts and starves
        # the teacher cache — cached embeddings are byte-identical across
        # runs, restoring determinism AND skipping the spend.
        if kind in ("chat", "embeddings"):
            cache_key = self._cache_key(body)
            cached = self._cache_get(cache_key)
            if cached is not None:
                self._reply(200, cached)
                self._count("cache_hits", kind)
                return
        self._forward(body, cache_key=cache_key, kind=kind)

    def do_GET(self):
        kind = self._endpoint_kind(self.path)
        if not self._permitted(kind):
            self._refuse(kind)
            return
        self._forward(None, kind=kind)

    # --- teacher cache (repeated teacher queries must not be paid
    # twice). Keyed on the SEMANTIC request body
    # (provider routing stripped — it does not change the answer), so any
    # prompt-template or parameter change self-busts. Stored harness-side
    # only; the responses are byte-identical to what the upstream returned,
    # so clients (ADL included) cannot tell a hit from a live call. Cost
    # note: token counters therefore still count cached calls as spend —
    # a provider delta BELOW the expected spend is the cache working.
    def _cache_key(self, body: bytes) -> str | None:
        if self.cache_dir is None:
            return None
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("stream"):
            return None
        payload = {k: v for k, v in payload.items() if k != "provider"}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(
            (CACHE_VERSION + canonical).encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / key[:2] / f"{key}.json"

    def _cache_get(self, key: str | None) -> bytes | None:
        if key is None:
            return None
        try:
            return self._cache_path(key).read_bytes()
        except OSError:
            return None

    def _cache_put(self, key: str | None, payload: bytes,
                   kind: str | None = None) -> None:
        """Cache only verified-good responses — a degenerate provider
        response (blank body, empty choices/data) must never be
        immortalized."""
        if key is None:
            return
        try:
            parsed = json.loads(payload.decode("utf-8"))
            if kind == "embeddings":
                first = (parsed.get("data") or [{}])[0]
                if not first.get("embedding"):
                    return
            else:
                choice = (parsed.get("choices") or [{}])[0]
                content = ((choice.get("message") or {}).get("content") or "")
                if not content.strip():
                    return
        except (ValueError, UnicodeDecodeError, AttributeError, IndexError):
            return
        try:
            path = self._cache_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(payload)
            tmp.rename(path)
        except OSError:
            pass

    def _reply(self, status: int, payload: bytes,
               content_type: str = "application/json") -> None:
        self._deliver(status, [("Content-Type", content_type)], payload)

    def _deliver(self, status: int, headers: list, payload: bytes) -> None:
        """Write to the CLIENT, tolerating its disappearance. A client that
        timed out and retried leaves a dead socket here, and the resulting
        BrokenPipe would escape to socketserver's stderr as a traceback
        per occurrence.
        By this point the upstream result is already cached, so the retry
        is served from cache: losing the write is expected, not an error."""
        try:
            self.send_response(status)
            for k, v in headers:
                if k.lower() != "content-length":  # ours, from len(payload)
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self._bump("client_gone")

    def _pin(self, body: bytes) -> bytes:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return body  # not JSON we understand — pass through untouched
        if isinstance(payload, dict) and "provider" not in payload \
                and "deepseek" in str(payload.get("model", "")).lower():
            # The pin names DEEPSEEK-serving endpoints; injected into any
            # other model's body it filters the endpoint list to zero and
            # OpenRouter answers "No endpoints found".
            payload["provider"] = PROVIDER_PIN
            self._bump("pinned")   # locked, like every other counter
            return json.dumps(payload).encode("utf-8")
        return body

    def _forward(self, body: bytes | None, cache_key: str | None = None,
                 kind: str | None = None):
        target = self._target()
        kind = kind or "other"
        # Defence in depth, not a second policy: re-classify what is ABOUT
        # TO GO ON THE WIRE and refuse unless the policy named it. A
        # disagreement between classifier and forwarder (see _split_target)
        # then becomes a refusal instead of a spend.
        outgoing = self._endpoint_kind(target)
        if not self._permitted(outgoing):
            self._refuse(outgoing)
            return
        if not self._permitted(kind):
            self._refuse(kind)
            return
        url = self.upstream + target
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in _HOP_BY_HOP}
        if self.override_auth:
            headers["Authorization"] = f"Bearer {self.override_auth}"
        if body is not None:
            headers["Content-Length"] = str(len(body))
        request = urllib.request.Request(
            url, data=body, headers=headers, method=self.command)
        try:
            # generous timeout: teacher calls on big prompts are slow, and
            # the CLIENT (ADL) owns retry policy — the proxy must not add
            # a tighter deadline than the caller expects
            with urllib.request.urlopen(request, timeout=600) as resp:
                payload = resp.read()
                status = resp.status
                fwd_headers = [(k, v) for k, v in resp.headers.items()
                               if k.lower() not in _HOP_BY_HOP]
            if status == 200:
                self._cache_put(cache_key, payload, kind=kind)
                # priced from the response's own usage block, so what we
                # record is what the provider counted, not our estimate
                self._account(kind, payload, body)
            self._deliver(status, fwd_headers, payload)
            self._count("forwarded", kind)
        except urllib.error.HTTPError as exc:  # upstream 4xx/5xx: relay
            payload = exc.read()
            self._deliver(exc.code, [("Content-Type", exc.headers.get(
                "Content-Type", "application/json"))], payload)
            self._count("errors", kind)
        except Exception as exc:  # noqa: BLE001 — network failure: 502
            payload = json.dumps({"error": {
                "message": f"AgenticDI teacher proxy: upstream unreachable "
                           f"({type(exc).__name__}: {exc})"}}).encode()
            self._deliver(502, [("Content-Type", "application/json")], payload)
            self._count("errors", kind)


class TeacherProxy:
    """Lifecycle wrapper: start() -> base_url for the client, stop() at
    the run's end. ``cache_dir`` enables the cross-run teacher cache.

    ``allow`` is the endpoint policy (default: every endpoint, the
    harness-side teacher instance). The runner builds the AGENT-FACING
    instance with ``allow=("embeddings",)`` and a ``refusal_hint`` naming
    the labeling broker when the setting ships one.
    """

    def __init__(self, upstream: str = "https://openrouter.ai/api/v1",
                 cache_dir: Path | str | None = None,
                 pin_enabled: bool | None = None,
                 override_auth: str | None = None,
                 allow=None,
                 refusal_hint: str = ""):
        if pin_enabled is None:  # pin is an OpenRouter concept
            pin_enabled = "openrouter" in upstream
        allowed = ALL_ENDPOINTS if allow is None else frozenset(allow)
        unknown = allowed - ALL_ENDPOINTS
        if unknown:
            raise ValueError(
                f"unknown endpoint kind(s) {sorted(unknown)} "
                f"(have: {', '.join(ENDPOINT_KINDS)})")
        handler = type("BoundHandler", (_Handler,),
                       {"upstream": upstream.rstrip("/"),
                        "cache_dir": Path(cache_dir) if cache_dir else None,
                        "pin_enabled": bool(pin_enabled),
                        # When set, the client's Authorization header is
                        # REPLACED with this key upstream-side. The client
                        # can then hold a worthless placeholder — the real
                        # key exists only in this harness process: the
                        # agent never sees a real key.
                        "override_auth": override_auth,
                        "allow": allowed,
                        "refusal_hint": refusal_hint,
                        "stats": _new_stats(allowed)})
        self._handler = handler
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    @property
    def allow(self) -> frozenset:
        return self._handler.allow

    @property
    def stats(self) -> dict:
        """A SNAPSHOT — the nested per-kind ledgers are copied too, so a
        caller that stashes stats at teardown cannot have them mutate
        underneath it while late requests drain."""
        with _STATS_LOCK:
            snapshot = dict(self._handler.stats)
        snapshot["by_kind"] = {k: dict(v)
                               for k, v in snapshot.get("by_kind", {}).items()}
        snapshot["refused_paths"] = list(snapshot.get("refused_paths", []))
        snapshot["unpriced_models"] = list(snapshot.get("unpriced_models", []))
        snapshot["allow"] = list(snapshot.get("allow", []))
        snapshot["spend_usd"] = round(snapshot.get("spend_usd", 0.0), 6)
        return snapshot

    def start(self) -> "TeacherProxy":
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        name="teacher-proxy", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
