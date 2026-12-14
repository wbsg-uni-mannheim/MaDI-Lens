"""Fine-tune a DeBERTa-v3 cross-encoder on train labels, report val, score all candidates.
Output: state/ce_scores.pkl (id1,id2,ce) for candidates and state/ce_val.pkl. Not run by rebuild.sh."""
import os, sys, math, random
import numpy as np, pandas as pd, torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification, get_linear_schedule_with_warmup

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
MODEL = os.environ.get('CE_MODEL', 'microsoft/deberta-v3-base')
EPOCHS = int(os.environ.get('CE_EPOCHS', 4))
SEED = int(os.environ.get('CE_SEED', 0))
FIELDS = [('brand', 'brand'), ('model', 'model'), ('model_number', 'mpn'), ('product_type', 'type'), ('chipset_name', 'chip'),
          ('vram_gb', 'vram'), ('storage_gb', 'cap'), ('read_speed_mb_s', 'read'), ('write_speed_mb_s', 'write'),
          ('bus_type', 'bus'), ('interface_type', 'if'), ('memory_type', 'mem'), ('form_factor', 'ff'), ('color', 'color')]

def ser(r):
    parts = [str(r['title'] or '')]
    for c, n in FIELDS:
        v = r[c]
        if v is None or (isinstance(v, float) and math.isnan(v)): continue
        if isinstance(v, float): v = ('%g' % v)
        parts.append(f'{n}: {v}')
    parts.append('desc: ' + str(r['description'] or '')[:250])
    return ' | '.join(parts)

def main():
    random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
    txt = {}
    for s in SRC:
        for r in pd.read_pickle(f'{B}/work/norm/{s}.pkl').to_dict('records'): txt[str(r['id'])] = ser(r)
    def lab(f):
        d = pd.read_csv(f, dtype=str)
        d['y'] = d.label.str.strip().str.upper().isin(['1', 'TRUE', '1.0']).astype(int)
        return d
    tr, va = lab(f'{B}/work/labels_train.csv'), lab(f'{B}/work/labels_val.csv')
    # symmetric augmentation
    tr2 = tr.rename(columns={'id1': 'id2', 'id2': 'id1'})
    trn = pd.concat([tr, tr2])
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=2).cuda()
    def enc(a, b):
        return tok([txt[x] for x in a], [txt[x] for x in b], truncation=True, max_length=320, padding=True, return_tensors='pt')
    bs = 16
    opt = torch.optim.AdamW(model.parameters(), lr=float(os.environ.get('CE_LR', 2e-5)), weight_decay=0.01)
    steps = EPOCHS * math.ceil(len(trn) / bs)
    sch = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    pw = (len(trn) - trn.y.sum()) / max(1, trn.y.sum())
    lossf = torch.nn.CrossEntropyLoss(weight=torch.tensor([1.0, float(min(pw, 4.0))]).cuda())
    def predict(a, b):
        model.eval(); out = []
        with torch.no_grad():
            for i in range(0, len(a), 128):
                x = {k: v.cuda() for k, v in enc(a[i:i+128], b[i:i+128]).items()}
                with torch.autocast('cuda', dtype=torch.bfloat16):
                    lg = model(**x).logits.float()
                out.append(torch.softmax(lg, -1)[:, 1].cpu().numpy())
        model.train()
        return np.concatenate(out) if out else np.array([])
    for ep in range(EPOCHS):
        idx = np.random.permutation(len(trn))
        model.train()
        for i in range(0, len(idx), bs):
            bb = trn.iloc[idx[i:i+bs]]
            x = {k: v.cuda() for k, v in enc(bb.id1.tolist(), bb.id2.tolist()).items()}
            with torch.autocast('cuda', dtype=torch.bfloat16):
                lg = model(**x).logits.float()
            loss = lossf(lg, torch.tensor(bb.y.values).cuda())
            loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sch.step(); opt.zero_grad()
        p = (predict(va.id1.tolist(), va.id2.tolist()) + predict(va.id2.tolist(), va.id1.tolist())) / 2
        best = max(((2 * ((p >= t) & (va.y == 1)).sum() / max(1, (p >= t).sum() + va.y.sum()), t) for t in np.arange(0.1, 0.95, 0.05)))
        print('epoch', ep, 'val best f1/thr', best, flush=True)
    va['ce'] = p
    tag = os.environ.get('CE_TAG', 'ce')
    va.to_pickle(f'{B}/work/state/{tag}_val.pkl')
    cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
    a, b = cand.id1.astype(str).tolist(), cand.id2.astype(str).tolist()
    s = (predict(a, b) + predict(b, a)) / 2
    pd.DataFrame({'id1': a, 'id2': b, 'ce': s}).to_pickle(f'{B}/work/state/{tag}_scores.pkl')
    # also score train pairs for stacking diagnostics
    print('done')

if __name__ == '__main__':
    main()
