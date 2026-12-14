#!/usr/bin/env python3
"""Gold-free submission contract validator (agent-runnable).

Checks presence, headers, and internal consistency of submission/ files.
Exit 0 = contract-valid; nonzero = problems (printed). Reads ONLY the
workspace — it cannot and does not check correctness against any gold.
"""

import csv
import json
import re
import os
import sys
from pathlib import Path

# Optional argv[1] = workspace root: lets the harness run its own pristine
# copy of this script against any workspace (agent usage needs no argument).
# The diagnostic half can be forced on regardless of the workspace marker:
# an arm may be built without diagnostics, but OUR post-run report still
# wants them. It is keyed off an environment variable rather than a CLI
# switch so it is not part of the command surface this script advertises —
# an ablation that withholds advice is not undone by reading --help.
_ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
WORKSPACE = (Path(_ARGS[0]).resolve() if _ARGS
             else Path(__file__).resolve().parent.parent)
SUBMISSION = WORKSPACE / "submission"

REQUIRED = {
    "sm_mapping.csv": ["source_dataset", "source_column", "target_dataset",
                       "target_column", "score"],
    "correspondences.csv": ["id1", "id2", "score"],
    "membership.csv": ["record_id", "source", "cluster_id"],
    "fused.csv": None,  # header checked separately (needs _id)
}


def read_header(path):
    with open(path, newline="") as f:
        return next(csv.reader(f), [])


def _source_id_values():
    """Every value of every column of every visible source table — the only
    strings a submitted record id may be. (Cheap: sources are small.)"""
    values = set()

    def add_scalar(v):
        if isinstance(v, (str, int, float)) and not isinstance(v, bool):
            s = str(v).strip()
            if s:
                values.add(s)

    def add_record(rec):
        if isinstance(rec, dict):
            for v in rec.values():
                if isinstance(v, list):
                    for item in v:
                        add_scalar(item)
                else:
                    add_scalar(v)

    data_dir = WORKSPACE / "task" / "input" / "data"
    for path in sorted(data_dir.glob("*.csv")):
        with open(path, newline="") as f:
            for row in csv.reader(f):
                values.update(v.strip() for v in row if v and v.strip())
    # JSON-source tasks: records are dicts in a list
    for path in sorted(data_dir.glob("*.json")):
        if path.name.endswith("_metadata.json"):
            continue
        try:
            with open(path) as f:
                blob = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        for rec in blob if isinstance(blob, list) else [blob]:
            add_record(rec)
    for path in sorted(data_dir.glob("*.jsonl")):
        with open(path) as f:
            for line in f:
                try:
                    add_record(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return values


def check_record_ids(problems):
    """Submitted ids MUST be native source ids (values that literally appear
    in task/input/data). Loader-generated ids (alpha-02945, cluster-00000
    style) score ZERO downstream because nothing can join them back to the
    sources — this check catches that without any gold."""
    membership = SUBMISSION / "membership.csv"
    corr = SUBMISSION / "correspondences.csv"
    if not membership.is_file():
        return
    source_values = _source_id_values()

    def sample_unknown(path, columns, n=2000):
        unknown, total = [], 0
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                for col in columns:
                    value = (row.get(col) or "").strip()
                    if not value:
                        continue
                    total += 1
                    if value not in source_values:
                        unknown.append(value)
                if total >= n:
                    break
        return unknown, total

    unknown, total = sample_unknown(membership, ["record_id"])
    if total and len(unknown) > total * 0.02:
        problems.append(
            f"membership.csv: {len(unknown)}/{total} sampled record_id values "
            f"do not appear in any source table (e.g. {unknown[0]!r}). Use "
            f"the NATIVE ids from each source's id column, not "
            f"loader-generated ones."
        )
    if corr.is_file():
        unknown, total = sample_unknown(corr, ["id1", "id2"])
        if total and len(unknown) > total * 0.02:
            problems.append(
                f"correspondences.csv: {len(unknown)}/{total} sampled ids do "
                f"not appear in any source table (e.g. {unknown[0]!r}). Use "
                f"NATIVE source ids."
            )


_TOKEN = re.compile(r"[a-z0-9]+")

# Identifying-attribute candidates, best first (target-schema/task-agnostic:
# every MaDI domain names its human-readable key one of these or *name*/*title*)
_IDENTIFYING = ("name", "title", "product_name", "company", "org_name")


def _identifying_column(header):
    lowered = {c.strip().lower(): c for c in header}
    for cand in _IDENTIFYING:
        if cand in lowered:
            return lowered[cand]
    for c in header:
        lc = c.strip().lower()
        if lc != "_id" and ("name" in lc or "title" in lc):
            return c
    return None


def _member_row_texts(wanted_ids):
    """record_id -> list of full-row texts for every source row/record that
    contains that id as a value (same literal-value semantics as
    check_record_ids; sources are small, one pass)."""
    texts = {}

    def scan(scalars):
        hits = [s for s in scalars if s in wanted_ids]
        if hits:
            blob = " ".join(scalars)
            for h in hits:
                texts.setdefault(h, []).append(blob)

    data_dir = WORKSPACE / "task" / "input" / "data"
    for path in sorted(data_dir.glob("*.csv")):
        with open(path, newline="") as f:
            for row in csv.reader(f):
                scan([v.strip() for v in row if v and v.strip()])
    for path in sorted(data_dir.glob("*.json")):
        if path.name.endswith("_metadata.json"):
            continue
        try:
            with open(path) as f:
                blob = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        for rec in blob if isinstance(blob, list) else [blob]:
            if isinstance(rec, dict):
                scan(_record_scalars(rec))
    for path in sorted(data_dir.glob("*.jsonl")):
        with open(path) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict):
                    scan(_record_scalars(rec))
    return texts


