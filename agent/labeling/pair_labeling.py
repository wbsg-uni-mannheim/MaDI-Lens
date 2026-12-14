"""Teacher-direct labeling of an EXPLICIT pair list.

The committee selects informative pairs for TRAINING; a measurement needs
a representative sample, which is exactly what the committee never gives.
This executor labels a caller-chosen list with the teacher directly —
committee bypassed BY DESIGN — so eval_self's precision probe can estimate
candidate-distribution precision above the shipped threshold (precision
measured on committee-chosen negatives is a lower bound).

Probe labels are a MEASUREMENT SAMPLE: they are never ingested into the
label pool and never enter training (the broker enforces both).
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from agent import config

_PROMPT = config.PROMPTS / "labeling" / "pair_label.txt"
MAX_PAIRS = 500


class PairRequestError(ValueError):
    pass


def validate_request(request: dict, cfg, state, workspace: Path,
                     enforce_quota: bool = True) -> None:
    from agent.labeling.broker import RequestError, ensure_inside_workspace

    if enforce_quota and state.invocations >= cfg.max_invocations:
        raise RequestError(
            f"labeling quota exhausted ({cfg.max_invocations} "
            f"invocations/episode)")
    if enforce_quota and state.teacher_spend_usd >= cfg.max_teacher_usd:
        raise RequestError(
            f"teacher side-budget exhausted (${cfg.max_teacher_usd:.2f})")
    for key in ("left_csv", "right_csv", "left_id_column", "right_id_column"):
        if not request.get(key):
            raise RequestError(f"missing required field: {key}")
    for key in ("left_csv", "right_csv"):
        ensure_inside_workspace(workspace, str(request[key]), key)
    pairs = request.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise RequestError("'pairs' must be a non-empty list of [id1, id2]")
    if len(pairs) > MAX_PAIRS:
        raise RequestError(f"at most {MAX_PAIRS} pairs per request "
                           f"(got {len(pairs)})")
    for pair in pairs:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            raise RequestError("every entry in 'pairs' must be [id1, id2]")


def _record_text(row: pd.Series) -> str:
    return "\n".join(f"  {c}: {v}" for c, v in row.items()
                     if str(v or "").strip())


def _parse(reply: str) -> tuple[str, str]:
    verdict, reasoning = "UNSURE", ""
    for line in reply.splitlines():
        upper = line.strip().upper()
        if upper.startswith("SAME_ENTITY:"):
            value = upper.split(":", 1)[1].strip()
            verdict = value if value in ("TRUE", "FALSE", "UNSURE") \
                else "UNSURE"
        elif upper.startswith("REASONING:"):
            reasoning = line.split(":", 1)[1].strip()
    return verdict, reasoning


def execute_label_pairs(request: dict, cfg, workspace: Path, run_dir: Path,
                        teacher_key: str, chat=None) -> dict:
    """Label the explicit pair list; failures are isolated per pair."""
    run_dir.mkdir(parents=True, exist_ok=True)
    left = pd.read_csv(workspace / request["left_csv"], dtype=str,
                       keep_default_na=False)
    right = pd.read_csv(workspace / request["right_csv"], dtype=str,
                        keep_default_na=False)
    lid, rid_col = request["left_id_column"], request["right_id_column"]
    left = left.set_index(left[lid].astype(str))
    right = right.set_index(right[rid_col].astype(str))

    if chat is None:
        from agent.labeling.teacher_chat import (
            TeacherChatConfig,
            make_teacher_chat,
        )

        f_cfg = TeacherChatConfig(
            teacher_model=cfg.teacher_model,
            api_base_url=cfg.api_base_url,
            max_teacher_usd=min(2.0, float(cfg.max_teacher_usd)),
            pin_provider_via_proxy=False, teacher_cache_enabled=False)
        chat = make_teacher_chat(f_cfg, teacher_key)

    from agent.labeling.teacher_chat import entity_section

    template = _PROMPT.read_text()
    section = entity_section(getattr(cfg, "entity_definition", ""))
    pairs = [(str(a), str(b)) for a, b in request["pairs"]]

    def one(pair):
        a, b = pair
        if a not in left.index or b not in right.index:
            return {"id1": a, "id2": b, "verdict": "MISSING", "reasoning":
                    "id not found in its table"}
        try:
            row_a = left.loc[a]
            row_b = right.loc[b]
            if isinstance(row_a, pd.DataFrame):
                row_a = row_a.iloc[0]
            if isinstance(row_b, pd.DataFrame):
                row_b = row_b.iloc[0]
            reply = chat(template.format(record_a=_record_text(row_a),
                                         record_b=_record_text(row_b),
                                         entity_section=section))
            verdict, reasoning = _parse(reply)
            return {"id1": a, "id2": b, "verdict": verdict,
                    "reasoning": reasoning}
        except Exception as exc:  # noqa: BLE001 — isolate per pair
            return {"id1": a, "id2": b, "verdict": "FAILED",
                    "reasoning": f"{type(exc).__name__}"}

    workers = max(1, min(8, len(pairs)))
    with ThreadPoolExecutor(max_workers=workers,
                            thread_name_prefix="pair-teacher") as pool:
        outcomes = list(pool.map(one, pairs))

    labeled = [o for o in outcomes if o["verdict"] in ("TRUE", "FALSE")]
    labels_csv = run_dir / "probe_labels.csv"
    pd.DataFrame(
        [{"id1": o["id1"], "id2": o["id2"], "label": o["verdict"]}
         for o in labeled],
        columns=["id1", "id2", "label"]).to_csv(labels_csv, index=False)
    (run_dir / "probe_outcomes.json").write_text(
        json.dumps(outcomes, indent=1))
    counts = {"n_true": sum(o["verdict"] == "TRUE" for o in outcomes),
              "n_false": sum(o["verdict"] == "FALSE" for o in outcomes),
              "n_unsure": sum(o["verdict"] == "UNSURE" for o in outcomes),
              "n_failed": sum(o["verdict"] == "FAILED" for o in outcomes),
              "n_missing": sum(o["verdict"] == "MISSING" for o in outcomes)}
    return {
        "ok": bool(labeled),
        "error": None if labeled else "no pair produced a TRUE/FALSE verdict",
        "kind": "label_pairs",
        "labels_csv": str(labels_csv),
        "n_labeled": len(labeled),
        "n_positive": counts["n_true"],
        **counts,
        "embeddings": None,
        "cost_usd": round(float(chat.cost_usd()), 6)
        if hasattr(chat, "cost_usd") else 0.0,
    }
