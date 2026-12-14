"""Train the pair matcher on train split of teacher labels; pick threshold on val split. Saves state/matcher.pkl.
Not part of rebuild.sh (training is excluded there); the saved model is reused."""
import os, glob, pickle, subprocess, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_recall_fscore_support
import features

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
PY = sys.executable

def main():
    labs = []
    for f in sorted(glob.glob(f'{B}/work/adl/runs/*/labels_final.csv')):
        l = pd.read_csv(f, dtype=str); l['run'] = os.path.basename(os.path.dirname(f)); labs.append(l)
    L = pd.concat(labs).drop_duplicates(['id1', 'id2'])
    L.to_csv(f'{B}/work/labels_all.csv', index=False)
    subprocess.run([PY, f'{B}/scripts/eval_self.py', 'split', '--labels', f'{B}/work/labels_all.csv',
                    '--out-train', f'{B}/work/labels_train.csv', '--out-val', f'{B}/work/labels_val.csv'], check=True)
    tr = pd.read_csv(f'{B}/work/labels_train.csv', dtype=str); va = pd.read_csv(f'{B}/work/labels_val.csv', dtype=str)
    loc = {}
    for s in SRC:
        d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
        for i, r in enumerate(d.id.astype(str)): loc[r] = (s, i)
    def mk(df):
        rows = []
        for r in df.itertuples(index=False):
            (s1, r1), (s2, r2) = loc[r.id1], loc[r.id2]
            rows.append((r.id1, r.id2, s1, s2, r1, r2, int(str(r.label).strip().upper() in ('1','TRUE','1.0'))))
        return pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2', 'r1', 'r2', 'label'])
    tr, va = mk(tr), mk(va)
    Ftr, Fva = features.build(tr), features.build(va)
    cols = list(Ftr.columns)
    cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
    cs = set(zip(cand.id1.astype(str), cand.id2.astype(str))) | set(zip(cand.id2.astype(str), cand.id1.astype(str)))
    allL = pd.concat([tr, va])
    pos = allL[allL.label == 1]
    print('labels', len(allL), 'pos', len(pos), 'pos in candidates', np.mean([(a, b) in cs for a, b in zip(pos.id1, pos.id2)]))
    print('train', len(tr), tr.label.sum(), 'val', len(va), va.label.sum())
    best = None
    for name, m in [('hgb', HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)),
                    ('lr', LogisticRegression(max_iter=2000, C=1.0))]:
        m.fit(Ftr[cols], tr.label)
        p = m.predict_proba(Fva[cols])[:, 1]
        for t in np.arange(0.2, 0.9, 0.05):
            pr, rc, f1, _ = precision_recall_fscore_support(va.label, p >= t, average='binary', zero_division=0)
            if best is None or f1 > best[0]: best = (f1, name, t, pr, rc)
        print(name, 'val best so far', best)
    f1, name, t, pr, rc = best
    m = {'hgb': HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0),
         'lr': LogisticRegression(max_iter=2000, C=1.0)}[name]
    m.fit(Ftr[cols], tr.label)
    pass
    va['p'] = m.predict_proba(Fva[cols])[:, 1]
    va.to_pickle(f'{B}/work/state/val_pred.pkl')
    ce_tags = os.environ.get('CE_TAG', 'ce').split(',')
    ce_tag = '_'.join(ce_tags)
    w_best = 0.0
    if all(os.path.exists(f'{B}/work/state/{t_}_val.pkl') for t_ in ce_tags):
        cvs = [pd.read_pickle(f'{B}/work/state/{t_}_val.pkl')[['id1', 'id2', 'ce']] for t_ in ce_tags]
        cv = cvs[0].copy(); cv['ce'] = np.mean([c_.ce.values for c_ in cvs], axis=0)
        if len(ce_tags) > 1:
            sc = [pd.read_pickle(f'{B}/work/state/{t_}_scores.pkl') for t_ in ce_tags]
            s0 = sc[0].copy(); s0['ce'] = np.mean([s_.ce.values for s_ in sc], axis=0)
            s0.to_pickle(f'{B}/work/state/{ce_tag}_scores.pkl')
        vv = va.merge(cv, on=['id1', 'id2'], how='inner')
        print('ce val coverage', len(vv), '/', len(va))
        for w in np.arange(0, 1.01, 0.1):
            q = w * vv.ce + (1 - w) * vv.p
            for th in np.arange(0.1, 0.9, 0.05):
                f = f1_score(vv.label, q >= th)
                if f > best[0] + 1e-9 or (w > 0 and abs(f - best[0]) < 1e-9 and w > w_best):
                    best = (f, name, th, None, None); w_best = w
        print('combined best', best, 'w', w_best)
    t = best[2]
    pickle.dump({'model': m, 'cols': cols, 'threshold': float(round(t, 2)), 'name': name, 'val_f1': float(best[0]),
                 'ce_weight': float(round(w_best, 2)), 'ce_tag': ce_tag}, open(f'{B}/work/state/matcher.pkl', 'wb'))
    print('chosen', best, 'w', w_best)

if __name__ == '__main__':
    main()
