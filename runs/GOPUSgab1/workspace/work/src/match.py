"""Stage: score blocked group pairs with the saved per-pair GBM (no training here)."""
import pickle, os
import numpy as np, pandas as pd
from common import *
from train import PAIRNAME

F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
F['score'] = np.nan; F['decision'] = 0
for (a, b), pn in PAIRNAME.items():
    sel = (F.s1 == a) & (F.s2 == b)
    mp = f'{WS}/work/models/{"sm" if pn == "sm" else "db"}.pkl'
    if os.path.exists(mp):
        M = pickle.load(open(mp, 'rb'))
        p = M['model'].predict_proba(F.loc[sel, M['feats']])[:, 1]
        thr = float(os.environ.get("DB_THR", M["thr"])) if pn != "sm" else M["thr"]
        F.loc[sel, "score"] = p; F.loc[sel, "decision"] = (p >= thr).astype(int)
        print(pn, 'model thr', M['thr'], int((p >= M['thr']).sum()))
    else:  # heuristic fallback until labels exist
        s = (0.6 * F.tsort + 0.4 * F.jac - 0.3 * F.num_conflict - 0.05 * F.ydiff.clip(lower=0)).clip(0, 1)
        F.loc[sel, 'score'] = s[sel]; F.loc[sel, 'decision'] = (s[sel] >= 0.8).astype(int)
        print(pn, 'heuristic', int((s[sel] >= 0.8).sum()))
F[['g1', 'g2', 's1', 's2', 'score', 'decision', 'ydiff_rec', 'dev_rec']].to_csv(f'{STATE}/group_scored.csv', index=False)
G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
mem = {rid: m for s in SOURCES for rid, m in zip(G[s].rid, G[s].members)}
rows = [(m1, m2, round(sc, 6), d) for g1, g2, sc, d in zip(F.g1, F.g2, F.score, F.decision)
        for m1 in mem[g1] for m2 in mem[g2]]
write_csv(pd.DataFrame(rows, columns=['id1', 'id2', 'score', 'decision']).drop_duplicates(['id1', 'id2']),
          f'{SUB}/matching/scored_pairs.csv')
