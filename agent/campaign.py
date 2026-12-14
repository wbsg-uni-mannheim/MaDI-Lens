"""One Claude Code run on one MaDI-Bench task, as the runs of the paper were made.

Two settings, three models each (the arms D-OPUS, D-SOL, D-GLM, G-OPUS, G-SOL, G-GLM):

    default     Claude Code with nothing but the task: no skills, machine learning allowed, embeddings and a GPU
                available, no web tools
    guided      default plus the eight skill files (skills_guided/) and the LLM labeling service (the
                committee-guided labeling of the Automatic-data-labeling repository, run harness-side)

What a run gets: MaDI-Bench's visible input files of the task, read-only (tasks/<task>.json lists them with their
hashes); the system-prompt addition, the task brief and the submission specification (prompts/); the format checker
scripts/self_check.py; in the Guided setting also the labeling client and its helper scripts (kit/). One CLI call
shape for every model: an explicit --tools list, bundled skills off, the effort and the auto-compact window always
passed. The agent is told nothing about budgets; the stop value goes to --max-budget-usd as a runaway ceiling only.

Recording: a capture daemon outside the jail takes a git snapshot of the workspace after every tool call (capture/);
Opus costs come from Claude Code's session files, the OpenRouter models go through a metering proxy (provider pin,
runaway guard, billed cost). The jail (bwrap) has no network of its own (sandbox/netjail.py): the harness's proxies,
PyPI and Hugging Face model files are the only ways out, all logged; an egress probe runs in the real jail before the
CLI starts.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from agent import config
from agent import claudecode as cc
from agent.capture import ledger
from agent.capture.daemon import SPEC, CaptureDaemon, StreamWatchdog, hook_settings
from agent.capture.proxy import MeteringProxy, endpoint_prices
from agent.capture.reads import ReadWatcher
from agent.capture.store import Root
from agent import agent_openai, layout, skillindex, workspace as workspace_mod
from agent.sandbox import netjail
from agent.sandbox.spec import BwrapSpec, bwrap_preflight, gpu_preflight, python_runtime_roots

PROMPTS = config.PROMPTS
KIT_SCRIPTS = config.KIT_SCRIPTS
# The Guided setting's labeling client and its helpers: embed records, split labels and score predictions. The
# client blocks inside its Bash call until the service answers.
GUIDED_SCRIPTS = ((KIT_SCRIPTS / "embed_records.py"), (KIT_SCRIPTS / "eval_self.py"),
                  (KIT_SCRIPTS / "adl_label.py"))

# The same tool list for every model of a setting. Built-in tools that act outside the jail (web, cron, remote
# triggers, worktrees, subagents) are not served.
DEFAULT_TOOLS = ("Bash", "Read", "Edit", "Write")
# Wedge watchdog: no stream output and no hook this long, with no tool call open.
WEDGE_SECONDS = 30 * 60
# A provider error mid-response ends the CLI ("API Error: Server error mid-response", terminal_reason api_error).
# The runner then resumes the same session with a fixed prompt, at most MAX_RESUMES times; each resume is recorded
# in metadata["resumes"].
MAX_RESUMES = 3
RESUME_WAIT_S = 60
RESUME_MIN_LEFT_S = 600
MIN_CC_VERSION = (2, 1, 295)
WEB_TOOLS = ("WebSearch", "WebFetch")
DENIED_TOOLS = WEB_TOOLS

# Sites that publish this benchmark's labels: MaDI-Bench (repository and website), PyDI, the labeling code and the
# earlier pipelines live in the wbsg-uni-mannheim GitHub organisation (the name also catches forks and mirrors);
# webdatacommons.org publishes WDC Products (the products task's source benchmark) with its labels, and the Hub holds
# copies of it as datasets. The egress proxy refuses CONNECTs to hosts that name a term without "/".
BLOCKED_GITHUB_ORG = "wbsg-uni-mannheim"
BLOCKED_URL_TERMS = (BLOCKED_GITHUB_ORG, "madi-bench", "madi_bench", "madibench",
                     "webdatacommons",
                     "huggingface.co/datasets", "huggingface.co/api/datasets",
                     "hf.co/datasets", "hf.co/api/datasets")


@dataclass(frozen=True)
class Setting:
    skills: bool
    ml_allowed: bool
    gpu: bool
    embeddings: bool
    skills_dir: str = ""      # folder under agent/; "" = no skills
    web: bool = False         # WebSearch + WebFetch served (not used by these settings)
    labeling: bool = False    # the harness's LLM labeling service


SETTINGS = {
    "default": Setting(skills=False, ml_allowed=True, gpu=True, embeddings=True),
    "guided": Setting(skills=True, ml_allowed=True, gpu=True, embeddings=True,
                      skills_dir="skills_guided", labeling=True),
}


@dataclass(frozen=True)
class Arm:
    setting: str
    model: str
    provider: str
    auth_mode: str


ARMS: dict[str, Arm] = {}
_PAPER_MODELS = {
    "OPUS": ("claude-opus-5-5", "anthropic", "subscription"),
    "SOL": ("openai/gpt-6.1-sol", "openrouter", "api_key"),
    "GLM": ("z-ai/glm-5.3-flash", "openrouter", "api_key"),
}
for _prefix, _setting in (("D", "default"), ("G", "guided")):
    for _name, _model in _PAPER_MODELS.items():
        ARMS[f"{_prefix}-{_name}"] = Arm(_setting, *_model)

# Runaway guard: alert / stop in USD. The metering proxy enforces it for the OpenRouter models; the stop value is
# also the CLI's --max-budget-usd, scaled for its Opus-rated estimate of other models.
GUARD_USD = {
    "claude-opus-5-5": (60.0, 200.0),
    "openai/gpt-6.1-sol": (30.0, 100.0),
    "z-ai/glm-5.3-flash": (2.0, 10.0),
}

# One provider per model and run, set in the metering proxy: the model's own vendor, standard tier, with prompt
# caching.
PROVIDER_PIN = {
    "openai/gpt-6.1-sol": "openai",
    "z-ai/glm-5.3-flash": "z-ai",
}

# Served context windows (OpenRouter model listing), recorded per run because Claude Code's compaction depends on
# what it assumes.
CONTEXT_WINDOW = {
    "claude-opus-5-5": 1_000_000,
    "openai/gpt-6.1-sol": 1_050_000,
    "z-ai/glm-5.3-flash": 1_048_576,
}


@dataclass
class CampaignConfig:
    arm: str
    task_id: str = "products_base"
    # the first part of the experiment folder's name, <campaign>-<arm>-<task>-r<replicate>; default <task>_2611,
    # the form of the 42 runs, which MaDI-Lens's blinding (madilens/blind.py) masks
    campaign: str = ""
    replicate: int = 1
    effort: str = "medium"
    # None = the setting's list (DEFAULT_TOOLS)
    tools: tuple[str, ...] | None = None
    # Claude Code assumes 200k context for models it does not know and 1M for Opus; all three models serve about
    # 1M, so one window for every arm.
    autocompact: str = "1000000"
    # One generous ceiling for every model; a batch job's time limit must be at least this.
    wallclock_seconds: int = 24 * 3600
    isolation: str = "bwrap"
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.campaign and self.arm in ARMS:
            self.campaign = f"{self.task_id}_2611"

    @property
    def arm_spec(self) -> Arm:
        return ARMS[self.arm]

    @property
    def setting(self) -> Setting:
        return SETTINGS[self.arm_spec.setting]

    @property
    def tool_list(self) -> tuple[str, ...]:
        if self.tools is not None:
            return self.tools
        return DEFAULT_TOOLS + WEB_TOOLS if self.setting.web else DEFAULT_TOOLS

    @property
    def denied_tools(self) -> tuple[str, ...]:
        return () if self.setting.web else DENIED_TOOLS

    @property
    def replicate_key(self) -> str:
        return f"{self.campaign}/{self.arm}/{self.task_id}/r{self.replicate}"


def legacy_config(cfg: CampaignConfig) -> cc.ClaudeCodeConfig:
    """The config the shared env and stream helpers (claudecode.py) read."""
    arm, setting = cfg.arm_spec, cfg.setting
    return cc.ClaudeCodeConfig(
        model=arm.model, effort=cfg.effort, provider=arm.provider,
        auth_mode=arm.auth_mode, budget_usd=GUARD_USD[arm.model][1],
        wallclock_seconds=cfg.wallclock_seconds, isolation=cfg.isolation,
        gpu=setting.gpu, kit="minimal", labeling_enabled=False,
        openai_key="embeddings" if setting.embeddings else "none",
        denied_tools=cfg.denied_tools, notes=cfg.notes)


def egress_allow_hosts(cfg: "CampaignConfig") -> tuple[str, ...]:
    """Hosts the jail may CONNECT to at any time: PyPI (pip is permitted),
    the Hub's signed-URL CDNs (model files only, see netjail), and the model
    API for the subscription route (OpenRouter arms reach their model
    through the metering proxy on loopback)."""
    hosts = netjail.PYPI_HOSTS + netjail.HUB_CDN_HOSTS
    if cfg.arm_spec.auth_mode == "subscription":
        hosts += ("api.anthropic.com",)
    return hosts


def network_policy(cfg: "CampaignConfig") -> dict:
    return {
        "policy": ("own network namespace (bwrap --unshare-net); out only through the "
                   "harness: loopback proxies (model, embeddings), an egress proxy "
                   "(CONNECT by host) and a Hub proxy (models only). "
                   "WebSearch/WebFetch denied; no other host reachable."),
        "egress_locked": True,
        "egress_probe": None,
        "allow_hosts": list(egress_allow_hosts(cfg)),
        "hub": {"endpoint": "HF_ENDPOINT -> huggingface.co",
                "denied_path_prefixes": list(netjail.HUB_DENIED_PREFIXES)},
        "web_blocklist": None,
        "residuals": ["a model repo or PyPI package could carry data (every Hub path "
                      "and CONNECT host is logged)",
                      *(["the subscription OAuth token is in the jail env (Opus route)"]
                        if cfg.arm_spec.auth_mode == "subscription" else [])],
        "logs": ["network/egress.jsonl", "network/hub.jsonl", "network/egress_probe.json"],
    }


def labeling_config(task):
    """The Guided setting's labeling config: the default caps and teacher, the
    task's entity definition, and no state shared across runs (no label
    pool, no teacher cache), so replicates stay independent."""
    from agent import entity_definitions
    from agent.labeling.config import LabelingConfig

    return LabelingConfig(
        entity_definition=entity_definitions.labeling_text(task.domain),
        entity_definition_version=entity_definitions.ENTITY_DEFINITION_VERSION,
        label_pool_enabled=False, teacher_cache_enabled=False)


def cli_version() -> str | None:
    try:
        probe = subprocess.run([str(config.CAMPAIGN_CLAUDE_CODE_BIN), "--version"],
                               capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return probe.stdout.strip() or None


def preflight(cfg: CampaignConfig) -> str | None:
    """None when this node can run the arm; otherwise the reason."""
    if cfg.arm not in ARMS:
        return f"unknown arm {cfg.arm!r} (have {sorted(ARMS)})"
    arm, setting = cfg.arm_spec, cfg.setting
    if cfg.isolation not in ("bwrap", "none"):
        return f"unknown isolation {cfg.isolation!r}"
    if arm.auth_mode == "subscription" and cfg.isolation != "bwrap":
        return "subscription runs need isolation=bwrap (fresh HOME, no host config)"
    if not Path(config.CAMPAIGN_CLAUDE_CODE_BIN).is_file():
        return f"Claude Code binary missing at {config.CAMPAIGN_CLAUDE_CODE_BIN}"
    version = cli_version() or ""
    parsed = tuple(int(x) for x in version.split()[0].split(".")) if version[:1].isdigit() else ()
    if parsed < MIN_CC_VERSION:
        # onFailure:"block" (fail-closed hooks) needs 2.1.295; an older CLI
        # silently drops the whole settings object in -p mode.
        return f"Claude Code {version or '?'} is older than {'.'.join(map(str, MIN_CC_VERSION))}"
    key_env = ("CLAUDE_CODE_OAUTH_TOKEN" if arm.auth_mode == "subscription"
               else cc.PROVIDERS[arm.provider]["key_env"])
    if not os.environ.get(key_env):
        return f"{key_env} not set (load .env first)"
    if setting.embeddings and not os.environ.get("OPENAI_API_KEY"):
        return f"OPENAI_API_KEY not set (the {arm.setting} setting's embeddings proxy needs it)"
    if setting.labeling:
        from agent.labeling.config import LabelingConfig

        lab = LabelingConfig()
        for path in (lab.adl_python, lab.adl_script):
            if not Path(path).is_file():
                return f"labeling service needs {path}"
        if not os.environ.get(lab.api_key_env_var):
            return f"{lab.api_key_env_var} not set (the labeling teacher needs it)"
        missing = [p for p in GUIDED_SCRIPTS if not p.is_file()]
        if missing:
            return f"guided scripts missing: {missing}"
    python = config.agent_python()
    if not python.is_file():
        return f"agent interpreter missing: {python}"
    if cfg.isolation == "bwrap":
        reason = bwrap_preflight()
        if reason:
            return f"bwrap unavailable: {reason}"
        if setting.gpu:
            reason = gpu_preflight(python)
            if reason:
                return f"gpu requested but unusable: {reason}"
    try:
        task = workspace_mod.get_task(cfg.task_id)
        workspace_mod.load_inputs(task)
    except (FileNotFoundError, KeyError) as exc:
        return f"task not ready: {exc}"
    return None


# ---------------------------------------------------------------------------
# Agent-facing texts
# ---------------------------------------------------------------------------
def render_system_prompt(cfg: CampaignConfig, workspace: Path) -> str:
    setting = cfg.setting
    text = (PROMPTS / "system.md").read_text()
    for name, keep in (("free", setting.ml_allowed),
                       ("restricted", not setting.ml_allowed),
                       ("gpu", setting.gpu),
                       ("embeddings", setting.embeddings),
                       ("skills", setting.skills),
                       ("web", setting.web), ("noweb", not setting.web),
                       ("labeling", setting.labeling),
                       ("nolabeling", not setting.labeling)):
        text = skillindex.strip_blocks(text, name, keep)
    text = text.replace("{python}", str(config.agent_python()))
    index = workspace / "skills" / "INDEX.md"
    if setting.skills and index.is_file():
        text += "\n" + index.read_text()
    return text


def render_task_brief(task, workspace: Path, notes: str = "") -> str:
    from agent.entity_definitions import brief_text

    return (PROMPTS / "task_brief.md").read_text().format(
        task_label=task.domain,
        entity_definition=brief_text(task.domain),
        inventory=workspace_mod.inventory(workspace / "task"),
        notes=notes or "none",
    )


def render_submission_spec(task) -> str:
    return (PROMPTS / "SUBMISSION_SPEC.md").read_text().replace(
        "{comparison_rules}", (PROMPTS / "comparison_rules" / f"{task.domain}.md").read_text())


def _repo_file(path: Path) -> dict:
    p, root = Path(path).resolve(), Path(config.REPO_ROOT).resolve()
    return {"path": str(p.relative_to(root) if p.is_relative_to(root) else p),
            "sha256": workspace_mod.file_sha256(p)}


def _module_file(name: str) -> dict:
    import importlib
    return _repo_file(Path(importlib.import_module(name).__file__))


# The runner's own source, hashed per run.
RUNNER_MODULES = ("agent.campaign", "agent.claudecode", "agent.workspace",
                  "agent.capture.daemon", "agent.capture.proxy",
                  "agent.capture.reads",
                  "agent.capture.store", "agent.sandbox.spec",
                  "agent.sandbox.netjail", "agent.labeling.broker")


def prompt_sources(cfg: CampaignConfig, task) -> dict:
    """Where each frozen prompt file comes from. The frozen copies are
    RENDERED (templates plus per-domain or per-setting text), so their hashes
    match no file in the repo; these are the repo files they are built from."""
    return {
        "SUBMISSION_SPEC.md": {
            "template": _repo_file(PROMPTS / "SUBMISSION_SPEC.md"),
            "substituted": {"{comparison_rules}": _repo_file(
                PROMPTS / "comparison_rules" / f"{task.domain}.md")}},
        "claudecode_system_append.md": {
            "template": _repo_file(PROMPTS / "system.md"),
            "blocks_kept_for_setting": cfg.arm_spec.setting,
            "skills_index": (f"generated from {cfg.setting.skills_dir}/*/SKILL.md "
                             "(hashes in skills_sha256)" if cfg.setting.skills else None)},
        "claudecode_task_brief.md": {
            "template": _repo_file(PROMPTS / "task_brief.md"),
            "substituted": {"{entity_definition}": {
                "from": "agent.entity_definitions.brief_text(domain)",
                **_module_file("agent.entity_definitions")},
                "{inventory}": "workspace/task listing", "{notes}": "--notes"}},
        "kit.json": "written by build_workspace (marker, no template)",
        "claudecode_resume.md": {
            "template": _repo_file(PROMPTS / "resume_after_provider_error.md"),
            "frozen_only_if_used": "the user turn of a resume after a provider error"},
    }


def runner_sha256() -> dict:
    return {name: _module_file(name) for name in RUNNER_MODULES}


def build_workspace(cfg: CampaignConfig, task, workspace: Path) -> dict:
    """The task's visible inputs and the format checker (workspace.py), then
    the agent-facing texts over it."""
    info = workspace_mod.build_workspace(task, workspace)
    (workspace / "refs" / "task_brief.md").write_text(
        render_task_brief(task, workspace, cfg.notes))
    (workspace / "refs" / "SUBMISSION_SPEC.md").write_text(render_submission_spec(task))
    if cfg.setting.skills:
        shutil.copytree(config.AGENT_DIR / cfg.setting.skills_dir, workspace / "skills")
        (workspace / "skills" / "INDEX.md").write_text(
            skillindex.render_index(workspace / "skills"))
    if cfg.setting.labeling:
        for script in GUIDED_SCRIPTS:
            shutil.copyfile(script, workspace / "scripts" / script.name)
    marker_path = workspace / "refs" / "kit.json"
    marker = json.loads(marker_path.read_text())
    # Agent-visible: no campaign, arm or run names in here.
    marker.update(contract="phases-v1", profile=f"claudecode_{cfg.arm_spec.setting}",
                  action_log=False)
    marker_path.write_text(json.dumps(marker, indent=1))
    # Run-local package installs: a pip from the stdlib wheel into
    # work/pylibs, so the shared env stays read-only.
    import ensurepip
    import zipfile

    wheels = list((Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one bundled pip wheel, found {wheels}")
    pylibs = workspace / "work" / "pylibs"
    pylibs.mkdir(parents=True)
    with zipfile.ZipFile(wheels[0]) as wheel:
        wheel.extractall(pylibs)
    bindir = workspace / "work" / "bin"
    bindir.mkdir()
    (bindir / "pip").write_text('#!/bin/sh\nexec python -m pip "$@"\n')
    (bindir / "pip").chmod(0o755)
    info.update(profile=marker["profile"], contract="phases-v1",
                n_skills=len(list((workspace / "skills").glob("*/SKILL.md"))),
                package_installation="run_local")
    return info


# ---------------------------------------------------------------------------
# CLI and jail
# ---------------------------------------------------------------------------
def settings_json(hooks: dict | None = None) -> str:
    settings = {"autoMemoryEnabled": False, "fastMode": False}
    if hooks:
        settings["hooks"] = hooks
    return json.dumps(settings, separators=(",", ":"))


def build_argv(cfg: CampaignConfig, system_prompt: str, session_id: str,
               cli_budget_usd: float, hooks: dict | None = None) -> list[str]:
    """One invocation shape for every model and both auth routes."""
    lc = legacy_config(cfg)
    denied = ["--disallowed-tools", ",".join(cfg.denied_tools)] if cfg.denied_tools else []
    return [
        str(config.CAMPAIGN_CLAUDE_CODE_BIN),
        "-p",
        "--output-format", "stream-json", "--verbose",
        "--include-hook-events", "--forward-subagent-text",
        "--strict-mcp-config",
        "--permission-mode", "bypassPermissions",
        "--model", cc.qualified_model(lc),
        "--append-system-prompt", system_prompt,
        "--max-budget-usd", f"{cli_budget_usd:.2f}",
        "--session-id", session_id,
        "--tools", ",".join(cfg.tool_list),
        *denied,
        "--disable-slash-commands",
        "--setting-sources", "",
        "--settings", settings_json(hooks),
        "--effort", cfg.effort,
        "--autocompact", cfg.autocompact,
    ]


def jail_env(cfg: CampaignConfig, workspace: Path, state_dir: Path):
    """``(env, embeddings proxy, route)``; caches under $HOME/.cache, which
    the capture leaves out."""
    env, proxy, route = cc.agent_env(legacy_config(cfg), state_dir)
    home = Path(env["HOME"])
    work = workspace / "work"
    env.update(
        PIP_TARGET=str(work / "pylibs"), PYTHONPATH=str(work / "pylibs"),
        PIP_CACHE_DIR=str(home / ".cache" / "pip"),
        PIP_LOG=str(home / ".pip" / "install.log"),
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        HF_HOME=str(home / ".cache" / "huggingface"),
        # Long foreground jobs must not die at Claude Code's two-minute
        # default.
        BASH_DEFAULT_TIMEOUT_MS=str(30 * 60 * 1000),
        BASH_MAX_TIMEOUT_MS=str(cfg.wallclock_seconds * 1000),
    )
    env["PATH"] = f"{work / 'bin'}:{env['PATH']}"
    # Every request Claude Code makes goes to the arm's model: background
    # ("small fast") calls and subagents included, so no second model hides
    # in a run.
    model = cc.qualified_model(legacy_config(cfg))
    for var in ("ANTHROPIC_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "CLAUDE_CODE_SUBAGENT_MODEL"):
        env[var] = model
    return env, proxy, route


HOOK_SCRIPT = config.HOOK_SCRIPT
JAIL_SOCKET = "/capture/hook.sock"
JAIL_HOOK = "/capture/hook.py"


def capture_roots(workspace: Path, tmp_dir: Path, home: Path) -> list[Root]:
    """Snapshot roots and exclusions. Packages the agent installs
    (work/pylibs) and the pip / HF caches are covered by installs/."""
    return [
        Root("workspace", workspace, ("task/**", "work/pylibs/**")),
        Root("tmp", tmp_dir),
        Root("home", home, (".claude/projects/**/*.jsonl", ".cache/pip/**",
                            ".cache/huggingface/**",
                            # copies of .claude.json, which holds account details
                            ".claude/backups/**")),
    ]


def jail_spec(cfg: CampaignConfig, command: list[str], workspace: Path, state_dir: Path,
              tmp_dir: Path, socket_path: Path, env: dict,
              netlock: "netjail.NetLock | None", wrap: bool = True) -> BwrapSpec:
    ro_binds = python_runtime_roots(config.agent_env_bin().parent)
    ro_binds.append(Path(config.CAMPAIGN_CLAUDE_CODE_BIN))
    ro_overrides = [(HOOK_SCRIPT, Path(JAIL_HOOK))]
    rw_binds = [(socket_path, Path(JAIL_SOCKET))]
    if netlock is not None:
        ro_overrides.append((netjail.RELAY_SCRIPT, Path(netjail.JAIL_RELAY)))
        rw_binds.append((netlock.sock_dir, Path(netjail.JAIL_SOCK_DIR)))
        if wrap:
            command = netlock.wrap(command, str(config.agent_python()))
    return BwrapSpec(workspace=workspace.resolve(), state_dir=state_dir.resolve(),
                     ro_binds=ro_binds, env=env, command=command,
                     gpu=cfg.setting.gpu,
                     ro_inner=[(workspace / "task").resolve()],
                     ro_overrides=ro_overrides,
                     tmp_dir=tmp_dir.resolve(),
                     rw_binds=rw_binds,
                     unshare_net=netlock is not None)


def egress_probe(cfg: CampaignConfig, workspace: Path, state_dir: Path, tmp_dir: Path,
                 socket_path: Path, env: dict, netlock: "netjail.NetLock", out: Path) -> dict:
    """The probe runs in the same jail as the CLI (same binds, same env,
    same relay), with positive controls, so a dead network cannot pass."""
    jail_out = state_dir / "egress_probe.json"
    model_port = None
    base = env.get("ANTHROPIC_BASE_URL", "")
    if base.startswith("http://127.0.0.1:"):
        model_port = int(base.rsplit(":", 1)[1].split("/")[0])
    command = netlock.probe_command(str(config.agent_python()), str(jail_out), model_port)
    spec = jail_spec(cfg, command, workspace, state_dir, tmp_dir, socket_path, env, netlock,
                     wrap=False)
    try:
        proc = subprocess.run(spec.to_argv(), capture_output=True, text=True, timeout=180)
        result = (json.loads(jail_out.read_text()) if jail_out.is_file()
                  else {"blocked": False, "controls_ok": False, "result": "not run",
                        "stderr": proc.stderr[-2000:], "returncode": proc.returncode})
    except subprocess.TimeoutExpired:
        result = {"blocked": False, "controls_ok": False, "result": "probe timed out"}
    jail_out.unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1))
    return result


def read_roots(workspace: Path, tmp_dir: Path, home: Path) -> list[Root]:
    """Where the read watcher looks: the snapshot roots, task inputs
    INCLUDED (which inputs a call read is the point), installs and caches
    and the CLI's own state left out."""
    return [Root("workspace", workspace, ("work/pylibs/**",)),
            Root("tmp", tmp_dir),
            Root("home", home, (".cache/**", ".claude/**", ".pip/**"))]


