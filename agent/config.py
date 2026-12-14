"""Paths of the agent harness. Every path can be set by an environment variable:

  MADI_BENCH_ROOT   MaDI-Bench's task folders, <root>/<domain>/<tier>/ (default: <repo>/MaDI-Bench/use cases)
  CLAUDE_CODE_BIN   the Claude Code binary (the runs used version 2.1.308; default: where
                    `npm install --prefix vendor/claude-code @anthropic-ai/claude-code@2.1.308` puts it)
  AGENT_ENV         the agent's Python environment, the one its shell sees (default: <repo>/.venv-agent);
                    agent/agent_env.txt lists its packages as the runs had them
  ADL_SCRIPT        the labeling script the labeling service runs (Guided setting; default:
                    agent/labeling/adl/active_learning_ml.py, Automatic-data-labeling's committee labeling script)
  ADL_PYTHON        the Python environment that runs it (default: <AGENT_ENV>/bin/python)
  AGENT_RUNS_ROOT   where new runs are written (default: <repo>/agent_runs)
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_DIR = Path(__file__).resolve().parent


def _path_from_env(var: str, default: Path) -> Path:
    """An absolute path; symlinks are kept (a venv's bin/python is one, and resolving it would leave the venv)."""
    value = os.environ.get(var)
    return Path(os.path.abspath(os.path.expanduser(value))) if value else default


MADI_BENCH_ROOT = _path_from_env("MADI_BENCH_ROOT", REPO_ROOT / "MaDI-Bench" / "use cases")
CAMPAIGN_CLAUDE_CODE_BIN = _path_from_env(
    "CLAUDE_CODE_BIN",
    REPO_ROOT / "vendor" / "claude-code" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
AGENT_ENV_ROOT = _path_from_env("AGENT_ENV", REPO_ROOT / ".venv-agent")
ADL_SCRIPT = _path_from_env("ADL_SCRIPT", AGENT_DIR / "labeling" / "adl" / "active_learning_ml.py")
ADL_PYTHON = _path_from_env("ADL_PYTHON", AGENT_ENV_ROOT / "bin" / "python")
RUNS_ROOT = _path_from_env("AGENT_RUNS_ROOT", REPO_ROOT / "agent_runs")

PROMPTS = AGENT_DIR / "prompts"
KIT_SCRIPTS = AGENT_DIR / "kit"
SKILLS_GUIDED = AGENT_DIR / "skills_guided"
TASKS = AGENT_DIR / "tasks"
HOOK_SCRIPT = AGENT_DIR / "capture" / "hook.py"

# OpenRouter provider pin for the DeepSeek teacher (labeling/teacher_chat.py; labeling/proxy.py keeps its own copy).
OPENROUTER_DEEPSEEK_PROVIDER_PIN = {
    "order": ["DeepInfra", "Novita"],
    "allow_fallbacks": False,
}


def agent_env_bin() -> Path:
    """bin/ of the agent's environment."""
    return AGENT_ENV_ROOT / "bin"


def agent_python() -> Path:
    return agent_env_bin() / "python"
