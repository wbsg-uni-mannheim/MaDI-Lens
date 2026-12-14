#!/usr/bin/env python3
"""Stage 4b: train a pair classifier on ADL labels, score all candidates.

Trains a random forest on pair features with a source-pair indicator,
picks the decision threshold on the held-out validation split, and writes
work/pair_scores_final.csv + submission/matching/scored_pairs.csv.
The fitted model is cached to work/model.joblib; rebuild.sh reloads it
(no training at rebuild time).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

WS = Path(__file__).resolve().parent.parent
SUB = WS / "submission"
RUNS = WS / "work" / "adl" / "runs"

PAIR_ORDER = [("discogs", "lastfm"), ("discogs", "musicbrainz"),
              ("lastfm", "musicbrainz")]


def pair_of(a, b):
    sa = "discogs" if "discogs" in a.lower() else \
         "lastfm" if "lastfm" in a.lower() else "musicbrainz"
    sb = "discogs" if "discogs" in b.lower() else \
         "lastfm" if "lastfm" in b.lower() else "musicbrainz"
    for x, y in PAIR_ORDER:
        if {sa, sb} == {x, y}:
            return x, y
    raise ValueError((a, b))


def load_labels():
    frames = []
    for d in sorted(RUNS.iterdir()):
        lab = d / "labels_final.csv"
        if lab.exists():
            df = pd.read_csv(lab, dtype=str)
            df = df[["id1", "id2", "label"]]
            df["label"] = df["label"].str.upper().isin(("TRUE", "1", "1.0")).astype(int)
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["id1", "id2", "label"])


def issue_veto(df):
    """Hard veto from issue-level evidence (measured on ADL labels):
    a different release year, a different full release date, or a different
    release country makes two records different issues of the same title
    (<4% of labeled positives among such pairs)."""
    v = ((df["country_match"] == 0)
         | (df["date_mismatch"] == 1)
         | (df["year_diff"] >= 1))
    return v.fillna(False).astype(bool)


def main():
    from sklearn.ensemble import RandomForestClassifier

    feats_df = pd.read_csv(WS / "work" / "pair_features.csv", dtype=str)
    num_cols = [c for c in feats_df.columns
                if c not in ("id1", "id2", "source_a", "source_b", "score")]
    feats_df[num_cols] = feats_df[num_cols].apply(pd.to_numeric, errors="coerce")
    # source-pair indicator
    pk = feats_df["source_a"] + "#" + feats_df["source_b"]
    pair_dummies = pd.get_dummies(pk, prefix="pair")

    labels = load_labels()
    model_path = WS / "work" / "model.joblib"
    if len(labels):
        # canonical pair key so label direction need not match features
        labels["pkey"] = labels.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
        labels = labels.drop_duplicates("pkey")
    if len(labels) == 0:
        print("no labels yet; heuristic only", file=sys.stderr)
        feats_df["decision"] = (feats_df["score"] >= 0.55).astype(int)
        feats_df.loc[issue_veto(feats_df), "decision"] = 0
        out = feats_df[["id1", "id2", "score", "decision"]]
    elif model_path.exists():
        import joblib
        rf, cols = joblib.load(model_path)
        X = pd.concat([feats_df[num_cols], pair_dummies], axis=1).reindex(columns=cols, fill_value=0)
        proba = rf.predict_proba(X)[:, 1]
        feats_df["score"] = proba
        thr = json.loads((WS / "work" / "threshold.json").read_text())["threshold"]
        feats_df["decision"] = (proba >= thr).astype(int)
        feats_df.loc[issue_veto(feats_df), "decision"] = 0
        out = feats_df[["id1", "id2", "score", "decision"]]
    else:
        feats_df["pkey"] = feats_df.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
        m = labels[["pkey", "label"]].merge(feats_df, on=["pkey"], how="inner")
        X = pd.concat([m[num_cols], pd.get_dummies(m["source_a"] + "#" + m["source_b"], prefix="pair")], axis=1)
        y = m["label"].astype(int)
        # deterministic 60/40 split by pair-key hash (same rule as eval_self)
        import hashlib
        key = m.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
        rank = key.map(lambda k: hashlib.sha256(k.encode()).hexdigest())
        is_val = rank.rank(pct=True) <= 0.4
        rf = RandomForestClassifier(n_estimators=400, min_samples_leaf=3,
                                    random_state=0, class_weight="balanced")
        rf.fit(X[~is_val], y[~is_val])
        proba = rf.predict_proba(X[is_val])[:, 1]
        yv = y[is_val]
        best, best_thr = -1, 0.5
        curve = []
        for t in np.arange(0.05, 0.96, 0.05):
            p = (proba >= t)
            tp = (p & (yv == 1)).sum()
            prec = tp / max(p.sum(), 1)
            rec = tp / max((yv == 1).sum(), 1)
            f1 = 2 * prec * rec / max(prec + rec, 1e-9)
            curve.append((t, f1))
            if f1 > best:
                best = f1
        # lowest threshold within the 0.02 F1 tie band (hard-negative val
        # precision is pessimistic; the cheap side of a tie is recall)
        best_thr = next(t for t, f1 in curve if f1 >= best - 0.02)
        print(f"train n={len(m)} val n={is_val.sum()} best F1={best:.3f} thr={best_thr:.2f}")
        import joblib
        cols = list(X.columns)
        joblib.dump((rf, cols), model_path)
        (WS / "work" / "threshold.json").write_text(json.dumps({"threshold": float(best_thr)}))
        # score all candidates
        Xall = pd.concat([feats_df[num_cols], pair_dummies], axis=1).reindex(columns=cols, fill_value=0)
        proba_all = rf.predict_proba(Xall)[:, 1]
        feats_df["score"] = proba_all
        feats_df["decision"] = (proba_all >= best_thr).astype(int)
        feats_df.loc[issue_veto(feats_df), "decision"] = 0
        out = feats_df[["id1", "id2", "score", "decision"]]

    out = out.sort_values(["id1", "id2"])
    tmp = WS / "work" / "pair_scores_final.csv.tmp"
    out.to_csv(tmp, index=False)
    tmp.rename(WS / "work" / "pair_scores_final.csv")
    tmp = SUB / "matching" / "scored_pairs.csv.tmp"
    out.to_csv(tmp, index=False)
    tmp.rename(SUB / "matching" / "scored_pairs.csv")
    print("scored pairs:", len(out), "matches:", int(out.decision.sum()))


if __name__ == "__main__":
    main()