def spawn(cfg: CampaignConfig, argv: list[str], workspace: Path, state_dir: Path,
          tmp_dir: Path, socket_path: Path, env: dict, stream_path: Path,
          log_path: Path, prompt: str, daemon: CaptureDaemon,
          metering: MeteringProxy | None = None,
          netlock: "netjail.NetLock | None" = None,
          timeout_s: float | None = None, append: bool = False) -> tuple[int, str]:
    """Run the CLI with the watchdog; a capture failure stops it.
    ``append`` continues the stream and stderr files (a resume)."""
    if cfg.isolation == "bwrap":
        spec = jail_spec(cfg, argv, workspace, state_dir, tmp_dir, socket_path, env, netlock)
        argv, popen_env = spec.to_argv(), None
    else:
        popen_env = env
    stopped: list[str] = []
    mode = "a" if append else "w"
    offset = stream_path.stat().st_size if append and stream_path.is_file() else 0
    with open(stream_path, mode) as stream, open(log_path, mode) as log:
        proc = subprocess.Popen(argv, cwd=str(workspace), env=popen_env,
                                stdin=subprocess.PIPE, stdout=stream, stderr=log,
                                text=True, start_new_session=True)

        def stop_cli(reason: str) -> None:
            # SIGTERM first: CC exits 143 without a new tool call or request
            stopped.append(reason)
            threading.Thread(target=_terminate, args=(proc,), daemon=True).start()

        daemon.on_failure = stop_cli
        wedged: list[str] = []

        def wedge_stop(reason: str) -> None:
            wedged.append(reason)
            threading.Thread(target=_terminate, args=(proc,), daemon=True).start()

        guard: list[str] = []
        if metering is not None:
            def guard_stop(reason: str) -> None:
                guard.append(reason)
                threading.Thread(target=_terminate, args=(proc,), daemon=True).start()
            metering.on_stop = guard_stop
        watchdog = StreamWatchdog(stream_path, daemon, wedge_s=WEDGE_SECONDS,
                                  on_wedge=wedge_stop)
        watchdog._offset = offset   # a resume's watchdog reads only its own events
        watchdog.start()
        try:
            proc.communicate(input=prompt,
                             timeout=cfg.wallclock_seconds if timeout_s is None else timeout_s)
            reason = ("completed" if proc.returncode == 0 else f"exit_{proc.returncode}")
        except subprocess.TimeoutExpired:
            _terminate(proc)
            proc.communicate()
            reason = "wallclock_exhausted"
        finally:
            watchdog.poll()
            watchdog.stop()
    if stopped or daemon.failure:
        reason = "recording_incomplete"
    elif guard:
        reason = "guard_stop"
    elif wedged:
        reason = "wedged"
    return proc.returncode, reason


