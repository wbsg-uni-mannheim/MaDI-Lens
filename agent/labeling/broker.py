"""Harness-side labeling broker daemon.

Watches ``<work>/adl/requests/`` for request JSONs the agent's workspace
client drops, and for each: validates + clamps, executes ADL (or a caller-
supplied executor, for tests), writes a response JSON. Runs as a background
thread over the run; quota and the teacher side-budget are enforced
across the whole run.

Request schema (agent-written): {
  "id": "<uuid>", "left_csv", "right_csv",         # workspace-relative paths
  "embeddings_dir", "left_emb", "right_emb",       # workspace-relative
  "left_schema_map": {...}, "right_schema_map": {...},  # shared field maps
  "target_size": int, "target_positives": int, "run_name": str
}
Response schema (broker-written): {
  "id", "ok": bool, "labels_csv": <path>|null, "n_labeled", "n_positive",
  "embeddings": {
    "left": {"csv", "npy", "n_rows", "id_column"},
    "right": {"csv", "npy", "n_rows", "id_column"}
  }|null,
  "cost_usd", "error": str|null, "invocation": int,
  "quota": {"invocations_used", "invocations_left", "max_invocations",
            "quota_refunds_used", ...}   # also standing in <name>/quota.json
}
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from agent.labeling.config import LabelingConfig
from agent.labeling.label_pool import LabelPool, LabelPoolSelection

_RESERVED_SCHEMA_FIELDS = {
    "__rid", "pair_id", "label", "is_hard_negative", "rid1", "rid2", "similarity",
}


# How many harness-side failures may be refunded per run. Bounded so a
# pair that fails forever cannot spend the whole teacher budget retrying.
_MAX_QUOTA_REFUNDS = 3


class RequestError(Exception):
    """A labeling request is malformed or violates a hard cap."""


_RUN_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def safe_run_name(request: dict, rid: str) -> str:
    """A unique, traversal-safe run-dir name. The agent's run_name is a
    LABEL, not a key — always suffix the request id so two requests sharing a
    run_name get distinct dirs (colliding run_names would overwrite prior
    outputs)."""
    name = str(request.get("run_name") or "")
    if not _RUN_NAME.match(name) or name == rid:
        return rid
    return f"{name}-{rid}"


def ensure_inside_workspace(workspace: Path, rel: str, field: str) -> None:
    """Reject agent-supplied paths that escape the workspace. The brokers run
    harness-side with full filesystem access — without this check they are a
    confused deputy the agent could point at gold or the timeline."""
    resolved = (workspace / rel).resolve()
    if not resolved.is_relative_to(workspace.resolve()):
        raise RequestError(f"{field} escapes the workspace: {rel!r}")


@dataclass
class BrokerState:
    invocations: int = 0
    # Outcome counters: `invocations` alone would count fire-and-abandon
    # requests. completed =
    # executor returned with the request file still present; abandoned = the
    # agent deleted its request file (the sanctioned abandon path) mid-flight.
    completed: int = 0
    abandoned: int = 0
    reused: int = 0
    quota_refunds: int = 0
    teacher_spend_usd: float = 0.0
    processed_ids: set = field(default_factory=set)
    ledger: list = field(default_factory=list)


def validate_and_clamp(request: dict, cfg: LabelingConfig, state: BrokerState,
                       workspace: Path | None = None,
                       enforce_quota: bool = True) -> dict:
    """Return the clamped, safe parameter set — or raise RequestError."""
    if enforce_quota and state.invocations >= cfg.max_invocations:
        raise RequestError(
            f"labeling quota exhausted ({cfg.max_invocations} invocations/episode)"
        )
    if enforce_quota and state.teacher_spend_usd >= cfg.max_teacher_usd:
        raise RequestError(
            f"teacher side-budget exhausted (${cfg.max_teacher_usd:.2f})"
        )
    for key in ("left_csv", "right_csv", "embeddings_dir", "left_emb", "right_emb"):
        if not request.get(key):
            raise RequestError(f"missing required field: {key}")
    if workspace is not None:
        for key in ("left_csv", "right_csv"):
            ensure_inside_workspace(workspace, str(request[key]), key)
        for key in ("left_emb", "right_emb"):
            ensure_inside_workspace(
                workspace,
                str(Path(str(request["embeddings_dir"])) / str(request[key])),
                key,
            )
    for side in ("left", "right"):
        smap = request.get(f"{side}_schema_map") or {}
        if not isinstance(smap, dict):
            raise RequestError(f"{side}_schema_map must be an object")
        for target, source in smap.items():
            target = str(target).strip()
            if not target:
                raise RequestError(
                    f"{side}_schema_map contains an empty target field")
            if target.startswith("__") or target.lower() in _RESERVED_SCHEMA_FIELDS:
                raise RequestError(
                    f"{side}_schema_map uses reserved target field {target!r}")
            if not isinstance(source, str) or not source.strip():
                raise RequestError(
                    f"{side}_schema_map target {target!r} must map to a "
                    "non-empty source column name")
        if "id" not in smap:
            raise RequestError(f"{side}_schema_map must map the 'id' field")

    target_size = min(int(request.get("target_size", 1000)), cfg.max_target_size)
    max_pos = int(target_size * cfg.max_positive_fraction)
    target_positives = min(int(request.get("target_positives", max_pos)), max_pos)
    # Agent-tunable ADL knobs, clamped to safe bounds;
    # absent fields fall back to the harness defaults.
    seed_size = min(max(10, int(request.get("seed_size", cfg.seed_size))),
                    cfg.max_seed_size)
    seed_positives = min(
        max(2, int(request.get("seed_positives", cfg.seed_positives))),
        cfg.max_seed_positives, max(2, seed_size // 2))
    faiss_k = min(max(cfg.min_faiss_k,
                      int(request.get("faiss_k", cfg.default_faiss_k))),
                  cfg.max_faiss_k)
    labels_per_iteration = min(
        max(50, int(request.get("labels_per_iteration", 500))),
        cfg.max_labels_per_iteration)
    return {
        "target_size": max(4, target_size),
        "target_positives": max(1, target_positives),
        "llm_concurrency": cfg.max_llm_concurrency,
        "max_iterations": cfg.max_iterations,
        "seed_size": seed_size,
        "seed_positives": seed_positives,
        "faiss_k": faiss_k,
        "labels_per_iteration": labels_per_iteration,
    }


# ADL calls load_dotenv() at startup; python-dotenv walks UP from the SCRIPT
# file's directory (not cwd), and the ADL checkout sits inside this repo, so
# the walk reaches the root .env with the real keys — verified empirically; a
# cwd sentinel .env does NOT stop it. This shim neuters load_dotenv before
# ADL imports it, then runs the script unchanged.
# The entity definition reaches ADL's teacher from OUTSIDE the ADL checkout:
# ADL builds its system prompt inside _label_pair with
# no flag for extra instructions, so the launcher wraps the OpenAI chat call
# in the subprocess and appends the sentence to every system message. The
# text arrives through the scoped env; ADL's code is untouched; the sentence
# is also written into the run dir as an artifact.
ENTITY_DEFINITION_PATCH = (
    "import os\n"
    "_defn = os.environ.get('AGENTICDI_ENTITY_DEFINITION', '').strip()\n"
    "if _defn:\n"
    "    import openai.resources.chat.completions as _cc\n"
    "    _orig_create = _cc.Completions.create\n"
    "    def _create(self, *a, **k):\n"
    "        m = k.get('messages')\n"
    "        if isinstance(m, list) and m and isinstance(m[0], dict) \\\n"
    "                and m[0].get('role') == 'system':\n"
    "            head = dict(m[0])\n"
    "            head['content'] = (str(head.get('content') or '').rstrip()\n"
    "                               + ' ENTITY DEFINITION FOR THIS TASK: '\n"
    "                               + _defn)\n"
    "            k['messages'] = [head] + list(m[1:])\n"
    "        return _orig_create(self, *a, **k)\n"
    "    _cc.Completions.create = _create\n"
)
DOTENV_SHIM = (
    "import dotenv, runpy, sys\n"
    "dotenv.load_dotenv = lambda *a, **k: False\n"
    + ENTITY_DEFINITION_PATCH
    + "sys.argv = sys.argv[1:]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


def _schema_map_arg(request: dict, side: str, run_dir: Path) -> str:
    """Write the schema map to a file and pass ADL the PATH.

    ADL sniffs this argument with Path(raw).exists(), and on Linux exists()
    on a string over 255 bytes RAISES ENAMETOOLONG instead of returning
    False; a 14-attribute map serializes to ~450 bytes, so every labeling
    attempt would die before labeling began. A file path
    takes the sniff's intended branch and removes the length limit; the
    map also becomes a run artifact."""
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / f"{side}_schema_map.json"
    path.write_text(json.dumps(request.get(f"{side}_schema_map") or {}))
    return str(path)


def build_adl_command(
    request: dict, clamped: dict, cfg: LabelingConfig, workspace: Path, run_dir: Path
) -> list[str]:
    def wp(rel: str) -> str:
        return str((workspace / rel).resolve())

    command = [
        cfg.adl_python, "-c", DOTENV_SHIM, cfg.adl_script,
        "--left-csv", wp(request["left_csv"]),
        "--right-csv", wp(request["right_csv"]),
        "--embeddings-dir", wp(request["embeddings_dir"]),
        "--left-emb", request["left_emb"],
        "--right-emb", request["right_emb"],
        "--left-schema-map", _schema_map_arg(request, "left", run_dir),
        "--right-schema-map", _schema_map_arg(request, "right", run_dir),
        "--model", cfg.teacher_model_arg(),
        "--api-base-url", cfg.api_base_url,
        "--api-key-env-var", cfg.api_key_env_var,
        "--target-size", str(clamped["target_size"]),
        "--target-positives", str(clamped["target_positives"]),
        "--llm-concurrency", str(clamped["llm_concurrency"]),
        "--max-iterations", str(clamped["max_iterations"]),
        "--seed-max-calls", str(cfg.max_seed_calls),
        "--seed-size", str(clamped["seed_size"]),
        "--seed-positives", str(clamped["seed_positives"]),
        "--faiss-k", str(clamped["faiss_k"]),
        "--labels-per-iteration", str(clamped["labels_per_iteration"]),
        "--output-root", str(run_dir.parent),
        "--run-name", run_dir.name,
    ]
    if request.get("_resume_from_label_pool"):
        command.append("--resume")
    return command


def _scoped_env(cfg: LabelingConfig, teacher_key: str, run_dir: Path) -> dict:
    """Explicit env for the ADL subprocess: only the teacher key (under ADL's
    expected var name) + a minimal PATH + the macOS OMP shims. Root-.env
    re-introduction is blocked by DOTENV_SHIM in the command, not here."""
    import os

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", str(run_dir)),
        cfg.api_key_env_var: teacher_key,
        "OMP_NUM_THREADS": "1",
        "KMP_DUPLICATE_LIB_OK": "TRUE",
        "PYTHONPATH": cfg.adl_repo,
    }
    if getattr(cfg, "entity_definition", ""):
        env["AGENTICDI_ENTITY_DEFINITION"] = str(cfg.entity_definition)
    return env


def record_definition_artifact(env: dict, run_dir: Path) -> Path | None:
    """The entity-definition sentence the ADL teacher actually saw, kept
    beside the run's other artifacts (None when the era has none)."""
    text = env.get("AGENTICDI_ENTITY_DEFINITION")
    if not text:
        return None
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "entity_definition.txt"
    path.write_text(str(text).rstrip() + "\n")
    return path


