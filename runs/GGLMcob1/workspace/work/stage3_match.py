"""Stage 3: pair scoring + match decision.

Features per candidate pair (cross-source only):
  name: token Jaccard, Jaro-Winkler, containment, exact-norm flag
  country / city / industry equality (missingness-aware)
  founded-year agreement, assets/revenue log-ratio agreement,
  keypeople token overlap, embedding cosine.

Decision: logistic-regression matcher trained on harness-provided labels
(work/labels_train.csv) if available, else rule-based score. Threshold is
calibrated on work/labels_val.csv and cached in work/threshold.json.
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SUB, norm_name, read_csv, write_csv, jw

WORK = os.path.dirname(os.path.abspath(__file__))
SOURCES = ['dbpedia', 'forbes', 'fullcontact']

def year_of(date):
    return int(date[:4]) if date else None

def people_tokens(lst):
    out = set()
    for p in lst:
        out |= set(norm_name(p).split())
    return out

def features(norm, emb_index, pairs):
    X, meta = [], []
    for (a, b) in pairs:
        va = norm['byid'][a]; vb = norm['byid'][b]
        na, nb = norm_name(va['name']), norm_name(vb['name'])
        ta, tb = set(na.split()), set(nb.split())
        inter = len(ta & tb)
        uni = max(1, len(ta | tb))
        f = [
            inter / uni,                                            # 0 token jaccard
            jw(na, nb),                                             # 1 jaro-winkler
            inter / max(1, min(len(ta), len(tb))),                  # 2 containment
            1.0 if na == nb and na else 0.0,                        # 3 exact norm
            min(len(ta), len(tb)),                                  # 4 min tokens
        ]
        ca, cb = va['country'], vb['country']
        f.append(1.0 if (ca and cb and ca == cb) else 0.0)          # 5 country eq
        f.append(0.0 if (ca and cb and ca != cb) else -1.0)         # 6 country ne
        ya, yb = norm_name(va['city']), norm_name(vb['city'])
        f.append(jw(ya, yb) if (ya and yb) else 0.0)                # 7 city sim
        f.append(1.0 if (ya and yb and ya == yb) else 0.0)          # 8 city eq
        f.append(1.0 if (va['industry'] and vb['industry'] and va['industry'] == vb['industry']) else 0.0)
        fa, fb = year_of(va['founded']), year_of(vb['founded'])
        if fa and fb:
            f.append(1.0 if fa == fb else max(0.0, 1 - abs(fa - fb) / 5))
            f.append(1.0 if fa == fb else 0.0)
        else:
            f.append(-1.0); f.append(-1.0)
        for attr in ('assets', 'revenue'):
            xa, xb = va[attr], vb[attr]
            if xa and xb:
                d = abs(np.log10(xa / xb))
                f.append(max(0.0, 1 - d / 1.0))                     # 13/15
                f.append(1.0 if xa == xb else 0.0)                  # 14/16
            else:
                f.append(-1.0); f.append(-1.0)
        pa, pb = people_tokens(va['keypeople']), people_tokens(vb['keypeople'])
        f.append(inter := len(pa & pb) / max(1, min(len(pa), len(pb))) if (pa and pb) else 0.0)
        f.append(1.0 if (pa and pb and (pa & pb)) else 0.0)
        # embedding cosine
        f.append(float(emb_index.sim(a, b)))
        X.append(f)
        meta.append((a, b))
    return np.array(X), meta

class EmbIndex:
    def __init__(self):
        self.vec = {}
        for s in SOURCES:
            rows = read_csv(f'task/input/data/{s}.csv')
            idc = {'dbpedia': 'entity_uri', 'forbes': 'forbes_url',
                   'fullcontact': 'Attribute_1'}[s]
            E = np.load(os.path.join(WORK, 'emb', s + '.npy'))
            E = E / np.linalg.norm(E, axis=1, keepdims=True)
            for r, v in zip(rows, E):
                self.vec[r[idc]] = v
        self.cache = {}

    def sim(self, a, b):
        key = (a, b) if a < b else (b, a)
        if key in self.cache:
            return self.cache[key]
        s = float(self.vec[key[0]] @ self.vec[key[1]])
        self.cache[key] = s
        return s

def load_norm():
    with open(os.path.join(WORK, 'normalized.json'), encoding='utf-8') as fh:
        raw = json.load(fh)
    byid = {}
    src_of = {}
    for s, recs in raw.items():
        for rid, v in recs.items():
            byid[rid] = v
            src_of[rid] = s
    return {'byid': byid, 'src_of': src_of}

def rule_score(X):
    """Fallback heuristic when no trained model is available."""
    s = (2.0 * X[:, 0] + 2.0 * X[:, 1] + 1.0 * X[:, 2] + 1.5 * X[:, 3]
         + 0.8 * X[:, 5] - 1.2 * np.clip(-X[:, 6], 0, 1)
         + 0.5 * X[:, 7] + 0.5 * X[:, 8]
         + 0.3 * X[:, 11] + 0.5 * X[:, 12] + 0.5 * X[:, 14]
         + 0.6 * X[:, 16] + 0.8 * X[:, 17] + 1.0 * X[:, 18])
    return s / 12.0

def main():
    norm = load_norm()
    cand = read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'))
    pairs = [(r['id1'], r['id2']) for r in cand]
    print('candidates:', len(pairs))
    ei = EmbIndex()
    X, meta = features(norm, ei, pairs)
    np.save(os.path.join(WORK, 'pair_features.npy'), X)
    with open(os.path.join(WORK, 'pair_meta.json'), 'w') as fh:
        json.dump(meta, fh)

    model_path = os.path.join(WORK, 'model.pkl')
    thr_path = os.path.join(WORK, 'threshold.json')
    if os.path.exists(model_path):
        import pickle
        with open(model_path, 'rb') as fh:
            model = pickle.load(fh)
        prob = model.predict_proba(X)[:, 1]
        thr = json.load(open(thr_path))['threshold']
        print('using trained model, threshold', thr)
    else:
        prob = rule_score(X)
        thr = 0.5
        print('no trained model; rule-based scoring')
    dec = (prob >= thr).astype(int)
    write_csv(os.path.join(SUB, 'matching', 'scored_pairs.csv'),
              ['id1', 'id2', 'score', 'decision'],
              [[a, b, f'{p:.4f}', d] for (a, b), p, d in zip(meta, prob, dec)])
    print('positives at threshold:', dec.sum())

if __name__ == '__main__':
    main()