def provider_error(stream_path: Path, offset: int = 0) -> dict | None:
    """The last result event after ``offset``, when the CLI ended on a
    provider server error (terminal_reason api_error, status none or 5xx);
    else None. Rate limits, auth and request errors (4xx) are not resumed."""
    if not stream_path.is_file():
        return None
    result = None
    with open(stream_path, "rb") as handle:
        handle.seek(offset)
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "result":
                result = event
    if not result or result.get("terminal_reason") != "api_error":
        return None
    status = result.get("api_error_status")
    if status is not None and not (isinstance(status, int) and status >= 500):
        return None
    return {k: result.get(k) for k in ("terminal_reason", "api_error_status", "result",
                                        "num_turns", "total_cost_usd", "duration_ms")}


def resume_argv(argv: list[str], session_id: str) -> list[str]:
    """The same invocation, continuing the session instead of starting it."""
    i = argv.index("--session-id")
    return argv[:i] + ["--resume", session_id] + argv[i + 2:]


def _terminate(proc: subprocess.Popen, grace_s: float = 30.0) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            return
        try:
            proc.wait(timeout=grace_s)
            return
        except subprocess.TimeoutExpired:
            continue


def agent_packages(python: Path, path: Path | None = None) -> str:
    """name==version lines of the agent env, or of a run-local target dir."""
    script = ("import importlib.metadata as md, sys\n"
              "paths = sys.argv[1:] or None\n"
              "dists = md.distributions(path=paths) if paths else md.distributions()\n"
              "print('\\n'.join(sorted({f\"{d.metadata['Name']}=={d.version}\" for d in dists})))")
    args = [str(python), "-I", "-c", script] + ([str(path)] if path else [])
    proc = subprocess.run(args, capture_output=True, text=True, timeout=120)
    return proc.stdout


