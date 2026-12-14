"""Persistent, cumulative labels keyed by the two source datasets.

Entries are immutable CSV fragments.  This avoids lost updates when several
runs finish labels for the same pair concurrently; reads simply merge and
deduplicate the fragments.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


TRUE_LABEL = "TRUE"
FALSE_LABEL = "FALSE"


@dataclass(frozen=True)
class LabelPoolSelection:
    pair_key: str
    left_fingerprint: str
    right_fingerprint: str
    labels: pd.DataFrame
    available_positive: int
    available_negative: int
    target_positive: int
    target_negative: int

    @property
    def positive(self) -> int:
        return int((self.labels["label"] == TRUE_LABEL).sum())

    @property
    def negative(self) -> int:
        return int((self.labels["label"] == FALSE_LABEL).sum())

    @property
    def full_hit(self) -> bool:
        return (self.positive >= self.target_positive
                and self.negative >= self.target_negative)

    def metadata(self) -> dict:
        return {
            "pair_key": self.pair_key,
            "available_positive": self.available_positive,
            "available_negative": self.available_negative,
            "reused_positive": self.positive,
            "reused_negative": self.negative,
            "missing_positive": max(0, self.target_positive - self.positive),
            "missing_negative": max(0, self.target_negative - self.negative),
            "full_hit": self.full_hit,
        }


class LabelPool:
    """Store and select native-id labels for unordered dataset pairs."""

    VERSION = "v1"

    def __init__(self, root: str | Path, definition_version: int = 0):
        # Pools are keyed by the entity-definition version: labels made by
        # a teacher that never saw the definition (pools at the root
        # itself, version 0) are never served to a run under one.
        self.definition_version = int(definition_version or 0)
        self.root = Path(root)
        if self.definition_version:
            self.root = self.root / f"def{self.definition_version}"
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def fingerprint_of_ids(ids) -> str:
        """The fingerprint core over an id list — exposed so curation
        tooling can locate a pool dir from task tables of ANY format."""
        ordered = sorted(str(i) for i in ids)
        payload = "\n".join(ordered).encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()
        return f"{len(ordered)}-{digest}"

    @classmethod
    def dataset_fingerprint(cls, csv_path: str | Path, id_column: str) -> str:
        """Fingerprint a dataset by its native-id universe.

        The ID universe remains stable across enriched/normalized CSV copies,
        unlike paths or full row content.  Duplicate IDs are retained in the
        digest so an accidental cardinality change invalidates reuse.
        """
        frame = pd.read_csv(csv_path, usecols=[id_column], dtype=str,
                            keep_default_na=False)
        return cls.fingerprint_of_ids(frame[id_column].astype(str).tolist())

    @classmethod
    def _pair_key(cls, first: str, second: str) -> str:
        ordered = sorted((first, second))
        raw = f"{cls.VERSION}\0{ordered[0]}\0{ordered[1]}".encode()
        return hashlib.sha256(raw).hexdigest()

    def _pair_dir(self, first: str, second: str) -> Path:
        return self.root / self._pair_key(first, second)

    @staticmethod
    def _canonicalize(
        labels: pd.DataFrame,
        left_fingerprint: str,
        right_fingerprint: str,
    ) -> pd.DataFrame:
        required = {"id1", "id2", "label"}
        if not required.issubset(labels.columns):
            raise ValueError(f"labels missing columns: {sorted(required - set(labels.columns))}")
        out = labels[["id1", "id2", "label"]].copy()
        out["id1"] = out["id1"].astype(str)
        out["id2"] = out["id2"].astype(str)
        out["label"] = out["label"].astype(str).str.upper()
        out = out[out["label"].isin((TRUE_LABEL, FALSE_LABEL))]
        if left_fingerprint <= right_fingerprint:
            out = out.rename(columns={"id1": "dataset_a_id", "id2": "dataset_b_id"})
        else:
            out = out.rename(columns={"id1": "dataset_b_id", "id2": "dataset_a_id"})
        return out[["dataset_a_id", "dataset_b_id", "label"]]

    def ingest(
        self,
        labels_csv: str | Path,
        left_csv: str | Path,
        right_csv: str | Path,
        left_id_column: str,
        right_id_column: str,
        *,
        provenance: dict | None = None,
    ) -> int:
        """Add one successful result to the pool; identical content is free."""
        left_fp = self.dataset_fingerprint(left_csv, left_id_column)
        right_fp = self.dataset_fingerprint(right_csv, right_id_column)
        if left_fp == right_fp:
            # With indistinguishable ID universes, swapping source direction
            # cannot be reconstructed safely.  Prefer a cache miss to pairing
            # the wrong endpoints.
            return 0
        labels = pd.read_csv(labels_csv, dtype=str, keep_default_na=False)
        canonical = self._canonicalize(labels, left_fp, right_fp)
        canonical = canonical.drop_duplicates(
            ["dataset_a_id", "dataset_b_id"], keep="last"
        ).sort_values(["dataset_a_id", "dataset_b_id"]).reset_index(drop=True)
        if canonical.empty:
            return 0

        content = canonical.to_csv(index=False).encode("utf-8")
        entry_id = hashlib.sha256(content).hexdigest()[:24]
        pair_dir = self._pair_dir(left_fp, right_fp)
        pair_dir.mkdir(parents=True, exist_ok=True)
        final = pair_dir / f"{entry_id}.csv"
        if not final.exists():
            token = uuid.uuid4().hex
            tmp = pair_dir / f".{entry_id}.{token}.tmp"
            tmp.write_bytes(content)
            try:
                tmp.replace(final)
            finally:
                tmp.unlink(missing_ok=True)
            metadata = {
                "version": self.VERSION,
                "left_fingerprint": left_fp,
                "right_fingerprint": right_fp,
                "n_labels": len(canonical),
                **(provenance or {}),
            }
            meta_tmp = pair_dir / f".{entry_id}.{token}.json.tmp"
            meta_tmp.write_text(json.dumps(metadata, indent=1, default=str))
            try:
                meta_tmp.replace(pair_dir / f"{entry_id}.json")
            finally:
                meta_tmp.unlink(missing_ok=True)
        return len(canonical)

    @staticmethod
    def _curation_level(fragment_csv: Path) -> int:
        """The fragment's curation level from its sidecar (default 1)."""
        sidecar = fragment_csv.with_suffix(".json")
        try:
            metadata = json.loads(sidecar.read_text())
            return int(metadata.get("curation") or 1)
        except (OSError, ValueError, TypeError):
            return 1

    def ingest_response(self, response: dict) -> int:
        """Ingest a broker response, including imported validation results."""
        if response.get("kind") == "label_pairs":
            # measurement samples (pair labeling) are NEVER training data —
            # the embeddings requirement below would refuse them anyway, but
            # the rule deserves its own line
            return 0
        if not response.get("ok") or not response.get("labels_csv"):
            return 0
        embeddings = response.get("embeddings") or {}
        left = embeddings.get("left") or {}
        right = embeddings.get("right") or {}
        required = (
            response.get("labels_csv"), left.get("csv"), right.get("csv"),
            left.get("id_column"), right.get("id_column"),
        )
        if not all(required):
            return 0
        return self.ingest(
            labels_csv=required[0], left_csv=required[1], right_csv=required[2],
            left_id_column=required[3], right_id_column=required[4],
            provenance={
                "response_id": response.get("id"),
                "original_cost_usd": response.get("original_cost_usd",
                                                  response.get("cost_usd")),
            },
        )

    def ingest_responses(self, responses_dir: str | Path) -> int:
        total = 0
        for path in sorted(Path(responses_dir).glob("*.json")):
            try:
                total += self.ingest_response(json.loads(path.read_text()))
            except (OSError, ValueError, KeyError, pd.errors.ParserError):
                continue
        return total

    def select(
        self,
        left_csv: str | Path,
        right_csv: str | Path,
        left_id_column: str,
        right_id_column: str,
        target_positive: int,
        target_negative: int,
    ) -> LabelPoolSelection:
        left_fp = self.dataset_fingerprint(left_csv, left_id_column)
        right_fp = self.dataset_fingerprint(right_csv, right_id_column)
        empty = pd.DataFrame(columns=["id1", "id2", "label"])
        pair_key = self._pair_key(left_fp, right_fp)
        if left_fp == right_fp:
            return LabelPoolSelection(pair_key, left_fp, right_fp, empty,
                                      0, 0, target_positive, target_negative)

        fragments = []
        for path in sorted(self._pair_dir(left_fp, right_fp).glob("*.csv")):
            try:
                frame = pd.read_csv(path, dtype=str, keep_default_na=False)
            except (OSError, pd.errors.ParserError):
                continue
            if {"dataset_a_id", "dataset_b_id", "label"}.issubset(frame.columns):
                frame = frame[["dataset_a_id", "dataset_b_id", "label"]].copy()
                frame["_curation"] = self._curation_level(path)
                fragments.append(frame)
        if not fragments:
            return LabelPoolSelection(pair_key, left_fp, right_fp, empty,
                                      0, 0, target_positive, target_negative)

        pooled = pd.concat(fragments, ignore_index=True)
        pooled["label"] = pooled["label"].astype(str).str.upper()
        pooled = pooled[pooled["label"].isin((TRUE_LABEL, FALSE_LABEL))]
        keys = ["dataset_a_id", "dataset_b_id"]
        # Curation precedence: a fragment at a higher curation level
        # CORRECTS earlier judgments rather than colliding with
        # them — for each pair only the rows at its highest curation level
        # participate. Without this, every correction would trip the
        # conflict rule below and delete the pair it fixed.
        top = pooled.groupby(keys)["_curation"].transform("max")
        pooled = pooled[pooled["_curation"] == top]
        # Conflicting cached judgments AT THE SAME LEVEL are unsafe
        # training data. Exclude the pair entirely until curated (again).
        conflicts = pooled.groupby(keys)["label"].nunique()
        conflict_keys = set(conflicts[conflicts > 1].index)
        if conflict_keys:
            pooled = pooled[~pooled.set_index(keys).index.isin(conflict_keys)]
        pooled = pooled.drop_duplicates(keys, keep="first").sort_values(keys)
        pooled = pooled.drop(columns=["_curation"])

        positives = pooled[pooled["label"] == TRUE_LABEL]
        negatives = pooled[pooled["label"] == FALSE_LABEL]
        selected = pd.concat([
            positives.head(max(0, int(target_positive))),
            negatives.head(max(0, int(target_negative))),
        ], ignore_index=True)
        if left_fp <= right_fp:
            selected = selected.rename(
                columns={"dataset_a_id": "id1", "dataset_b_id": "id2"})
        else:
            selected = selected.rename(
                columns={"dataset_b_id": "id1", "dataset_a_id": "id2"})
        selected = selected[["id1", "id2", "label"]]
        return LabelPoolSelection(
            pair_key, left_fp, right_fp, selected,
            available_positive=len(positives), available_negative=len(negatives),
            target_positive=target_positive, target_negative=target_negative,
        )
