"""Helpers shared by the runner (campaign.py): the model and provider settings, the agent's environment, the
OpenRouter prices, and reading the Claude Code stream.

Containment is the bwrap jail, never Claude Code's own permission prompts: only the workspace and read-only
runtimes are bound into it, so `--permission-mode bypassPermissions` (required for an unattended run) cannot reach
anything else. With `--isolation none` (local development only) that does NOT hold: the agent then sees the host's
file system.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from agent import config
from agent import agent_openai

PROVIDERS = {
    "anthropic": {"base_url": None, "key_env": "ANTHROPIC_API_KEY",
                  "model_prefix": ""},
    "openrouter": {"base_url": "https://openrouter.ai/api",
                   "key_env": "OPENROUTER_API_KEY",
                   "model_prefix": "anthropic/"},
}


@dataclass
class ClaudeCodeConfig:
    # Full model id, not an alias: an alias silently re-points when a new
    # model ships. The provider's prefix is applied at argv time, so this
    # stays the bare id.
    model: str = "claude-opus-5"
    effort: str | None = None
    provider: str = "anthropic"
    auth_mode: str = "api_key"
    # Enforced by Claude Code itself via --max-budget-usd, computed from its
    # OWN price table, so on OpenRouter it is a list-price estimate.
    budget_usd: float = 15.0
    wallclock_seconds: int = 8 * 3600
    # "none" = unjailed (development only) | "bwrap" = the Linux jail.
    isolation: str = "none"
    # Expose the node's NVIDIA GPU inside the jail.
    gpu: bool = False
    kit: str = "minimal"
    labeling_enabled: bool = True
    # The agent's OpenAI access (agent_openai.py): "embeddings" = an
    # embeddings-only proxy that holds the real key harness-side, "none" = no
    # endpoint and no key. Spend on this route is not part of total_cost_usd.
    openai_key: str = "auto"
    denied_tools: tuple[str, ...] = ("WebSearch", "WebFetch")
    notes: str = ""


# Claude Code prices a model it does not recognise at claude-opus-5 rates, and
# --max-budget-usd is enforced against that number, so the cap is scaled by
# budget_scale() for the OpenRouter models.
UNKNOWN_MODEL_RATES = {"prompt": 5e-6, "completion": 25e-6,
                       "input_cache_read": 0.5e-6}
# Ceiling on the scaled cap, so a pricing lookup gone wrong cannot hand a run
# an unbounded budget. The wallclock is the other bound.
MAX_SCALED_BUDGET_USD = 2000.0


def fetch_openrouter_pricing(model: str, api_key: str) -> dict | None:
    """Per-token prices for ``model``, or None when unreachable (never raise:
    this is accounting, not control flow)."""
    import urllib.request

    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/models",
        headers={"Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except Exception:  # noqa: BLE001
        return None
    for entry in payload.get("data", ()):
        if entry.get("id") == model:
            price = entry.get("pricing") or {}
            out = {}
            for key in ("prompt", "completion", "input_cache_read"):
                try:
                    out[key] = float(price[key])
                except (KeyError, TypeError, ValueError):
                    continue
            return out or None
    return None


def real_cost(usage: dict, pricing: dict) -> float | None:
    """Provider-true cost of one run from its token counts."""
    if not usage or not pricing:
        return None
    fields = (("input_tokens", "prompt"),
              ("output_tokens", "completion"),
              ("cache_read_input_tokens", "input_cache_read"),
              ("cache_creation_input_tokens", "prompt"))
    total = 0.0
    for token_key, price_key in fields:
        rate = pricing.get(price_key)
        if rate is None:
            continue
        total += (usage.get(token_key) or 0) * rate
    return round(total, 6)


def budget_scale(pricing: dict) -> float:
    """How much to inflate --max-budget-usd so the CLI's Opus-rate estimate
    binds at the intended REAL spend.

    Uses the LARGEST per-component ratio deliberately: the failure mode that
    matters is truncating a run early on a fictional number, so the cap
    is generous and the wallclock stays the effective bound.
    """
    ratios = [UNKNOWN_MODEL_RATES[k] / pricing[k]
              for k in UNKNOWN_MODEL_RATES
              if pricing.get(k)]
    return max(ratios) if ratios else 1.0


def qualified_model(cfg: ClaudeCodeConfig) -> str:
    """The provider-qualified model id.

    A bare id (`claude-opus-5`) gets the provider's default vendor prefix; an
    id that already names its vendor (`z-ai/glm-5.3-flash`) is passed
    through: OpenRouter's Anthropic-Messages endpoint serves non-Anthropic
    models, and Claude Code drives them including tool use.
    """
    if "/" in cfg.model:
        return cfg.model
    return PROVIDERS[cfg.provider]["model_prefix"] + cfg.model


def solver_key(cfg: ClaudeCodeConfig) -> str:
    return os.environ.get(PROVIDERS[cfg.provider]["key_env"], "")


def _jail_env(cfg: ClaudeCodeConfig, state_dir: Path) -> dict[str, str]:
    """The COMPLETE env the CLI (and thus every agent shell) sees under
    --clearenv. Whitelist by construction: no harness key NAME exists in here.

    Claude Code IS the process making the model calls, and the agent's shell
    inherits its environment, so a solver key here would be readable from
    inside. The runner therefore replaces it: OpenRouter models get the
    metering proxy's per-run placeholder token, and OpenAI access is a base
    URL plus a placeholder (agent_env() below).
    """
    provider = PROVIDERS[cfg.provider]
    env = {
        "PATH": f"{config.agent_env_bin()}:/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(state_dir / "home"),
        "TMPDIR": "/tmp",
        "LANG": "C.UTF-8",
        "OMP_NUM_THREADS": "1",
        "KMP_DUPLICATE_LIB_OK": "TRUE",
        # The pin is only a pin if the CLI cannot replace itself mid-run.
        "DISABLE_AUTOUPDATER": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "DISABLE_BUG_COMMAND": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    if cfg.auth_mode == "subscription":
        env["CLAUDE_CODE_OAUTH_TOKEN"] = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
        env["CLAUDE_CONFIG_DIR"] = str(state_dir / "home" / ".claude")
    else:
        env["ANTHROPIC_API_KEY"] = solver_key(cfg)
    if provider["base_url"]:
        env["ANTHROPIC_BASE_URL"] = provider["base_url"]
    if cfg.gpu:
        # The batch system tells the job which card it owns; the jail cannot
        # infer it, and binding every /dev/nvidia* without this would let the
        # agent address a device the cgroup denies.
        env["CUDA_VISIBLE_DEVICES"] = os.environ.get("CUDA_VISIBLE_DEVICES", "0")
    return env


def agent_env(cfg: ClaudeCodeConfig, state_dir: Path,
              real_key: str | None = None):
    """The COMPLETE env the agent gets, OpenAI access included, as
    ``(env, proxy, route)``. The caller stops the proxy and archives route."""
    env = _jail_env(cfg, state_dir)
    access = agent_openai.resolve(cfg.openai_key, kit=cfg.kit)
    extra, proxy, route = agent_openai.grant(
        access,
        real_key=(os.environ.get("OPENAI_API_KEY") if real_key is None
                  else real_key),
        isolation=cfg.isolation,
        broker_available=cfg.kit == "full" and cfg.labeling_enabled,
    )
    env.update(extra)
    return env, proxy, route


def read_stream(stream_path: Path) -> dict:
    """Digest the stream-json transcript: the final `result` event carries the
    CLI's own cost and turn accounting, and the tool calls are the action log.

    Tolerates a truncated last line: a killed run's transcript ends mid-write.
    """
    events, tools = [], {}
    result: dict | None = None
    if not stream_path.is_file():
        return {"n_events": 0, "n_tool_calls": 0, "tools": {}, "result": None}
    with open(stream_path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue  # truncated tail
            events.append(event)
            if event.get("type") == "result":
                result = event
            message = event.get("message")
            # system events (permission_denied) carry "message" as a string
            if not isinstance(message, dict):
                continue
            for block in message.get("content") or ():
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tools[block.get("name", "?")] = tools.get(
                        block.get("name", "?"), 0) + 1
    return {
        "n_events": len(events),
        "n_tool_calls": sum(tools.values()),
        "tools": dict(sorted(tools.items())),
        "result": {k: result.get(k) for k in (
            "subtype", "is_error", "num_turns", "duration_ms",
            "total_cost_usd", "session_id", "usage", "modelUsage",
        )} if result else None,
    }


def derive_exit_reason(exit_reason: str, result: dict | None) -> str:
    """Promote the CLI's own result subtype over a bare nonzero-returncode
    reason: the CLI exits 1 for every terminal condition, so budget
    exhaustion and a crash must not read alike (`error_max_budget_usd` is the
    healthy end of a capped run).

    Only an is_error=false result may promote verbatim: the CLI emits
    `subtype: "success", is_error: true` on failures. An is_error result is
    archived as `error_<subtype>`, still carrying the CLI's word, never
    reading as a success. "completed" / "wallclock_exhausted" stay as the
    returncode decided them."""
    subtype = (result or {}).get("subtype")
    if not subtype or not exit_reason.startswith("exit_"):
        return exit_reason
    if (result or {}).get("is_error"):
        return subtype if subtype.startswith("error") else f"error_{subtype}"
    return subtype


def _self_check(workspace_dir: Path) -> dict:
    """The format check of the submission, run with the harness's PRISTINE
    copy of scripts/self_check.py, never the agent-writable one."""
    pristine = config.KIT_SCRIPTS / "self_check.py"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": os.environ.get("HOME", "/tmp")}
    workspace_dir = workspace_dir.resolve()
    proc = subprocess.run(
        [sys.executable, str(pristine), str(workspace_dir)],
        capture_output=True, text=True, cwd=workspace_dir, env=env)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"ok": False,
                "problems": [f"self_check unparseable: {proc.stdout[:200]}"]}


def _copy_submission(dirs) -> dict:
    import shutil

    n = 0
    for item in (dirs["workspace"] / "submission").rglob("*"):
        if item.is_file():
            target = dirs["submission"] / item.relative_to(
                dirs["workspace"] / "submission")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)
            n += 1
    return {"n_files": n, "files": sorted(
        p.name for p in dirs["submission"].rglob("*") if p.is_file())}