def served_session(stream_path: Path) -> dict | None:
    """What the init event says the run actually got."""
    if not stream_path.is_file():
        return None
    with open(stream_path) as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "system" and event.get("subtype") == "init":
                return {k: event.get(k) for k in (
                    "tools", "agents", "skills", "slash_commands", "model",
                    "apiKeySource", "permissionMode", "claude_code_version",
                    "mcp_servers", "capabilities")}
    return None


def stream_events(stream_path: Path) -> dict:
    """Facts from the stream: rate-limit events by status, API retries,
    compactions, counts per event kind."""
    kinds: dict[str, int] = {}
    rate_limits: dict[str, int] = {}
    with open(stream_path) as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = "/".join(str(x) for x in (event.get("type"), event.get("subtype")) if x)
            kinds[kind] = kinds.get(kind, 0) + 1
            if event.get("type") == "rate_limit_event":
                info = event.get("rate_limit_info") or event
                status = str(info.get("status") or info.get("rateLimitType") or "unknown")
                rate_limits[status] = rate_limits.get(status, 0) + 1
    return {"rate_limits": rate_limits,
            "api_retries": sum(v for k, v in kinds.items() if "retry" in k),
            "compactions": sum(v for k, v in kinds.items() if "compact" in k),
            "kinds": dict(sorted(kinds.items()))}


