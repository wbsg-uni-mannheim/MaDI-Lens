#!/usr/bin/env python3
"""Split self-made labels into DISJOINT train/val, and score predictions.

Split (deterministic, hash-based — rerunning never moves a pair between
sides, so train/val stay disjoint across iterations):

  python scripts/eval_self.py split --labels work/adl/runs/pairA/labels_final.csv \
      --out-train work/labels_train.csv --out-val work/labels_val.csv

Score a correspondence set (id1,id2[,score]) against the val split only.
--all-scores is the FULL scored candidate set (every blocked pair with its
score); without it the threshold curve only sees pairs that already passed
your cutoff, and this command refuses the result:

  python scripts/eval_self.py score --pred submission/correspondences.csv \
      --all-scores work/state/pair_scores.csv \
      --val work/labels_val.csv --note "threshold 0.85"

Retune the cutoff without re-scoring anything — the scored set is already on
disk, so trying twenty thresholds costs twenty seconds, not twenty pipeline
re-runs:

  python scripts/eval_self.py sweep --all-scores work/state/pair_scores.csv \
      --val work/labels_val.csv --apply 0.42 --out submission/correspondences.csv

Never train on pairs from the val file — that is the one rule that keeps
your own numbers meaningful.

Score your fused table against a fusion-eval set (from scripts/fusion_eval.py).
The set is keyed by a stable anchor record id, so ONE generated set re-scores
across re-clusterings — generate it once, then re-score after every upstream
change:

  python scripts/eval_self.py fusion \
      --eval work/fusion_eval/runs/fuse1/fusion_eval.csv \
      --membership submission/membership.csv --fused submission/fused.csv \
      --note "after blocking v2"
"""

import argparse
import ast
import csv
import hashlib
import math
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd

WORKSPACE = Path(__file__).resolve().parent.parent


def _em_skill_hint() -> str:
    """Mention the entity-matching playbook only when this workspace
    ships it (refs/kit.json says which skills are present)."""
    try:
        import json
        mode = json.loads(
            (WORKSPACE / "refs" / "kit.json").read_text()).get(
                "skills_mode", "full")
    except Exception:
        mode = "full"
    if mode == "full":
        return "see skills/entity-matching for why"
    return "note that"
def _sha256_of(path) -> str | None:
    """Hash of the file a ledger row scored — the row then DESCRIBES that
    exact artifact, and a later overwrite without re-measuring is
    detectable instead of silently passing every gate on a stale row."""
    import hashlib
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
    except OSError:
        return None


METRICS_LOG = WORKSPACE / "work" / "metrics_log.jsonl"
VAL_FRACTION = 0.4
MIN_VAL = 500  # validation floor per dataset pair
# A sweep argmax is a point estimate on a few hundred labeled pairs, so the
# top of the curve is a plateau, not a peak. Inside this relative band the
# sweep genuinely cannot rank two cutoffs — and every zero-label run measured
# so far sits at 93-100 precision and 54-91 recall, so the cheap side of a tie
# is the LOW cutoff. This picks the lowest threshold still inside the band.
RECALL_TIE_BAND = 0.02
# A probability classifier ships at its 0.5 default unless the sweep beats
# the default by at least this much F1 on your own validation split.
DEFAULT_GAIN = 0.03


