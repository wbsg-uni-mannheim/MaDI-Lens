"""TRAINING (not in rebuild). Cross-fitted stack: 5-fold CE -> out-of-fold CE score as GBM feature.
Outputs: work/ce_scores.csv (final CE on all labels, every candidate), work/matcher.pkl (GBM incl. 'ce' feature),
work/stack_oof.csv (out-of-fold stacked predictions on all labeled pairs, for self-evaluation)."""
import pandas as pd, numpy as np, torch, glob, random, pickle, hashlib
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import f1_score, precision_score, recall_score
MODEL = 'roberta-base'; dev = 'cuda'
raw = {}
for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
    r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
T = {}
for s in ['dbpedia', 'forbes', 'fullcontact']:
    for r in pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).itertuples():
        parts = [raw[r.record_id] if '�' not in raw[r.record_id] else r.name]
        for k, v in [('country', r.country), ('city', r.city), ('founded', r.founded[:4]), ('industry', r.industry)]:
            if v: parts.append(f'{k} {v}')
        T[r.record_id] = ' ; '.join(parts)
L = pd.concat([pd.read_csv(f, dtype=str)[['id1', 'id2', 'label']] for f in sorted(glob.glob('work/labels/*_train.csv')) + sorted(glob.glob('work/labels/*_val.csv'))])
L = L.drop_duplicates(['id1', 'id2']).reset_index(drop=True)
L['y'] = (L.label.str.upper() == 'TRUE').astype(int)
L['fold'] = [int(hashlib.md5((a + '|' + b).encode()).hexdigest(), 16) % 5 for a, b in zip(L.id1, L.id2)]
F = pd.read_pickle('work/features.pkl')
FEATS = [c for c in F.columns if c not in ('id1', 'id2')]
lk = set(zip(L.id1, L.id2))
def gbm():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)
# easy negatives from a no-CE GBM trained on all labels
LF = L.merge(F, on=['id1', 'id2'])
g0 = gbm().fit(LF[FEATS], LF.y)
F['g0'] = g0.predict_proba(F[FEATS])[:, 1]
easy = F[(F.g0 < 0.01) & [k not in lk for k in zip(F.id1, F.id2)]].sample(4000, random_state=0)[['id1', 'id2']].copy()
easy['y'] = 0; easy['fold'] = [int(hashlib.md5((a + '|' + b).encode()).hexdigest(), 16) % 5 for a, b in zip(easy.id1, easy.id2)]
tok = AutoTokenizer.from_pretrained(MODEL)
def enc(a, b): return tok([T[x] for x in a], [T[x] for x in b], truncation=True, max_length=128, padding=True, return_tensors='pt').to(dev)
def train_ce(tr, seed=0):
    torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
    m = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=1).to(dev)
    trs = pd.concat([tr, tr.rename(columns={'id1': 'id2', 'id2': 'id1'})]).reset_index(drop=True)
    EP, BS = 5, 16; opt = torch.optim.AdamW(m.parameters(), lr=2e-5, weight_decay=0.01)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-5, total_steps=EP * (len(trs) // BS + 1), pct_start=0.1)
    lf = torch.nn.BCEWithLogitsLoss()
    for ep in range(EP):
        m.train(); idx = np.random.permutation(len(trs))
        for i in range(0, len(idx), BS):
            d = trs.iloc[idx[i:i+BS]]
            with torch.autocast('cuda', dtype=torch.bfloat16): lo = m(**enc(d.id1, d.id2)).logits.float().squeeze(-1)
            loss = lf(lo, torch.tensor(d.y.values, dtype=torch.float, device=dev)); opt.zero_grad(); loss.backward(); opt.step(); sch.step()
    return m
def pred(m, df, bs=512):
    m.eval(); out = []
    with torch.no_grad():
        for i in range(0, len(df), bs):
            d = df.iloc[i:i+bs]
            with torch.autocast('cuda', dtype=torch.bfloat16): out.append(torch.sigmoid(m(**enc(d.id1, d.id2)).logits.float().squeeze(-1)).cpu().numpy())
    return np.concatenate(out)
L['ce'] = np.nan
for k in range(5):
    tr = pd.concat([L[L.fold != k][['id1', 'id2', 'y']], easy[easy.fold != k][['id1', 'id2', 'y']]])
    m = train_ce(tr); L.loc[L.fold == k, 'ce'] = pred(m, L[L.fold == k]); del m; torch.cuda.empty_cache()
    print('fold', k, 'CE F1 %.3f' % f1_score(L.y[L.fold == k], L.ce[L.fold == k] >= 0.5), flush=True)
# stacked GBM, cross-fitted evaluation
LF = L.merge(F[['id1', 'id2'] + FEATS], on=['id1', 'id2'], how='left')
inC = LF.emb.notna()
SF = FEATS + ['ce']
LF['oof'] = 0.0
for k in range(5):
    tr = LF[inC & (LF.fold != k)]; te = inC & (LF.fold == k)
    LF.loc[te, 'oof'] = gbm().fit(tr[SF], tr.y).predict_proba(LF.loc[te, SF])[:, 1]
    LF.loc[te, 'oof_nostack'] = gbm().fit(tr[FEATS], tr.y).predict_proba(LF.loc[te, FEATS])[:, 1]
LF['oof_nostack'] = LF.oof_nostack.fillna(0)
for nm in ['oof', 'oof_nostack', 'ce']:
    print(nm, ' '.join('%.1f:%.3f' % (t, f1_score(LF.y, LF[nm] >= t)) for t in [0.3, 0.4, 0.5, 0.6, 0.7]))
LF[['id1', 'id2', 'y', 'fold', 'ce', 'oof', 'oof_nostack']].to_csv('work/stack_oof.csv', index=False)
final_gbm = gbm().fit(LF[inC][SF], LF[inC].y)
pickle.dump({'model': final_gbm, 'feats': SF}, open('work/matcher.pkl', 'wb'))
m = train_ce(pd.concat([L[['id1', 'id2', 'y']], easy[['id1', 'id2', 'y']]]))
m.save_pretrained('work/ce_model'); tok.save_pretrained('work/ce_model')
C = pd.read_csv('work/candidates.csv', dtype=str); C['ce'] = pred(m, C).round(5); C.to_csv('work/ce_scores.csv', index=False)
print('done')