def _update_manifest(run_dir: Path, **fields) -> None:
    path = run_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest.update(fields)
    path.write_text(json.dumps(manifest, indent=1))


def _update_network(run_dir: Path, **fields) -> None:
    path = run_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest.setdefault("config", {}).setdefault("network", {}).update(fields)
    path.write_text(json.dumps(manifest, indent=1))


def verify_inputs(task_dir: Path, inputs: dict) -> dict:
    """The read-only inputs still hash to the task's list (checked at the end)."""
    expected = {e["path"]: e["sha256"] for e in inputs["files"]}
    changed = sorted(p for p, sha in expected.items()
                     if not (task_dir / p).is_file()
                     or workspace_mod.file_sha256(task_dir / p) != sha)
    return {"n_files": len(expected), "changed": changed, "ok": not changed}


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------
def run_campaign(cfg: CampaignConfig, runs_root: Path | None = None) -> dict:
    reason = preflight(cfg)
    if reason:
        raise RuntimeError(f"campaign preflight failed: {reason}")
    started = time.time()
    arm, setting = cfg.arm_spec, cfg.setting
    lc = legacy_config(cfg)
    task = workspace_mod.get_task(cfg.task_id)
    task_inputs = workspace_mod.load_inputs(task)
    version = cli_version()

    router_key = os.environ.get("OPENROUTER_API_KEY", "")
    pricing = (cc.fetch_openrouter_pricing(arm.model, router_key)
               if arm.provider == "openrouter" and router_key else None)
    alert_usd, stop_usd = GUARD_USD[arm.model]
    scale = cc.budget_scale(pricing) if pricing else 1.0
    cli_budget = min(stop_usd * scale, cc.MAX_SCALED_BUDGET_USD)

    experiment = f"{cfg.campaign}-{cfg.arm}-{cfg.task_id}-r{cfg.replicate}"
    run_config = {
        "task_id": cfg.task_id, "system": "claudecode", "profile": "madilens_campaign",
        "campaign": {"id": cfg.campaign, "arm": cfg.arm, "replicate": cfg.replicate,
                     "run_key": cfg.replicate_key},
        "setting": {"name": arm.setting, **asdict(setting)},
        "claude_code_version": version,
        "claude_code_binary_sha256": workspace_mod.file_sha256(Path(config.CAMPAIGN_CLAUDE_CODE_BIN)),
        "model": arm.model, "provider": arm.provider, "auth_mode": arm.auth_mode,
        "effort": cfg.effort, "autocompact": cfg.autocompact,
        "context_window": CONTEXT_WINDOW[arm.model],
        "tools": list(cfg.tool_list), "denied_tools": list(cfg.denied_tools),
        "bundled_skills": "disabled (--disable-slash-commands)",
        "isolation": cfg.isolation, "gpu": setting.gpu,
        "pydi_available": False, "kit": "minimal", "self_check": "phases-v1, no advice",
        "agent_openai": lc.openai_key, "package_installation": "run_local",
        "guard": {"alert_usd": alert_usd, "stop_usd": stop_usd,
                  "enforced_by": ("metering proxy (estimate from list prices), cli "
                                  "--max-budget-usd as backstop" if arm.provider == "openrouter"
                                  else "cli --max-budget-usd (API-equivalent)"),
                  "cli_budget_usd": round(cli_budget, 2), "cli_budget_scale": round(scale, 3),
                  "wallclock_seconds": cfg.wallclock_seconds,
                  "wedge_seconds": WEDGE_SECONDS,
                  "exit_reasons": ["completed", "exit_<code>", "error_<subtype>",
                                   "wallclock_exhausted", "recording_incomplete",
                                   "guard_stop", "wedged"]},
        "rebuild_entrypoint": "work/rebuild.sh (required by refs/SUBMISSION_SPEC.md)",
        "network": network_policy(cfg),
        "labeling": (_labeling_manifest(task) if setting.labeling else None),
        "recording": {
            "capture": {"spec": SPEC, "store": "git", "hook_route": "command+unix-socket",
                        "roots": ["workspace", "tmp", "home"],
                        "reads": {"file": "capture/reads.jsonl", "via": "io_hook",
                                  "signal": "inotify IN_CLOSE_NOWRITE on workspace (task "
                                            "inputs included), tmp, home; any process; tagged "
                                            "with the tool calls open at that moment",
                                  "excluded": ["workspace/work/pylibs/**", "home/.cache/**",
                                               "home/.claude/**", "home/.pip/**",
                                               "**/__pycache__/**",
                                               "reads by the capture daemon's own snapshots"]},
                        "excluded": ["workspace/task/** (read-only inputs, hashed)",
                                     "workspace/work/pylibs/** (installs, see installs/)",
                                     "home/.cache/pip/**", "home/.cache/huggingface/**",
                                     "home/.claude/projects/**/*.jsonl (archived at the end)",
                                     "home/.claude/backups/** (account details)",
                                     "**/__pycache__/**", "credential files"]},
            "metering": {"harness_via": ("session" if arm.auth_mode == "subscription"
                                         else "proxy"),
                         "side_via": "embeddings proxy (agent_openai)" if setting.embeddings else None,
                         "price_table": (ledger.PRICE_TABLE["version"]
                                         if arm.auth_mode == "subscription"
                                         else "OpenRouter generation records"),
                         "provider_pin": PROVIDER_PIN.get(arm.model),
                         "model_roles": "all CC model roles set to the arm model"}},
        "inputs": {"source": "madibench", "root": str(task.root),
                   "madibench_checkout": layout.read_git_head(config.MADI_BENCH_ROOT.parent),
                   "input_list": _repo_file(workspace_mod.inputs_path(task)),
                   "transforms": "none", "read_only": cfg.isolation == "bwrap"},
        "steering": {"interventions": [], "follow_up_prompts": []},
    }
    run_dir = layout.create_run(experiment, run_config, runs_root=runs_root)
    dirs = layout.create_task_dirs(run_dir, task.task_id, domain=task.domain)

    build_info = build_workspace(cfg, task, dirs["workspace"])
    system_prompt = render_system_prompt(cfg, dirs["workspace"])
    layout.freeze_prompt(run_dir, "claudecode_system_append.md", system_prompt)
    prompt = (dirs["workspace"] / "refs" / "task_brief.md").read_text()
    layout.freeze_prompt(run_dir, "claudecode_task_brief.md", prompt)
    for name in ("SUBMISSION_SPEC.md", "kit.json"):
        layout.freeze_prompt(run_dir, name,
                             (dirs["workspace"] / "refs" / name).read_text())
    skills = {p.parent.name: workspace_mod.file_sha256(p)
              for p in sorted((dirs["workspace"] / "skills").glob("*/SKILL.md"))}
    _update_manifest(run_dir, skills_sha256=skills,
                     prompt_sources=prompt_sources(cfg, task), runner_sha256=runner_sha256())

    state_dir = dirs["task"] / "jail"
    home = state_dir / "home"
    home.mkdir(parents=True)
    tmp_dir = dirs["task"] / "tmp"
    tmp_dir.mkdir()
    env, proxy, route = jail_env(cfg, dirs["workspace"], state_dir)
    installs = dirs["task"] / "installs"
    installs.mkdir()
    (installs / "freeze_start.txt").write_text(agent_packages(config.agent_python()))

    # The daemon's socket lives on a short host path (AF_UNIX limit ~108
    # bytes); the jail sees it at JAIL_SOCKET.
    socket_path = Path(tempfile.mkdtemp(prefix="agdi-cap-")) / "hook.sock"
    token = secrets.token_hex(16)

    daemon = CaptureDaemon(dirs["task"] / "capture",
                           capture_roots(dirs["workspace"], tmp_dir, home),
                           socket_path, token)
    daemon.start()
    daemon.take_snapshot("initial")
    jailed = cfg.isolation == "bwrap"
    hooks = hook_settings(str(config.agent_python()),
                          JAIL_HOOK if jailed else str(HOOK_SCRIPT),
                          JAIL_SOCKET if jailed else str(socket_path), token)

    # OpenRouter arms: CC talks to the metering proxy with a per-run
    # placeholder key; the real key never enters the jail.
    metering = None
    if arm.provider == "openrouter":
        pin = PROVIDER_PIN.get(arm.model)
        metering = MeteringProxy(dirs["task"] / "metering", cc.solver_key(lc), arm.model, pin,
                                 endpoint_prices(arm.model, pin), alert_usd, stop_usd)
        env["ANTHROPIC_BASE_URL"] = metering.start()
        env["ANTHROPIC_API_KEY"] = metering.token

    # Network lock: proxies start now, the bridge is built from the final
    # env (every loopback URL in it), the probe runs in the real jail.
    netlock = None
    if jailed:
        net_dir = dirs["task"] / "network"
        netlock = netjail.NetLock(
            net_dir, Path(tempfile.mkdtemp(prefix="agdi-net-")),
            allow_hosts=egress_allow_hosts(cfg), blocked_terms=BLOCKED_URL_TERMS,
            open_calls=daemon.open_tool_ids)
        env.update(netlock.start(env))
        netlock.bridge_env(env)

    # Guided: the labeling service runs harness-side and answers the
    # file-protocol requests the agent's scripts/adl_label.py drops into
    # work/adl/ (the client blocks inside its Bash call while it waits).
    broker = None
    session_id = str(uuid.uuid4())
    argv = build_argv(cfg, system_prompt, session_id, cli_budget, hooks=hooks)
    stream_path = dirs["task"] / "claude_stream.jsonl"
    log_path = dirs["task"] / "claude_stderr.txt"
    proxy_stats = None
    watcher = None
    reads_summary = None
    resumes: list[dict] = []
    try:
        if setting.labeling:
            from agent.labeling.broker import LabelingBroker

            lab = labeling_config(task)
            broker = LabelingBroker(dirs["workspace"] / "work", lab,
                                    teacher_key=os.environ.get(lab.api_key_env_var, ""))
            broker.start()
        if netlock is not None:
            probe = egress_probe(cfg, dirs["workspace"], state_dir, tmp_dir, socket_path,
                                 env, netlock, dirs["task"] / "network" / "egress_probe.json")
            _update_network(run_dir, egress_probe=probe)
            if not (probe.get("blocked") and probe.get("controls_ok")):
                raise RuntimeError(f"egress probe not as intended: {probe}")
        watcher = ReadWatcher(dirs["task"] / "capture" / "reads.jsonl",
                              read_roots(dirs["workspace"], tmp_dir, home),
                              lambda: (daemon.open_tool_ids(), daemon.snapshotting)).start()
        cli_started = time.time()
        returncode, exit_reason = spawn(cfg, argv, dirs["workspace"], state_dir, tmp_dir,
                                        socket_path, env, stream_path, log_path, prompt,
                                        daemon, metering, netlock)
        offset = 0
        while exit_reason.startswith("exit_") and len(resumes) < MAX_RESUMES:
            error = provider_error(stream_path, offset)
            left = cfg.wallclock_seconds - (time.time() - cli_started)
            if error is None or left < RESUME_MIN_LEFT_S + RESUME_WAIT_S:
                break
            time.sleep(RESUME_WAIT_S)
            offset = stream_path.stat().st_size
            resume_prompt = (PROMPTS / "resume_after_provider_error.md").read_text()
            if not resumes:
                layout.freeze_prompt(run_dir, "claudecode_resume.md", resume_prompt)
            resumes.append({"n": len(resumes) + 1, "at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "after": error,
                "returncode_before": returncode, "stream_offset": offset,
                "prompt": "claudecode_resume.md"})
            returncode, exit_reason = spawn(
                cfg, resume_argv(argv, session_id), dirs["workspace"], state_dir, tmp_dir,
                socket_path, env, stream_path, log_path, resume_prompt, daemon, metering,
                netlock, timeout_s=left - RESUME_WAIT_S, append=True)
    finally:
        if watcher is not None:
            try:
                reads_summary = watcher.stop()
            except Exception as exc:  # noqa: BLE001
                reads_summary = {"available": False, "error": f"{type(exc).__name__}: {exc}"}
        if broker is not None:
            broker.stop()
        if metering is not None:
            metering.stop()
        if netlock is not None:
            netlock.stop()
            shutil.rmtree(netlock.sock_dir, ignore_errors=True)
        if proxy is not None:
            proxy_stats = proxy.stats
            proxy.stop()
        try:
            daemon.take_snapshot("final")
        except Exception as exc:  # noqa: BLE001
            daemon.fail(f"final snapshot: {exc}")
        daemon.stop()
        socket_path.parent.rmdir()

    metadata: dict = {
        "task_id": cfg.task_id, "system": "claudecode",
        "campaign": run_config["campaign"], "setting": arm.setting,
        "claude_code_version": version, "session_id": session_id,
        "model": arm.model, "effort": cfg.effort, "provider": arm.provider,
        "auth_mode": arm.auth_mode, "isolation": cfg.isolation, "gpu": setting.gpu,
        "kit": "minimal", "tools_requested": list(cfg.tool_list),
        "denied_tools": list(cfg.denied_tools), "pydi_available": False,
        "labeling_enabled": setting.labeling, "returncode": returncode,
        "resumes": resumes,
        "network": netlock.summary() if netlock is not None else None,
        "workspace_build": build_info, "skills_sha256": skills,
        "openai_key_exposed": env.get("OPENAI_API_KEY") not in (
            None, agent_openai.PLACEHOLDER_KEY),
        "archive_errors": [],
        **agent_openai.record(lc.openai_key, route, proxy_stats),
    }

    def guarded(key, fn):
        try:
            metadata[key] = fn()
        except Exception as exc:  # noqa: BLE001
            metadata["archive_errors"].append(f"{key}: {type(exc).__name__}: {exc}")

    guarded("stream", lambda: cc.read_stream(stream_path))
    result = (metadata.get("stream") or {}).get("result") or {}
    metadata["exit_reason"] = cc.derive_exit_reason(exit_reason, result)
    metadata["is_error"] = bool(result.get("is_error")) if result else None
    metadata["n_turns"] = result.get("num_turns")
    if resumes:
        # the stream's last result event covers the last segment only; the
        # earlier segments' results are in resumes[*].after, the ledger
        # (proxy or session archive) covers every request
        metadata["result_scope"] = "last_segment"
    guarded("session", lambda: served_session(stream_path))
    guarded("stream_events", lambda: stream_events(stream_path))
    served_tools = set((metadata.get("session") or {}).get("tools") or ())
    metadata["tools_match"] = served_tools == set(cfg.tool_list) if served_tools else None
    if broker is not None:
        # Teacher spend per request (the service's ledger); the per-call
        # teacher rows are in work/adl/runs/*/ (the labeling code's own logs).
        guarded("labeling", broker.summary)
    guarded("submission", lambda: cc._copy_submission(dirs))
    guarded("self_check", lambda: cc._self_check(dirs["workspace"]))
    guarded("inputs_verified", lambda: verify_inputs(dirs["workspace"] / "task",
                                                     task_inputs))

    # Recording: the session archive, the request ledger (Opus via the
    # session files), the installs, the capture summary (metadata.recording).
    guarded("session_archive", lambda: ledger.archive_session(
        home, dirs["task"] / "claude_session"))
    if arm.auth_mode == "subscription":
        guarded("metering", lambda: ledger.write_ledger(
            dirs["task"], ledger.build_ledger(dirs["task"] / "claude_session"),
            result.get("usage")))
    elif metering is not None:
        guarded("metering", lambda: ledger.write_ledger(
            dirs["task"], metering.finalize(), result.get("usage"), via="proxy"))
        metadata["guard"] = {"estimated_usd": round(metering.estimated_usd, 4),
                             "alert_usd": alert_usd, "stop_usd": stop_usd,
                             "alerted": metering.alerted, "stopped": metering.stopped,
                             "provider_pin": metering.provider,
                             "requests": metering.n_requests}
    guarded("installs", lambda: _record_installs(installs, dirs["workspace"], home))
    n_calls = (metadata.get("stream") or {}).get("n_tool_calls")
    recording = daemon.summary(stream_tool_calls=n_calls)
    recording.update(cc_version=version, stream={"files": [stream_path.name]},
                     session_archive=metadata.get("session_archive"), reads=reads_summary)
    guarded("store_gc", daemon.store.gc)
    recording["store_bytes_after_gc"] = daemon.store.store_bytes()
    (dirs["task"] / "capture" / "summary.json").write_text(json.dumps(recording, indent=1))
    metadata["recording"] = recording
    if not recording["complete"]:
        metadata["exit_reason"] = "recording_incomplete"
    metadata["terminal"] = {"excluded": metadata["exit_reason"] == "recording_incomplete"}

    cli_cost = result.get("total_cost_usd")
    computed = cc.real_cost(result.get("usage") or {}, pricing or {})
    metadata["cost_usd_cli"] = cli_cost
    metadata["cost_usd_real"] = computed
    metadata["cost_usd"] = computed if computed is not None else cli_cost
    metadata["pricing"] = pricing
    (dirs["task"] / "costs.json").write_text(json.dumps({
        "cost_usd_cli": cli_cost, "cost_usd_real": computed,
        "cost_basis": ("api_equivalent" if arm.auth_mode == "subscription"
                       else "token_count_x_list_price"),
        "usage": result.get("usage"), "modelUsage": result.get("modelUsage"),
        "embeddings_spend_usd": (metadata.get("embeddings_proxy") or {}).get("spend_usd"),
        "labeling_spend_usd": (metadata.get("labeling") or {}).get("teacher_spend_usd"),
    }, indent=2))
    metadata["wall_seconds"] = round(time.time() - started, 1)
    metadata["submission_ready"] = bool((metadata.get("self_check") or {}).get("ok"))
    (dirs["task"] / "metadata.json").write_text(json.dumps(metadata, indent=1, default=str))
    return metadata


