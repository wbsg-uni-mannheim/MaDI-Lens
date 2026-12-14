"""The three coders and their calls.

Coders A and B code every list; coder C codes a list only where A's and B's answers differ. Each is an API model on
OpenRouter, pinned to one provider (no fallback), at temperature 0 and seed 7. A request's answer is checked
(``validate``); an answer with problems gets one corrective turn (its problems go back to the same model); an answer
still invalid after it, or cut at max_tokens, gets one fresh sample of the same request (seed 8; after a cut answer of
a coder whose reasoning is set by effort, at effort medium), again with one corrective turn. The answer taken is the
valid one, else the one with fewer problems, on a tie the first. At most four calls per answer.

Every call is cached on disk under its request key (sha256 of the model, the messages and the parameters), so a run
that is repeated makes no call it made before.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .texts import fill

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
KEY_VAR = "OPENROUTER_API_KEY"
TEMPERATURE, SEED, FRESH_SEED = 0, 7, 8
TIMEOUT_S = 900
RETRIES = 2                                        # a transient failure (429, 5xx, timeout) is tried again after 2, 4 s
FLEX_RETRIES, FLEX_BACKOFF_S, FLEX_BACKOFF_MAX_S = 6, 30.0, 300.0     # a flex endpoint answers a busy provider with 408
SPLIT_MARK, END_MARK = "<<<BEGIN PHASE FILE", "<<<END PHASE FILE"
CUT = "length"
LOWER = {"high": "medium"}


@dataclass(frozen=True)
class Coder:
    slot: str
    model: str
    provider: dict
    reasoning: dict
    max_tokens: int
    cache_prefix: bool = False      # first turns sent with an explicit prompt-cache breakpoint before the phase file

    @property
    def effort(self) -> str | None:
        e = self.reasoning.get("effort")
        return e if isinstance(e, str) else None


CODERS = {
    "A": Coder("A", "meta/muse-ember", {"order": ["google-vertex/global"], "allow_fallbacks": False},
               {"effort": "high"}, 128000),
    "B": Coder("B", "qwen/qwen3.8-flash", {"order": ["Alibaba"], "allow_fallbacks": False},
               {"max_tokens": 32000}, 72000),
    "C": Coder("C", "google/gemini-4-hydrogen", {"order": ["google-ai-studio/flex"], "allow_fallbacks": False},
               {"effort": "high"}, 64000, cache_prefix=True),
}


def params_of(coder: Coder) -> dict:
    return {"temperature": TEMPERATURE, "seed": SEED, "max_tokens": coder.max_tokens, "reasoning": dict(coder.reasoning)}


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def request_key(model: str, messages: list[dict], params: dict) -> str:
    return hashlib.sha256(canonical({"model": model, "messages": messages, "params": params}).encode("utf-8")).hexdigest()


def sample_key(key: str, effort: str | None = None) -> str:
    """The key of the fresh sample (and of its corrective turn) of the request whose key is ``key``."""
    tail = f"|effort-{effort}" if effort else ""
    return hashlib.sha256(f"{key}|ann5-sample-2{tail}".encode("utf-8")).hexdigest()


def corrective_message(template: str, problems: list[str]) -> str:
    return fill(template, problems="\n".join(f"- {p}" for p in problems[:20]))


# --------------------------------------------------------------------------------------------------------------------
# The cache and the client
# --------------------------------------------------------------------------------------------------------------------
class Cache:
    """One JSON file per call: <folder>/<model with '/' as '__'>/<key>.json (the answer text and the call's facts)."""

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def path(self, model: str, key: str) -> Path:
        return self.folder / model.replace("/", "__") / f"{key}.json"

    def get(self, model: str, key: str) -> dict | None:
        p = self.path(model, key)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def put(self, model: str, key: str, entry: dict) -> None:
        p = self.path(model, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)


class ClientError(RuntimeError):
    pass


def wire_messages(messages: list[dict]) -> list[dict]:
    """A first turn's user text in two parts, split at the phase file's begin marker, the first part marked as a cache
    breakpoint (the parts joined are the text byte for byte); any other request as it is."""
    if len(messages) != 2 or not all(isinstance(m.get("content"), str) for m in messages):
        return messages
    user = messages[1]["content"]
    e = user.rfind("\n" + END_MARK)
    i = user.rfind("\n" + SPLIT_MARK, 0, e if e >= 0 else len(user))
    if i < 0:
        return messages
    k = i + 1
    return [messages[0], {"role": "user", "content": [
        {"type": "text", "text": user[:k], "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": user[k:]}]}]


class Client:
    """OpenRouter chat completions; the key is read from the environment (``OPENROUTER_API_KEY``) at the first call."""

    def __init__(self, key: str | None = None, sleep: Callable[[float], None] = time.sleep):
        self._key, self.sleep = key, sleep

    def _post(self, body: dict) -> tuple[int | None, str]:
        key = self._key or os.environ.get(KEY_VAR)
        if not key:
            raise ClientError(f"{KEY_VAR} is not set")
        req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json", "X-Title": "MaDI-Lens"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def complete(self, coder: Coder, messages: list[dict], params: dict, seed: int, effort: str | None) -> dict:
        reasoning = dict(params["reasoning"])
        if effort:
            reasoning["effort"] = effort
        body = {"model": coder.model, "messages": wire_messages(messages) if coder.cache_prefix else messages,
                "temperature": params["temperature"], "seed": seed, "max_tokens": params["max_tokens"],
                "response_format": {"type": "json_object"}, "usage": {"include": True}, "reasoning": reasoning,
                "provider": json.loads(json.dumps(coder.provider))}
        flex = any(str(p).endswith("/flex") for p in coder.provider.get("order") or [])
        retries, transient = (FLEX_RETRIES, (408, 429)) if flex else (RETRIES, (429,))
        last = "no attempt"
        for attempt in range(retries + 1):
            try:
                status, text = self._post(body)
            except (OSError, TimeoutError) as exc:
                status, text, last = None, "", f"{type(exc).__name__}: {exc}"
            if status == 200:
                try:
                    return completion(json.loads(text))
                except (ValueError, TypeError, AttributeError):
                    last = "a 200 answer that is no JSON"
            elif status == 400 and "response_format" in body and "response_format" in (text or ""):
                body = {k: v for k, v in body.items() if k != "response_format"}
                continue
            elif status is not None:
                last = f"HTTP {status}: {(text or '')[:300]}"
                if status not in transient and status < 500:
                    raise ClientError(last)
            if attempt < retries:
                self.sleep(min(FLEX_BACKOFF_MAX_S, FLEX_BACKOFF_S * 2 ** attempt) if flex else 2.0 * 2 ** attempt)
        raise ClientError(f"gave up after {retries + 1} attempts: {last}")


def completion(data: dict) -> dict:
    choice = ((data.get("choices") or [{}])[0]) or {}
    content = (choice.get("message") or {}).get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    usage = data.get("usage") or {}
    return {"text": str(content or ""), "finish_reason": choice.get("finish_reason"), "provider": data.get("provider"),
            "model_returned": data.get("model"), "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"), "cost_usd": usage.get("cost")}