def _snapshot_submission(note: str) -> None:
    """Keep a copy of submission/ alongside the number just measured.

    Every measurement is a decision point, and the version that scored best
    is worthless if it has been overwritten by the time you find out. Best
    effort only: a failed snapshot must never take down a scoring run."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import revisions

        revisions.snapshot(note, quiet=True)   # stdout here is the result JSON
    except Exception as exc:  # noqa: BLE001
        print(f"(revision snapshot skipped: {type(exc).__name__}: {exc})",
              file=sys.stderr)


def _pair_key(id1: str, id2: str) -> str:
    return "||".join(sorted([str(id1), str(id2)]))


def _hash_rank(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def cmd_split(args) -> int:
    """Stratified deterministic split: within each class, pairs are ordered
    by content hash and the top fraction goes to validation — same label set
    in, same split out, and the class balance carries over to both sides.
    The val fraction is raised above --val-fraction when needed to reach
    --min-val validation pairs (capped at 0.8 so training never starves)."""
    labels = pd.read_csv(args.labels, dtype=str)
    for col in ("id1", "id2", "label"):
        if col not in labels.columns:
            print(f"labels file needs id1,id2,label; has {list(labels.columns)}",
                  file=sys.stderr)
            return 1
    keys = labels.apply(lambda r: _pair_key(r["id1"], r["id2"]), axis=1)
    labels = labels.loc[~keys.duplicated()].copy()
    keys = keys.loc[labels.index]

    n = len(labels)
    frac = max(args.val_fraction, min(args.min_val / n, 0.8)) if n else 0.0
    is_pos = labels["label"].str.upper().isin(("TRUE", "1", "1.0"))
    ranks = keys.map(_hash_rank)
    is_val = pd.Series(False, index=labels.index)
    for cls_mask in (is_pos, ~is_pos):
        cls_index = labels.index[cls_mask]
        if len(cls_index) == 0:
            continue
        take = math.ceil(frac * len(cls_index))
        chosen = ranks.loc[cls_index].sort_values().index[:take]
        is_val.loc[chosen] = True

    train, val = labels[~is_val], labels[is_val]
    train.to_csv(args.out_train, index=False)
    val.to_csv(args.out_val, index=False)
    print(f"split {n} pairs ({int(is_pos.sum())} positive) -> "
          f"train {len(train)} ({int((is_pos & ~is_val).sum())} pos), "
          f"val {len(val)} ({int((is_pos & is_val).sum())} pos) — "
          f"stratified, disjoint by construction")
    if len(val) < args.min_val:
        print(f"WARNING: only {len(val)} validation pairs (< {args.min_val}) — "
              f"request more labels for this pair", file=sys.stderr)
    return 0


def cmd_score(args) -> int:
    val = pd.read_csv(args.val, dtype=str)
    pred = pd.read_csv(args.pred, dtype=str)
    # The curve is only two-sided if it is computed on a file that still
    # contains the pairs you REJECTED. --all-scores is that file.
    curve_src = getattr(args, "all_scores", None)
    sweep_frame, curve_source = pred, "filtered"
    if curve_src:
        try:
            sweep_frame = pd.read_csv(curve_src, dtype=str)
            curve_source = "all_scores"
        except OSError as exc:
            print(f"--all-scores {curve_src}: {exc}", file=sys.stderr)
            return 1
        if not {"id1", "id2", "score"}.issubset(sweep_frame.columns):
            print(f"--all-scores needs id1,id2,score; has "
                  f"{list(sweep_frame.columns)}", file=sys.stderr)
            return 1
    if not {"id1", "id2"}.issubset(pred.columns):
        print(f"predictions need id1,id2; has {list(pred.columns)}", file=sys.stderr)
        return 1
    pred_keys = {_pair_key(r.id1, r.id2) for r in pred.itertuples()}
    val_pos = {_pair_key(r.id1, r.id2) for r in val.itertuples()
               if str(r.label).upper() == "TRUE"}
    val_neg = {_pair_key(r.id1, r.id2) for r in val.itertuples()
               if str(r.label).upper() != "TRUE"}
    tp = len(pred_keys & val_pos)
    fp = len(pred_keys & val_neg)
    fn = len(val_pos - pred_keys)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    result = {
        "ts": time.time(), "kind": "em_self_eval", "note": args.note,
        # The validation split identifies WHICH pair this number describes.
        # Without it every EM row looks alike and a regression on one source
        # pair cannot be told from a different, harder pair being measured
        # next — which is why the regression check used to skip EM entirely.
        "pred": str(args.pred), "val": str(args.val),
        "pred_sha256": _sha256_of(args.pred),
        "n_val_pos": len(val_pos), "n_val_neg": len(val_neg),
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(f1, 4),
    }
    # Threshold sweep : reporting ONE number at whatever cutoff
    # produced this file makes the operating point invisible — you cannot see
    # what you are trading, only what you got. When the predictions carry a
    # score, show the whole curve so the choice is explicit.
    curve = _threshold_curve(sweep_frame, val_pos, val_neg)
    if curve:
        result["threshold_curve"] = curve
        # The operating point, as MACHINE-READABLE fields rather than only as
        # printed advice. A hand-picked cutoff tends to sit far to the
        # precision side of its own sweep, discarding pairs blocking had
        # already surfaced, and a printed curve saying so does not stop it.
        # self_check gates on these fields.
        best = max(curve, key=lambda r: (r["f1"], -float(r["threshold"])))
        result["shipped_f1"] = round(float(f1), 4)
        result["sweep_best_f1"] = round(float(best["f1"]), 4)
        result["sweep_best_threshold"] = best["threshold"]
        result["sweep_best_recall"] = round(float(best["recall"]), 4)
        # Truncated: the file only holds pairs that already passed the
        # shipped cutoff, so the curve cannot see below it — the argmax is a
        # bound of this file, not evidence of an optimum.
        result["curve_truncated"] = bool(
            curve_source == "filtered"
            and curve[0]["f1"] >= max(r["f1"] for r in curve))
        result["curve_source"] = curve_source
        # The cheap side of a statistical tie. Reported next to the argmax so
        # the agent can see that a lower cutoff costs nothing measurable.
        favoured = _recall_favoured(curve)
        if favoured is not None:
            result["sweep_recall_favoured_f1"] = round(float(favoured["f1"]), 4)
            result["sweep_recall_favoured_threshold"] = favoured["threshold"]
            result["sweep_recall_favoured_recall"] = round(
                float(favoured["recall"]), 4)
    METRICS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(METRICS_LOG, "a") as f:
        f.write(json.dumps(result) + "\n")
    _snapshot_submission(args.note or "after em score")
    print(json.dumps(result, indent=1))
    if curve:
        print("\nTHRESHOLD CURVE over your validation split "
              "(threshold: precision / recall / F1, n predicted):")
        for row in curve:
            print("  %-8s P=%.3f  R=%.3f  F1=%.3f  n=%d"
                  % (row["threshold"], row["precision"], row["recall"],
                     row["f1"], row["n_pred"]))
        print("  The argmax of F1 here is ONE candidate operating point, not "
              "automatically the right one — " + _em_skill_hint() + " this "
              "sample differs from the pairs you will actually score, and a "
              "later stage can still fix one of the two error kinds.")
        gap = float(best["f1"]) - float(f1)
        if gap > 0:
            print("  YOU SHIPPED  F1=%.3f (R=%.3f) | SWEEP BEST  F1=%.3f "
                  "(R=%.3f) at threshold %s — giving up %.3f F1 and %.3f "
                  "recall. If that trade is deliberate, say so in report.md; "
                  "self_check refuses a large unexplained gap."
                  % (f1, recall, best["f1"], best["recall"],
                     best["threshold"], gap,
                     float(best["recall"]) - float(recall)))
        if favoured is not None and \
                float(favoured["threshold"]) < float(best["threshold"]):
            print("  TIE BAND: threshold %s reaches F1=%.3f (R=%.3f) — within "
                  "%.0f%% of the argmax, i.e. this split cannot tell the two "
                  "apart, and it is the cheaper side of the tie. Prefer it "
                  "unless a measured downstream failure says otherwise."
                  % (favoured["threshold"], favoured["f1"], favoured["recall"],
                     RECALL_TIE_BAND * 100))
    if result.get("curve_truncated"):
        print("\nREFUSED: this curve is TRUNCATED. It was computed on "
              f"{args.pred}, which only contains pairs that already passed "
              "your cutoff, so it cannot show what happens BELOW it — its "
              "argmax is a property of the file, not an optimum.\n"
              "  Fix: have your matching stage also write EVERY blocked pair "
              "with its score (id1,id2,score), then re-run with\n"
              f"    --pred {args.pred} --all-scores work/state/pair_scores.csv "
              f"--val {args.val}\n"
              "  The number above is logged but flagged curve_truncated; it "
              "is not a basis for choosing a threshold.")
        return 1
    print("\nNOTE — how to read this: your validation split comes from "
          "committee-guided labeling, which SELECTS the pairs the committee "
          "disagreed on. Its negatives are therefore the hardest near-misses "
          "in the data, not a random sample of what you will score — so the "
          "precision you measure here is a LOWER BOUND on precision over your "
          "full candidate set, and low measured precision is weak evidence "
          "for tightening the threshold. Recall runs the other way: matches "
          "your blocking never surfaced are invisible here, so treat recall "
          "as optimistic. Both are properties of how this split was built, "
          "not of your matcher. To size the precision gap yourself, score the "
          "same matcher on a RANDOM sample of candidates labeled by the same "
          "teacher and compare the two.")
    return 0


def cmd_sweep(args) -> int:
    """Re-threshold a CACHED scored candidate set. No re-scoring, no retrain.

    Retuning a cutoff should cost one command, not a pipeline re-run. A
    matching stage that rebuilds its pair-feature matrix on every threshold
    change pays that cost per attempt, which is how a run ends up trying two
    or three cutoffs and stopping. Point this at the scored file your
    matching stage already produced and try twenty."""
    try:
        scores = pd.read_csv(args.all_scores, dtype=str)
    except OSError as exc:
        print(f"{args.all_scores}: {exc}", file=sys.stderr)
        return 1
    if not {"id1", "id2", "score"}.issubset(scores.columns):
        print(f"needs id1,id2,score; has {list(scores.columns)}",
              file=sys.stderr)
        return 1
    val = pd.read_csv(args.val, dtype=str)
    val_pos = {_pair_key(r.id1, r.id2) for r in val.itertuples()
               if str(r.label).upper() == "TRUE"}
    val_neg = {_pair_key(r.id1, r.id2) for r in val.itertuples()
               if str(r.label).upper() != "TRUE"}
    curve = _threshold_curve(scores, val_pos, val_neg)
    if not curve:
        print("no usable score column — nothing to sweep", file=sys.stderr)
        return 1
    best = max(curve, key=lambda r: (r["f1"], -float(r["threshold"])))
    favoured = _recall_favoured(curve)
    print("TWO-SIDED SWEEP over %s (%d scored pairs):" %
          (args.all_scores, len(scores)))
    for row in curve:
        marks = []
        if row is best:
            marks.append("<- F1 argmax")
        if favoured is not None and row["threshold"] == favoured["threshold"]:
            marks.append("<- cheap side of the tie")
        print("  %-8s P=%.3f  R=%.3f  F1=%.3f  n=%d %s"
              % (row["threshold"], row["precision"], row["recall"],
                 row["f1"], row["n_pred"], "  ".join(marks)))
    default_point = None
    if args.kind == "probability":
        # A classifier probability has a natural decision rule; the sweep
        # exists to test it, not to replace it. 0.5 is the operating point
        # unless the curve beats it by DEFAULT_GAIN on your own validation.
        default_point = _point_metrics(scores, 0.5, val_pos, val_neg)
        best_gain = round(float(best["f1"]) - default_point["f1"], 4)
        print("\nPROBABILITY DEFAULT: at 0.5 this scores "
              "P=%.3f R=%.3f F1=%.3f (n=%d); the argmax gains %+0.3f F1."
              % (default_point["precision"], default_point["recall"],
                 default_point["f1"], default_point["n_pred"], best_gain))
        print("A probability classifier ships at 0.5 unless the gain is at "
              "least %.2f F1 — applying any other cutoff records this "
              "comparison, and class imbalance belongs in training (class "
              "weights), not in the cutoff." % DEFAULT_GAIN)
    if args.apply is None:
        print("\nNothing written. Re-run with --apply <threshold> --out "
              "<file> to materialise a correspondence set at that cutoff.")
        return 0
    keep = scores[pd.to_numeric(scores["score"], errors="coerce")
                  >= float(args.apply)]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    keep[["id1", "id2", "score"]].to_csv(out, index=False)
    applied_point = _point_metrics(scores, float(args.apply), val_pos, val_neg)
    record = {"kind": "em_sweep_apply", "ts": time.time(),
              "score_kind": args.kind, "threshold": float(args.apply),
              "f1_at_applied": applied_point["f1"],
              "recall_at_applied": applied_point["recall"],
              "all_scores": str(args.all_scores), "val": str(args.val),
              "out": str(out), "n_kept": int(len(keep))}
    if default_point is not None:
        record["f1_at_default"] = default_point["f1"]
        record["gain_over_default"] = round(
            applied_point["f1"] - default_point["f1"], 4)
    METRICS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(METRICS_LOG, "a") as f:
        f.write(json.dumps(record) + "\n")
    print(f"\nwrote {len(keep)} correspondences at threshold "
          f"{args.apply} -> {out}")
    print("Now score it:  python scripts/eval_self.py score "
          f"--pred {out} --all-scores {args.all_scores} --val {args.val} "
          f"--note 'threshold {args.apply}'")
    return 0


def _point_metrics(pred, cutoff: float, val_pos: set, val_neg: set) -> dict:
    """P/R/F1 of `pred` cut at exactly `cutoff` — used for the 0.5 default
    of a probability classifier, which the sampled curve may not include."""
    keys = set()
    for row in pred.itertuples():
        try:
            if float(getattr(row, "score")) >= cutoff:
                keys.add(_pair_key(row.id1, row.id2))
        except (TypeError, ValueError):
            continue
    tp = len(keys & val_pos)
    fp = len(keys & val_neg)
    fn = len(val_pos - keys)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    return {"precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "n_pred": len(keys)}


def cmd_probe_precision(args) -> int:
    """Estimate precision on the CANDIDATE distribution above your shipped
    threshold — not on the validation split.

    Your validation negatives were CHOSEN for being hard (that is what
    committee selection does), so precision measured there is a lower
    bound, often far below reality. This probe samples random blocked
    candidates above the cutoff and has the teacher label exactly those —
    a representative sample, usable for measurement only.

    Two steps: without --collect it FILES a label_pairs request (one
    labeling invocation from your quota) and tells you where the response
    will land; with --collect <id> it reads the response and writes the
    estimate to the ledger."""
    import random
    import uuid

    if args.collect:
        rid = args.collect
        response_path = WORKSPACE / "work" / "adl" / "responses" / f"{rid}.json"
        if not response_path.is_file():
            print(f"no response yet at {response_path} — the request may "
                  f"still be running", file=sys.stderr)
            return 1
        response = json.loads(response_path.read_text())
        if not response.get("ok"):
            print(f"probe failed: {response.get('error')}", file=sys.stderr)
            return 1
        n_true = int(response.get("n_true") or 0)
        n_false = int(response.get("n_false") or 0)
        n_unsure = int(response.get("n_unsure") or 0)
        decided = n_true + n_false
        precision = (n_true / decided) if decided else None
        entry = {"kind": "em_precision_probe", "ts": time.time(),
                 "probe_id": rid,
                 "threshold": args.threshold,
                 "n_sampled": decided + n_unsure
                 + int(response.get("n_failed") or 0)
                 + int(response.get("n_missing") or 0),
                 "n_true": n_true, "n_false": n_false, "n_unsure": n_unsure,
                 "precision_candidate_dist":
                     round(precision, 4) if precision is not None else None}
        METRICS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(METRICS_LOG, "a") as f:
            f.write(json.dumps(entry) + "\n")
        print(json.dumps(entry, indent=1))
        if precision is not None:
            print(f"\nCandidate-distribution precision at threshold "
                  f"{args.threshold}: {precision:.3f} "
                  f"({n_true} same / {n_false} different, "
                  f"{n_unsure} unsure excluded). Compare this against the "
                  f"precision your validation split reports — the val "
                  f"figure is a lower bound (its negatives were chosen for "
                  f"being hard).")
        return 0

    if not (args.left and args.right):
        print("filing a probe needs --left and --right (the source CSVs "
              "the pair ids come from)", file=sys.stderr)
        return 1
    scores = pd.read_csv(args.all_scores, dtype=str)
    if not {"id1", "id2", "score"}.issubset(scores.columns):
        print(f"--all-scores needs id1,id2,score; has "
              f"{list(scores.columns)}", file=sys.stderr)
        return 1
    numeric = pd.to_numeric(scores["score"], errors="coerce")
    above = scores[numeric >= float(args.threshold)]
    if above.empty:
        print("no candidates above the threshold — nothing to probe",
              file=sys.stderr)
        return 1
    rng = random.Random(int(args.seed))
    take = min(int(args.n), len(above))
    picked = above.sample(n=take, random_state=int(args.seed))
    rid = f"probe{uuid.uuid4().hex[:8]}"
    request = {"id": rid, "kind": "label_pairs",
               "left_csv": args.left, "right_csv": args.right,
               "left_id_column": args.left_id,
               "right_id_column": args.right_id,
               "pairs": [[str(r.id1), str(r.id2)]
                         for r in picked.itertuples()]}
    requests_dir = WORKSPACE / "work" / "adl" / "requests"
    requests_dir.mkdir(parents=True, exist_ok=True)
    tmp = requests_dir / f".{rid}.json.tmp"
    tmp.write_text(json.dumps(request, indent=1))
    tmp.replace(requests_dir / f"{rid}.json")
    print(f"filed {take} pairs above threshold {args.threshold} as "
          f"request '{rid}' (costs ONE labeling invocation). The response "
          f"lands at work/adl/responses/{rid}.json — then run:\n"
          f"  python scripts/eval_self.py probe-precision "
          f"--all-scores {args.all_scores} --threshold {args.threshold} "
          f"--collect {rid}")
    return 0


def _threshold_curve(pred, val_pos: set, val_neg: set) -> list:
    """precision/recall/F1 across the score range of `pred`.

    Computed purely from the agent's own predictions and its own validation
    labels. Returns [] when the predictions carry no usable score column, in
    which case a single operating point is all that exists."""
    if "score" not in getattr(pred, "columns", []):
        return []
    scored = []
    for row in pred.itertuples():
        try:
            value = float(getattr(row, "score"))
        except (TypeError, ValueError):
            continue
        if value != value:          # NaN: each one would otherwise count as a
            continue                # distinct "value" and dilute the spacing
        scored.append((value, _pair_key(row.id1, row.id2)))
    if len(scored) < 2:
        return []
    # Select on RAW scores and round only when printing. Rounding first and
    # then filtering `v >= cutoff` meant that whenever round(max, 4) rounded
    # UP, the top cutoff admitted NOTHING and every metric there read 0.000,
    # which reads as an argument for a LOWER cutoff.
    values = sorted({v for v, _ in scored})
    if len(values) < 2:
        return []
    # ~12 cutoffs spanning the observed range. Slicing every Nth DISTINCT
    # value stops short of the top whenever the count is not a multiple of the
    # step, so the highest cutoffs printed still admitted most of the
    # predictions and the precision end of the trade stayed invisible.
    # Sample by POSITION across the whole range and always include the top.
    n = min(12, len(values))
    idx = sorted({round(i * (len(values) - 1) / (n - 1)) for i in range(n)})
    cutoffs = [values[i] for i in idx]
    curve = []
    for cutoff in cutoffs:
        keys = {k for v, k in scored if v >= cutoff}
        tp = len(keys & val_pos)
        fp = len(keys & val_neg)
        fn = len(val_pos - keys)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = (2 * precision * recall / (precision + recall)
              if precision + recall else 0.0)
        if not keys:
            continue            # a cutoff that selects nothing measures nothing
        curve.append({"threshold": f"{cutoff:.4g}",
                      "precision": round(precision, 4),
                      "recall": round(recall, 4),
                      "f1": round(f1, 4),
                      "n_pred": len(keys)})
    return curve


def _recall_favoured(curve: list) -> dict | None:
    """The LOWEST cutoff whose F1 is within RECALL_TIE_BAND of the argmax.

    Reported alongside the argmax, never instead of it: self_check's
    operating-point gate compares against the true argmax, and moving that
    goalpost would quietly widen the band the gate tolerates."""
    if not curve:
        return None
    best_f1 = max(float(r["f1"]) for r in curve)
    if best_f1 <= 0:
        return None
    floor = best_f1 * (1.0 - RECALL_TIE_BAND)
    inside = [r for r in curve if float(r["f1"]) >= floor]
    if not inside:
        return None
    return min(inside, key=lambda r: float(r["threshold"]))


def _norm_value(v) -> str:
    s = "" if v is None else str(v)
    s = " ".join(s.strip().lower().split())
    return "" if s in ("nan", "none") else s


# --- schema-aware value comparison ------------------------------------------
# Kept byte-identical in eval_self.py and fusion_experiments.py (pinned by
# tests/test_kit_comparator.py) so the bake-off and the self-eval agree on
# what "correct" means.
_YEAR_RE = re.compile(r"(?:^|\D)([12][0-9]{3})(?:\D|$)")
_DATEISH_RE = re.compile(r"^[12][0-9]{3}([-/.][0-9]{1,2}([-/.][0-9]{1,2})?)?$")
_LIST_SEP_RE = re.compile(r"[|;]")

# The numeric tolerances your fused values are evaluated at, per attribute:
# ("abs", x) accepts |a - b| <= x; ("rel", x) accepts |a - b| <= x * max(|a|,|b|);
# ("drift", (floor, rate)) accepts |a - b| <= max(floor, rate * |expected|), for
# a count that keeps growing between crawls. Attributes not listed here use
# _DEFAULT_NUMERIC_TOLERANCE. A tolerance forgives how a value is WRITTEN —
# rounding, a unit conversion, a rating on a coarser scale — never sources that
# disagree about the fact, so the windows are narrow: pick the right value,
# do not count on the band.
_ATTR_TOLERANCE = {
    "duration": ("abs", 5.0),
    "criticscore": ("abs", 1.0),
    "userscore": ("abs", 0.1),
    # a reference count is an integer fact; there is nothing to round
    "referenced_works_count": ("abs", 0.0),
    # a citation count is a snapshot that grows between crawls
    "cited_by_count": ("drift", (2.0, 0.10)),
    "revenue": ("rel", 0.02),
    "assets": ("rel", 0.02),
    "vram_gb": ("rel", 0.02),
    "storage_gb": ("rel", 0.02),
    "read_speed_mb_s": ("rel", 0.02),
    "write_speed_mb_s": ("rel", 0.02),
    "width_mm": ("rel", 0.02),
    "length_mm": ("rel", 0.02),
    "height_mm": ("rel", 0.02),
    "weight_g": ("rel", 0.02),
}
_DEFAULT_NUMERIC_TOLERANCE = ("rel", 0.05)

# How a list-valued attribute is compared. Where the expected value is a set of
# labels drawn from a taxonomy that does not claim to be exhaustive (genres, a
# release's labels), EVERY expected member has to be present and extra members
# are tolerated; everywhere else the whole set has to be reproduced exactly.
# Sharing one member is never enough — a 40-track album would "match" a
# 2-track single on one shared title.
_LIST_SUBSET_ATTRS = {"genres", "label"}

# Date attributes compared as a WHOLE calendar date: padding a partial date is
# your normalization job, so a value that stops at the year or the month is not
# the same date. Every other date-shaped attribute (a release YEAR, a founding
# year) still compares by year alone.
_FULL_DATE_ATTRS = {"release-date", "release_date"}


# Attributes that are YEARS even when the schema types them as a number
# (a year attribute can be `type: integer` with no pattern). Without this
# they fall to the numeric branch, where the default 5% relative tolerance is
# a HUNDRED YEARS wide — 2005 would match 2100.
_YEARLIKE_ATTRS = {"publication_year", "releaseyear", "founded", "year",
                   "release-date", "release_date", "publicationyear"}


def load_schema_props(path) -> dict:
    """attr -> property spec from the target schema (an agent-visible input).
    Best-effort: no schema -> {} -> plain normalized equality."""
    try:
        props = json.loads(Path(path).read_text()).get("properties", {})
        return {k: v for k, v in props.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


def _list_tokens(s: str) -> set:
    """Tokens of an array-valued attribute in any serialization that reaches
    a CSV: a JSON list, a Python list literal (what pandas writes when you
    assign a real list to a column), or a '|'-separated string. Comparing one
    representation against another as raw strings can never match, which
    silently scored whole list attributes as 0."""
    if s.startswith("[") and s.endswith("]"):
        for loader in (json.loads, ast.literal_eval):
            try:
                data = loader(s)
            except (ValueError, SyntaxError):
                continue
            if isinstance(data, (list, tuple, set)):
                return {_norm_value(x) for x in data if _norm_value(x)}
    return {t.strip() for t in _LIST_SEP_RE.split(s) if t.strip()}


def _looks_listy(s: str) -> bool:
    return bool(_LIST_SEP_RE.search(s)) or (s.startswith("[") and s.endswith("]"))


def values_match(attr: str, left, right, schema_props: dict | None) -> bool:
    """Schema-aware comparison at the tolerances your submission is evaluated
    with: the per-attribute numeric tolerance from _ATTR_TOLERANCE, year-only
    for date attributes (whole-date for _FULL_DATE_ATTRS), and set comparison
    for list attributes in any
    serialization. Verdicts from your fusion-eval set are free-format ('2010')
    while fused values follow the schema (''), so plain string
    equality scored correct values wrong — and wrong ones right — on format
    alone."""
    a, b = _norm_value(left), _norm_value(right)
    if not a or not b:
        return a == b
    spec = (schema_props or {}).get(attr) or {}
    declared = spec.get("type")
    attr_key = str(attr).strip().lower()

    # Numerics FIRST: a duration of 2486 seconds or a weight of 1200 g looks
    # exactly like a year to the date heuristic, which would compare it for
    # equality and silently discard the tolerance. Year-like attributes are
    # the exception in the other direction and are excluded explicitly.
    if declared in ("number", "integer") and attr_key not in _YEARLIKE_ATTRS:
        try:
            num_a, num_b = float(a), float(b)
        except ValueError:
            pass
        else:
            kind, tol = _ATTR_TOLERANCE.get(attr_key,
                                            _DEFAULT_NUMERIC_TOLERANCE)
            if kind == "abs":
                limit = tol
            elif kind == "drift":
                floor, rate = tol
                limit = max(floor, rate * abs(num_b))
            else:
                limit = tol * max(abs(num_a), abs(num_b))
            # +1e-9: a difference EQUAL to the window must pass, and in
            # binary floating point |7.4 - 7.3| computes to 0.10000000000000053
            return abs(num_a - num_b) <= limit + 1e-9

    pattern = str(spec.get("pattern") or "")
    date_pattern = bool(re.search(r"(\[0-9\]|\\d)\{4\}", pattern))
    if date_pattern or (_DATEISH_RE.match(a) and _DATEISH_RE.match(b)):
        if attr_key in _FULL_DATE_ATTRS:
            # separators normalised, a time part dropped; a bare year loses
            day = lambda v: re.split(r"[ t]", v.replace("/", "-"), maxsplit=1)[0]
            return day(a) == day(b)
        year_a, year_b = _YEAR_RE.search(a), _YEAR_RE.search(b)
        if year_a and year_b:
            return year_a.group(1) == year_b.group(1)

    if declared == "array" or _looks_listy(a) or _looks_listy(b):
        set_a, set_b = _list_tokens(a), _list_tokens(b)
        if set_a and set_b:
            if attr_key in _LIST_SUBSET_ATTRS:
                return set_b <= set_a
            return set_a == set_b
    return a == b
# ---------------------------------------------------------------------------


def _parse_anchors(raw) -> list:
    """The eval set's 'anchors' cell -> [(source, record_id), ...] (all of the
    entity's native member ids). Re-scoring tries them in order and uses the
    first still present in the current membership."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return []
    return [(str(m[0]), str(m[1])) for m in data
            if isinstance(m, (list, tuple)) and len(m) == 2] \
        if isinstance(data, list) else []


