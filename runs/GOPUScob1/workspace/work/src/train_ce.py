"""Fine-tune a cross-encoder on train-split labels (TRAINING; not part of rebuild). Saves model to work/ce_model and
scores ALL candidates -> work/ce_scores.csv (cached artifact used by rebuild)."""
import pandas as pd, numpy as np, torch, glob, sys, random
from transformers import AutoTokenizer, AutoModelForSequenceClassification
MODEL = sys.argv[1] if len(sys.argv) > 1 else 'roberta-base'
torch.manual_seed(0); random.seed(0); np.random.seed(0)
def recs():
    out = {}
    raw = {}
    for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
        r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
    for s in ['dbpedia', 'forbes', 'fullcontact']:
        n = pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False)
        for r in n.itertuples():
            nm = raw[r.record_id] if '�' not in raw[r.record_id] else r.name
            parts = [nm]
            if r.country: parts.append('country ' + r.country)
            if r.city: parts.append('city ' + r.city)
            if r.founded: parts.append('founded ' + r.founded[:4])
            if r.industry: parts.append('industry ' + r.industry)
            out[r.record_id] = ' ; '.join(parts)
    return out
T = recs()
def load(kind):
    l = pd.concat([pd.read_csv(f, dtype=str) for f in sorted(glob.glob(f'work/labels/*_{kind}.csv'))])
    l['y'] = (l.label.str.upper() == 'TRUE').astype(int); return l
tr, va = load('train'), load('val')
# easy negatives: candidate pairs the GBM (trained on train split) scores < 0.01; keeps CE calibrated on ordinary candidates
import pickle
F = pd.read_pickle('work/features.pkl'); M = pickle.load(open('work/matcher.pkl', 'rb'))
F['g'] = M['model'].predict_proba(F[M['feats']])[:, 1]
vk = set(zip(va.id1, va.id2)) | set(zip(tr.id1, tr.id2))
easy = F[(F.g < 0.01) & [k not in vk for k in zip(F.id1, F.id2)]].sample(4000, random_state=0)[['id1', 'id2']]
easy['y'] = 0
tr = pd.concat([tr[['id1', 'id2', 'y']], easy])
dev = 'cuda'
tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=1, ignore_mismatched_sizes=True).to(dev)
def enc(a, b):
    return tok([T[x] for x in a], [T[x] for x in b], truncation=True, max_length=128, padding=True, return_tensors='pt').to(dev)
def predict(df, bs=512):
    model.eval(); out = []
    with torch.no_grad():
        for i in range(0, len(df), bs):
            d = df.iloc[i:i+bs]
            with torch.autocast('cuda', dtype=torch.bfloat16):
                out.append(torch.sigmoid(model(**enc(d.id1, d.id2)).logits.float().squeeze(-1)).cpu().numpy())
    return np.concatenate(out)
# augment with swapped order
trs = pd.concat([tr, tr.rename(columns={'id1': 'id2', 'id2': 'id1'})]).reset_index(drop=True)
opt = torch.optim.AdamW(model.parameters(), lr=2e-5, weight_decay=0.01)
EP, BS = 5, 16
steps = EP * (len(trs) // BS + 1); sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-5, total_steps=steps, pct_start=0.1)
lossf = torch.nn.BCEWithLogitsLoss()
from sklearn.metrics import f1_score
for ep in range(EP):
    model.train(); idx = np.random.permutation(len(trs))
    for i in range(0, len(idx), BS):
        d = trs.iloc[idx[i:i+BS]]
        with torch.autocast('cuda', dtype=torch.bfloat16):
            lo = model(**enc(d.id1, d.id2)).logits.float().squeeze(-1)
        loss = lossf(lo, torch.tensor(d.y.values, dtype=torch.float, device=dev))
        opt.zero_grad(); loss.backward(); opt.step(); sched.step()
    p = predict(va)
    print(ep, ' '.join('t%.1f F1 %.3f' % (t, f1_score(va.y, p >= t)) for t in [0.3, 0.5, 0.7]), flush=True)
model.save_pretrained('work/ce_model'); tok.save_pretrained('work/ce_model')
C = pd.read_csv('work/candidates.csv', dtype=str)
C['ce'] = predict(C).round(5)
C.to_csv('work/ce_scores.csv', index=False)
