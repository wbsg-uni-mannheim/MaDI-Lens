"""The agent's workspace: the task's visible input files and the format checker.

    workspace/
    ├── task/input/...   the visible input files of the MaDI-Bench task (read-only)
    ├── refs/            task_brief.md, SUBMISSION_SPEC.md, kit.json (written by campaign.py)
    ├── scripts/         self_check.py (+ the labeling client and its helpers in the Guided setting)
    ├── skills/          the Guided setting's skill files and their INDEX.md
    ├── work/            the agent's scratch space
    └── submission/      the deliverables

The visible files are an allowlist: tasks/<task>.json names each file with its hash, as the runs of the paper
received them. Everything else in the task folder (the labeled entity matching pairs, the fusion validation and
test sets, the schema matching gold, reference solutions) stays outside the workspace.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from agent import config

DOMAINS = ("companies", "games", "music", "products", "papers")
TIERS = ("base", "easy", "medium", "hard")
_CHUNK = 1 << 20


@dataclass(frozen=True)
class TaskSpec:
    domain: str
    tier: str
    root: Path

    @property
    def task_id(self) -> str:
        return f"{self.domain}_{self.tier}"


def get_task(task_id: str, root: Path | None = None) -> TaskSpec:
    """One task from MaDI-Bench's own folders (``<domain>/<tier>``)."""
    domain, _, tier = task_id.rpartition("_")
    if domain not in DOMAINS or tier not in TIERS:
        raise KeyError(task_id)
    task_root = (root or config.MADI_BENCH_ROOT) / domain / tier
    if not task_root.is_dir():
        raise FileNotFoundError(f"MaDI-Bench task dir missing: {task_root}")
    return TaskSpec(domain=domain, tier=tier, root=task_root)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def inputs_path(task: TaskSpec) -> Path:
    return config.TASKS / f"{task.task_id}.json"


def load_inputs(task: TaskSpec) -> dict:
    """The task's visible input files: {"task_id", "files": [{"path", "sha256", "size"}]}."""
    path = inputs_path(task)
    if not path.is_file():
        raise FileNotFoundError(f"no input list for {task.task_id} at {path}")
    inputs = json.loads(path.read_text())
    if inputs.get("task_id") != task.task_id:
        raise ValueError(f"{path} is for {inputs.get('task_id')}, not {task.task_id}")
    return inputs


def inventory(task_dir: Path) -> str:
    lines = []
    for path in sorted(task_dir.rglob("*")):
        if path.is_file():
            size = path.stat().st_size
            lines.append(f"- task/{path.relative_to(task_dir).as_posix()} ({size:,} bytes)")
    return "\n".join(lines)


def copy_inputs(task: TaskSpec, dest: Path, inputs: dict) -> dict:
    """Copy the listed files into ``dest`` (the workspace's task/), check each copy's hash, and make the files and
    folders read-only (with writable folders the read-only files could be unlinked and replaced)."""
    dest.mkdir(parents=True, exist_ok=False)
    copied = []
    for entry in inputs["files"]:
        src = task.root / entry["path"]
        target = dest / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        sha = file_sha256(target)
        if sha != entry["sha256"]:
            raise ValueError(f"{entry['path']}: copied hash {sha} is not the listed {entry['sha256']} "
                             f"(the MaDI-Bench checkout differs from the one the runs used)")
        target.chmod(0o444)
        copied.append({"path": entry["path"], "sha256": sha, "size": target.stat().st_size})
    for dirpath in sorted((p for p in dest.rglob("*") if p.is_dir()), reverse=True):
        dirpath.chmod(0o555)
    dest.chmod(0o555)
    return {"task_id": task.task_id, "dest": str(dest), "n_copied": len(copied), "copied": copied}


def build_workspace(task: TaskSpec, workspace: Path) -> dict:
    """The task's inputs, the folders, the format checker and the base kit marker in an existing, empty workspace
    folder."""
    from agent.entity_definitions import ENTITY_DEFINITION_VERSION, brief_text, definition_sha256

    brief_text(task.domain)   # a domain without an entity definition must not build at all
    inputs = copy_inputs(task, workspace / "task", load_inputs(task))
    for sub in ("refs", "scripts", "work", "submission"):
        (workspace / sub).mkdir(exist_ok=True)
    target = workspace / "scripts" / "self_check.py"
    shutil.copyfile(config.KIT_SCRIPTS / "self_check.py", target)
    target.chmod(0o755)
    # refs/kit.json tells scripts/self_check.py what this workspace was given
    (workspace / "refs" / "kit.json").write_text(
        json.dumps({"kit": "minimal", "action_log": False, "advice": False}, indent=1))
    return {
        "inputs": inputs,
        "entity_definition_version": ENTITY_DEFINITION_VERSION,
        "entity_definition_sha256": definition_sha256(task.domain),
        "kit": "minimal",
        "n_scripts": 1,
        "advice": False,
    }