def _record_scalars(rec):
    scalars = []
    for v in rec.values():
        for item in v if isinstance(v, list) else [v]:
            if isinstance(item, (str, int, float)) and not isinstance(item, bool):
                s = str(item).strip()
                if s:
                    scalars.append(s)
    return scalars


def check_fused_membership_alignment(problems, n_sample=20, min_resolved=5):
    """Semantic fused<->membership JOIN check (the permutation trap): id-SET
    checks pass a fully permuted mapping (every membership cluster_id exists
    in fused._id — just carrying another cluster's values). Sample up to
    n_sample multi-member clusters, join each fused row to its members'
    source records, and require the fused identifying attribute to share
    most of its tokens with AT LEAST ONE member record. A single mismatch is
    legitimate (fusion may canonicalize); a MAJORITY of mismatches is the
    permutation signature and fails the check."""
    fused_path = SUBMISSION / "fused.csv"
    membership_path = SUBMISSION / "membership.csv"
    if not fused_path.is_file() or not membership_path.is_file():
        return
    members = {}
    with open(membership_path, newline="") as f:
        for row in csv.DictReader(f):
            cid = (row.get("cluster_id") or "").strip()
            rid = (row.get("record_id") or "").strip()
            if cid and rid:
                members.setdefault(cid, []).append(rid)
    multi = sorted(c for c, m in members.items() if len(m) >= 2)
    if len(multi) < min_resolved:
        return  # too few multi-member clusters to carry a signal
    step = max(1, len(multi) // n_sample)
    sample = multi[::step][:n_sample]

    with open(fused_path, newline="") as f:
        reader = csv.DictReader(f)
        column = _identifying_column(reader.fieldnames or [])
        if column is None:
            return
        need = set(sample)
        fused_values = {}
        for row in reader:
            fid = (row.get("_id") or "").strip()
            if fid in need:
                fused_values[fid] = (row.get(column) or "").strip()
                need.discard(fid)
                if not need:
                    break

    texts = _member_row_texts({r for c in sample for r in members[c]})
    resolved, mismatched, example = 0, 0, None
    for cid in sample:
        fused_tokens = set(_TOKEN.findall(fused_values.get(cid, "").lower()))
        member_texts = [t for rid in members[cid] for t in texts.get(rid, ())]
        if not fused_tokens or not member_texts:
            continue  # unresolvable (empty value / foreign ids) — no signal
        resolved += 1
        best = max(
            len(fused_tokens & set(_TOKEN.findall(t.lower()))) / len(fused_tokens)
            for t in member_texts
        )
        if best < 0.5:
            mismatched += 1
            example = example or (cid, fused_values[cid])
    if resolved >= min_resolved and mismatched >= resolved * 0.5:
        problems.append(
            f"fused.csv looks PERMUTED against membership.csv: in "
            f"{mismatched}/{resolved} sampled multi-member clusters the fused "
            f"{column!r} value (e.g. cluster {example[0]!r} -> {example[1]!r}) "
            f"shares almost no tokens with ANY of that cluster's member "
            f"records in the source tables. This is the signature of "
            f"assigning _id positionally (engine/clusterer output order is "
            f"NOT your cluster order). Key each fused row BY the cluster_id "
            f"it was fused from (or rebuild membership.csv from the fusion "
            f"engine's per-row source-id column), then re-run this check."
        )


def check_cluster_structure(problems, warnings, advice=True):
    """Transitive over-merge detector (label-free, structural). A real-world
    entity can only appear a handful of times per source, so a cluster far
    larger than a small multiple of the source count is chained garbage —
    fusion then votes inside wrong groups and every value it picks is
    suspect, no matter the resolver. Observed: a 517-record cluster on a
    4-source task zeroed fusion while pairwise matching was excellent."""
    membership = SUBMISSION / "membership.csv"
    if not membership.is_file():
        return
    sizes: dict = {}
    sources: set = set()
    with open(membership, newline="") as f:
        for row in csv.DictReader(f):
            cid = row.get("cluster_id")
            if cid:
                sizes[cid] = sizes.get(cid, 0) + 1
            if row.get("source"):
                sources.add(row["source"])
    if not sizes or not sources:
        return
    n_sources = len(sources)
    biggest = max(sizes.values())
    warn_at, fail_at = 5 * n_sources, 25 * n_sources
    n_large = sum(1 for s in sizes.values() if s > warn_at)
    # Detection is contract, the remedy is knowledge: without advice the
    # message states the facts and the consequence, never the method.
    tail = _remedy("cluster_structure") or (
        "a cluster this large merges records of distinct entities, and "
        "every fused value produced from it is suspect")
    if biggest > fail_at:
        problems.append(
            f"membership.csv: largest cluster has {biggest} records across "
            f"{n_sources} sources ({n_large} clusters are oversized"
            f") — {tail}"
        )
    elif biggest > warn_at:
        warnings.append(
            f"membership.csv: largest cluster has {biggest} records across "
            f"{n_sources} sources — {tail}"
        )


# Membership completeness: the submission claims to integrate the given
# sources, so every source record must be accounted for — records absent
# from membership cannot appear in the fused output at all. The threshold
# leaves slack only for malformed rows.
COMPLETENESS_FAIL = 0.98


def _source_row_counts():
    """Records per visible source table (csv rows / json list entries /
    jsonl lines), keyed by file stem — the dataset naming the spec mandates
    for membership.csv's source column."""
    counts = {}
    data_dir = WORKSPACE / "task" / "input" / "data"
    for path in sorted(data_dir.glob("*.csv")):
        with open(path, newline="") as f:
            counts[path.stem] = max(sum(1 for _ in csv.reader(f)) - 1, 0)
    for path in sorted(data_dir.glob("*.json")):
        if path.name.endswith("_metadata.json"):
            continue
        try:
            with open(path) as f:
                blob = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        counts[path.stem] = len(blob) if isinstance(blob, list) else 1
    for path in sorted(data_dir.glob("*.jsonl")):
        with open(path) as f:
            counts[path.stem] = sum(1 for line in f if line.strip())
    return counts


def check_membership_completeness(problems, warnings):
    """EVERY source record must appear in membership — unmatched records as
    their own singleton cluster (SUBMISSION_SPEC; refinement skill). Count
    distinct record_ids per source label against the source table's rows."""
    path = SUBMISSION / "membership.csv"
    if not path.is_file():
        return
    seen = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            src, rid = row.get("source"), row.get("record_id")
            if src is None or rid is None:
                return  # malformed header — reported by the REQUIRED check
            seen.setdefault(src, set()).add(rid)
    for src, n_rows in sorted(_source_row_counts().items()):
        if not n_rows:
            continue
        if src not in seen:
            warnings.append(
                f"membership.csv: source table '{src}' is never referenced "
                f"— dropped entirely, or named differently from its file "
                f"stem (the spec requires stem naming)."
            )
            continue
        coverage = len(seen[src]) / n_rows
        if coverage < COMPLETENESS_FAIL:
            problems.append(
                f"membership.csv: only {len(seen[src])} of {n_rows} '{src}' "
                f"records appear ({coverage:.1%}) — EVERY source record must "
                f"be in membership, unmatched ones as their own singleton "
                f"cluster (include_singletons=True downstream). Dropped "
                f"records disappear from your fused output entirely."
            )
        elif coverage < 1.0:
            warnings.append(
                f"membership.csv: {n_rows - len(seen[src])} '{src}' "
                f"record(s) missing ({coverage:.1%} covered) — verify the "
                f"drops are deliberate."
            )


# Same-source over-merge detector: a cluster holding 2+ records from ONE
# source keeps a single fused row, so every extra same-source member is an
# entity that silently disappears from the output — a definitional output
# loss, independent of any scoring. Low rates may be genuine intra-source
# duplicates; high rates almost never are.


def _input_dataset_names() -> set:
    """Dataset names as they appear in task/input/data (agent-visible)."""
    names = set()
    data_dir = WORKSPACE / "task" / "input" / "data"
    if not data_dir.is_dir():
        return names
    for path in data_dir.iterdir():
        if path.suffix.lower() not in (".csv", ".json", ".jsonl"):
            continue
        stem = path.stem
        if stem.endswith("_metadata"):
            continue
        names.add(stem)
    return names


def check_sm_source_names(problems, warnings):
    """sm_mapping.source_dataset must name tables that actually exist.

    one archived run mapped every column from 'd1'..'d4' while the task
    ships dataset_1..dataset_4. Schema matching is scored by joining on those
    names, so the whole stage scored zero while every downstream stage worked
    perfectly and nothing else flagged it. Purely a name check against the
    agent's own input directory."""
    path = SUBMISSION / "sm_mapping.csv"
    if not path.is_file():
        return
    real = _input_dataset_names()
    if not real:
        return
    used = set()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            value = (row.get("source_dataset") or "").strip()
            if value:
                used.add(value)
    if not used:
        return
    unknown = sorted(used - real)
    if not unknown:
        return
    sample = ", ".join(repr(u) for u in unknown[:5])
    detail = (
        f"sm_mapping.csv: source_dataset value(s) {sample} do not match any "
        f"table in task/input/data ({', '.join(sorted(real))})"
    )
    if used.isdisjoint(real):
        problems.append(
            detail + " — NONE of your source_dataset values name a real "
            "input table, so this mapping cannot be joined to the data it "
            "describes. Use the dataset names exactly as the input files are "
            "named, not an alias you introduced while working."
        )
    else:
        warnings.append(detail + " — check these are not typos or aliases.")


def _labelled_pairs() -> dict:
    """Positive pairs from the agent's OWN label sets, keyed by run dir.
    Reads work/adl/runs/*/labels_final.csv — self-made data, nothing else."""
    out = {}
    root = WORKSPACE / "work" / "adl" / "runs"
    if not root.is_dir():
        return out
    for run in sorted(root.iterdir()):
        labels = run / "labels_final.csv"
        if not labels.is_file():
            continue
        positives = set()
        try:
            with open(labels, newline="") as f:
                for row in csv.DictReader(f):
                    if str(row.get("label", "")).strip().upper() in ("TRUE", "1"):
                        a, b = str(row.get("id1")), str(row.get("id2"))
                        positives.add(tuple(sorted((a, b))))
        except OSError:
            continue
        if positives:
            out[run.name] = positives
    return out


BLOCK_RECALL_FAIL = 0.80


CHAIN_SIZE_FACTOR = 3      # cluster size > this x n_sources is chain-shaped
CHAIN_ABS_FLOOR = 8        # ...and at least this many records
CHAIN_RECORD_SHARE_FAIL = 0.05   # share of ALL records sitting in such clusters


def check_cluster_chaining(problems, warnings, advice=True):
    """Fail on transitive chaining — distinct from legitimate duplication.

    Same-source membership is reported, not gated: whether a source
    repeats entities is a property of that source. Chains are a different
    animal and always wrong — they merge records that were never pairwise
    matched at all."""
    path = SUBMISSION / "membership.csv"
    if not path.is_file():
        return
    sizes = {}
    sources = set()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            cid, src = row.get("cluster_id"), row.get("source")
            if cid is None or src is None:
                return
            sizes[cid] = sizes.get(cid, 0) + 1
            sources.add(src)
    if not sizes:
        return
    n_sources = max(len(sources), 1)
    limit = max(CHAIN_SIZE_FACTOR * n_sources, CHAIN_ABS_FLOOR)
    chained = {cid: n for cid, n in sizes.items() if n > limit}
    n_records = sum(sizes.values())
    share = sum(chained.values()) / n_records if n_records else 0.0
    if not chained:
        return
    biggest = sorted(chained.items(), key=lambda kv: -kv[1])[:5]
    detail = (
        # The exact limit is deliberately not quoted: capping cluster
        # size at the limit satisfies the arithmetic without fixing the
        # matching that chained them.
        f"membership.csv: {len(chained)} cluster(s) hold more records than "
        f"{n_sources} sources can contribute to one entity; the largest "
        f"are " + ", ".join(f"{c} ({n})" for c, n in biggest)
        + f" — together {share:.1%} of all clustered records"
    )
    guidance = _remedy("cluster_chaining") or (
        " — records of distinct entities are grouped together, and every "
        "fused value produced from these clusters is unreliable.")
    if share > CHAIN_RECORD_SHARE_FAIL:
        problems.append(detail + guidance)
    else:
        warnings.append(detail + guidance)


def _load_diagnostics():
    """Load the advice half FROM THE WORKSPACE, never from beside this
    file.

    The harness runs its own pristine copy of this script against a
    workspace, so a plain import would resolve next to the pristine copy
    and hand every arm the advice — including the arms defined by not
    having it. Presence in the WORKSPACE is the policy, so the same
    question gets the same answer whoever runs the check.
    """
    path = WORKSPACE / "scripts" / "_self_check_diagnostics.py"
    if not path.is_file():
        return None
    try:
        import importlib.util as _ilu
        spec = _ilu.spec_from_file_location("_self_check_diagnostics", path)
        module = _ilu.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:      # noqa: BLE001 — a broken half is no half
        return None


_diag = _load_diagnostics()


def _bind_diagnostics() -> None:
    """Hand the diagnostic half the state and helpers it shares with the
    contract half. It holds no copy of its own, so the two can never
    disagree about what the workspace is."""
    if _diag is None:
        return
    _diag.bind(WORKSPACE=WORKSPACE, SUBMISSION=SUBMISSION,
               _input_dataset_names=_input_dataset_names,
               _labelled_pairs=_labelled_pairs,
               _membership_hash=_membership_hash,
               _target_schema_props=_target_schema_props,
               _usable_fusion_eval_exists=_usable_fusion_eval_exists,
               inspect_clusters=globals().get("inspect_clusters"))


def _remedy(key: str) -> str:
    """The sentence saying what to DO about a structural finding, or ""
    when this arm ships no advice. The FACTS are reported either way."""
    if _diag is None:
        return ""
    return _diag.REMEDY.get(key, "")


def _latest_stamped_row(kind: str, sha_field: str, path_field: str,
                        artifact) -> dict | None:
    """The newest stamped row that measured THIS artifact. Rows that
    scored a work-dir copy or a single pair's predictions do not bind —
    per-pair measurement plus concatenation is the normal EM flow, and
    binding those would flag every multi-pair run."""
    log = WORKSPACE / "work" / "metrics_log.jsonl"
    if not log.is_file():
        return None
    try:
        target = Path(artifact).resolve()
    except OSError:
        return None
    latest = None
    try:
        for line in log.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("kind") != kind \
                    or not row.get(sha_field) or not row.get(path_field):
                continue
            try:
                measured = (WORKSPACE / str(row[path_field])).resolve() \
                    if not str(row[path_field]).startswith("/") \
                    else Path(str(row[path_field])).resolve()
            except OSError:
                continue
            if measured != target:
                continue
            if latest is None or float(row.get("ts") or 0) >= float(
                    latest.get("ts") or 0):
                latest = row
    except OSError:
        return None
    return latest


def check_measurement_binding(problems: list) -> None:
    """The latest measurement must DESCRIBE the shipped artifact.

    A row without a hash predates the stamping era and is skipped; once a
    stamped row exists, an artifact that changed since it was scored is a
    contract problem in every arm — the remedy costs seconds and cannot
    be satisfied by acknowledgment."""
    import hashlib

    for kind, sha_field, path_field, artifact, remedy in (
            ("em_self_eval", "pred_sha256", "pred",
             SUBMISSION / "correspondences.csv",
             "re-run scripts/eval_self.py score against it"),
            ("fusion_self_eval", "fused_sha256", "fused",
             SUBMISSION / "fused.csv",
             "re-run scripts/eval_self.py fusion against it")):
        row = _latest_stamped_row(kind, sha_field, path_field, artifact)
        if row is None or not artifact.is_file():
            continue
        try:
            shipped = hashlib.sha256(
                artifact.read_bytes()).hexdigest()[:16]
        except OSError:
            continue
        if row[sha_field] != shipped:
            problems.append(
                f"{artifact.relative_to(WORKSPACE)} changed since your "
                f"last measurement of it (ledger row ts {row.get('ts')}) "
                f"— the number you would act on describes a file that no "
                f"longer exists. {remedy}, then re-run "
                f"scripts/self_check.py.")


def check_rebuild_entrypoint(warnings: list) -> None:
    """Contract fact, reported in every arm: acceptance re-executes
    work/rebuild.sh against a fresh workspace copy and compares what it
    produces to submission/. Missing here is a warning so you hear it
    early; at acceptance it is a refusal."""
    if not (WORKSPACE / "work" / "rebuild.sh").is_file():
        warnings.append(
            "work/rebuild.sh not found — the submission contract requires "
            "a rebuild entrypoint that regenerates submission/ from your "
            "workspace (refs/SUBMISSION_SPEC.md); acceptance re-runs it")


def advice_expected() -> bool:
    """Whether THIS workspace's arm gets the diagnostic half of this script.

    The checks below split into two kinds. CONTRACT checks answer "is this
    submission well-formed" — missing files, bad headers, ids that join
    nowhere, records dropped from membership. DIAGNOSTIC checks answer "is
    this integration any good" — chained clusters, blocking recall, a
    fusion grid left unmeasured — and they carry real method advice in
    their text.

    That advice is scaffolding, and a workspace meant to show what gets
    worked out unaided must not receive it from the format checker on
    every submission update — so it is not shipped there at all.
    """
    # Presence IS the policy: the advice lives in a module that ships
    # only with an arm entitled to it, so there is no branch to read and
    # no flag to flip. kit.json still records the arm's intent for the
    # archive, and a mismatch between the two would be a build bug.
    return _diag is not None


def action_log_expected() -> bool:
    """Whether THIS workspace's arm was ever told about the action log.

    refs/kit.json is written by the workspace builder. Absent -> True, so
    every workspace built before the marker existed keeps its old behaviour.
    """
    marker = WORKSPACE / "refs" / "kit.json"
    if not marker.is_file():
        return True
    try:
        return bool(json.loads(marker.read_text()).get("action_log", True))
    except (json.JSONDecodeError, OSError):
        return True


def check_action_log(warnings):
    """SOFT protocol check: warn — never fail — when the
    agent's reasoning log is missing or structurally broken. The harness
    measures coverage separately; this is the agent-facing nudge.

    Silent for arms that never received the protocol (lean kits): a checker
    demanding a file no prompt asked for sends the agent chasing a rule it
    was never given — the same reason the brief withholds the broker clause.
    """
    if not action_log_expected():
        return
    path = WORKSPACE / "work" / "action_log.jsonl"
    if not path.is_file():
        warnings.append(
            "work/action_log.jsonl missing — the action-log protocol in "
            "your system prompt requires one JSON line per semantic action "
            "(what + why)")
        return
    entries, bad = [], 0
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
                entries.append(entry if isinstance(entry, dict) else bad)
            except json.JSONDecodeError:
                bad += 1
    if bad:
        warnings.append(f"action_log.jsonl: {bad} unparseable line(s)")
    missing = sum(1 for e in entries if isinstance(e, dict) and any(
        k not in e for k in ("seq", "action_type", "what", "why")))
    if missing:
        warnings.append(
            f"action_log.jsonl: {missing}/{len(entries)} entries lack a "
            f"required field (seq, action_type, what, why)")
    seqs = [e.get("seq") for e in entries
            if isinstance(e, dict) and isinstance(e.get("seq"), int)]
    if any(b <= a for a, b in zip(seqs, seqs[1:])):
        warnings.append("action_log.jsonl: seq not strictly increasing")


def _data_rows(path):
    """Row count excluding the header."""
    with open(path, newline="") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def _membership_hash(path):
    """Same contract as scripts/fusion_experiments.py membership_hash():
    sha256 over sorted 'record_id|source|cluster_id' lines, first 12 hex.
    Kept dependency-free here because self_check also runs as a pristine
    copy outside the workspace."""
    import hashlib

    try:
        with open(path, newline="") as f:
            lines = sorted(f"{r['record_id']}|{r['source']}|{r['cluster_id']}"
                           for r in csv.DictReader(f))
    except (OSError, KeyError, TypeError):
        return None
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12]


