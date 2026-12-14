"""Stage 4: pairwise matching with LightGBM trained on own LLM-teacher labels (train split only).
Usage: match.py train   -> fits model, saves work/cache/model.txt, prints val metrics
       match.py score   -> scores all candidates with saved model, writes scored_pairs.csv"""
import os, sys
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from features import load_records, featurize, ROOT, CACHE

SUB = f"{ROOT}/submission"
LAB = f"{ROOT}/work/labels"
NAMES = ["mb_lfm", "mb_dc", "lfm_dc"]
THRESH = 0.5

def lab(split):
    ls = []
    for n in NAMES:
        l = pd.read_csv(f"{LAB}/{n}_{split}.csv", dtype=str)
        l["y"] = (l.label.str.upper() == "TRUE").astype(int)
        l["pair"] = n
        ls.append(l[["id1", "id2", "y", "pair"]])
    return pd.concat(ls, ignore_index=True)

def content_rule(X):
    """Content identity: title, artist and (fuzzy) tracklist agree. Last.fm lists partial tracklists with
    partial durations, so coverage is measured over the shorter list and duration/date are not required."""
    artist_ok = (X.artist_tsr >= 0.85) | (X.artist_abbr == 1)
    name_ok = (X.core_ratio >= 0.85) | (X.name_tsr >= 0.95)
    tracks_ok = X.tr_fuzzy_cov >= 0.8
    no_tracks = X.tr_fuzzy_cov.isna() & (X.pair_type == 0) & (X.core_ratio >= 0.95)
    return (artist_ok & name_ok & (tracks_ok | no_tracks)).values

PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=15, min_data_in_leaf=10,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, seed=7, verbose=-1)
NROUND = 300

def train():
    recs = load_records()
    tr, va = lab("train"), lab("val")
    Xtr = featurize(zip(tr.id1, tr.id2), recs); Xva = featurize(zip(va.id1, va.id2), recs)
    # The teacher rejects Last.fm records whose (partial) tracklist/duration is shorter than the release's;
    # Last.fm lists partial tracklists by construction, so for Last.fm pairs a content-identity match is relabeled 1.
    for d, X in ((tr, Xtr), (va, Xva)):
        fix = (d.pair != "mb_dc").values & content_rule(X) & (d.y == 0).values
        print("relabeled", int(fix.sum()), "of", len(d))
        d.loc[fix, "y"] = 1
    m = lgb.train(PARAMS, lgb.Dataset(Xtr, tr.y), NROUND)
    p = m.predict(Xva)
    from sklearn.metrics import precision_recall_fscore_support, roc_auc_score
    for n in NAMES + ["all"]:
        mask = (va.pair == n) if n != "all" else np.ones(len(va), bool)
        for t in (0.3, 0.5, 0.7):
            P, R, F, _ = precision_recall_fscore_support(va.y[mask], p[mask] >= t, average="binary", zero_division=0)
            print(f"{n:7s} t={t} P={P:.3f} R={R:.3f} F1={F:.3f}")
        print(n, "AUC", round(roc_auc_score(va.y[mask], p[mask]), 4))
    va["p"] = p
    va.to_csv(f"{CACHE}/val_preds.csv", index=False)
    imp = sorted(zip(m.feature_importance("gain"), Xtr.columns), reverse=True)
    print([(c, int(g)) for g, c in imp[:12]])
    # final model on train only (validation kept for reporting), saved for rebuild
    m.save_model(f"{CACHE}/model.txt")

def score():
    recs = load_records()
    c = pd.read_csv(f"{SUB}/blocking/candidates.csv", dtype=str)
    X = featurize(zip(c.id1, c.id2), recs)
    m = lgb.Booster(model_file=f"{CACHE}/model.txt")
    p = m.predict(X)
    rule = content_rule(X)
    c["score"] = np.round(np.where(rule, 0.5 + 0.5 * p, p), 6)
    c["decision"] = (c.score >= THRESH).astype(int)
    os.makedirs(f"{SUB}/matching", exist_ok=True)
    c.to_csv(f"{SUB}/matching/scored_pairs.csv.tmp", index=False)
    os.replace(f"{SUB}/matching/scored_pairs.csv.tmp", f"{SUB}/matching/scored_pairs.csv")
    print("rule-boosted", int(rule.sum()))
    print("scored", len(c), "positive decisions", int(c.decision.sum()))

if __name__ == "__main__":
    {"train": train, "score": score}[sys.argv[1]]()