def _labeling_manifest(task) -> dict:
    lab = labeling_config(task)
    return {"service": "committee-guided LLM labeling (ADL active_learning_ml.py, "
                       "harness-side broker)",
            "teacher_model": lab.teacher_model,
            "entity_definition_version": lab.entity_definition_version,
            "label_pool": lab.label_pool_enabled, "teacher_cache": lab.teacher_cache_enabled,
            "caps": {"max_invocations": lab.max_invocations,
                     "max_target_size": lab.max_target_size,
                     "max_teacher_usd": lab.max_teacher_usd,
                     "max_parallel_requests": lab.max_parallel_requests},
            "client_scripts": {p.name: workspace_mod.file_sha256(p) for p in GUIDED_SCRIPTS}}


def _record_installs(installs: Path, workspace: Path, home: Path) -> dict:
    pylibs = workspace / "work" / "pylibs"
    (installs / "freeze_end.txt").write_text(agent_packages(config.agent_python()))
    run_local = agent_packages(config.agent_python(), pylibs)
    (installs / "pylibs_end.txt").write_text(run_local)
    log = home / ".pip" / "install.log"
    if log.is_file():
        shutil.copyfile(log, installs / "pip_install.log")
    return {"run_local_packages": len(run_local.split()), "pip_log": log.is_file()}


