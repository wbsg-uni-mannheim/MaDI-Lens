"""The run folder.

<runs root>/<experiment>/<UTC run id>/       created with mkdir(exist_ok=False)
├── manifest.json                          versions, config, prompt hashes
├── prompts/                               frozen copies of the prompts the agent received
├── tasks_map.json                         task folder name -> task id
└── tasks/<domain>/
    ├── workspace/                         the agent's world (task inputs, refs, scripts, work, submission)
    ├── submission/                        a copy of workspace/submission after the run
    └── ...                                claude_stream.jsonl, capture/, metering/, network/, installs/,
                                           metadata.json, costs.json
"""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

from agent import config

RUN_SCHEMA_VERSION = 1


def _utc_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def create_run(
    experiment: str,
    run_config: dict,
    runs_root: Path | None = None,
) -> Path:
    """Create <runs root>/<experiment>/<UTC id>/ with its manifest.
    Collisions within the same second get a numeric suffix."""
    # resolve(): a RELATIVE runs_root breaks every subprocess that combines
    # stored paths with a different cwd
    root = (runs_root or config.RUNS_ROOT).resolve() / experiment
    root.mkdir(parents=True, exist_ok=True)
    run_id = _utc_run_id()
    run_dir = root / run_id
    suffix = 0
    while True:
        try:
            run_dir.mkdir(exist_ok=False)
            break
        except FileExistsError:
            suffix += 1
            run_dir = root / f"{run_id}-{suffix}"
    (run_dir / "prompts").mkdir()
    (run_dir / "tasks").mkdir()
    write_manifest(run_dir, experiment, run_config)
    return run_dir


def _package_versions() -> dict:
    import importlib.metadata as md

    versions: dict[str, str | None] = {"python": platform.python_version()}
    for package in ("pandas", "numpy"):
        try:
            versions[package] = md.version(package)
        except md.PackageNotFoundError:
            versions[package] = None
    return versions


# The agent trains in its own environment, not in the harness's: its ML stack
# is recorded per run.
AGENT_ENV_PACKAGES = ("torch", "transformers", "accelerate",
                      "huggingface-hub", "ditto-modern")


def _agent_env_versions() -> dict | None:
    """The ML stack of the environment the agent ran on."""
    import subprocess

    python = config.agent_python()
    if not python.is_file():
        return None
    # importlib.metadata reads dist-info without importing the package, so
    # this stays subsecond even with torch in the list. ditto_modern is a
    # vendored copy with no dist-info, so it is pinned by content hash rather
    # than by a version it does not have.
    script = (
        "import importlib.metadata as md, json, hashlib, pathlib, sysconfig\n"
        f"pkgs = {list(AGENT_ENV_PACKAGES)!r}\n"
        "out = {}\n"
        "for p in pkgs:\n"
        "    try:\n"
        "        out[p] = md.version(p)\n"
        "    except md.PackageNotFoundError:\n"
        "        out[p] = None\n"
        "if out.get('ditto-modern') is None:\n"
        "    mod = pathlib.Path(sysconfig.get_paths()['purelib']) / 'ditto_modern'\n"
        "    if mod.is_dir():\n"
        "        h = hashlib.sha256()\n"
        "        for f in sorted(mod.rglob('*.py')):\n"
        "            h.update(f.name.encode() + f.read_bytes())\n"
        "        out['ditto-modern'] = 'sha256:' + h.hexdigest()[:16]\n"
        "print(json.dumps(out))"
    )
    try:
        proc = subprocess.run([str(python), "-c", script],
                              capture_output=True, text=True, timeout=30)
        return json.loads(proc.stdout) if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def read_git_head(repo_root: Path) -> dict:
    """Pin a checkout's commit by plain-file reads of .git/HEAD (+ the ref it
    names, falling back to packed-refs), without running git."""
    git = repo_root / ".git"
    result: dict = {"commit": None, "ref": None}
    try:
        head = (git / "HEAD").read_text().strip()
    except OSError:
        return result
    if not head.startswith("ref:"):
        result["commit"] = head or None   # detached HEAD
        return result
    ref = head.split(":", 1)[1].strip()
    result["ref"] = ref
    try:
        result["commit"] = (git / ref).read_text().strip() or None
        return result
    except OSError:
        pass
    try:
        for line in (git / "packed-refs").read_text().splitlines():
            line = line.strip()
            if line.endswith(ref) and not line.startswith(("#", "^")):
                result["commit"] = line.split(" ", 1)[0]
                break
    except OSError:
        pass
    return result


def write_manifest(run_dir: Path, experiment: str, run_config: dict) -> Path:
    manifest = {
        "schema_version": RUN_SCHEMA_VERSION,
        "experiment": experiment,
        "run_id": run_dir.name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "harness": "madilens-agent",
        "versions": _package_versions(),
        "agent_env_versions": _agent_env_versions(),
        "config": run_config,
        "prompt_sha256": {},  # filled by the runner when prompts are frozen
    }
    path = run_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=1))
    return path


def freeze_prompt(run_dir: Path, name: str, text: str) -> str:
    """Copy a prompt into the run and record its hash in the manifest."""
    sha = hashlib.sha256(text.encode()).hexdigest()
    (run_dir / "prompts" / name).write_text(text)
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["prompt_sha256"][name] = sha
    manifest_path.write_text(json.dumps(manifest, indent=1))
    return sha


def anon_task_dir_name(run_dir: Path, domain: str) -> str:
    """Agent-visible folder name WITHOUT the tier (`pwd` in the workspace
    must not reveal easy/medium/hard): the domain, with an enumeration suffix
    on collision; the mapping lives in tasks_map.json."""
    base = domain
    name = base
    counter = 1
    while (run_dir / "tasks" / name).exists():
        counter += 1
        name = f"{base}-{counter}"
    return name


def _record_task_mapping(run_dir: Path, dir_name: str, task_id: str) -> None:
    path = run_dir / "tasks_map.json"
    mapping = json.loads(path.read_text()) if path.exists() else {}
    mapping[dir_name] = task_id
    path.write_text(json.dumps(mapping, indent=1))


def create_task_dirs(run_dir: Path, task_id: str,
                     domain: str | None = None) -> dict[str, Path]:
    dir_name = anon_task_dir_name(run_dir, domain or task_id.rsplit("_", 1)[0])
    task_dir = run_dir / "tasks" / dir_name
    dirs = {
        "task": task_dir,
        "workspace": task_dir / "workspace",
        "submission": task_dir / "submission",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=False)
    _record_task_mapping(run_dir, dir_name, task_id)
    return dirs