def _row_is_conflicted(row) -> bool:
    """True when the eval row's sources disagreed on the value.

    Prefers the recorded source_values (present in teacher-built sets);
    falls back to check_kind for sets that carry only the tag. A set with
    neither column is treated as all-conflicting, which is what the
    conflict-only generators used to produce.
    """
    raw = getattr(row, "source_values", None)
    if raw is not None and str(raw) not in ("", "nan"):
        try:
            values = json.loads(str(raw))
        except (TypeError, ValueError):
            values = None
        # A non-EMPTY dict is evidence; an empty one carries none, so it
        # falls through rather than passing as "the sources agreed".
        if isinstance(values, dict) and values:
            distinct = {str(v).strip().lower() for v in values.values()
                        if str(v).strip().lower() not in ("", "nan", "none")}
            return len(distinct) > 1
    kind = getattr(row, "check_kind", None)
    if kind is not None and str(kind) not in ("", "nan"):
        return str(kind) != "plausibility"
    return True


def cmd_fusion(args) -> int:
    ev = pd.read_csv(args.eval, dtype=str)
    need = {"anchors", "attribute", "correct_value"}
    if not need.issubset(ev.columns):
        print(f"fusion-eval file needs {sorted(need)}; has {list(ev.columns)}",
              file=sys.stderr)
        return 1
    mem = pd.read_csv(args.membership, dtype=str)
    if not {"record_id", "source", "cluster_id"}.issubset(mem.columns):
        print(f"membership needs record_id,source,cluster_id; has "
              f"{list(mem.columns)}", file=sys.stderr)
        return 1
    fused = pd.read_csv(args.fused, dtype=str)
    if "_id" not in fused.columns:
        print(f"fused needs an _id column; has {list(fused.columns)}",
              file=sys.stderr)
        return 1

    # Re-join through the CURRENT membership: stable anchor -> today's cluster
    # id -> fused row. This is what lets one eval set survive re-clustering.
    anchor_to_cluster: dict[tuple[str, str], str] = {}
    for r in mem.itertuples(index=False):
        anchor_to_cluster.setdefault(
            (str(r.source), str(r.record_id)), str(r.cluster_id))
    fused_by_id: dict = {}
    for _, r in fused.iterrows():
        fused_by_id.setdefault(str(r["_id"]), r)
    fused_cols = set(fused.columns)
    schema_props = load_schema_props("task/input/schemamatching/target_schema.json")

    LOW_SUPPORT = 5   # below this, per-attribute accuracy is noise
    # Whether this eval set records what each source said, or at least tags
    # each row's kind. With neither there is no way to tell a decided row
    # from an agreed one, so the conflict-subset figures are withheld rather
    # than guessed — a set that simply lacks the columns is not a set where
    # every row happened to be a conflict.
    conflict_info = ("source_values" in ev.columns
                     or "check_kind" in ev.columns)

    n_total = len(ev)
    n_resolved = n_correct = n_attr_missing = 0
    n_intact = n_intact_correct = 0
    split_entities: set = set()
    n_conflict = n_conflict_correct = 0
    split_examples: list = []
    by_attr: dict[str, dict] = {}
    # Keyed by ENTITY (the anchors cell), not by eval row: an eval set is
    # long-format — one row per (entity, attribute) — so counting cluster
    # ids per row makes every multi-attribute entity look like a pile of
    # colliding anchors. Measured: a PERFECTLY clustered papers pipeline
    # reported 933 collisions and coverage 0.097 from 1033 rows over 100
    # entities. Two archived runs tuned their matcher against that ghost.
    resolved_cid_by_entity: dict = {}
    correct_by_entity: dict = {}
    for row in ev.itertuples(index=False):
        cid = None
        anchors = _parse_anchors(row.anchors)
        for key in anchors:
            cid = anchor_to_cluster.get(key)
            if cid is not None:
                break   # first surviving member wins (deterministic order)
        if cid is None or cid not in fused_by_id:
            continue   # no member of the entity is in the current pipeline
        n_resolved += 1
        resolved_cid_by_entity[str(row.anchors)] = cid
        # SPLIT ANCHORS  — the mirror of the collision check
        # below. The eval entity's members were ONE entity when this set was
        # generated; if they now sit in DIFFERENT clusters, the pipeline has
        # split it, and the "fusion" check on this row is really scoring a
        # single-source passthrough — no conflict was ever resolved. Scoring
        # stays unchanged (this is the submitted pipeline's real output), but
        # a high split rate means the accuracy below is measuring matching,
        # not fusion, and points at ENTITY MATCHING recall.
        member_cids = {anchor_to_cluster.get(k) for k in anchors}
        member_cids.discard(None)
        is_split = len(member_cids) > 1
        if is_split:
            # Entity-level, same reason as the collision counter: counting
            # per row multiplies one split entity by its attribute count.
            split_entities.add(str(row.anchors))
            if len(split_examples) < 8:
                split_examples.append(
                    {"attribute": str(row.attribute),
                     "clusters": sorted(str(c) for c in member_cids)[:4]})
        attr = str(row.attribute)
        stats = by_attr.setdefault(attr, {"n": 0, "correct": 0})
        if attr not in fused_cols:
            n_attr_missing += 1
            continue
        stats["n"] += 1
        hit = values_match(attr, fused_by_id[cid][attr], row.correct_value,
                           schema_props)
        if not is_split:
            n_intact += 1
            n_intact_correct += int(hit)
        # DISCRIMINATIVE rows: the sources disagreed, so this row is one
        # your resolver actually decided. Rows where every source agrees
        # score identically under EVERY strategy — they inflate accuracy
        # and flatten the ranking between resolvers.
        if conflict_info and _row_is_conflicted(row):
            n_conflict += 1
            n_conflict_correct += int(hit)
        if hit:
            n_correct += 1
            stats["correct"] += 1
            correct_by_entity[str(row.anchors)] = (
                correct_by_entity.get(str(row.anchors), 0) + 1)

    accuracy = n_correct / n_resolved if n_resolved else 0.0
    # RESOLUTION vs COVERAGE. The old `coverage` field was
    # n_resolved/n_total, which is pinned at 1.0 even when clustering has
    # collapsed: an over-merged mega-cluster still gives every anchor SOME
    # fused row, so resolution looks perfect exactly when clustering is at
    # its worst.
    # The honest signal is COLLISIONS: eval anchors were distinct entities
    # when this eval set was generated, so two anchors resolving to the
    # SAME cluster today means they have been merged into one. `coverage`
    # now counts DISTINCT resolved clusters — it drops when entities
    # collapse together and recovers when they are separated again.
    # A collision is a symptom to DIAGNOSE, not an auto-verdict: it usually
    # means over-merge, but if the membership at eval-generation time had
    # wrongly SPLIT one entity, a later correct merge also collides —
    # inspect the listed clusters before acting.
    n_split = len(split_entities)
    resolution_rate = n_resolved / n_total if n_total else 0.0
    # Entity-level throughout: n_entities_total is how many distinct entities
    # the eval set describes, n_entities_resolved how many the pipeline can
    # still find, and a COLLISION is two DIFFERENT entities landing in one
    # cluster — which is the over-merge signal this was always meant to be.
    n_entities_total = ev["anchors"].astype(str).nunique() if n_total else 0
    n_entities_resolved = len(resolved_cid_by_entity)
    cid_counts = Counter(resolved_cid_by_entity.values())
    n_distinct = len(cid_counts)
    n_anchor_collisions = n_entities_resolved - n_distinct
    colliding_clusters = {
        cid: n for cid, n in cid_counts.most_common(8) if n > 1
    }
    coverage = n_distinct / n_entities_total if n_entities_total else 0.0

    # ALL-ENTITIES ACCURACY — the number to optimize. `accuracy` below is
    # over rows the pipeline can still resolve, so it CANNOT DROP when a
    # hard entity is discarded or welded into a blob: the challenge just
    # leaves the denominator. Here every eval row counts, and when two
    # eval entities share one cluster only ONE keeps its answer slot
    # (deterministic: lexicographically first) — the other entity's rows
    # score wrong, exactly like an unresolved entity. Dropping or
    # over-merging challenging entities therefore LOWERS this number.
    keeper_by_cid: dict = {}
    for ent, cid in resolved_cid_by_entity.items():
        cur = keeper_by_cid.get(cid)
        if cur is None or ent < cur:
            keeper_by_cid[cid] = ent
    kept_entities = set(keeper_by_cid.values())
    n_correct_kept = sum(c for e, c in correct_by_entity.items()
                         if e in kept_entities)
    accuracy_all_entities = n_correct_kept / n_total if n_total else 0.0

    # RECORD SURVIVAL : the eval set can only score value
    # accuracy on entities it can still find — it is structurally blind to
    # records silently falling out of the pipeline (dropped from membership,
    # or grouped into a cluster with no fused row). Survival is that missing
    # instrument: per source table, the fraction of its records that reach a
    # fused row. A drop here after a matching/refinement change means the
    # change is discarding records, no matter how accuracy moves.
    fused_ids = set(fused_by_id)
    surviving: dict[str, set] = {}
    seen_ids: dict[str, set] = {}
    for r in mem.itertuples(index=False):
        src = str(r.source)
        seen_ids.setdefault(src, set()).add(str(r.record_id))
        if str(r.cluster_id) in fused_ids:
            surviving.setdefault(src, set()).add(str(r.record_id))
    survival = {}
    for path in sorted(Path("task/input/data").glob("*")):
        if path.suffix == ".csv":
            with open(path, newline="") as f:
                n_rows = max(sum(1 for _ in csv.reader(f)) - 1, 0)
        elif path.suffix == ".json" and not path.name.endswith("_metadata.json"):
            try:
                blob = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                continue
            n_rows = len(blob) if isinstance(blob, list) else 1
        elif path.suffix == ".jsonl":
            with open(path) as f:
                n_rows = sum(1 for line in f if line.strip())
        else:
            continue
        if n_rows and path.stem in seen_ids:
            survival[path.stem] = round(
                len(surviving.get(path.stem, ())) / n_rows, 4)
    per_attr = {
        attr: {"n": s["n"],
               "accuracy": round(s["correct"] / s["n"], 4) if s["n"] else None,
               # per-attribute accuracy on a handful of values is NOISE —
               # never tune a resolver against a LOW-SUPPORT number
               "reliability": ("ok" if s["n"] >= LOW_SUPPORT
                               else "LOW-SUPPORT (directional only)")}
        for attr, s in sorted(by_attr.items())
    }
    result = {
        "ts": time.time(), "kind": "fusion_self_eval", "note": args.note,
        "eval": str(args.eval), "fused": str(args.fused),
        "fused_sha256": _sha256_of(args.fused),
        "n_eval": n_total, "n_resolved": n_resolved,
        "n_entities": n_entities_total,
        "n_entities_resolved": n_entities_resolved,
        "n_attr_missing": n_attr_missing, "n_correct": n_correct,
        # headline: every eval row in the denominator (unresolved,
        # over-merged/shadowed, missing-attribute all wrong)
        "accuracy_all_entities": round(accuracy_all_entities, 4),
        "accuracy": round(accuracy, 4),
        # coverage = DISTINCT clusters resolved / eval anchors — it drops
        # when formerly-separate entities collapse into one cluster.
        # resolution_rate is the old permissive fraction (kept for
        # continuity; it stays high even under severe over-merge).
        "coverage": round(coverage, 4),
        "resolution_rate": round(resolution_rate, 4),
        "n_anchor_collisions": n_anchor_collisions,
        "colliding_clusters": colliding_clusters,
        # split anchors: eval entities your pipeline has torn apart. These
        # rows score a single-source passthrough, not a fusion decision.
        "n_split_anchors": n_split,
        "split_anchor_rate": (round(n_split / n_entities_resolved, 4)
                             if n_entities_resolved else 0.0),
        "split_anchor_examples": split_examples,
        "accuracy_intact_anchors": (round(n_intact_correct / n_intact, 4)
                                    if n_intact else None),
        "n_intact_scored": n_intact,
        # THE number to compare resolvers on: accuracy restricted to rows
        # whose sources disagreed. `accuracy` above mixes in rows every
        # strategy gets right, so two very different resolvers can differ
        # by a couple of points there while differing hugely here.
        "accuracy_conflict_rows": (round(n_conflict_correct / n_conflict, 4)
                                   if n_conflict else None),
        "n_conflict_rows": n_conflict if conflict_info else None,
        "record_survival": survival,
        "per_attribute": per_attr,
        # schema-aware comparison: year-tolerant dates, per-attribute
        # numeric tolerances, list overlap in either serialization
        "comparator": "schema_aware_v2",
    }
    METRICS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(METRICS_LOG, "a") as f:
        f.write(json.dumps(result) + "\n")
    _snapshot_submission(args.note or "after fusion score")
    print(json.dumps(result, indent=1))
    print(f"\nHEADLINE: accuracy_all_entities={accuracy_all_entities:.4f} "
          f"— correct answers over ALL {n_total} eval rows. Unresolved "
          f"entities, entities sharing a cluster with another eval entity "
          f"(only one keeps the slot), and missing attributes all count "
          f"as WRONG. Optimize THIS number: `accuracy` "
          f"({accuracy:.4f} over resolved rows only) cannot drop when "
          f"challenging entities are discarded or merged away.")
    if survival:
        print("\nRECORD SURVIVAL (fraction of each source's records that "
              "reach a fused row): "
              + ", ".join(f"{s}={v:.1%}" for s, v in sorted(survival.items()))
              + " — if any of these DROPPED after a change, records are "
              "being discarded upstream (membership/clustering), which no "
              "accuracy number will show you.")
    if n_anchor_collisions:
        print(f"\nANCHOR COLLISIONS: {n_anchor_collisions} eval anchors "
              f"resolve to a cluster ALREADY claimed by another anchor "
              f"(clusters: "
              + ", ".join(f"{c} x{n}" for c, n in colliding_clusters.items())
              + "). These anchors were distinct entities when this eval set "
              "was built — sharing a cluster now usually means OVER-MERGE "
              "(and accuracy above cannot see it). Inspect those clusters "
              "before tuning fusion: if the merged records are genuinely "
              "one entity (the eval-time clustering had split it), the "
              "merge is an improvement and this flag is benign.")
    if n_split:
        print(f"\nSPLIT ANCHORS: {n_split} of {n_entities_resolved} resolved "
              f"eval entities have their members in DIFFERENT clusters "
              f"({100 * n_split / n_entities_resolved:.0f}%). Each was ONE entity when "
              "the eval set was built, so those rows score a single-source "
              "passthrough — no conflict was resolved and no resolver choice "
              "could change them. accuracy_intact_anchors "
              f"({result['accuracy_intact_anchors']}) is the number that "
              "reflects your FUSION decisions; the gap between it and "
              "accuracy is a MATCHING-recall problem, not a fusion one.")
    if n_conflict:
        print(f"\nCONFLICT ROWS: {n_conflict} of {n_resolved} resolved eval "
              f"rows had DISAGREEING sources; accuracy on them is "
              f"{result['accuracy_conflict_rows']} vs {result['accuracy']} "
              "overall. Only these rows are decided by your resolver — the "
              "rest score the same under every strategy. Compare fusion "
              "strategies on accuracy_conflict_rows; use accuracy for the "
              "headline only.")
    print("\nNOTE: a noisy signal — famous-entity biased. accuracy is over "
          "resolved anchors only. coverage counts DISTINCT resolved "
          "clusters per eval anchor — it drops when entities collapse "
          "together even though every anchor still finds a fused row. "
          "Per-attribute accuracies marked LOW-SUPPORT rest "
          "on too few verified values to tune against — judge those "
          "attributes by cross-source agreement instead.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("split")
    ps.add_argument("--labels", required=True)
    ps.add_argument("--out-train", required=True)
    ps.add_argument("--out-val", required=True)
    ps.add_argument("--val-fraction", type=float, default=VAL_FRACTION)
    ps.add_argument("--min-val", type=int, default=MIN_VAL)
    ps.set_defaults(fn=cmd_split)
    pc = sub.add_parser("score")
    pc.add_argument("--pred", required=True)
    pc.add_argument("--val", required=True)
    pc.add_argument("--all-scores", default=None,
                    help="EVERY blocked pair with its score (id1,id2,score). "
                         "Without it the threshold curve is one-sided and "
                         "this command refuses the result.")
    pc.add_argument("--note", default="")
    pc.set_defaults(fn=cmd_score)
    pw = sub.add_parser("sweep", help="re-threshold a cached scored set — "
                                      "no re-scoring, no retrain")
    pw.add_argument("--all-scores", required=True)
    pw.add_argument("--val", required=True)
    pw.add_argument("--apply", default=None,
                    help="materialise the correspondence set at this cutoff")
    pw.add_argument("--kind", choices=("similarity", "probability"),
                    default="similarity",
                    help="what the score IS: a similarity has no natural "
                         "cutoff and sweeps freely; a classifier "
                         "probability defaults to 0.5")
    pw.add_argument("--out", default="submission/correspondences.csv")
    pw.set_defaults(fn=cmd_sweep)
    pb = sub.add_parser("probe-precision",
                        help="estimate precision on the CANDIDATE "
                             "distribution above your threshold — the val "
                             "split's figure is a lower bound")
    pb.add_argument("--all-scores", required=True)
    pb.add_argument("--threshold", type=float, required=True)
    pb.add_argument("--n", type=int, default=200)
    pb.add_argument("--seed", type=int, default=7)
    pb.add_argument("--left", default=None,
                    help="left source CSV (required when filing)")
    pb.add_argument("--right", default=None)
    pb.add_argument("--left-id", default="id")
    pb.add_argument("--right-id", default="id")
    pb.add_argument("--collect", default=None, metavar="RID",
                    help="read the response and write the ledger entry")
    pb.set_defaults(fn=cmd_probe_precision)
    pf = sub.add_parser("fusion")
    pf.add_argument("--eval", required=True,
                    help="fusion_eval.csv from scripts/fusion_eval.py")
    pf.add_argument("--membership", required=True,
                    help="submission/membership.csv (record_id,source,cluster_id)")
    pf.add_argument("--fused", required=True, help="submission/fused.csv (_id,...)")
    pf.add_argument("--note", default="")
    pf.set_defaults(fn=cmd_fusion)
    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