def _provided_validation_mode() -> str:
    """Which official validation data this arm was BUILT with (refs/kit.json,
    written by the workspace builder). Absent key -> 'self_made', so every
    workspace built before the D4 arms existed keeps its old behaviour."""
    marker = WORKSPACE / "refs" / "kit.json"
    if not marker.is_file():
        return "self_made"
    try:
        return str(json.loads(marker.read_text())
                   .get("provided_validation", "self_made"))
    except (json.JSONDecodeError, OSError):
        return "self_made"


def _usable_fusion_eval_exists():
    # Provided-validation arms (D4): the official split ships pre-converted
    # and IS the usable eval set — without this, the bake-off requirement
    # below would silently switch off in exactly the arms that get the best
    # validation data (no broker response ever exists there).
    if _provided_validation_mode() in ("fusion", "fusion_em") and (
            WORKSPACE / "refs" / "official_fusion_validation.csv").is_file():
        return True
    responses = WORKSPACE / "work" / "fusion_eval" / "responses"
    if not responses.is_dir():
        return False
    for resp in sorted(responses.glob("*.json")):
        try:
            payload = json.loads(resp.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("ok") is True and payload.get("n_records", 0) > 0:
            return True
    return False


# An operating point is a DECISION, and it is only defensible against the
# sweep the agent itself ran. A hand-picked cutoff reliably lands far to the
# precision side of that sweep, discarding pairs blocking had already
# surfaced, and re-deriving it from the sweep is one of the largest cheap
# gains available at this stage. Printing the curve does not prevent this, so
# this refuses instead.


def check_deliverables_non_empty(problems):
    """A header-only deliverable must fail loudly.

    Every other check here degrades to silence on an empty file: the native-id
    sampler sees total==0 and skips its threshold, and the fused<->membership
    alignment check returns early because it finds too few multi-member
    clusters to carry a signal. So a membership.csv containing nothing but its
    header passed self_check completely, and the episode submitted very many
    fused rows against zero membership rows — scoring died on
    'cannot derive fusion anchor' and the run produced no fusion result.
    """
    for name in ("correspondences.csv", "membership.csv", "fused.csv"):
        path = SUBMISSION / name
        if path.is_file() and _data_rows(path) == 0:
            problems.append(
                f"{name}: header only, no data rows — this scores ZERO. "
                f"Write the file from the artifact you actually produced."
            )

    fused_p, memb_p = SUBMISSION / "fused.csv", SUBMISSION / "membership.csv"
    if fused_p.is_file() and memb_p.is_file():
        n_fused, n_memb = _data_rows(fused_p), _data_rows(memb_p)
        # Membership names the members of each cluster, so it can never be
        # shorter than the number of clusters. Far fewer rows than fused rows
        # means it was written from the wrong object or only partially.
        if n_fused and n_memb < n_fused:
            problems.append(
                f"membership.csv has {n_memb} rows for {n_fused} fused rows — "
                f"every fused cluster needs at least one membership row "
                f"(singletons included). Rebuild membership from the SAME "
                f"grouping that produced fused.csv."
            )


def cluster_report():
    """Informational cluster-shape report : the enforcement
    checks report EXTREMES (largest cluster, duplication rates); nobody ever
    handed the agent the size distribution or named which clusters to open.
    Evidence, not judgment — this never affects ok/problems."""
    path = SUBMISSION / "membership.csv"
    if not path.is_file():
        return None
    sizes: dict[str, int] = {}
    cluster_sources: dict[str, set] = {}
    per_source: dict[tuple, int] = {}
    all_sources: set = set()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            cid, src = row.get("cluster_id"), row.get("source")
            if cid is None or src is None:
                return None   # malformed header — the REQUIRED check reports it
            sizes[cid] = sizes.get(cid, 0) + 1
            cluster_sources.setdefault(cid, set()).add(src)
            per_source[(cid, src)] = per_source.get((cid, src), 0) + 1
            all_sources.add(src)
    if not sizes:
        return None
    n_sources = len(all_sources)
    histogram: dict[str, int] = {}
    for size in sizes.values():
        if size <= 10:
            key = str(size)
        elif size <= 25:
            key = "11-25"
        elif size <= 100:
            key = "26-100"
        else:
            key = ">100"
        histogram[key] = histogram.get(key, 0) + 1
    dup_by_cluster: dict[str, dict] = {}
    for (cid, src), count in per_source.items():
        if count > 1:
            dup_by_cluster.setdefault(cid, {})[src] = count
    suspects = [cid for cid in sizes
                if cid in dup_by_cluster or sizes[cid] > n_sources]
    suspects.sort(key=lambda cid: (
        -max(dup_by_cluster.get(cid, {}).values(), default=1), -sizes[cid]))
    dubious = [{"cluster_id": cid, "size": sizes[cid],
                "n_sources": len(cluster_sources[cid]),
                "same_source": dup_by_cluster.get(cid, {})}
               for cid in suspects[:5]]
    return {
        "n_clusters": len(sizes),
        "n_sources": n_sources,
        "size_histogram": dict(sorted(
            histogram.items(), key=lambda kv: (len(kv[0]), kv[0]))),
        "max_cluster_size": max(sizes.values()),
        "n_clusters_larger_than_n_sources": sum(
            1 for s in sizes.values() if s > n_sources),
        "n_clusters_with_same_source_duplicates": len(dup_by_cluster),
        "dubious_clusters": dubious,
        "note": (
            "Open the dubious clusters record-by-record (join membership to "
            "your source tables) before trusting EM or fusion numbers: an "
            "oversized or same-source cluster usually merges DISTINCT "
            "entities. Trace the correspondences that connect its members — "
            "a high-score wrong match points at matching or the keys "
            "feeding it (normalization/blocking); a low-score transitive "
            "bridge is refinement's to cut."
        ) if dubious else None,
    }


def _target_schema_props() -> set:
    """Declared property names of the target schema (the submission
    contract's vocabulary). Empty set when unreadable — checks depending on
    it then skip rather than misfire."""
    path = WORKSPACE / "task" / "input" / "schemamatching" / "target_schema.json"
    try:
        schema = json.loads(path.read_text())
    except (OSError, ValueError):
        return set()
    props = schema.get("properties")
    if isinstance(props, dict):
        return set(props)
    items = schema.get("items")
    if isinstance(items, dict) and isinstance(items.get("properties"), dict):
        return set(items["properties"])
    return set()


def check_schema_contract(problems, warnings) -> None:
    """Mechanical contract checks against the target schema — zero labels.

    A single mis-spelled target name is expensive and invisible: writing
    ``release_date`` in sm_mapping.csv while your OWN fused.csv header
    correctly spells ``release-date`` costs real schema-matching score,
    because the mapping is scored against the schema's names and nothing
    else surfaces the typo. Both directions checked:
    sm_mapping target columns must be declared schema properties, and every
    schema property should appear in the fused.csv header (a missing column
    scores zero on that attribute — deliberate omission deserves a warning,
    not silence).
    """
    props = _target_schema_props()
    if not props:
        return
    sm_path = SUBMISSION / "sm_mapping.csv"
    if sm_path.is_file():
        with open(sm_path, newline="") as f:
            targets = {row.get("target_column", "").strip()
                       for row in csv.DictReader(f)}
        unknown = sorted(t for t in targets if t and t not in props)
        if unknown:
            problems.append(
                f"sm_mapping.csv: target_column values {unknown} are not "
                f"properties of target_schema.json — the mapping is scored "
                f"against the schema's exact names (check spelling: "
                f"hyphens vs underscores)."
            )
    fused_path = SUBMISSION / "fused.csv"
    if fused_path.is_file():
        header = set(read_header(fused_path))
        absent = sorted(p for p in props if p not in header)
        if absent:
            warnings.append(
                f"fused.csv: target-schema attributes {absent} are missing "
                f"from the header — each scores zero for every entity. If "
                f"the sources genuinely carry no such values, note that in "
                f"report.md; otherwise add the column."
            )


def check_blocking_submitted(problems) -> None:
    """blocking/candidates.csv is a required deliverable: without it the
    blocking stage cannot be evaluated at all."""
    if not (SUBMISSION / "blocking" / "candidates.csv").is_file():
        problems.append(
            "missing: blocking/candidates.csv — submit your FULL candidate "
            "set (header id1,id2); blocking is scored over exactly this file."
        )


def phase_contract_expected() -> bool:
    """Whether this workspace's brief asks for the per-phase files
    (normalization/, matching/scored_pairs.csv). Set by the workspace
    builder in refs/kit.json; absent means the older four-file contract."""
    marker = WORKSPACE / "refs" / "kit.json"
    try:
        return json.loads(marker.read_text()).get("contract") == "phases-v1"
    except (OSError, ValueError, AttributeError):
        return False


_FLOAT_INT_RE = re.compile(r"^-?\d+\.0+$")


def _integer_props() -> set:
    """Target-schema properties declared as integers."""
    path = WORKSPACE / "task" / "input" / "schemamatching" / "target_schema.json"
    try:
        schema = json.loads(path.read_text())
    except (OSError, ValueError):
        return set()
    props = schema.get("properties")
    if not isinstance(props, dict):
        props = (schema.get("items") or {}).get("properties") or {}
    out = set()
    for name, spec in props.items():
        kind = spec.get("type") if isinstance(spec, dict) else None
        if kind == "integer" or (isinstance(kind, list) and "integer" in kind):
            out.add(name)
    return out


def check_phase_files(problems) -> None:
    """The per-phase files of the phases-v1 contract (refs/SUBMISSION_SPEC.md):
    present, with the required header, complete, and never left half-written."""
    leftovers = sorted(p.relative_to(SUBMISSION).as_posix()
                       for p in SUBMISSION.rglob("*.tmp"))
    if leftovers:
        problems.append(
            f"submission/ holds unfinished temporary files {leftovers[:5]} — "
            f"rename each to its final name once it is fully written.")

    props = _target_schema_props()
    integers = _integer_props()
    source_ids = None
    for stem, n_rows in sorted(_source_row_counts().items()):
        path = SUBMISSION / "normalization" / f"{stem}.csv"
        if not path.is_file():
            problems.append(f"missing: normalization/{stem}.csv")
            continue
        header = [c.strip() for c in read_header(path)]
        if not header or header[0] != "record_id":
            problems.append(f"normalization/{stem}.csv: first column must be "
                            f"record_id (header {header[:4]})")
            continue
        unknown = sorted(c for c in header[1:] if props and c not in props)
        if unknown:
            problems.append(f"normalization/{stem}.csv: columns {unknown} are "
                            f"not target-schema attributes")
        ids, float_ints = set(), set()
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                ids.add((row.get("record_id") or "").strip())
                for column, value in row.items():
                    if column in integers and value \
                            and _FLOAT_INT_RE.match(value.strip()):
                        float_ints.add(column)
        if n_rows and len(ids - {""}) < n_rows:
            problems.append(f"normalization/{stem}.csv: {len(ids - {''})} of "
                            f"{n_rows} records — every record of the source "
                            f"must have a row")
        if source_ids is None:
            source_ids = _source_id_values()
        foreign = [i for i in ids - {""} if i not in source_ids]
        if foreign:
            problems.append(f"normalization/{stem}.csv: record_id values "
                            f"{sorted(foreign)[:3]} do not appear in the "
                            f"source tables — use the source's own ids")
        if float_ints:
            problems.append(f"normalization/{stem}.csv: integers written with "
                            f"a decimal part in {sorted(float_ints)[:5]} — "
                            f"write 3, not 3.0 (values compare as strings)")

    path = SUBMISSION / "matching" / "scored_pairs.csv"
    if not path.is_file():
        problems.append("missing: matching/scored_pairs.csv")
    else:
        header = [c.strip() for c in read_header(path)]
        if header[:4] != ["id1", "id2", "score", "decision"]:
            problems.append(f"matching/scored_pairs.csv: header {header[:4]} "
                            f"!= required ['id1', 'id2', 'score', 'decision']")
        else:
            bad = 0
            with open(path, newline="") as f:
                for row in csv.DictReader(f):
                    bad += (row.get("decision") or "").strip() not in ("0", "1")
            if bad:
                problems.append(f"matching/scored_pairs.csv: {bad} rows with a "
                                f"decision other than 0 or 1")

    path = SUBMISSION / "fusion" / "provenance.csv"
    if path.is_file():
        header = [c.strip() for c in read_header(path)]
        if header[:3] != ["_id", "attribute", "record_ids"]:
            problems.append(f"fusion/provenance.csv: header {header[:3]} != "
                            f"required ['_id', 'attribute', 'record_ids']")


def main() -> int:
    problems = []
    warnings = []
    for name, columns in REQUIRED.items():
        path = SUBMISSION / name
        if not path.is_file():
            problems.append(f"missing: {name}")
            continue
        header = read_header(path)
        if columns and [c.strip() for c in header[:len(columns)]] != columns:
            problems.append(f"{name}: header {header} != required {columns}")
        if name == "fused.csv" and "_id" not in header:
            problems.append("fused.csv: no _id column")

    fused = SUBMISSION / "fused.csv"
    membership = SUBMISSION / "membership.csv"
    if fused.is_file() and membership.is_file():
        with open(fused, newline="") as f:
            reader = csv.DictReader(f)
            fused_ids = {row.get("_id") for row in reader}
        member_cluster_ids = set()
        orphan = 0
        with open(membership, newline="") as f:
            for row in csv.DictReader(f):
                cid = row.get("cluster_id")
                member_cluster_ids.add(cid)
                if cid not in fused_ids:
                    orphan += 1
        if orphan:
            problems.append(
                f"membership.csv: {orphan} rows whose cluster_id has no "
                f"matching fused._id"
            )
        stale = fused_ids - member_cluster_ids - {None}
        if stale:
            problems.append(
                f"fused.csv: {len(stale)} rows whose _id appears nowhere in "
                f"membership.cluster_id (e.g. {sorted(stale)[:3]}) — stale or "
                f"renumbered fusion output; regenerate membership.csv and "
                f"fused.csv from the SAME final clustering."
            )

    advice = advice_expected()

    # Contract: is the submission well-formed and joinable? Always run.
    check_deliverables_non_empty(problems)
    check_record_ids(problems)
    check_fused_membership_alignment(problems)
    check_sm_source_names(problems, warnings)
    check_membership_completeness(problems, warnings)
    check_schema_contract(problems, warnings)
    check_blocking_submitted(problems)
    if phase_contract_expected():
        check_phase_files(problems)

    # Structural over-merge DETECTION is contract, not advice: the
    # advice-gated version silently disarmed the tripwire in no-advice
    # arms, which then shipped 100-300-record blob clusters with ok:true
    # and lost half their entity coverage. The two structural checks run
    # in EVERY arm; only their remedy text is knowledge, so the no-advice
    # rendering states facts and consequences without the method.
    # Diagnostic checks below stay advice-gated: they exist to hand out
    # method advice.
    check_cluster_structure(problems, warnings, advice=advice)
    check_cluster_chaining(problems, warnings, advice=advice)
    check_rebuild_entrypoint(warnings)
    check_measurement_binding(problems)
    if _diag is not None:
        _bind_diagnostics()
        for check in _diag.CHECKS:
            check(problems, warnings)

    # Deliverable coherence: you cannot have matched a pair you never
    # blocked — if submitted candidates exist, the submitted correspondences
    # must (mostly) be contained in them. Catches truncated/sampled
    # candidates files (a 5k-row sample cratered the blocking
    # deliverable while matching was fine).
    cand_path = SUBMISSION / "blocking" / "candidates.csv"
    corr_path = SUBMISSION / "correspondences.csv"
    if cand_path.is_file() and corr_path.is_file():
        # Only meaningful when the candidates file uses the id1/id2 contract —
        # a nonstandard header is a different problem, not "truncated"
        # (M4 review: DictReader None-keys made everything look missing).
        # Stream the candidate file and keep ONLY the pairs the correspondence
        # set asks about. Materializing it (plus its mirror) peaked at 4.7 GB
        # on a 367 MB file and was OOM-killed on a 1.4 GB one — and this runs
        # at EVERY segment boundary, so the cost is paid many times an episode.
        if {"id1", "id2"}.issubset(set(read_header(cand_path))):
            with open(corr_path, newline="") as f:
                corr = [(r.get("id1"), r.get("id2")) for r in csv.DictReader(f)]
            wanted = {p for p in corr} | {(b, a) for a, b in corr}
            cand = set()
            with open(cand_path, newline="") as f:
                for r in csv.DictReader(f):
                    pair = (r.get("id1"), r.get("id2"))
                    if pair in wanted:
                        cand.add(pair)
        else:
            cand = None
            with open(corr_path, newline="") as f:
                corr = [(r.get("id1"), r.get("id2")) for r in csv.DictReader(f)]
        if cand is not None:
            cand |= {(b, a) for a, b in cand}
        if cand is not None and corr:
            missing = sum(1 for p in corr if p not in cand)
            if missing > len(corr) * 0.05:
                problems.append(
                    f"blocking/candidates.csv looks truncated: {missing}/"
                    f"{len(corr)} correspondences are not in it — export "
                    f"your FULL candidate set, not a sample."
                )

    if not (SUBMISSION / "report.md").is_file():
        problems.append("missing: report.md")

    if advice:
        check_action_log(warnings)
    output = {"ok": not problems, "problems": problems,
              "warnings": warnings if advice else []}
    # cluster_report is evidence rather than advice, but it is evidence about
    # integration QUALITY (cluster sizes, co-clustered same-source members) —
    # the same diagnosis the checks above spell out, just unlabelled. A
    # no-advice arm has to look at its own clusters.
    report = cluster_report() if advice else None
    if report is not None:
        output["cluster_report"] = report   # last: it is by far the largest
    print(json.dumps(output, indent=1))
    # Plain-text tail. The JSON already carries everything, but this script is
    # almost always run through a pipe (`| tail -40`, `| head -60`, `| grep`,
    # `| python -c ...`), and a warning sitting in the middle of a long JSON
    # object is exactly what those drop. Warnings are the diagnostics that
    # cost nothing to act on and everything to miss, so restate them briefly
    # where a tail-style pipe will still show them.
    # NO extra output on ANY stream. stdout is a machine contract: this is
    # commonly invoked as `... 2>&1 | python -c "json.load(sys.stdin)"`, and
    # anything printed to EITHER stream then lands inside the JSON and makes
    # the parse fail, costing the caller the whole report. The keys below are
    # ordered so ok/problems/warnings precede the bulky cluster_report and
    # survive a truncating pipe.
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