def _adl_cost(labeling_cost, cfg: LabelingConfig) -> float:
    """USD from ADL's summary.json `labeling_cost` block. ADL prices only the
    models in its own table (gpt-5.2); for ours it reports token counts with
    available=False, so fall back to pricing those with our config rates."""
    if not isinstance(labeling_cost, dict):
        return float(labeling_cost or 0.0)
    if labeling_cost.get("total_cost_usd") is not None:
        return float(labeling_cost["total_cost_usd"])
    prompt = int(labeling_cost.get("prompt_tokens", 0) or 0)
    completion = int(labeling_cost.get("completion_tokens", 0) or 0)
    return (prompt / 1e6 * cfg.prompt_usd_per_m
            + completion / 1e6 * cfg.completion_usd_per_m)


def prefilter_left_queries(
    request: dict, cfg: LabelingConfig, workspace: Path, run_dir: Path,
    required_left_ids: set[str] | None = None,
) -> tuple[dict, dict]:
    """Query prioritization: write filtered copies of the LEFT csv + npy
    (rows whose top-1 cosine against the right embeddings clears
    cfg.prefilter_min_cosine, floor cfg.prefilter_min_keep) into run_dir and
    return (request-with-absolute-filtered-paths, stats). Row alignment
    between csv and npy is preserved by construction; native ids untouched.
    On any failure returns the request unchanged (prefilter is an optimizer,
    never a gate)."""
    import numpy as np
    import pandas as pd

    stats: dict = {"applied": False}
    if not cfg.prefilter_queries:
        return request, stats
    try:
        left_csv = workspace / str(request["left_csv"])
        emb_dir = workspace / str(request["embeddings_dir"])
        left_emb = np.load(emb_dir / str(request["left_emb"]))
        right_emb = np.load(emb_dir / str(request["right_emb"]))
        left = pd.read_csv(left_csv, dtype=str)
        if len(left) != len(left_emb):
            stats["skipped"] = "left csv/npy row mismatch"
            return request, stats

        def normed(m):
            m = np.nan_to_num(m.astype(np.float32), nan=0.0)
            norms = np.linalg.norm(m, axis=1, keepdims=True)
            return m / np.maximum(norms, 1e-9)

        ln, rn = normed(left_emb), normed(right_emb)
        top1 = np.empty(len(ln), dtype=np.float32)
        chunk = 512
        for s in range(0, len(ln), chunk):
            top1[s:s + chunk] = (ln[s:s + chunk] @ rn.T).max(axis=1)

        keep = top1 >= cfg.prefilter_min_cosine
        if keep.sum() < min(cfg.prefilter_min_keep, len(left)):
            order = np.argsort(-top1)[: min(cfg.prefilter_min_keep, len(left))]
            keep = np.zeros(len(left), dtype=bool)
            keep[order] = True
        if required_left_ids:
            id_column = (request.get("left_schema_map") or {}).get("id")
            if id_column in left.columns:
                keep |= left[id_column].astype(str).isin(required_left_ids).to_numpy()

        run_dir.mkdir(parents=True, exist_ok=True)
        filtered_csv = run_dir / "prefiltered_left.csv"
        filtered_npy = run_dir / "prefiltered_left.npy"
        right_npy = run_dir / "right_full.npy"
        left[keep].to_csv(filtered_csv, index=False)
        np.save(filtered_npy, left_emb[keep])
        np.save(right_npy, right_emb)  # embeddings_dir moves to run_dir, so
        #                                the (unfiltered) right side comes too

        stats.update({
            "applied": True,
            "n_left_original": int(len(left)),
            "n_left_kept": int(keep.sum()),
            "min_cosine": cfg.prefilter_min_cosine,
            "kept_fraction": round(float(keep.sum()) / len(left), 3),
        })
        filtered_request = dict(request)
        filtered_request["left_csv"] = str(filtered_csv)
        filtered_request["embeddings_dir"] = str(run_dir)
        filtered_request["left_emb"] = filtered_npy.name
        filtered_request["right_emb"] = right_npy.name
        return filtered_request, stats
    except Exception as exc:  # noqa: BLE001 — optimizer, never a gate
        stats["skipped"] = f"{type(exc).__name__}: {exc}"
        return request, stats


