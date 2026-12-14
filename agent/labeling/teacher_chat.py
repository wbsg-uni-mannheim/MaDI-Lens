"""The teacher chat that pair labeling uses (labeling/pair_labeling.py).

Taken from the harness's fusion-evaluation module, which this release does
not ship: the chat closure, its retry and concurrency limits, and the
entity-definition prompt line. The configuration keeps only the fields the
chat and its caller use, with their original values.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from agent import config


@dataclass
class TeacherChatConfig:
    teacher_model: str = "openrouter/deepseek/deepseek-v4-flash-0731"
    api_base_url: str = ""
    # List prices (USD per 1M tokens), set in __post_init__; estimation
    # only, the provider's bill is the truth.
    prompt_usd_per_m: float = -1.0
    completion_usd_per_m: float = -1.0
    # Set by the caller; the chat itself uses no proxy, cache or budget.
    pin_provider_via_proxy: bool = True
    teacher_cache_enabled: bool = True
    max_teacher_usd: float = 10.0
    # Total teacher calls in flight across the WHOLE process.
    max_teacher_calls_in_flight: int = 12
    # Transient failures retry with exponential backoff; auth/request
    # errors (4xx except 429) fail immediately.
    teacher_max_attempts: int = 4
    teacher_retry_backoff_s: float = 2.0
    # Per-HTTP-attempt timeout.
    teacher_call_timeout_s: float = 240.0

    def __post_init__(self) -> None:
        openrouter = self.teacher_model.startswith("openrouter/")
        if not self.api_base_url:
            self.api_base_url = (
                "https://openrouter.ai/api/v1"
                if openrouter
                else "https://api.openai.com/v1"
            )
        # list prices (USD per 1M tokens): the pinned teacher / an OpenAI
        # model
        if self.prompt_usd_per_m < 0:
            self.prompt_usd_per_m = 0.14 if openrouter else 2.50
        if self.completion_usd_per_m < 0:
            self.completion_usd_per_m = 0.28 if openrouter else 15.00

    def teacher_model_arg(self) -> str:
        """The id the API endpoint expects. OpenRouter takes
        'vendor/model' — strip only our routing prefix; a direct OpenAI
        endpoint takes the bare id."""
        if self.teacher_model.startswith("openrouter/"):
            return self.teacher_model.removeprefix("openrouter/")
        return self.teacher_model.removeprefix("openai/")


def entity_section(definition: str) -> str:
    """The prompt line carrying the task's entity definition ('' when
    the config has none, so every prompt keeps rendering)."""
    definition = str(definition or "").strip()
    return (f"ENTITY DEFINITION FOR THIS TASK: {definition}\n"
            if definition else "")


class TeacherCancelled(Exception):
    """A cancelled teacher run: the chat closure raises this before its next teacher call when
    should_cancel() is truthy."""


class TeacherUnavailable(Exception):
    """Every retry of one teacher call failed — provider-side outage, not a property of the
    agent's request."""


_TEACHER_SLOTS: dict = {}


_TEACHER_SLOTS_LOCK = threading.Lock()


def teacher_slots(limit: int) -> threading.Semaphore:
    """Process-wide cap on concurrent teacher HTTP calls.

    Sized once per process: the point is a ceiling the provider sees, so a
    later broker with a different config cannot widen it.
    """
    with _TEACHER_SLOTS_LOCK:
        if "sem" not in _TEACHER_SLOTS:
            _TEACHER_SLOTS["sem"] = threading.Semaphore(max(1, limit))
            _TEACHER_SLOTS["limit"] = max(1, limit)
    return _TEACHER_SLOTS["sem"]


def make_teacher_chat(cfg: TeacherChatConfig, api_key: str, should_cancel=None):
    """OpenRouter chat closure with token/cost tracking (.cost_usd). If
    should_cancel() is truthy the closure raises TeacherCancelled before the
    call — the cooperative stop point for in-flight runs."""
    from openai import OpenAI

    # Explicit per-attempt timeout, and max_retries=0 so OUR loop owns retry
    # policy — the client's default (600s timeout, 2 silent retries) would
    # hide a stalled call from the attempt accounting.
    client = OpenAI(api_key=api_key, base_url=cfg.api_base_url,
                    timeout=cfg.teacher_call_timeout_s, max_retries=0)
    totals = {"prompt": 0, "completion": 0}

    def chat(prompt: str) -> str:
        extra = {}
        if cfg.teacher_model.startswith("openrouter/"):
            extra["temperature"] = 0
            # The provider pin is DEEPSEEK-specific endpoint routing; on
            # any other openrouter model it names providers that do not
            # serve the model and the call fails.
            if "deepseek" in cfg.teacher_model:
                extra["extra_body"] = {
                    "provider": dict(config.OPENROUTER_DEEPSEEK_PROVIDER_PIN)
                }
        attempts = max(1, cfg.teacher_max_attempts)
        last_exc: Exception | None = None
        for attempt in range(attempts):
            if should_cancel is not None and should_cancel():
                raise TeacherCancelled()
            if attempt:
                time.sleep(cfg.teacher_retry_backoff_s * 2 ** (attempt - 1))
            try:
                with teacher_slots(cfg.max_teacher_calls_in_flight):
                    response = client.chat.completions.create(
                        model=cfg.teacher_model_arg(),
                        messages=[{"role": "user", "content": prompt}],
                        **extra,
                    )
            except TeacherCancelled:
                raise
            except Exception as exc:  # noqa: BLE001 — classify below
                # Deterministic request/auth failures would fail identically
                # on retry; everything else (5xx, timeouts, connection resets,
                # non-JSON bodies surfacing as JSONDecodeError) is transient.
                status = getattr(exc, "status_code", None)
                if status in (400, 401, 403, 404, 422):
                    raise
                last_exc = exc
                continue
            if response.usage:
                totals["prompt"] += response.usage.prompt_tokens or 0
                totals["completion"] += response.usage.completion_tokens or 0
            # OpenRouter can answer 200 with choices=null and the real error
            # in an `error` field. An empty completion is a TRANSIENT
            # failure — retry it, never raise it.
            if not response.choices:
                last_exc = TeacherUnavailable(
                    "empty choices in 200 response: "
                    f"{getattr(response, 'error', None)!r}")
                continue
            message = response.choices[0].message
            return (message.content or "") if message else ""
        raise TeacherUnavailable(
            f"teacher call failed after {attempts} attempts: "
            f"{type(last_exc).__name__}: {last_exc}"
        ) from last_exc

    def cost_usd() -> float:
        return (totals["prompt"] / 1e6 * cfg.prompt_usd_per_m
                + totals["completion"] / 1e6 * cfg.completion_usd_per_m)

    chat.cost_usd = cost_usd
    return chat