def main(argv: list[str] | None = None) -> int:
    """`python -m agent --arm D-GLM --task companies_base --replicate 1`"""
    import argparse

    p = argparse.ArgumentParser(prog="python -m agent",
                                description="One Claude Code run on one MaDI-Bench task.")
    p.add_argument("--arm", required=True, choices=sorted(ARMS),
                   help="D (Default) or G (Guided), and the model: OPUS, SOL, GLM")
    p.add_argument("--task", required=True,
                   help="a MaDI-Bench task, <domain>_<tier>: companies_base, games_base, "
                        "music_base, papers_base, products_base")
    p.add_argument("--campaign", default="",
                   help="the first part of the experiment folder's name (default: <task>_2611, the form "
                        "MaDI-Lens's blinding masks)")
    p.add_argument("--replicate", type=int, required=True)
    p.add_argument("--effort", default="medium",
                   choices=("low", "medium", "high", "xhigh", "max"))
    p.add_argument("--tools", default=None,
                   help="comma list; default: the setting's list")
    p.add_argument("--wallclock-hours", type=float, default=24.0)
    p.add_argument("--isolation", default="bwrap", choices=("bwrap", "none"))
    p.add_argument("--runs-root", type=Path, default=None)
    args = p.parse_args(argv)
    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        load_dotenv(config.REPO_ROOT / ".env")
    cfg = CampaignConfig(arm=args.arm, task_id=args.task, campaign=args.campaign,
                         replicate=args.replicate, effort=args.effort,
                         tools=(tuple(t for t in args.tools.split(",") if t)
                                if args.tools is not None else None),
                         wallclock_seconds=int(args.wallclock_hours * 3600),
                         isolation=args.isolation)
    metadata = run_campaign(cfg, runs_root=args.runs_root)
    print(json.dumps({k: metadata.get(k) for k in (
        "exit_reason", "cost_usd", "submission_ready", "tools_match")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