def _run_state_cost(run_dir: Path, cfg: LabelingConfig) -> float:
    """Actual teacher spend from ADL's checkpoint, for runs that die before
    summary.json exists — a timed-out run has still burned tokens and MUST
    count against the side-budget."""
    try:
        state = json.loads((run_dir / "run_state.json").read_text())
        usage = state.get("token_usage", {})
        return (int(usage.get("prompt_tokens", 0) or 0) / 1e6 * cfg.prompt_usd_per_m
                + int(usage.get("completion_tokens", 0) or 0) / 1e6
                * cfg.completion_usd_per_m)
    except (OSError, json.JSONDecodeError, ValueError):
        return 0.0


def snapshot_embedding_artifacts(
    request: dict, workspace: Path, run_dir: Path,
) -> dict:
    """Persist full row-aligned embeddings beside the labeling result.

    The ADL prefilter creates a shortened left array for labeling efficiency.
    Downstream blocking instead needs the original full arrays, each paired
    with the exact CSV whose row order it follows.
    """
    import shutil

    import numpy as np
    import pandas as pd

    emb_dir = (workspace / str(request["embeddings_dir"])).resolve()
    artifacts: dict = {}
    run_dir.mkdir(parents=True, exist_ok=True)
    for side in ("left", "right"):
        csv_path = (workspace / str(request[f"{side}_csv"])).resolve()
        source_npy = (emb_dir / str(request[f"{side}_emb"])).resolve()
        frame = pd.read_csv(csv_path, dtype=str)
        embeddings = np.load(source_npy, mmap_mode="r")
        if len(frame) != len(embeddings):
            raise RequestError(
                f"{side} csv/npy row mismatch: {len(frame)} rows vs "
                f"{len(embeddings)} embeddings"
            )
        target_npy = (run_dir / f"{side}_full.npy").resolve()
        if source_npy != target_npy:
            shutil.copy2(source_npy, target_npy)
        artifacts[side] = {
            "csv": str(csv_path),
            "npy": str(target_npy),
            "n_rows": len(frame),
            "id_column": (request.get(f"{side}_schema_map") or {}).get("id"),
        }
    return artifacts


