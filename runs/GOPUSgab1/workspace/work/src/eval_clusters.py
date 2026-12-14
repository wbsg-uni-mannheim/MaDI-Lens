"""Own diagnostic: pair-level P/R of final clusters on held-out val labels (teacher labels)."""
import pandas as pd, sys
from common import *
mb = pd.read_csv(f'{SUB}/membership.csv', dtype=str).set_index('record_id').cluster_id
raw = pd.read_csv(f'{DATA}/dbpedia.csv', dtype=str, keep_default_na=False)
nd = pd.read_csv(f'{STATE}/norm_dbpedia.csv', dtype=str, keep_default_na=False)
dk = raw.title + '||' + nd.platform
dups = dict(zip(raw.wiki_ref, dk)); grp = raw.wiki_ref.groupby(dk).apply(list).to_dict()
for pn in ['sm', 'sd', 'md', 'sd3', 'md3']:
    V = pd.read_csv(f'{WS}/work/lab/{pn}_val.csv', dtype=str)
    y = V.label.str.upper() == 'TRUE'
    if pn == 'sm':
        pred = [mb[a] == mb[b] for a, b in zip(V.id1, V.id2)]
    else:  # labels were on a dbpedia representative: any duplicate row of it counts
        pred = [any(mb[a] == mb[d] for d in grp[dups[b]]) for a, b in zip(V.id1, V.id2)]
    pred = pd.Series(pred)
    tp = (pred & y.values).sum(); P = tp / max(1, pred.sum()); R = tp / max(1, y.sum())
    print(pn, f'P={P:.3f} R={R:.3f} F1={2*P*R/(P+R):.3f}')