# --------------------------------------------------------------------------------------------------------------------
# One answer
# --------------------------------------------------------------------------------------------------------------------
Validator = Callable[[Any, str], tuple[Any, list[str], list[str]]]     # (answer, problems, warnings)


@dataclass
class Answer:
    coder: str
    model: str
    valid: bool
    answer: Any
    problems: list[str]
    warnings: list[str]
    turn: str                      # first, corrective, fresh, fresh-corrective, fresh-medium, fresh-medium-corrective
    cache_key: str
    finish_reason: str | None
    provider: str | None
    calls: int = 0
    samples: list[dict] = field(default_factory=list)


class Caller:
    """Answers requests: the cache first, else a call (``client``; None: cached answers only, a missing one is an
    error)."""

    def __init__(self, cache: Cache, client: Client | None, corrective_template: str, validate: Validator,
                 max_calls: int | None = None):
        self.cache, self.client, self.corrective_t, self.validate = cache, client, corrective_template, validate
        self.max_calls, self.calls, self.cost_usd = max_calls, 0, 0.0
        self.lock = threading.Lock()

    def _entry(self, coder: Coder, messages: list[dict], params: dict, key: str, seed: int,
               effort: str | None) -> tuple[dict, int]:
        e = self.cache.get(coder.model, key)
        if e is not None:
            return e, 0
        if self.client is None:
            raise ClientError(f"not in the cache: {coder.model} {key}")
        with self.lock:
            if self.max_calls is not None and self.calls >= self.max_calls:
                raise ClientError(f"stopped at {self.max_calls} calls")
            self.calls += 1
        e = {**self.client.complete(coder, messages, params, seed, effort), "seed": seed, "effort_sent": effort}
        self.cache.put(coder.model, key, e)
        with self.lock:
            self.cost_usd += float(e.get("cost_usd") or 0.0)
        return e, 1

    def sample(self, request: Any, coder: Coder, fresh: bool, effort: str | None) -> Answer:
        """One sample: the first turn, and its corrective turn when the answer has problems (not after a cut)."""
        params = params_of(coder)
        messages = request.messages()
        key = request_key(coder.model, messages, params)
        seed = FRESH_SEED if fresh else SEED
        k1 = sample_key(key, effort) if fresh else key
        e1, n = self._entry(coder, messages, params, k1, seed, effort)
        answer, problems, warnings = self.validate(request, e1["text"])
        turn, entry, used = "first", e1, k1
        if problems and e1.get("finish_reason") != CUT:
            msgs2 = messages + [{"role": "assistant", "content": e1["text"]},
                                {"role": "user", "content": corrective_message(self.corrective_t, problems)}]
            key2 = request_key(coder.model, msgs2, params)
            k2 = sample_key(key2, effort) if fresh else key2
            e2, n2 = self._entry(coder, msgs2, params, k2, seed, effort)
            n += n2
            a2, p2, w2 = self.validate(request, e2["text"])
            if not p2 or len(p2) < len(problems):
                answer, problems, warnings, entry, used, turn = a2, p2, w2, e2, k2, "corrective"
        if entry.get("finish_reason") == CUT:
            problems = ["truncated at max_tokens"] + list(problems)
        if fresh:
            turn = ("fresh-medium" if effort else "fresh") + ("" if turn == "first" else "-corrective")
        return Answer(coder=coder.slot, model=coder.model, valid=not problems, answer=answer, problems=list(problems),
                      warnings=list(warnings), turn=turn, cache_key=used, finish_reason=entry.get("finish_reason"),
                      provider=entry.get("provider"), calls=n)

    def answer(self, request: Any, coder: Coder) -> Answer:
        """The answer of ``coder`` to ``request`` under the retry rule."""
        a1 = self.sample(request, coder, False, None)
        a1.samples = [{"turn": a1.turn, "valid": a1.valid, "problems": len(a1.problems)}]
        if a1.valid:
            return a1
        effort = LOWER.get(coder.effort) if a1.finish_reason == CUT and coder.effort else None
        a2 = self.sample(request, coder, True, effort)
        samples = a1.samples + [{"turn": a2.turn, "valid": a2.valid, "problems": len(a2.problems)}]
        take = a2 if (not a2.problems or len(a2.problems) < len(a1.problems)) else a1
        take.samples, take.calls = samples, a1.calls + a2.calls
        return take