def _workspace_path(workspace: Path, value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (workspace / path).resolve()


def write_label_pool_resume(
    labels: list[dict], request: dict, workspace: Path, run_dir: Path,
) -> int:
    """Write cached native-id labels as a current-ADL RID checkpoint."""
    import pandas as pd

    if not labels:
        return 0
    cached = pd.DataFrame(labels)
    left_id = (request.get("left_schema_map") or {}).get("id")
    right_id = (request.get("right_schema_map") or {}).get("id")
    left = pd.read_csv(_workspace_path(workspace, request["left_csv"]),
                       dtype=str, keep_default_na=False)
    right = pd.read_csv(_workspace_path(workspace, request["right_csv"]),
                        dtype=str, keep_default_na=False)
    if left_id not in left.columns or right_id not in right.columns:
        raise RequestError("label-pool resume could not map native id columns")

    left_rids: dict[str, str] = {}
    right_rids: dict[str, str] = {}
    for i, value in enumerate(left[left_id].astype(str)):
        left_rids.setdefault(value, f"L:{i}")
    for i, value in enumerate(right[right_id].astype(str)):
        right_rids.setdefault(value, f"R:{i}")
    cached["rid1"] = cached["id1"].astype(str).map(left_rids)
    cached["rid2"] = cached["id2"].astype(str).map(right_rids)
    missing = cached["rid1"].isna() | cached["rid2"].isna()
    if missing.any():
        raise RequestError(
            f"label-pool resume could not map {int(missing.sum())} cached pairs "
            "to the current dataset rows"
        )
    cached["similarity"] = 0.0
    cached["label_stage"] = "cache"
    cached["label_iteration"] = 0
    cached["al_source"] = "label_pool"
    run_dir.mkdir(parents=True, exist_ok=True)
    cached.to_csv(run_dir / "active_labels_latest.csv", index=False)
    return len(cached)


# No automatic retry after an out-of-memory kill: on the papers task the kill
# is a fixed ~44 GB faiss allocation driven by fetch_k = max(k + 50,
# len(right_ids)) inside ADL, which none of target_size / seed_size / faiss_k
# affect, so a retry would fail the same way.


# Live ADL subprocesses by run_dir — lets broker.stop() terminate an
# in-flight run instead of orphaning it past the run's end. _PROC_RIDS
# maps the same run_dir key to its request id (for abandon-cancellation).
_ACTIVE_PROCS: dict[str, subprocess.Popen] = {}
_PROC_RIDS: dict[str, str] = {}
# runs_dir(str) -> that broker's cancelled Event: lets EXECUTORS (which only
# see cfg/run_dir) notice the run's end before launching expensive work (a
# worker in its prefilter at stop() must not launch a fresh ADL subprocess).
_CANCEL_EVENTS: dict[str, "threading.Event"] = {}


def execute_adl(
    request: dict, clamped: dict, cfg: LabelingConfig,
    workspace: Path, run_dir: Path, teacher_key: str,
    timeout: float | None = None,
) -> dict:
    """Real executor: run ADL, parse its outputs. Returns response fields."""
    import pandas as pd

    run_dir.mkdir(parents=True, exist_ok=True)
    cancel = _CANCEL_EVENTS.get(str(run_dir.parent))
    if cancel is not None and cancel.is_set():
        # The run ended while this worker was in its pre-launch phase (the
        # prefilter can take seconds): do NOT start a fresh teacher run.
        return {"ok": False,
                "error": "episode ended before labeling launched",
                "labels_csv": None, "n_labeled": 0, "n_positive": 0,
                "embeddings": None, "cost_usd": 0.0,
                "prefilter": {"applied": False}}
    try:
        embedding_artifacts = snapshot_embedding_artifacts(
            request, workspace, run_dir
        )
    except (OSError, ValueError, RequestError) as exc:
        return {
            "ok": False,
            "error": f"could not preserve row-aligned embeddings: {exc}",
            "labels_csv": None, "n_labeled": 0, "n_positive": 0,
            "embeddings": None, "cost_usd": 0.0,
            "prefilter": {"applied": False},
        }
    cached_labels = request.get("_label_pool_labels") or []
    required_left_ids = {str(row["id1"]) for row in cached_labels}
    request, prefilter_stats = prefilter_left_queries(
        request, cfg, workspace, run_dir,
        required_left_ids=required_left_ids,
    )
    if cached_labels:
        try:
            write_label_pool_resume(
                cached_labels, request, workspace, run_dir,
            )
        except (OSError, ValueError, KeyError, RequestError) as exc:
            return {
                "ok": False,
                "error": f"could not seed ADL from label pool: {exc}",
                "labels_csv": None, "n_labeled": 0, "n_positive": 0,
                "embeddings": embedding_artifacts, "cost_usd": 0.0,
                "prefilter": prefilter_stats,
            }
        request["_resume_from_label_pool"] = True
    cmd = build_adl_command(request, clamped, cfg, workspace, run_dir)
    env = _scoped_env(cfg, teacher_key, run_dir)
    record_definition_artifact(env, run_dir)
    proc = subprocess.Popen(
        cmd, cwd=run_dir, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    _ACTIVE_PROCS[str(run_dir)] = proc
    _PROC_RIDS[str(run_dir)] = str(request.get("_rid") or request.get("id") or "")
    # No progress-based stall watchdog: ADL writes NOTHING during the whole
    # active-learning phase (a successful run dir contains only
    # labels_final.csv and the two .npy files), so a fingerprint of its files
    # would stay constant and kill healthy runs. The hard limit below bounds
    # a stalled run.
    hard_limit = timeout if timeout is not None else cfg.adl_timeout_seconds
    try:
        _, stderr = proc.communicate(timeout=hard_limit)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        stderr = None
    finally:
        _ACTIVE_PROCS.pop(str(run_dir), None)
        _PROC_RIDS.pop(str(run_dir), None)
    if stderr is None:
        return {
            "ok": False,
            "error": f"ADL timed out after {hard_limit:.0f}s "
                     f"(spend below is from its checkpoint)",
            "labels_csv": None, "n_labeled": 0, "n_positive": 0,
            "embeddings": embedding_artifacts,
            "cost_usd": round(_run_state_cost(run_dir, cfg), 6),
        }
    labels_path = run_dir / "labels_final.csv"
    if proc.returncode != 0 or not labels_path.is_file():
        return {
            "ok": False,
            "error": f"ADL exit {proc.returncode}: {(stderr or '')[-500:]}",
            "labels_csv": None, "n_labeled": 0, "n_positive": 0,
            "embeddings": embedding_artifacts,
            "cost_usd": round(_run_state_cost(run_dir, cfg), 6),
        }
    labels = pd.read_csv(labels_path)
    cost = 0.0
    summary_path = run_dir / "summary.json"
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text())
        cost = _adl_cost(summary.get("labeling_cost"), cfg)
    if not cost:
        cost = _run_state_cost(run_dir, cfg)
    n_pos = int((labels["label"].astype(str).str.upper() == "TRUE").sum()) \
        if "label" in labels.columns else 0
    if n_pos == 0:
        # A positive-free label set cannot train or validate a matcher. The
        # usual cause is the JOIN DIRECTION: ADL queries per LEFT row, so a
        # huge low-coverage left table burns the seed budget on unmatchable
        # entities.
        return {
            "ok": False,
            "error": "labeling produced 0 positive pairs — unusable for "
                     "training/validation. Most likely cause: your LEFT "
                     "table is large and mostly unmatchable. Retry with the "
                     "SMALLER, higher-overlap table as --left-csv.",
            "labels_csv": str(labels_path),
            "n_labeled": len(labels), "n_positive": 0, "cost_usd": cost,
            "embeddings": embedding_artifacts, "prefilter": prefilter_stats,
        }
    return {
        "ok": True, "error": None,
        "labels_csv": str(labels_path),
        "n_labeled": len(labels), "n_positive": n_pos, "cost_usd": cost,
        "embeddings": embedding_artifacts, "prefilter": prefilter_stats,
    }


class RequestBroker:
    """Generic file-protocol daemon: watch <work>/<name>/requests/ for request
    JSONs, answer atomically into <work>/<name>/responses/. Subclasses set
    `name` + `_empty_result` and implement _handle()."""

    name = "broker"
    _empty_result: dict = {}
    max_parallel = 1
    # Unanswered-dispatch backstop (an in-process executor that grinds on
    # past every soft bound would leave the agent waiting on a request that
    # can neither complete nor fail). When a dispatched request has no
    # response after this many
    # seconds, the broker writes the failure response the executor never
    # produced — first-writer-wins in _write_response makes a late real
    # completion harmless. None disables; subclasses set it ABOVE their
    # executor's own deadline so it only fires when that machinery is dead.
    watchdog_seconds: float | None = None

    def __init__(self, work_dir: Path, poll_interval: float = 0.5,
                 on_admit=None):
        base = work_dir / self.name
        self.requests_dir = base / "requests"
        self.responses_dir = base / "responses"
        self.runs_dir = base / "runs"
        for d in (self.requests_dir, self.responses_dir, self.runs_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.workspace = work_dir.parent  # work/ is under the workspace
        self.poll_interval = poll_interval
        # admission hook: a callback the runner may register, fired at
        # ADMISSION (request accepted + quota charged). Failures in the
        # callback must never break request handling.
        self._on_admit = on_admit
        self._proxy = None   # pin/cache proxy, started per cfg flags
        self.state = BrokerState()
        self._charged: set[str] = set()  # rids whose spend is already ledgered
        self._dispatched_at: dict[str, float] = {}  # rid -> dispatch ts (watchdog)
        self._read_failures: dict[str, int] = {}  # rid -> consecutive read fails
        self._lock = threading.Lock()    # guards state + _charged (workers)
        self._cancelled = threading.Event()
        _CANCEL_EVENTS[str(self.runs_dir)] = self._cancelled
        self._pool: ThreadPoolExecutor | None = None
        self._futures: list = []
        self._poll_failures = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _record_outcome(self, rid: str) -> None:
        """Completion accounting.
        Clients never delete their own request file — deletion is the
        sanctioned ABANDON path — so file-present-when-the-executor-returned
        distinguishes a consumed completion from fire-and-abandon. Called by
        subclasses at the end of _handle, POST-admission only (RequestError
        early-rejects must not count toward the validation gate)."""
        with self._lock:
            if (self.requests_dir / f"{rid}.json").exists():
                self.state.completed += 1
            else:
                self.state.abandoned += 1

    def register_reused(self, ids: list[str]) -> None:
        """Register compatible validation artifacts imported before start.

        Reuse satisfies the completion gate without pretending a new teacher
        invocation or spend occurred in this run.
        """
        if not ids:
            return
        with self._lock:
            fresh = [rid for rid in ids if rid not in self.state.processed_ids]
            self.state.processed_ids.update(fresh)
            self.state.completed += len(fresh)
            self.state.reused += len(fresh)
            self.state.ledger.extend({
                "id": rid,
                "invocation": None,
                "cost_usd": 0.0,
                "ok": True,
                "reused": True,
            } for rid in fresh)

    def _charge_once(self, rid: str, cost: float, entry: dict) -> bool:
        """Ledger a request's spend AT MOST ONCE (a daemon completion racing
        finalize_orphans could otherwise double-charge the same run).
        Thread-safe: workers run in parallel. Returns False if
        already charged."""
        with self._lock:
            if rid in self._charged:
                return False
            self._charged.add(rid)
            self.state.teacher_spend_usd += float(cost or 0.0)
            self.state.ledger.append(entry)
            return True

    def start(self) -> None:
        # Provider-pin + teacher-cache proxy, driven by cfg flags: unpinned
        # routing can bill above list price. Proxy startup must never
        # block the broker: on failure, fall back to the direct upstream.
        cfg = getattr(self, "cfg", None)
        if cfg is not None and getattr(cfg, "pin_provider_via_proxy", False):
            try:
                import dataclasses

                from agent.labeling.proxy import TeacherProxy

                cache_dir = (getattr(cfg, "teacher_cache_dir", None)
                             if getattr(cfg, "teacher_cache_enabled", False)
                             else None)
                self._proxy = TeacherProxy(
                    upstream=cfg.api_base_url,
                    cache_dir=cache_dir).start()
                self.cfg = dataclasses.replace(
                    cfg, api_base_url=self._proxy.base_url)
            except Exception:  # noqa: BLE001
                self._proxy = None
        self._write_quota_file()   # queryable from t0, before any request
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        # Order matters: set the CANCELLED flag first so workers
        # that have not yet registered a subprocess/control refuse to launch;
        # then kill registered work so workers return and write their own
        # (spend-priced) failure responses; join with BOUNDED waits (the old
        # wait=True could block stop() for a full adl_timeout); run a SECOND
        # kill pass for anything that registered during the race; orphan the
        # rest.
        self._cancelled.set()
        self._terminate_inflight()
        if self._thread:
            self._thread.join(timeout=10)
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            deadline = time.time() + 30
            while time.time() < deadline and any(
                    not f.done() for f in self._futures):
                time.sleep(0.2)
        self._terminate_inflight()  # catch late registrations
        if self._pool is not None:
            deadline = time.time() + 10
            while time.time() < deadline and any(
                    not f.done() for f in self._futures):
                time.sleep(0.2)
        self.finalize_orphans()
        if self._proxy is not None:
            try:
                self._proxy.stop()
            except Exception:  # noqa: BLE001
                pass

    def _terminate_inflight(self) -> None:  # subclass hook
        return

    def finalize_orphans(self) -> None:
        """Requests without a response when the run ends (in-flight or
        never picked up) get an explicit failure response, and subclasses
        charge their actual spend (an in-flight ADL run may have burned
        tokens)."""
        for req_path in sorted(self.requests_dir.glob("*.json")):
            rid = req_path.stem
            if (self.responses_dir / f"{rid}.json").exists():
                continue
            try:
                request = json.loads(req_path.read_text())
            except (OSError, json.JSONDecodeError):
                request = {}
            self._write_response(rid, self._orphan_response(request, rid))

    def _orphan_response(self, request: dict, rid: str) -> dict:
        # Known under-ledgered spend tails at stop() — all BOUNDED, and the
        # provider's own billing absorbs them as a small gap: (1) one
        # in-flight HTTP teacher call that returns after stop()'s bounded
        # join waits, (2) up to one ADL checkpoint interval of tokens not yet
        # flushed to run_state.json, (3) a torn run_state.json read pricing
        # as $0.
        self._charge_once(rid, 0.0, {
            "id": rid, "invocation": None, "cost_usd": 0.0, "ok": False,
            "note": "orphaned at episode end (no response ever written)",
        })
        return {"ok": False,
                "error": "episode ended before this request completed",
                "cost_usd": 0.0, **self._empty_result}

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.process_pending()
                self._check_abandoned()
                self._watchdog_sweep()
            except Exception:  # noqa: BLE001 — the poll thread must never die
                # (e.g. a _write_response failure because the agent deleted
                # responses/); the next poll retries, finalize_orphans is the
                # backstop for anything left unanswered. NEVER silent: the
                # 6 h music wedge was only attributable because py-spy could
                # still reach the live process — log the first traceback and
                # then one line a minute so a deterministic failure shows in
                # the harness log without flooding it.
                self._poll_failures += 1
                if self._poll_failures == 1 or self._poll_failures % 60 == 0:
                    print(f"[{self.name}-broker] poll failure "
                          f"#{self._poll_failures} (swallowed, will retry):",
                          file=sys.stderr)
                    traceback.print_exc()
            time.sleep(self.poll_interval)
        # NO drain on stop: draining here could LAUNCH a brand new teacher
        # execution after the run ended; finalize_orphans()
        # answers anything unprocessed with a failure instead.

    def _check_abandoned(self) -> None:  # subclass hook
        """The sanctioned abandon path is deleting the request file; give
        subclasses a chance to cancel the matching in-flight work."""
        return

    def _watchdog_sweep(self) -> None:
        """Answer any dispatched request whose executor has been silent past
        watchdog_seconds. The worker thread itself cannot be killed — it may
        stay wedged until the run's end, but the AGENT gets unblocked: its
        client returns on the response file like on any other completion."""
        if not self.watchdog_seconds:
            return
        now = time.time()
        for rid, t0 in list(self._dispatched_at.items()):
            if (self.responses_dir / f"{rid}.json").exists():
                self._dispatched_at.pop(rid, None)
                continue
            if now - t0 < self.watchdog_seconds:
                continue
            # Write FIRST, forget after: popping before a failed write
            # disarmed this backstop permanently for that rid (same
            # mutate-then-fail shape as the dispatch wedge) — the next
            # sweep retries instead.
            self._write_response(rid, self._watchdog_response(rid, now - t0))
            self._dispatched_at.pop(rid, None)

    def _watchdog_response(self, rid: str, elapsed: float) -> dict:
        """Subclass hook: build the failure response for a watchdog-expired
        request (cancel in-flight work, price live spend, refund quota)."""
        return {"ok": False,
                "error": (f"harness watchdog: no result after "
                          f"{int(elapsed / 60)} min — the executor is "
                          f"presumed stuck; safe to resubmit"),
                "cost_usd": 0.0, **self._empty_result}

    def process_pending(self) -> None:
        """Dispatch unseen requests. With max_parallel > 1, requests for
        different source pairs run concurrently in a bounded worker pool
        (serializing independent pairs wastes wall-clock time);
        processed_ids is marked at DISPATCH time, in this thread only, so a
        request is never double-submitted."""
        for req_path in sorted(self.requests_dir.glob("*.json")):
            rid = req_path.stem
            if rid in self.state.processed_ids:
                continue
            if (self.responses_dir / f"{rid}.json").exists():
                self.state.processed_ids.add(rid)
                continue
            self._dispatched_at.setdefault(rid, time.time())
            if self.max_parallel <= 1:
                # Serial path shares the pool path's crash guard: one bad
                # request must not take down the poll thread (safe:
                # _process_one re-adds rid to processed_ids idempotently).
                self._process_one_safe(req_path, rid)
                continue
            if self._pool is None:
                self._pool = ThreadPoolExecutor(
                    max_workers=self.max_parallel,
                    thread_name_prefix=f"{self.name}-worker",
                )
            # Submit BEFORE marking processed. In the reverse order a submit
            # that raised after the mark would be swallowed by _loop's guard,
            # and every later poll would skip the request as already
            # processed: no worker, no response, and the watchdog never fires
            # because nothing was dispatched. Marking after a successful submit is
            # still single-threaded (this poll thread only), so the
            # never-double-submitted invariant holds.
            self._futures.append(self._pool.submit(self._process_one_safe,
                                                   req_path, rid))
            self.state.processed_ids.add(rid)

    def _process_one_safe(self, req_path: Path, rid: str) -> None:
        try:
            self._process_one(req_path, rid)
        except Exception as exc:  # noqa: BLE001 — a worker must never die silent
            self._write_response(rid, {
                "ok": False, "error": f"worker crashed: {type(exc).__name__}: {exc}",
                "cost_usd": 0.0, **self._empty_result,
            })

    def _process_one(self, req_path: Path, rid: str) -> None:
        self.state.processed_ids.add(rid)
        try:
            request = json.loads(req_path.read_text())
        except OSError as exc:
            if not req_path.exists():
                # request file deleted between glob and read (sanctioned
                # abandon racing the poll) — not an error, and must not kill
                # the daemon
                return
            # File PRESENT but unreadable (a mkdir'd x.json, a chmod'd file):
            # retry a couple of polls, then answer with a failure response —
            # otherwise the rid is a permanent phantom in-flight request that
            # counts as a completion.
            with self._lock:
                failures = self._read_failures.get(rid, 0) + 1
                self._read_failures[rid] = failures
            if failures < 3:
                self.state.processed_ids.discard(rid)  # retry next poll
                return
            self._write_response(rid, {"ok": False,
                                       "error": f"request file unreadable: {exc}",
                                       "cost_usd": 0.0, **self._empty_result})
            return
        except json.JSONDecodeError as exc:
            self._write_response(rid, {"ok": False,
                                       "error": f"bad request json: {exc}",
                                       "cost_usd": 0.0, **self._empty_result})
            return
        with self._lock:
            self._read_failures.pop(rid, None)  # consecutive-failure counter
        self._write_response(rid, self._handle(request, rid))

    def _handle(self, request: dict, rid: str) -> dict:  # pragma: no cover
        raise NotImplementedError

    # Bounded-refund cap for the quota block; None = this broker does not
    # cap refunds.
    MAX_QUOTA_REFUNDS: int | None = None

    def quota_snapshot(self) -> dict | None:
        """Facts only: where this broker's quota stands right now.

        Responses carry "invocation": N; this adds the cap, the remaining
        count, the refund state and the teacher-spend position, so an agent
        can see where it stands."""
        cfg = getattr(self, "cfg", None)
        state = getattr(self, "state", None)
        max_invocations = getattr(cfg, "max_invocations", None)
        if state is None or max_invocations is None:
            return None
        used = int(state.invocations)
        snap = {
            "invocations_used": used,
            "invocations_left": max(0, int(max_invocations) - used),
            "max_invocations": int(max_invocations),
            "quota_refunds_used": int(getattr(state, "quota_refunds", 0)),
        }
        if self.MAX_QUOTA_REFUNDS is not None:
            snap["max_quota_refunds"] = self.MAX_QUOTA_REFUNDS
        max_usd = getattr(cfg, "max_teacher_usd", None)
        if max_usd is not None:
            spend = float(getattr(state, "teacher_spend_usd", 0.0))
            snap["teacher_spend_usd"] = round(spend, 4)
            snap["max_teacher_usd"] = float(max_usd)
            snap["teacher_usd_left"] = round(
                max(0.0, float(max_usd) - spend), 4)
        return snap

    def _write_quota_file(self) -> None:
        """<work>/<name>/quota.json — the same facts as the response block,
        readable at any time without filing a request."""
        snap = self.quota_snapshot()
        if snap is None:
            return
        path = self.responses_dir.parent / "quota.json"
        tmp = self.responses_dir.parent / "quota.json.tmp"
        try:
            tmp.write_text(json.dumps(snap, indent=1))
            tmp.replace(path)
        except OSError:
            pass  # a status file must never break a response

    def _write_response(self, rid: str, result: dict) -> None:
        # First writer wins: a late daemon completion must not
        # clobber an orphan response the client may already have consumed —
        # and vice versa.
        final = self.responses_dir / f"{rid}.json"
        if final.exists():
            self._write_quota_file()
            return
        result = {"id": rid, **result}
        snap = self.quota_snapshot()
        if snap is not None:
            result.setdefault("quota", snap)
        tmp = self.responses_dir / f"{rid}.json.tmp"
        tmp.write_text(json.dumps(result, indent=1, default=str))
        tmp.rename(final)  # atomic for the client
        self._write_quota_file()

    def summary(self) -> dict:
        return {
            "provider_pin_proxy": (self._proxy.stats
                                   if self._proxy is not None else None),
            # `invocations` is now REFUNDABLE (harness-side failures give the
            # slot back), so it is a remaining-quota figure, not a count of
            # attempts. Report both, or the archived record undercounts what
            # the run actually did and cannot be reconstructed.
            "invocations": self.state.invocations,
            "quota_refunds": self.state.quota_refunds,
            "attempts": self.state.invocations + self.state.quota_refunds,
            "completed": self.state.completed,
            "abandoned": self.state.abandoned,
            "reused": self.state.reused,
            "teacher_spend_usd": round(self.state.teacher_spend_usd, 4),
            "ledger": self.state.ledger,
        }


def _norm_cell(value) -> str:
    """Compare-shape for a cell: trimmed, lowercased, whitespace-collapsed."""
    text = "" if value is None else str(value)
    if text.strip().lower() in ("", "nan", "none", "null"):
        return ""
    return " ".join(text.split()).lower()


def label_composition(labels_csv, left_csv, right_csv, left_id, right_id,
                      max_pairs: int = 2000) -> dict | None:
    """Per-attribute agreement among the POSITIVE labels just returned.

    A data fact about what the teacher called "the same entity", and the
    only place the agent can see it: the labels themselves say which
    attributes its entity definition treats as identifying. Games'
    teacher may call cross-platform same-title pairs matches, so every
    downstream artifact would inherit a title-level entity definition that
    no self-made validation could contradict.

    Reported, never interpreted: the composition is data; what to do about
    it is left to the agent.

    Returns {"n_positives": int, "agreement": {attribute: rate}} with the
    most-disagreeing attribute first, or None when it cannot be computed.
    """
    try:
        labels = pd.read_csv(labels_csv, dtype=str)
        if not {"id1", "id2", "label"} <= set(labels.columns):
            return None
        positives = labels[labels["label"].astype(str).str.strip().str.lower()
                           .isin(("true", "1", "yes"))]
        if positives.empty:
            return None
        left = pd.read_csv(left_csv, dtype=str)
        right = pd.read_csv(right_csv, dtype=str)
        if left_id not in left.columns or right_id not in right.columns:
            return None
        shared = [c for c in left.columns
                  if c in right.columns and c not in (left_id, right_id)]
        if not shared:
            return None
        lrows = {str(r[left_id]): r for _, r in left.iterrows()}
        rrows = {str(r[right_id]): r for _, r in right.iterrows()}
        agree: dict[str, int] = {c: 0 for c in shared}
        seen: dict[str, int] = {c: 0 for c in shared}
        n = 0
        for _, pair in positives.head(max_pairs).iterrows():
            a, b = str(pair["id1"]), str(pair["id2"])
            lrow, rrow = lrows.get(a), rrows.get(b)
            if lrow is None or rrow is None:     # ids may arrive swapped
                lrow, rrow = lrows.get(b), rrows.get(a)
            if lrow is None or rrow is None:
                continue
            n += 1
            for c in shared:
                lv, rv = _norm_cell(lrow.get(c)), _norm_cell(rrow.get(c))
                if not lv or not rv:
                    continue                     # unknown, not a disagreement
                seen[c] += 1
                agree[c] += int(lv == rv)
        if not n:
            return None
        rates = {c: agree[c] / seen[c] for c in shared if seen[c]}
        if not rates:
            return None
        return {"n_positives": n,
                "agreement": dict(sorted(rates.items(), key=lambda kv: kv[1]))}
    except Exception:  # noqa: BLE001 — a transparency note never fails a response
        return None


def format_label_composition(comp: dict, max_attributes: int = 8) -> str:
    """The composition as one factual note line."""
    items = list(comp["agreement"].items())[:max_attributes]
    body = ", ".join(f"{c} {rate:.0%}" for c, rate in items)
    more = "" if len(comp["agreement"]) <= max_attributes else ", ..."
    return (f"label composition (n={comp['n_positives']} positives scored): "
            f"attribute agreement {body}{more}")


class LabelingBroker(RequestBroker):
    """Background daemon servicing EM-labeling requests for one run."""

    name = "adl"
    MAX_QUOTA_REFUNDS = _MAX_QUOTA_REFUNDS
    _empty_result = {
        "labels_csv": None, "n_labeled": 0, "n_positive": 0,
        "embeddings": None,
    }

    def __init__(
        self, work_dir: Path, cfg: LabelingConfig, teacher_key: str,
        executor=execute_adl, poll_interval: float = 0.5, on_admit=None,
    ):
        super().__init__(work_dir, poll_interval, on_admit=on_admit)
        self.cfg = cfg
        self.teacher_key = teacher_key
        self.executor = executor
        self.max_parallel = max(1, cfg.max_parallel_requests)
        # ADL runs as a subprocess with its own hard timeout; the watchdog
        # sits above it and only fires if that timeout machinery is dead.
        self.watchdog_seconds = float(cfg.adl_timeout_seconds) + 900.0
        self.label_pool = LabelPool(
            cfg.label_pool_dir,
            definition_version=getattr(cfg, "entity_definition_version", 0)) \
            if cfg.label_pool_enabled else None
        if self.label_pool is not None:
            # Validation reuse imports responses before broker construction.
            # Fold them into the cumulative pool immediately.
            self.label_pool.ingest_responses(self.responses_dir)

    def _select_from_label_pool(
        self, request: dict, clamped: dict,
    ) -> LabelPoolSelection | None:
        if self.label_pool is None:
            return None
        try:
            # Pick up responses completed by another worker since startup.
            self.label_pool.ingest_responses(self.responses_dir)
            return self.label_pool.select(
                _workspace_path(self.workspace, request["left_csv"]),
                _workspace_path(self.workspace, request["right_csv"]),
                (request.get("left_schema_map") or {})["id"],
                (request.get("right_schema_map") or {})["id"],
                clamped["target_positives"],
                clamped["target_size"] - clamped["target_positives"],
            )
        except (OSError, ValueError, KeyError, pd.errors.ParserError):
            # Cache lookup is an optimization, never a request gate.
            return None

    def _fulfill_from_label_pool(
        self, request: dict, rid: str, selection: LabelPoolSelection,
    ) -> dict:
        run_dir = self.runs_dir / safe_run_name(request, rid)
        try:
            embeddings = snapshot_embedding_artifacts(
                request, self.workspace, run_dir,
            )
            labels_path = run_dir / "labels_final.csv"
            selection.labels.to_csv(labels_path, index=False)
        except (OSError, ValueError, RequestError) as exc:
            return {
                "ok": False,
                "error": f"could not materialize label-pool hit: {exc}",
                "cost_usd": 0.0, **self._empty_result,
            }
        metadata = selection.metadata()
        result = {
            "ok": True, "error": None, "labels_csv": str(labels_path),
            "n_labeled": len(selection.labels),
            "n_positive": selection.positive,
            "embeddings": embeddings, "cost_usd": 0.0,
            "prefilter": {"applied": False, "skipped": "full label-pool hit"},
            "label_pool": metadata, "invocation": 0,
        }
        with self._lock:
            self.state.reused += 1
        self._charge_once(rid, 0.0, {
            "id": rid, "invocation": None, "cost_usd": 0.0, "ok": True,
            "reused": True, "label_pool": metadata,
        })
        self._record_outcome(rid)
        return result

    def _ingest_label_result(self, request: dict, rid: str, result: dict) -> int:
        # the clamped knob set for provenance — recomputed (the executor's
        # copy is out of scope here); the request already passed admission,
        # so failure is cosmetic and must not block ingestion
        try:
            clamped = validate_and_clamp(request, self.cfg, self.state,
                                         enforce_quota=False)
        except (RequestError, ValueError, KeyError, TypeError):
            clamped = {}
        if self.label_pool is None or not result.get("ok") \
                or not result.get("labels_csv"):
            return 0
        try:
            embeddings = result.get("embeddings") or {}
            left = embeddings.get("left") or {}
            right = embeddings.get("right") or {}
            return self.label_pool.ingest(
                result["labels_csv"],
                left.get("csv") or _workspace_path(
                    self.workspace, request["left_csv"]),
                right.get("csv") or _workspace_path(
                    self.workspace, request["right_csv"]),
                left.get("id_column")
                or (request.get("left_schema_map") or {})["id"],
                right.get("id_column")
                or (request.get("right_schema_map") or {})["id"],
                provenance={"response_id": rid,
                            # provenance: the teacher model, timestamp and
                            # committee configuration of the pool fragment
                            "teacher_model": self.cfg.teacher_model,
                            "ingested_at": time.time(),
                            "committee": {
                                k: clamped.get(k) for k in
                                ("seed_size", "seed_positives", "faiss_k",
                                 "labels_per_iteration", "target_size",
                                 "target_positives")},
                            "cost_usd": result.get("cost_usd", 0.0),
                            # on a PARTIAL pool hit the cost is the fresh
                            # delta only: record how
                            # many labels that delta actually bought, so
                            # the effort counterfactual prices per FRESH
                            # label, not per pooled label
                            "n_fresh_labels": (
                                (result.get("label_pool") or {}).get(
                                    "newly_labeled_positive", 0)
                                + (result.get("label_pool") or {}).get(
                                    "newly_labeled_negative", 0))
                            if result.get("label_pool") else None},
            )
        except (OSError, ValueError, KeyError, pd.errors.ParserError):
            return 0

    def progress(self, rid: str) -> str | None:
        """Human-readable live progress of an in-flight run, from its
        checkpoint. Surfaced to the AGENT in deferral/status messages so
        'wait for it' comes with a concrete countdown (m4-redemo: the agent
        quit 10 minutes before its labels would have landed)."""
        for run_dir in self.runs_dir.glob(f"*{rid}"):
            state_path = run_dir / "run_state.json"
            if not state_path.is_file():
                continue
            try:
                s = json.loads(state_path.read_text())
            except (OSError, json.JSONDecodeError, ValueError):
                return None
            stage = str(s.get("stage") or "?")
            if stage == "seed_labeling":
                head = (f"seed labeling: {s.get('seed_pos', 0)}/"
                        f"{s.get('seed_target_pos', '?')} positives after "
                        f"{s.get('llm_calls', '?')}/{self.cfg.max_seed_calls} "
                        f"calls")
                # Pace claim: project the
                # calls needed to reach the positive target at the observed
                # yield instead of asserting "on pace" unconditionally.
                # Missing checkpoint fields fall back to the on-pace line.
                try:
                    calls = int(s.get("llm_calls") or 0)
                    pos = int(s.get("seed_pos") or 0)
                    target = int(s.get("seed_target_pos") or 0)
                except (TypeError, ValueError):
                    calls = pos = target = 0
                cap = self.cfg.max_seed_calls
                projected = (calls + (target - pos) * (calls / pos)
                             if pos > 0 else None)
                on_pace = (projected <= cap if projected is not None
                           else calls < cap / 2)
                if on_pace:
                    return head + (" — on pace, typically done within "
                                   "~15 min; WAIT for it")
                return head + (f" — LOW yield: at this rate the run will hit "
                               f"the {cap}-call seed cap before reaching "
                               f"{target} positives; it still returns (and "
                               f"its spend is charged); WAIT for it")
            if stage in ("done", "finished"):
                return "finalizing (labels being written — seconds away)"
            return f"in progress (stage: {stage})"
        return None

    def _terminate_inflight(self) -> None:
        prefix = str(self.runs_dir)
        for key, proc in list(_ACTIVE_PROCS.items()):
            if key.startswith(prefix) and proc.poll() is None:
                proc.kill()

    def _check_abandoned(self) -> None:
        """Agent deleted a request file mid-flight (the sanctioned abandon
        path): kill the matching ADL run so its teacher spend stops."""
        prefix = str(self.runs_dir)
        for key, proc in list(_ACTIVE_PROCS.items()):
            if not key.startswith(prefix) or proc.poll() is not None:
                continue
            rid = _PROC_RIDS.get(key)
            if rid and not (self.requests_dir / f"{rid}.json").exists():
                proc.kill()

    def _orphan_response(self, request: dict, rid: str) -> dict:
        """Charge the checkpoint spend of a run whose daemon never got to
        answer (crash/still-queued cases; in-flight runs normally respond
        themselves after _terminate_inflight kills their subprocess)."""
        run_dir = self.runs_dir / safe_run_name(request, rid)
        cost = round(_run_state_cost(run_dir, self.cfg), 6)
        self._charge_once(rid, cost, {
            "id": rid, "invocation": None, "clamped": None,
            "cost_usd": cost, "n_labeled": 0, "ok": False,
            "note": "orphaned at episode end; checkpoint spend charged",
        })
        return {"ok": False,
                "error": "episode ended before labeling completed "
                         f"(checkpoint spend ${cost:.4f} charged)",
                "cost_usd": cost, **self._empty_result}

    def _handle_label_pairs(self, request: dict, rid: str) -> dict:
        """Teacher-direct labeling of an explicit pair list (the request
        eval_self.py's precision probe files): committee bypassed BY
        DESIGN, shared quota, and the labels are a
        MEASUREMENT sample — never ingested into the pool, never
        training data."""
        from agent.labeling import pair_labeling

        try:
            pair_labeling.validate_request(request, self.cfg, self.state,
                                           self.workspace,
                                           enforce_quota=False)
        except RequestError as exc:
            return {"ok": False, "error": str(exc), "cost_usd": 0.0,
                    "note": "rejected before the quota counter: no "
                            "invocation was consumed. Fix the field named "
                            "in 'error' and refile — this check is "
                            "quota-free.",
                    **self._empty_result}
        with self._lock:
            try:
                pair_labeling.validate_request(request, self.cfg, self.state,
                                               self.workspace)
            except RequestError as exc:
                return {"ok": False, "error": str(exc), "cost_usd": 0.0,
                        "note": "rejected before the quota counter: no "
                                "invocation was consumed. Fix the field "
                                "named in 'error' and refile — this check "
                                "is quota-free.",
                        **self._empty_result}
            self.state.invocations += 1
            invocation = self.state.invocations
        self._write_quota_file()
        if self._on_admit is not None:
            try:
                self._on_admit(rid)
            except Exception:  # noqa: BLE001 — hook must never break requests
                pass
        run_dir = self.runs_dir / safe_run_name(request, rid)
        try:
            result = pair_labeling.execute_label_pairs(
                request, self.cfg, self.workspace, run_dir, self.teacher_key)
        except Exception as exc:  # noqa: BLE001 — never kill the daemon
            result = {"ok": False,
                      "error": f"{type(exc).__name__}: {exc}",
                      "cost_usd": 0.0, **self._empty_result}
        result["invocation"] = invocation
        doctrine = ("measurement sample: the committee was bypassed BY "
                    "DESIGN — these labels estimate your candidate "
                    "distribution and are NOT training data; they are "
                    "never added to the shared label pool")
        result["note"] = (f"{result['note']}; {doctrine}"
                          if result.get("note") else doctrine)
        # same refund rule as every request: nothing delivered through no
        # fault of the request gives the slot back, up to the cap
        still_requested = (self.requests_dir / f"{rid}.json").exists()
        if (still_requested and not result.get("ok")
                and int(result.get("n_labeled") or 0) == 0):
            with self._lock:
                if self.state.quota_refunds < _MAX_QUOTA_REFUNDS:
                    self.state.invocations = max(
                        0, self.state.invocations - 1)
                    self.state.quota_refunds += 1
                    result["quota_refunded"] = True
                else:
                    cap_note = (
                        "this failure was not caused by your request, but "
                        f"the refund cap ({_MAX_QUOTA_REFUNDS}/episode) is "
                        "already spent, so the invocation slot stays "
                        "consumed")
                    result["note"] = f"{result['note']}; {cap_note}"
        self._charge_once(rid, result.get("cost_usd", 0.0), {
            "id": rid, "invocation": invocation, "kind": "label_pairs",
            "cost_usd": result.get("cost_usd", 0.0),
            "n_labeled": result.get("n_labeled", 0)})
        return result

    def _handle(self, request: dict, rid: str) -> dict:
        if self._cancelled.is_set():
            return {"ok": False, "error": "episode ended before this request "
                    "was serviced", "cost_usd": 0.0, **self._empty_result}
        if str(request.get("kind") or "") == "label_pairs":
            return self._handle_label_pairs(request, rid)
        # Validate structure and clamps before quota admission so a complete
        # pool hit remains usable even after the run's invocation/spend
        # budget is exhausted.
        try:
            clamped = validate_and_clamp(
                request, self.cfg, self.state, workspace=self.workspace,
                enforce_quota=False,
            )
        except RequestError as exc:
            return {"ok": False, "error": str(exc), "cost_usd": 0.0,
                    "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile — this check is quota-free.",
                    **self._empty_result}
        selection = self._select_from_label_pool(request, clamped)
        if selection is not None and selection.full_hit:
            return self._fulfill_from_label_pool(request, rid, selection)

        # Admission is lock-serialized: quota check + increment must be
        # atomic once workers run in parallel. Partial hits still need one
        # ADL invocation, but ADL receives the cached rows and labels only
        # the remaining per-class deficits.
        with self._lock:
            try:
                clamped = validate_and_clamp(request, self.cfg, self.state,
                                             workspace=self.workspace)
            except RequestError as exc:
                return {"ok": False, "error": str(exc), "cost_usd": 0.0,
                        "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile — this check is quota-free.",
                        **self._empty_result}
            self.state.invocations += 1
            invocation = self.state.invocations
        self._write_quota_file()   # the standing file must not lag the charge
        if self._on_admit is not None:
            try:
                self._on_admit(rid)
            except Exception:  # noqa: BLE001 — hook must never break requests
                pass
        run_dir = self.runs_dir / safe_run_name(request, rid)
        request = {**request, "_rid": rid}  # abandon-cancel keys on the FILE
        #                                     stem, not the payload id
        if selection is not None and not selection.labels.empty:
            request["_label_pool_labels"] = selection.labels.to_dict("records")
        try:
            result = self.executor(
                request, clamped, self.cfg, self.workspace, run_dir, self.teacher_key,
            )
        except Exception as exc:  # noqa: BLE001 — never kill the daemon
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                      # a crashed executor may still have burned teacher
                      # tokens: charge the checkpoint, not $0
                      "cost_usd": round(_run_state_cost(run_dir, self.cfg), 6),
                      **self._empty_result}
        try:
            # Clamp transparency: compare only fields the AGENT
            # actually sent, so harness defaults never read as clamps.
            # Best-effort — a note failure must never fail a good response.
            clamp_fields = ("target_size", "target_positives", "seed_size",
                            "seed_positives", "faiss_k", "labels_per_iteration")
            clamps = {f: clamped[f] for f in clamp_fields
                      if f in request and int(request[f]) != clamped[f]}
            if clamps:
                result["clamped"] = clamps
                note = "; ".join(
                    f"{f} clamped {int(request[f])}->{clamped[f]}"
                    for f in clamp_fields if f in clamps)
                result["note"] = (f"{result['note']}; {note}"
                                  if result.get("note") else note)
        except Exception:  # noqa: BLE001 — transparency only
            pass
        try:
            # Label composition: the returned labels carry an entity
            # DEFINITION the agent cannot otherwise see. A data fact in the
            # response note, never a method sentence.
            if result.get("ok") and result.get("labels_csv"):
                embeddings = result.get("embeddings") or {}
                comp = label_composition(
                    result["labels_csv"],
                    (embeddings.get("left") or {}).get("csv")
                    or _workspace_path(self.workspace, request["left_csv"]),
                    (embeddings.get("right") or {}).get("csv")
                    or _workspace_path(self.workspace, request["right_csv"]),
                    (embeddings.get("left") or {}).get("id_column")
                    or (request.get("left_schema_map") or {})["id"],
                    (embeddings.get("right") or {}).get("id_column")
                    or (request.get("right_schema_map") or {})["id"])
                if comp:
                    result["label_composition"] = comp
                    line = format_label_composition(comp)
                    result["note"] = (f"{result['note']}; {line}"
                                      if result.get("note") else line)
        except Exception:  # noqa: BLE001 — transparency only
            pass
        # Quota refund for harness-side failure (verified on the archive: a
        # majority of one domain's labeling invocations returned zero labels
        # and every one still consumed a slot out of only max_invocations).
        # The agent asked correctly, the harness could not deliver, and the
        # agent then has fewer chances left to obtain the validation data the
        # submission gate REQUIRES of it. Refund only when: the executor
        # produced no labels at all, the request was not the agent's fault
        # (RequestError is rejected before the counter, so anything here is
        # ours), and we have not already refunded _MAX_QUOTA_REFUNDS times —
        # a bounded backstop so a persistently failing pair cannot loop.
        # ABANDONMENT IS NOT A HARNESS FAILURE: if the agent deleted its
        # request file mid-run it made that choice and keeps paying for the
        # slot (the same present-file signal _finalize uses to tell a consumed
        # completion from fire-and-abandon).
        still_requested = (self.requests_dir / f"{rid}.json").exists()
        if (still_requested and not result.get("ok")
                and int(result.get("n_labeled") or 0) == 0):
            with self._lock:
                if self.state.quota_refunds < _MAX_QUOTA_REFUNDS:
                    self.state.invocations = max(0, self.state.invocations - 1)
                    self.state.quota_refunds += 1
                    result["quota_refunded"] = True
                else:
                    cap_note = (
                        "this failure was not caused by your request, but "
                        f"the refund cap ({_MAX_QUOTA_REFUNDS}/episode) is "
                        "already spent, so the invocation slot stays "
                        "consumed")
                    result["note"] = (f"{result['note']}; {cap_note}"
                                      if result.get("note") else cap_note)
        cached_positive = selection.positive if selection is not None else 0
        cached_negative = selection.negative if selection is not None else 0
        if selection is not None:
            pool_metadata = selection.metadata()
            pool_metadata.update({
                "newly_labeled_positive": max(
                    0, int(result.get("n_positive", 0)) - cached_positive),
                "newly_labeled_negative": max(
                    0, int(result.get("n_labeled", 0))
                    - int(result.get("n_positive", 0)) - cached_negative),
            })
            result["label_pool"] = pool_metadata
        self._ingest_label_result(request, rid, result)
        self._charge_once(rid, result.get("cost_usd", 0.0), {
            "id": rid, "invocation": invocation,
            "clamped": clamped, "cost_usd": result.get("cost_usd", 0.0),
            "n_labeled": result.get("n_labeled", 0), "ok": result.get("ok"),
        })
        self._record_outcome(rid)
        result["invocation"] = invocation
        return result
