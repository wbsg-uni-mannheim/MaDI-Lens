The files of workspace/work/ and workspace/submission/ as the run left them (166 files; pylibs/, bin/ and __pycache__/ left out). 38 files follow in full, each line with its number; then one line of facts per other file (128).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from cached artifacts (embeddings, trained matcher).
   3 set -euo pipefail
   4 cd "$(dirname "$0")"
   5 P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 export PYTHONPATH="$(pwd)/pylibs:${PYTHONPATH:-}"
   7 mkdir -p ../submission
   8 $P sm.py
   9 $P normalize.py
  10 $P blocking.py
  11 $P -c "import pandas as pd, features; c=pd.read_pickle('state/candidates.pkl'); features.build(c).to_pickle('state/features.pkl')"
  12 $P match.py
  13 $P fusion.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/blocking.py (76 lines)>>>
   1 """Candidate generation across all source pairs: embedding kNN + TF-IDF kNN + shared code tokens."""
   2 import os, re, itertools
   3 import numpy as np, pandas as pd
   4 from sklearn.feature_extraction.text import TfidfVectorizer
   5 
   6 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   7 SRC = [f'dataset_{i}' for i in range(1, 5)]
   8 K_EMB, K_TF = 10, 10
   9 
  10 def load():
  11     recs = []
  12     for i, s in enumerate(SRC):
  13         d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
  14         d['source'] = s
  15         d['row'] = np.arange(len(d))
  16         recs.append(d)
  17     return recs
  18 
  19 def code_tokens(r):
  20     txt = ' '.join(str(r[c]) for c in ('title', 'model', 'model_number') if r[c])
  21     toks = set()
  22     for t in re.findall(r'[A-Za-z0-9\-]+', txt):
  23         t2 = t.replace('-', '').lower()
  24         if len(t2) >= 6 and re.search(r'\d', t2) and re.search(r'[a-z]', t2) and not re.fullmatch(r'\d+(gb|tb|mb|mhz|rpm|gbps|mbs)', t2):
  25             toks.add(t2)
  26     if r['model_number']:
  27         toks.add(re.sub(r'[^a-z0-9]', '', r['model_number'].lower()))
  28     return toks
  29 
  30 def block_text(r):
  31     return ' '.join(str(r[c]) for c in ('brand', 'title', 'model', 'model_number') if r[c]).lower()
  32 
  33 def main():
  34     recs = load()
  35     embs = [np.load(f'{B}/work/emb/d{i+1}.npy') for i in range(4)]
  36     embs = [e / np.linalg.norm(e, axis=1, keepdims=True) for e in embs]
  37     alltxt = pd.concat([d.apply(block_text, axis=1) for d in recs])
  38     vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True).fit(alltxt)
  39     tf = [vec.transform(d.apply(block_text, axis=1)) for d in recs]
  40     toks = [d.apply(code_tokens, axis=1).tolist() for d in recs]
  41     pairs = {}
  42     for a, b in itertools.combinations(range(4), 2):
  43         A, Bd = recs[a], recs[b]
  44         ta = A.product_type.values; tb = Bd.product_type.values
  45         compat = (ta[:, None] == tb[None, :]) | pd.isna(ta)[:, None] | pd.isna(tb)[None, :]
  46         for name, S in (('emb', embs[a] @ embs[b].T), ('tfidf', (tf[a] @ tf[b].T).toarray())):
  47             S = np.where(compat, S, -1)
  48             k = K_EMB if name == 'emb' else K_TF
  49             for i in range(S.shape[0]):
  50                 for j in np.argsort(-S[i])[:k]:
  51                     pairs.setdefault((a, i, b, j), set()).add(name)
  52             for j in range(S.shape[1]):
  53                 for i in np.argsort(-S[:, j])[:k]:
  54                     pairs.setdefault((a, i, b, j), set()).add(name)
  55         inv = {}
  56         for j, ts in enumerate(toks[b]):
  57             for t in ts: inv.setdefault(t, []).append(j)
  58         for i, ts in enumerate(toks[a]):
  59             for t in ts:
  60                 js = inv.get(t, [])
  61                 if len(js) <= 5:
  62                     for j in js: pairs.setdefault((a, i, b, j), set()).add('code')
  63     rows = []
  64     for (a, i, b, j), m in pairs.items():
  65         rows.append((recs[a].id.iat[i], recs[b].id.iat[j], SRC[a], SRC[b], i, j, '|'.join(sorted(m))))
  66     cand = pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2', 'r1', 'r2', 'methods'])
  67     os.makedirs(f'{B}/work/state', exist_ok=True)
  68     cand.to_pickle(f'{B}/work/state/candidates.pkl')
  69     os.makedirs(f'{B}/submission/blocking', exist_ok=True)
  70     p = f'{B}/submission/blocking/candidates.csv'
  71     cand[['id1', 'id2']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
  72     print(len(cand), cand.groupby(['s1', 's2']).size().to_dict())
  73     print(cand.methods.value_counts().to_dict())
  74 
  75 if __name__ == '__main__':
  76     main()
<<<END FILE work/blocking.py>>>
<<<FILE work/ce.py (84 lines)>>>
   1 """Fine-tune a DeBERTa-v3 cross-encoder on train labels, report val, score all candidates.
   2 Output: state/ce_scores.pkl (id1,id2,ce) for candidates and state/ce_val.pkl. Not run by rebuild.sh."""
   3 import os, sys, math, random
   4 import numpy as np, pandas as pd, torch
   5 from transformers import AutoTokenizer, AutoModelForSequenceClassification, get_linear_schedule_with_warmup
   6 
   7 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   8 SRC = [f'dataset_{i}' for i in range(1, 5)]
   9 MODEL = os.environ.get('CE_MODEL', 'microsoft/deberta-v3-base')
  10 EPOCHS = int(os.environ.get('CE_EPOCHS', 4))
  11 SEED = int(os.environ.get('CE_SEED', 0))
  12 FIELDS = [('brand', 'brand'), ('model', 'model'), ('model_number', 'mpn'), ('product_type', 'type'), ('chipset_name', 'chip'),
  13           ('vram_gb', 'vram'), ('storage_gb', 'cap'), ('read_speed_mb_s', 'read'), ('write_speed_mb_s', 'write'),
  14           ('bus_type', 'bus'), ('interface_type', 'if'), ('memory_type', 'mem'), ('form_factor', 'ff'), ('color', 'color')]
  15 
  16 def ser(r):
  17     parts = [str(r['title'] or '')]
  18     for c, n in FIELDS:
  19         v = r[c]
  20         if v is None or (isinstance(v, float) and math.isnan(v)): continue
  21         if isinstance(v, float): v = ('%g' % v)
  22         parts.append(f'{n}: {v}')
  23     parts.append('desc: ' + str(r['description'] or '')[:250])
  24     return ' | '.join(parts)
  25 
  26 def main():
  27     random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
  28     txt = {}
  29     for s in SRC:
  30         for r in pd.read_pickle(f'{B}/work/norm/{s}.pkl').to_dict('records'): txt[str(r['id'])] = ser(r)
  31     def lab(f):
  32         d = pd.read_csv(f, dtype=str)
  33         d['y'] = d.label.str.strip().str.upper().isin(['1', 'TRUE', '1.0']).astype(int)
  34         return d
  35     tr, va = lab(f'{B}/work/labels_train.csv'), lab(f'{B}/work/labels_val.csv')
  36     # symmetric augmentation
  37     tr2 = tr.rename(columns={'id1': 'id2', 'id2': 'id1'})
  38     trn = pd.concat([tr, tr2])
  39     tok = AutoTokenizer.from_pretrained(MODEL)
  40     model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=2).cuda()
  41     def enc(a, b):
  42         return tok([txt[x] for x in a], [txt[x] for x in b], truncation=True, max_length=320, padding=True, return_tensors='pt')
  43     bs = 16
  44     opt = torch.optim.AdamW(model.parameters(), lr=float(os.environ.get('CE_LR', 2e-5)), weight_decay=0.01)
  45     steps = EPOCHS * math.ceil(len(trn) / bs)
  46     sch = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
  47     pw = (len(trn) - trn.y.sum()) / max(1, trn.y.sum())
  48     lossf = torch.nn.CrossEntropyLoss(weight=torch.tensor([1.0, float(min(pw, 4.0))]).cuda())
  49     def predict(a, b):
  50         model.eval(); out = []
  51         with torch.no_grad():
  52             for i in range(0, len(a), 128):
  53                 x = {k: v.cuda() for k, v in enc(a[i:i+128], b[i:i+128]).items()}
  54                 with torch.autocast('cuda', dtype=torch.bfloat16):
  55                     lg = model(**x).logits.float()
  56                 out.append(torch.softmax(lg, -1)[:, 1].cpu().numpy())
  57         model.train()
  58         return np.concatenate(out) if out else np.array([])
  59     for ep in range(EPOCHS):
  60         idx = np.random.permutation(len(trn))
  61         model.train()
  62         for i in range(0, len(idx), bs):
  63             bb = trn.iloc[idx[i:i+bs]]
  64             x = {k: v.cuda() for k, v in enc(bb.id1.tolist(), bb.id2.tolist()).items()}
  65             with torch.autocast('cuda', dtype=torch.bfloat16):
  66                 lg = model(**x).logits.float()
  67             loss = lossf(lg, torch.tensor(bb.y.values).cuda())
  68             loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
  69             opt.step(); sch.step(); opt.zero_grad()
  70         p = (predict(va.id1.tolist(), va.id2.tolist()) + predict(va.id2.tolist(), va.id1.tolist())) / 2
  71         best = max(((2 * ((p >= t) & (va.y == 1)).sum() / max(1, (p >= t).sum() + va.y.sum()), t) for t in np.arange(0.1, 0.95, 0.05)))
  72         print('epoch', ep, 'val best f1/thr', best, flush=True)
  73     va['ce'] = p
  74     tag = os.environ.get('CE_TAG', 'ce')
  75     va.to_pickle(f'{B}/work/state/{tag}_val.pkl')
  76     cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
  77     a, b = cand.id1.astype(str).tolist(), cand.id2.astype(str).tolist()
  78     s = (predict(a, b) + predict(b, a)) / 2
  79     pd.DataFrame({'id1': a, 'id2': b, 'ce': s}).to_pickle(f'{B}/work/state/{tag}_scores.pkl')
  80     # also score train pairs for stacking diagnostics
  81     print('done')
  82 
  83 if __name__ == '__main__':
  84     main()
<<<END FILE work/ce.py>>>
<<<FILE work/diag.py (20 lines)>>>
   1 import pandas as pd, sys
   2 v=pd.read_csv('labels_val.csv',dtype=str); v['y']=v.label.str.upper().isin(['1','TRUE'])
   3 mem=pd.read_csv('../submission/membership.csv',dtype=str); w=dict(zip(mem.record_id,mem.cluster_id))
   4 ps=pd.read_pickle('state/pair_scores.pkl'); S={}
   5 for a,b,s in zip(ps.id1,ps.id2,ps.score): S[(a,b)]=s;S[(b,a)]=s
   6 n={}
   7 for i in range(1,5):
   8   for r in pd.read_pickle(f'norm/dataset_{i}.pkl').to_dict('records'): n[str(r['id'])]=r
   9 v['same']=[w[a]==w[b] for a,b in zip(v.id1,v.id2)]; v['s']=[S.get((a,b),-1) for a,b in zip(v.id1,v.id2)]
  10 print(pd.crosstab(v.y,v.same))
  11 fn=v[v.y&~v.same]
  12 print(fn.s.describe())
  13 for r in fn.sample(min(15,len(fn)),random_state=int(sys.argv[1]) if len(sys.argv)>1 else 0).itertuples():
  14   a,b=n[r.id1],n[r.id2]
  15   print(f'{r.s:.2f} | {a["title"][:90]} || {b["title"][:90]}')
  16 fp=v[~v.y&v.same]
  17 print('FP')
  18 for r in fp.head(15).itertuples():
  19   a,b=n[r.id1],n[r.id2]
  20   print(f'{r.s:.2f} | {a["title"][:90]} || {b["title"][:90]}')
<<<END FILE work/diag.py>>>
<<<FILE work/evalclu.py (6 lines)>>>
   1 import pandas as pd
   2 v=pd.read_csv('labels_val.csv',dtype=str); v['y']=v.label.str.upper().isin(['1','TRUE'])
   3 mem=pd.read_csv('../submission/membership.csv',dtype=str); w=dict(zip(mem.record_id,mem.cluster_id))
   4 v['same']=[w[a]==w[b] for a,b in zip(v.id1,v.id2)]
   5 tp=(v.y&v.same).sum(); fp=(~v.y&v.same).sum(); fn=(v.y&~v.same).sum()
   6 p=tp/(tp+fp); r=tp/(tp+fn); print(f'closure-on-val P={p:.3f} R={r:.3f} F1={2*p*r/(p+r):.3f}')
<<<END FILE work/evalclu.py>>>
<<<FILE work/features.py (119 lines)>>>
   1 """Pairwise similarity features for candidate pairs."""
   2 import os, re
   3 import numpy as np, pandas as pd
   4 from rapidfuzz import fuzz
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 
   7 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   8 SRC = [f'dataset_{i}' for i in range(1, 5)]
   9 VARIANT = ['super', 'ti', 'xt', 'oc', 'pro', 'evo', 'plus', 'qvo', 'max', 'mini', 'lite', 'gaming', 'ultra', 'portable',
  10            'external', 'nas', 'red', 'blue', 'black', 'green', 'purple', 'gold', 'nvme', 'sata', 'sas', 'dual', 'strix', 'tuf',
  11            'windforce', 'ventus', 'aorus', 'eagle', 'twin', 'phoenix', 'amp', 'xc', 'ftw3', 'ftw', 'sc', 'hybrid', 'low', 'profile']
  12 
  13 from blocking import code_tokens
  14 
  15 def ntok(s):
  16     return set(re.findall(r'[a-z0-9]+', (s or '').lower()))
  17 
  18 def nums(s):
  19     return set(re.findall(r'\d+(?:\.\d+)?', (s or '').lower()))
  20 
  21 def nk(x):
  22     return re.sub(r'[^a-z0-9]', '', x.lower()) if x else None
  23 
  24 def rel(a, b):
  25     if a is None or b is None or (isinstance(a, float) and np.isnan(a)) or (isinstance(b, float) and np.isnan(b)): return -1.0
  26     return float(abs(a - b) / max(abs(a), abs(b), 1e-9))
  27 
  28 def eq(a, b):
  29     if a is None or b is None or (isinstance(a, float) and np.isnan(a)) or (isinstance(b, float) and np.isnan(b)): return -1
  30     return int(str(a).lower() == str(b).lower())
  31 
  32 GPU_RE = re.compile(r'\b(rtx|gtx|gt|rx|wx|quadro\s*[a-z]*|vega)\s*-?(\d{2,4})\s*(ti|super|xt|s\b)?', re.I)
  33 
  34 def gpu_model(t):
  35     out = set()
  36     for m in GPU_RE.finditer(t or ''):
  37         suf = (m.group(3) or '').lower()
  38         suf = 'super' if suf == 's' else suf
  39         out.add(m.group(2) + suf)
  40     return out
  41 
  42 def rpm(t):
  43     t = (t or '').lower()
  44     m = re.search(r'(\d{4,5})\s*rpm', t) or re.search(r'(\d{1,2}(?:\.\d)?)\s*k\s*(?:rpm)?\b', t)
  45     if not m: return None
  46     v = float(m.group(1))
  47     return v * 1000 if v < 100 else v
  48 
  49 def cache(t):
  50     m = re.search(r'(\d{2,3})\s*mb\s*(?:cache|buffer)?', (t or '').lower())
  51     return float(m.group(1)) if m else None
  52 
  53 def tcap(t):
  54     from normalize import caps_in
  55     c = caps_in(t)
  56     return c[0] if c else None
  57 
  58 def setcmp(a, b):
  59     if not a or not b: return -1
  60     return int(bool(a & b)) * (1 + int(a == b))
  61 
  62 def build(cand):
  63     recs = [pd.read_pickle(f'{B}/work/norm/{s}.pkl') for s in SRC]
  64     embs = [np.load(f'{B}/work/emb/d{i+1}.npy') for i in range(4)]
  65     embs = [e / np.linalg.norm(e, axis=1, keepdims=True) for e in embs]
  66     sidx = {s: i for i, s in enumerate(SRC)}
  67     alltitle = pd.concat([d.title.fillna('') for d in recs])
  68     vec = TfidfVectorizer(analyzer='word', token_pattern=r'[a-z0-9]+', lowercase=True, sublinear_tf=True).fit(alltitle)
  69     T = [vec.transform(d.title.fillna('')) for d in recs]
  70     full = [(d.title.fillna('') + ' ' + d.description.fillna('').str.slice(0, 500)) for d in recs]
  71     vd = TfidfVectorizer(analyzer='word', token_pattern=r'[a-z0-9]+', lowercase=True, sublinear_tf=True, min_df=2).fit(pd.concat(full))
  72     D = [vd.transform(f_) for f_ in full]
  73     R = [d.to_dict('records') for d in recs]
  74     toks = [[code_tokens(r) for r in rr] for rr in R]
  75     feats = []
  76     for c in cand.itertuples(index=False):
  77         a, b = sidx[c.s1], sidx[c.s2]
  78         x, y = R[a][c.r1], R[b][c.r2]
  79         tx, ty = x['title'] or '', y['title'] or ''
  80         f = {}
  81         f['emb'] = float(embs[a][c.r1] @ embs[b][c.r2])
  82         f['tfidf'] = float((T[a][c.r1] @ T[b][c.r2].T).toarray()[0, 0])
  83         f['tsr'] = fuzz.token_set_ratio(tx.lower(), ty.lower()) / 100
  84         f['tsort'] = fuzz.token_sort_ratio(tx.lower(), ty.lower()) / 100
  85         A, Bt = ntok(tx), ntok(ty)
  86         f['jac'] = len(A & Bt) / max(1, len(A | Bt))
  87         na, nb = nums(tx), nums(ty)
  88         f['num_jac'] = len(na & nb) / max(1, len(na | nb))
  89         f['num_diff'] = len(na ^ nb)
  90         va = {v for v in VARIANT if v in A}; vb = {v for v in VARIANT if v in Bt}
  91         f['var_diff'] = len(va ^ vb)
  92         ca, cb = toks[a][c.r1], toks[b][c.r2]
  93         f['code_shared'] = len(ca & cb)
  94         f['code_conflict'] = int(bool(ca) and bool(cb) and not (ca & cb))
  95         mx, my = nk(x['model_number']), nk(y['model_number'])
  96         f['mn_eq'] = -1 if not (mx and my) else int(mx == my)
  97         f['mn_in_title'] = int(bool(mx and mx in nk(ty))) + int(bool(my and my in nk(tx)))
  98         mdx, mdy = nk(x['model']), nk(y['model'])
  99         f['model_eq'] = -1 if not (mdx and mdy) else int(mdx == mdy)
 100         f['model_fz'] = -1 if not (mdx and mdy) else fuzz.ratio(mdx, mdy) / 100
 101         f['brand_eq'] = eq(x['brand'], y['brand'])
 102         f['type_eq'] = eq(x['product_type'], y['product_type'])
 103         f['cap_rel'] = rel(x['storage_gb'], y['storage_gb'])
 104         f['vram_rel'] = rel(x['vram_gb'], y['vram_gb'])
 105         f['read_rel'] = rel(x['read_speed_mb_s'], y['read_speed_mb_s'])
 106         f['write_rel'] = rel(x['write_speed_mb_s'], y['write_speed_mb_s'])
 107         f['chip_eq'] = eq(x['chipset_name'], y['chipset_name'])
 108         f['mem_eq'] = eq(x['memory_type'], y['memory_type'])
 109         f['iface_eq'] = eq(x['interface_type'], y['interface_type'])
 110         f['ff_eq'] = eq(x['form_factor'], y['form_factor'])
 111         f['bus_eq'] = eq(x['bus_type'], y['bus_type'])
 112         f['conn_eq'] = eq(x['storage_connection_type'], y['storage_connection_type'])
 113         f['gpu_m'] = setcmp(gpu_model(tx), gpu_model(ty))
 114         f['rpm_rel'] = rel(rpm(tx + ' ' + (x['description'] or '')[:300]), rpm(ty + ' ' + (y['description'] or '')[:300]))
 115         f['cache_rel'] = rel(cache(tx), cache(ty))
 116         f['tcap_rel'] = rel(tcap(tx), tcap(ty))
 117         f['tfidf_desc'] = float((D[a][c.r1] @ D[b][c.r2].T).toarray()[0, 0])
 118         feats.append(f)
 119     return pd.DataFrame(feats)
<<<END FILE work/features.py>>>
<<<FILE work/fusion.py (79 lines)>>>
   1 """Fuse clusters from submission/membership.csv using normalized tables. Writes fused.csv + fusion/provenance.csv."""
   2 import os, re, math
   3 from collections import defaultdict
   4 import pandas as pd
   5 from normalize import T, NUM, fmt
   6 
   7 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   8 SRC = [f'dataset_{i}' for i in range(1, 5)]
   9 TYPE_ATTRS = {'chipset_name': {'GPU'}, 'vram_gb': {'GPU'}, 'storage_gb': {'SSD', 'HDD', 'USB_STICK'},
  10               'read_speed_mb_s': {'SSD', 'HDD', 'USB_STICK'}, 'write_speed_mb_s': {'SSD', 'HDD', 'USB_STICK'},
  11               'storage_connection_type': {'SSD', 'HDD', 'USB_STICK'}, 'memory_type': {'GPU', 'SSD'}}
  12 
  13 def empty(v):
  14     return v is None or (isinstance(v, float) and math.isnan(v)) or v == ''
  15 
  16 def key(attr, v):
  17     if attr in ('model', 'model_number'): return re.sub(r'[^a-z0-9]', '', str(v).lower())
  18     return str(v).strip().lower()
  19 
  20 def vote_cat(attr, vals):
  21     """vals: list of (value, rid, order). Majority over canonical key; tie -> more specific (longer) value, then source order."""
  22     groups = defaultdict(list)
  23     for v, rid, o in vals: groups[key(attr, v)].append((v, rid, o))
  24     best = max(groups.values(), key=lambda g: (len(g), len(str(g[0][0])), -min(x[2] for x in g)))
  25     spell = defaultdict(int)
  26     for v, _, _ in best: spell[v] += 1
  27     rep = max(spell, key=lambda s_: (spell[s_], -min(x[2] for x in best if x[0] == s_)))
  28     return rep, [x[1] for x in best]
  29 
  30 def vote_num(vals, tol=0.02):
  31     best = None
  32     for v, rid, o in vals:
  33         sup = [x for x in vals if abs(x[0] - v) <= tol * max(abs(v), abs(x[0]))]
  34         k = (len(sup), -o)
  35         if best is None or k > best[0]: best = (k, v, sup)
  36     _, v, sup = best
  37     return v, [x[1] for x in sup]
  38 
  39 def main():
  40     norm = {}
  41     for i, s in enumerate(SRC):
  42         d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
  43         for o, r in enumerate(d.to_dict('records')):
  44             norm[str(r['id'])] = (i * 10000 + o, r)
  45     mem = pd.read_csv(f'{B}/submission/membership.csv', dtype=str)
  46     rows, prov = [], []
  47     for cid, g in mem.groupby('cluster_id', sort=True):
  48         members = sorted((norm[r] for r in g.record_id), key=lambda x: x[0])
  49         out = {'_id': cid, 'id': cid}
  50         for attr in T[1:]:
  51             vals = [(r[attr], str(r['id']), o) for o, r in members if not empty(r[attr])]
  52             if not vals:
  53                 out[attr] = ''; continue
  54             if attr in NUM:
  55                 v, src = vote_num(vals); out[attr] = fmt(v)
  56             elif attr in ('title', 'description'):
  57                 v, src = vote_cat(attr, vals)
  58                 if len(src) == 1:  # no agreement: first by source order
  59                     v, src = vals[0][0], [vals[0][1]]
  60                 out[attr] = v
  61             else:
  62                 v, src = vote_cat(attr, vals); out[attr] = v
  63             prov.append((cid, attr, '|'.join(src)))
  64         pt = out.get('product_type')
  65         for attr, ok in TYPE_ATTRS.items():
  66             if pt and pt not in ok and out[attr] != '':
  67                 out[attr] = ''
  68                 prov = [p for p in prov if not (p[0] == cid and p[1] == attr)]
  69         rows.append(out)
  70     fused = pd.DataFrame(rows, columns=['_id'] + T)
  71     p = f'{B}/submission/fused.csv'
  72     fused.to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
  73     os.makedirs(f'{B}/submission/fusion', exist_ok=True)
  74     p = f'{B}/submission/fusion/provenance.csv'
  75     pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']).to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
  76     print('fused rows', len(fused))
  77 
  78 if __name__ == '__main__':
  79     main()
<<<END FILE work/fusion.py>>>
<<<FILE work/make_lab.py (6 lines)>>>
   1 import pandas as pd
   2 C=['id','brand','title','description','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','memory_type','color','form_factor']
   3 for i in range(1,5):
   4     d=pd.read_pickle(f'work/src/dataset_{i}.pkl')[C].copy()
   5     d['description']=d.description.fillna('').astype(str).str.slice(0,400)
   6     d.to_csv(f'work/lab/d{i}.csv',index=False)
<<<END FILE work/make_lab.py>>>
<<<FILE work/match.py (195 lines)>>>
   1 """Score candidates (trained GBM if a saved model exists, else heuristic), decide, cluster under
   2 one-record-per-source constraint, write scored_pairs / correspondences / membership."""
   3 import os, sys, json, pickle
   4 import numpy as np, pandas as pd
   5 
   6 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   7 SRC = [f'dataset_{i}' for i in range(1, 5)]
   8 MODEL = f'{B}/work/state/matcher.pkl'
   9 
  10 def heuristic(F):
  11     s = 0.4 * F.tfidf + 0.3 * F.emb + 0.3 * F.tsr
  12     s += 0.3 * (F.mn_eq == 1) + 0.15 * (F.code_shared > 0) - 0.2 * F.code_conflict
  13     s -= 0.3 * (F.cap_rel > 0.02) + 0.3 * (F.vram_rel > 0.02) + 0.2 * (F.chip_eq == 0) + 0.3 * (F.brand_eq == 0)
  14     return s.clip(0, 1.5) / 1.5
  15 
  16 def score(F, cand):
  17     if os.path.exists(MODEL):
  18         m = pickle.load(open(MODEL, 'rb'))
  19         p = m['model'].predict_proba(F[m['cols']])[:, 1]
  20         w = m.get('ce_weight', 0.0)
  21         if w > 0:
  22             ce = pd.read_pickle(f'{B}/work/state/{m["ce_tag"]}_scores.pkl')
  23             ce = dict(zip(zip(ce.id1.astype(str), ce.id2.astype(str)), ce.ce))
  24             c = np.array([ce[(a, b)] for a, b in zip(cand.id1, cand.id2)])
  25             p = w * c + (1 - w) * p
  26         return p, m['threshold'], m.get('name', 'gbm') + f'+ce{w}'
  27     return heuristic(F).values, 0.62, 'heuristic'
  28 
  29 def cluster(c, ids_by_src):
  30     """Greedy: accept decided edges in descending score; merge only if no source appears twice."""
  31     parent = {}
  32     srcs = {}
  33     for s, ids in ids_by_src.items():
  34         for r in ids:
  35             parent[r] = r; srcs[r] = {s}
  36     def find(x):
  37         while parent[x] != x:
  38             parent[x] = parent[parent[x]]; x = parent[x]
  39         return x
  40     acc = []
  41     for e in c[c.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples(index=False):
  42         a, b = find(e.id1), find(e.id2)
  43         if a == b:
  44             acc.append(e); continue
  45         if srcs[a] & srcs[b]: continue
  46         parent[b] = a; srcs[a] |= srcs[b]
  47         acc.append(e)
  48     return find, acc
  49 
  50 ASSIGN_MIN = float(os.environ.get('ASSIGN_MIN', 0.3))
  51 EDGE_MIN = float(os.environ.get('EDGE_MIN', 0.0))
  52 ROUNDS = 2
  53 
  54 def assign_clusters(cand, ids_by_src):
  55     """Multi-partite one-to-one assignment: sources are added one at a time and each record is assigned
  56     (Hungarian, maximizing mean pairwise score to the cluster's members) to at most one existing cluster;
  57     then each source is re-assigned against the clusters formed by the other sources (ROUNDS passes)."""
  58     from scipy.optimize import linear_sum_assignment
  59     P = {}
  60     for a, b, s in zip(cand.id1, cand.id2, cand.score):
  61         P[(a, b)] = s; P[(b, a)] = s
  62     nbr = {}
  63     for a, b in zip(cand.id1, cand.id2):
  64         nbr.setdefault(a, set()).add(b); nbr.setdefault(b, set()).add(a)
  65     order = sorted(ids_by_src, key=lambda s: -len(ids_by_src[s]))
  66     clusters = {}   # cid -> {source: rid}
  67     where = {}      # rid -> cid
  68     seq = []
  69     def place(s):
  70         recs = ids_by_src[s]
  71         cids = sorted({where[m] for r in recs for m in nbr.get(r, ()) if m in where and s not in clusters[where[m]]})
  72         cix = {c: j for j, c in enumerate(cids)}
  73         M = np.zeros((len(recs), len(cids)))
  74         for i, r in enumerate(recs):
  75             for c in {where[m] for m in nbr.get(r, ()) if m in where and where[m] in cix}:
  76                 mem = [m for ss, m in clusters[c].items() if ss != s]
  77                 M[i, cix[c]] = sum(P.get((r, m), 0.0) for m in mem) / len(mem)
  78         M[M < ASSIGN_MIN] = 0
  79         ri, ci = linear_sum_assignment(M, maximize=True) if len(cids) else ([], [])
  80         got = set()
  81         for i, j in zip(ri, ci):
  82             if M[i, j] > 0:
  83                 clusters[cids[j]][s] = recs[i]; where[recs[i]] = cids[j]; got.add(i)
  84         for i, r in enumerate(recs):
  85             if i not in got:
  86                 c = f'c{len(seq)}'; seq.append(c); clusters[c] = {s: r}; where[r] = c
  87     for s in order:
  88         place(s)
  89     for _ in range(ROUNDS):
  90         for s in order:
  91             for r in ids_by_src[s]:
  92                 c = where.pop(r); del clusters[c][s]
  93                 if not clusters[c]: del clusters[c]
  94             place(s)
  95     return where, P
  96 
  97 AVG_MIN = float(os.environ.get('AVG_MIN', 0.3))
  98 CLUSTER = os.environ.get('CLUSTER', 'avg')
  99 
 100 VETO = float(os.environ.get('VETO', 0.0))
 101 ATTR_VETO = int(os.environ.get('ATTR_VETO', 1))
 102 COLORS = ['rose gold', 'black', 'red', 'blue', 'orange', 'gold', 'white', 'silver', 'grey', 'gray', 'purple', 'yellow', 'green', 'pink', 'titan', 'indigo', 'cobalt', 'colbolt']
 103 SIG = {}
 104 
 105 def signature(r):
 106     import re
 107     t = (r['title'] or '').lower()
 108     col = set()
 109     for c in COLORS:
 110         if re.search(r'\b' + c + r'\b', t):
 111             col.add({'gray': 'grey', 'colbolt': 'cobalt'}.get(c, c)); t = t.replace(c, ' ')
 112     if r['color']:
 113         cc = str(r['color']).lower()
 114         for c in COLORS:
 115             if c in cc: col.add({'gray': 'grey', 'colbolt': 'cobalt'}.get(c, c))
 116     col -= {'black'} if 'wd' in (r['brand'] or '').lower() and 'black' in t else set()
 117     mn = r['model_number']
 118     core = None
 119     if mn:
 120         core = re.sub(r'[^a-z0-9]', '', re.split(r'[/ ]', mn.lower())[0])
 121         core = re.sub(r'(wesn|wes|ww|eu|am|wrty)$', '', core)
 122         if len(core) < 6: core = None
 123     return frozenset(col), core
 124 
 125 def conflict(A, B):
 126     for x in A:
 127         cx, mx = SIG[x]
 128         for y in B:
 129             cy, my = SIG[y]
 130             if ATTR_VETO & 1 and cx and cy and not (cx & cy): return True
 131             if ATTR_VETO & 2 and mx and my and mx != my and not (mx in my or my in mx): return True
 132     return False
 133 
 134 def avg_link(cand, ids_by_src, thr):
 135     """Greedy average-linkage: process decided edges by descending score; merge two clusters only if the
 136     mean score over all their cross-source record pairs (non-candidate pairs count as 0) is >= AVG_MIN."""
 137     P = {}
 138     for a, b, s in zip(cand.id1, cand.id2, cand.score):
 139         P[(a, b)] = s; P[(b, a)] = s
 140     src = {r: s for s, ids in ids_by_src.items() for r in ids}
 141     members = {r: [r] for r in src}
 142     where = {r: r for r in src}
 143     E = cand[cand.score >= thr].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
 144     for a, b in zip(E.id1, E.id2):
 145         ca, cb = where[a], where[b]
 146         if ca == cb: continue
 147         tot, n = 0.0, 0
 148         for x in members[ca]:
 149             for y in members[cb]:
 150                 if src[x] != src[y]:
 151                     tot += P.get((x, y), 0.0); n += 1
 152         if VETO > 0 and any(P.get((x, y), 1.0) < VETO for x in members[ca] for y in members[cb]):
 153             continue
 154         if ATTR_VETO and conflict(members[ca], members[cb]):
 155             continue
 156         if n and tot / n >= AVG_MIN:
 157             if len(members[ca]) < len(members[cb]): ca, cb = cb, ca
 158             for y in members[cb]: where[y] = ca
 159             members[ca] += members.pop(cb)
 160     return where, P
 161 
 162 def main():
 163     cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
 164     F = pd.read_pickle(f'{B}/work/state/features.pkl')
 165     cand['id1'] = cand.id1.astype(str); cand['id2'] = cand.id2.astype(str)
 166     sc, thr, name = score(F, cand)
 167     cand['score'] = np.round(sc, 6)
 168     cand['decision'] = (cand.score >= thr).astype(int)
 169     cand[['id1', 'id2', 'score', 'decision', 's1', 's2']].to_pickle(f'{B}/work/state/pair_scores.pkl')
 170     os.makedirs(f'{B}/submission/matching', exist_ok=True)
 171     p = f'{B}/submission/matching/scored_pairs.csv'
 172     cand[['id1', 'id2', 'score', 'decision']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
 173     cand[['id1', 'id2', 'score']].to_csv(f'{B}/work/state/pair_scores.csv', index=False)
 174     ids_by_src = {s: pd.read_pickle(f'{B}/work/norm/{s}.pkl').id.astype(str).tolist() for s in SRC}
 175     for s in SRC:
 176         for r in pd.read_pickle(f'{B}/work/norm/{s}.pkl').to_dict('records'): SIG[str(r['id'])] = signature(r)
 177     where, P = assign_clusters(cand, ids_by_src) if CLUSTER == 'assign' else avg_link(cand, ids_by_src, thr)
 178     find = where.get
 179     acc = cand[[where[a] == where[b] and s >= max(EDGE_MIN, thr if CLUSTER == 'avg' else 0) for a, b, s in zip(cand.id1, cand.id2, cand.score)]]
 180     p = f'{B}/submission/correspondences.csv'
 181     acc[['id1', 'id2', 'score']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
 182     rows = []
 183     for s, ids in ids_by_src.items():
 184         for r in ids: rows.append((r, s, find(r)))
 185     mem = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
 186     roots = sorted(mem.root.unique())
 187     cid = {r: f'e{k:05d}' for k, r in enumerate(roots)}
 188     mem['cluster_id'] = mem.root.map(cid)
 189     p = f'{B}/submission/membership.csv'
 190     mem[['record_id', 'source', 'cluster_id']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
 191     sizes = mem.cluster_id.value_counts().value_counts().sort_index()
 192     print(name, 'thr', thr, 'decided', int(cand.decision.sum()), 'accepted', len(acc), 'clusters', len(roots), 'sizes', sizes.to_dict())
 193 
 194 if __name__ == '__main__':
 195     main()
<<<END FILE work/match.py>>>
<<<FILE work/normalize.py (375 lines)>>>
   1 """Normalize each source (target-named columns from sm.py) into target-schema format.
   2 Writes work/norm/<source>.pkl (typed values) and submission/normalization/<source>.csv."""
   3 import os, re, math, json
   4 import pandas as pd
   5 
   6 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
   7 T = ['id','brand','title','description','price','priceCurrency','url','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','width_mm','length_mm','height_mm','weight_g','storage_connection_type','memory_type','color','form_factor']
   8 NUM = ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']
   9 
  10 def s(x):
  11     if x is None or (isinstance(x, float) and math.isnan(x)):
  12         return None
  13     x = str(x).replace('®', '').replace('™', '').strip()
  14     return x or None
  15 
  16 # ---------------- brand
  17 BRAND_ALIAS = {
  18     'wd': 'Western Digital', 'western digital': 'Western Digital', 'western digital corporation': 'Western Digital',
  19     'wd western digital': 'Western Digital', 'wd_black': 'Western Digital', 'asus': 'ASUS', 'rog strix': 'ASUS', '华硕': 'ASUS', 'gigabyte': 'Gigabyte', 'aorus': 'Gigabyte',
  20     'zotac': 'Zotac', 'zotac gaming': 'Zotac', 'kingston': 'Kingston', 'kingston technology': 'Kingston',
  21     'kingston digital': 'Kingston', 'hyperx': 'Kingston', 'adata': 'ADATA', 'a-data': 'ADATA', 'adata xpg': 'ADATA',
  22     'xpg': 'ADATA', 'seagate': 'Seagate', 'barracuda': 'Seagate', 'firecuda': 'Seagate', 'ironwolf': 'Seagate',
  23     'exos': 'Seagate', 'hikvision seagate': 'Seagate', 'sg': 'Seagate', 'samsung': 'Samsung', 'sandisk': 'SanDisk',
  24     'hpe': 'HPE', 'hewlett packard enterprise': 'HPE', 'hp enterprise': 'HPE', 'midline': 'HPE',
  25     'hp': 'HP', 'hewlett-packard': 'HP', 'hewlett packard': 'HP', 'hewlett packard hp': 'HP',
  26     'sapphire': 'Sapphire', 'sapphire technology': 'Sapphire', 'lacie': 'LaCie', 'la cie': 'LaCie', 'seagate lacie': 'LaCie',
  27     'corsair': 'Corsair', 'patriot': 'Patriot', 'patriot memory': 'Patriot', 'msi': 'MSI', 'pny': 'PNY',
  28     'palit': 'Palit', 'powercolor': 'PowerColor', 'nvidia': 'NVIDIA', 'intel': 'Intel', 'crucial': 'Crucial',
  29     'team group': 'Team Group', 'teamgroup': 'Team Group', 'team': 'Team Group', 'asrock': 'ASRock',
  30     'fujitsu': 'Fujitsu', 'dell equallogic': 'Dell', 'maxtor/seagate': 'Maxtor', 'radeon': 'AMD',
  31     'toshiba': 'Toshiba', 'micron': 'Micron', 'evga': 'EVGA', 'xfx': 'XFX', 'transcend': 'Transcend',
  32     'silicon power': 'Silicon Power', 'intenso': 'Intenso', 'inno3d': 'Inno3D', 'sabrent': 'Sabrent', 'lexar': 'Lexar',
  33     'amd': 'AMD', 'dell': 'Dell', 'lenovo': 'Lenovo', 'g-technology': 'G-Technology', 'istorage': 'iStorage',
  34 }
  35 TITLE_BRANDS = ['western digital', 'wd', 'seagate', 'samsung', 'gigabyte', 'asus', 'kingston', 'hpe', 'hp', 'msi',
  36                 'toshiba', 'intel', 'sandisk', 'zotac', 'crucial', 'adata', 'sapphire', 'corsair', 'evga', 'pny',
  37                 'palit', 'patriot', 'lacie', 'xpg', 'silicon power', 'xfx', 'micron', 'transcend', 'powercolor',
  38                 'intenso', 'dell', 'lenovo', 'nvidia', 'inno3d', 'sabrent', 'asrock', 'lexar', 'fujitsu', 'amd',
  39                 'hewlett packard enterprise', 'aorus', 'barracuda', 'ironwolf', 'firecuda']
  40 
  41 LINE_BRANDS = [(r'my passport|wd_?black|\bwd\b', 'Western Digital'), (r'skyhawk|exos|constellation|barracuda|ironwolf|firecuda|backup plus|\bst\d{3,5}[a-z]{2}', 'Seagate'),
  42                (r'\bt[57] portable|\b(860|870|970|980) (evo|pro|qvo)|\bm3 portable', 'Samsung'), (r'\bkc\d{3,4}\b|\ba400\b', 'Kingston')]
  43 
  44 def norm_brand(b, title):
  45     b = s(b)
  46     if b:
  47         k = b.lower().replace('®', '').strip()
  48         return BRAND_ALIAS.get(k, b)
  49     t = (title or '').lower()
  50     for pat, br in LINE_BRANDS:
  51         if re.search(pat, t): return br
  52     for tb in TITLE_BRANDS:
  53         if re.search(r'(^|[^a-z0-9])' + re.escape(tb) + r'($|[^a-z0-9])', t[:60]):
  54             return BRAND_ALIAS.get(tb, tb)
  55     return None
  56 
  57 # ---------------- numbers
  58 def fnum(x):
  59     if x is None: return None
  60     try:
  61         if isinstance(x, str):
  62             x = x.strip().replace(',', '')
  63             if not x: return None
  64         v = float(x)
  65         return None if math.isnan(v) else v
  66     except Exception:
  67         return None
  68 
  69 def fmt(v):
  70     if v is None: return ''
  71     v = round(v, 3)
  72     if abs(v - round(v)) < 1e-9: return str(int(round(v)))
  73     return ('%.3f' % v).rstrip('0').rstrip('.')
  74 
  75 CAP_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(TB|GB|TO|GO)\b', re.I)
  76 
  77 def caps_in(text):
  78     out = []
  79     for m in CAP_RE.finditer(text or ''):
  80         n = float(m.group(1).replace(',', '.'))
  81         u = m.group(2).upper()
  82         out.append(n * 1000 if u in ('TB', 'TO') else n)
  83     return out
  84 
  85 def norm_storage(raw, title, desc, ptype):
  86     if ptype == 'GPU': return None
  87     v = fnum(raw)
  88     tc = caps_in(title)
  89     if v is not None:
  90         if v * 1000 in tc and v not in tc:
  91             v = v * 1000
  92         elif v < 20 and ptype in ('HDD', 'SSD') and not tc and v * 1000 in caps_in(desc):
  93             v = v * 1000
  94         return v
  95     if tc:
  96         return tc[0]
  97     return None
  98 
  99 def norm_vram(raw, title, ptype):
 100     v = fnum(raw)
 101     if v is not None:
 102         if v >= 256: v = v / 1024
 103         if abs(v - 1.024) < 1e-6: v = 1.0
 104         return v
 105     if ptype == 'GPU':
 106         m = re.search(r'(\d+)\s*G(?:B|D)?\b', title or '')
 107         m = re.search(r'\b(\d{1,2})\s*GB\b', title or '', re.I)
 108         if m: return float(m.group(1))
 109     return None
 110 
 111 def norm_speed(raw, text):
 112     v = fnum(raw)
 113     if v is None: return None
 114     if v < 10 and re.search(re.escape(fmt(v)) + r'\s*GB/?s', text or '', re.I):
 115         v = v * 1000
 116     return v
 117 
 118 def norm_dim(raw, text):
 119     v = fnum(raw)
 120     if v is None: return None
 121     t = text or ''
 122     num = re.escape(fmt(v))
 123     if re.search(num + r'\s*cm\b', t, re.I): return v * 10
 124     if re.search(num + r'\s*(\"|”|″|in\b|inch)', t, re.I) and v < 20: return v * 25.4
 125     return v
 126 
 127 def norm_weight(raw, text):
 128     v = fnum(raw)
 129     if v is None: return None
 130     t = text or ''
 131     num = re.escape(fmt(v))
 132     if re.search(num + r'\s*(lb|lbs|pound)', t, re.I): return v * 453.592
 133     if re.search(num + r'\s*oz', t, re.I): return v * 28.3495
 134     if re.search(num + r'\s*kg', t, re.I): return v * 1000
 135     if re.search(num + r'\s*g\b', t, re.I): return v
 136     if v < 5: return v * 1000
 137     return v
 138 
 139 # ---------------- categorical
 140 def size_of(x):
 141     xl = x.lower()
 142     if 'msata' in xl: return 'mSATA'
 143     if 'u.2' in xl: return 'U.2'
 144     if re.search(r'm\.?2|2280|22\s*x\s*80|2242|2230', xl): return 'M.2'
 145     if re.search(r'2[.,]\s?5|\bsff\b', xl): return '2.5-inch'
 146     if re.search(r'3[.,]\s?5|\blff\b', xl): return '3.5-inch'
 147     return None
 148 
 149 def norm_form_factor(x):
 150     x = s(x)
 151     if not x: return None
 152     xl = x.lower()
 153     if '2.5' in xl and '3.5' in xl and 'carrier' not in xl and '-' in xl: return x
 154     z = size_of(x)
 155     if z and z != 'U.2': return z
 156     if re.search(r'low[\s-]?profile', xl): return 'Low Profile'
 157     if 'atx' in xl and 'mini' not in xl: return 'ATX'
 158     if 'external' in xl or 'portable' in xl: return 'External'
 159     return x
 160 
 161 def norm_conn(x):
 162     x = s(x)
 163     if not x: return None
 164     xl = x.lower()
 165     z = size_of(x)
 166     if z in ('M.2', 'mSATA'): return z
 167     usb = None
 168     if 'lightning' in xl: usb = 'Lightning'
 169     elif re.search(r'type[\s-]?c|usb[\s-]?c\b', xl): usb = 'USB-C'
 170     elif 'usb' in xl or 'type-a' in xl or 'type a' in xl: usb = 'USB'
 171     if usb and not z: return usb
 172     iface = None
 173     if 'sas' in xl: iface = 'SAS'
 174     elif 'sata' in xl: iface = 'SATA'
 175     if z == 'U.2': return 'U.2'
 176     if z:
 177         return z + (' ' + iface if iface else '')
 178     if iface: return iface
 179     return x
 180 
 181 def norm_bus(x, iface=None):
 182     x = s(x)
 183     if not x: return None
 184     xl = x.lower().replace('×', 'x')
 185     if 'thunderbolt' in xl:
 186         m = re.search(r'thunderbolt\s*(\d)', xl)
 187         return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
 188     if 'usb' in xl:
 189         if re.search(r'gen\.?\s*2\s*x\s*2', xl): return 'USB 3.2 Gen 2x2'
 190         if re.search(r'gen\.?\s*2', xl) or '10gbps' in xl.replace(' ', ''):
 191             return 'USB 3.2 Gen 2' if '3.2' in xl else 'USB 3.1 Gen 2'
 192         if re.search(r'gen\.?\s*1', xl) or re.search(r'usb\s*3(\.0)?\b', xl) or '3.0' in xl: return 'USB 3.0'
 193         if '3.1' in xl: return 'USB 3.1'
 194         if '3.2' in xl: return 'USB 3.2'
 195         if '2.0' in xl: return 'USB 2.0'
 196         return 'USB'
 197     if 'firewire' in xl: return 'FireWire'
 198     if re.search(r'pci|gen\s*\d|nvme', xl):
 199         gen = None
 200         m = re.search(r'(?:gen\s*\.?\s*|pci[\w\s-]*?)(\d)\.(\d)', xl) or re.search(r'\b([2-5])\.([01])\b', xl)
 201         if m: gen = m.group(1) + '.' + m.group(2)
 202         else:
 203             m = re.search(r'gen\.?\s*(\d)|g(\d)\b|(\d)\s*gen', xl)
 204             if m: gen = (m.group(1) or m.group(2) or m.group(3)) + '.0'
 205         lanes = None
 206         m = re.search(r'x\s*(16|8|4|2|1)\b', xl.replace('1x4', 'x4')) or re.search(r'\b(16|8|4|2|1)\s*x\b', xl) or re.search(r'(\d+)\s*lanes', xl)
 207         if m: lanes = m.group(1)
 208         out = 'PCIe' + (' ' + gen if gen else '') + (' x' + lanes if lanes else '')
 209         return out
 210     sas = 'sas' in xl or 'serial attached' in xl
 211     sata = 'sata' in xl or 'serial ata' in xl
 212     if not sas and not sata:
 213         if iface == 'SAS': sas = True
 214         elif iface == 'SATA': sata = True
 215     nx = xl.replace(' ', '')
 216     if sas:
 217         if re.search(r'12', nx) or 'sas-3' in xl or 'sas3' in nx: return 'SAS 12Gb/s'
 218         if re.search(r'6g|6\.0g|sas2|sas-2', nx): return 'SAS 6Gb/s'
 219         if re.search(r'3g|3\.0g', nx): return 'SAS 3Gb/s'
 220         return 'SAS'
 221     if sata:
 222         if re.search(r'1\.5g|150', nx): return 'SATA 1.5Gb/s'
 223         if re.search(r'sataii(?!i)|s-ataii(?!i)|3g|3\.0g|300\b|sata2\b', nx): return 'SATA 3Gb/s'
 224         if re.search(r'iii|6g|6\.0g|600|sata3|sata-3|sata\s*3|sata6', nx + ' ' + xl): return 'SATA 6Gb/s'
 225         return 'SATA'
 226     return x
 227 
 228 def norm_iface(x):
 229     x = s(x)
 230     if not x: return None
 231     xl = x.lower()
 232     if 'nvme' in xl: return 'NVMe'
 233     if 'lightning' in xl: return 'Lightning'
 234     if 'sas' in xl or 'serial attached' in xl: return 'SAS'
 235     if 'msata' in xl: return 'mSATA'
 236     if 'sata' in xl or 'serial ata' in xl or 'série ata' in xl: return 'SATA'
 237     if 'micro' in xl and ('usb' in xl or 'b' in xl): return 'Micro USB'
 238     if re.search(r'type[\s-]?c|usb[\s-]?c\b|tip c', xl): return 'USB-C'
 239     if 'usb' in xl or 'type-a' in xl or 'otg' in xl: return 'USB'
 240     if 'pci' in xl: return 'PCIe'
 241     if 'm.2' in xl: return 'M.2'
 242     if 'u.2' in xl: return 'U.2'
 243     return x
 244 
 245 MEM_RE = re.compile(r'(LPDDR\dX?|GDDR\dX?|HBM\d?E?|DDR\dL?)', re.I)
 246 
 247 def norm_mem(x, ptype):
 248     x = s(x)
 249     if not x: return None
 250     xu = x.upper().replace(' ', '').replace('GDRR', 'GDDR')
 251     if 'HIGHBANDWIDTHMEMORY2' in xu: return 'HBM2'
 252     m = MEM_RE.search(xu)
 253     if m:
 254         v = m.group(1).upper()
 255         if v.endswith('E') and v.startswith('HBM'): v = v[:-1] + 'e'
 256         if v.endswith('L') and v.startswith('DDR'): v = v[:-1] + 'L'
 257         if ptype == 'GPU' and v in ('DDR6', 'DDR5X', 'DDR6X'): v = 'G' + v
 258         return v
 259     for k in ('TLC', 'MLC', 'QLC', 'SLC'):
 260         if k in xu: return k
 261     if 'NAND' in xu: return 'NAND'
 262     return x
 263 
 264 def norm_chipset(x):
 265     x = s(x)
 266     if not x: return None
 267     x = re.sub(r'^(nvidia|amd|ati)\s+', '', x, flags=re.I)
 268     x = re.sub(r'^GF\s+', 'GeForce ', x)
 269     x = re.sub(r'(\d)S\b', r'\1 SUPER', x)
 270     x = re.sub(r'\bWX\s*(\d)', r'WX \1', x, flags=re.I)
 271     x = re.sub(r'\bvega\b', 'Vega', x, flags=re.I)
 272     x = re.sub(r'\b(geforce|radeon|quadro)\b', lambda m: {'geforce': 'GeForce', 'radeon': 'Radeon', 'quadro': 'Quadro'}[m.group(1).lower()], x, flags=re.I)
 273     x = re.sub(r'\b(RTX|GTX|GT|RX)\s*(\d)', lambda m: m.group(1).upper() + ' ' + m.group(2), x, flags=re.I)
 274     x = re.sub(r'(\d)\s*(ti|super|xt)\b', r'\1 \2', x, flags=re.I)
 275     x = re.sub(r'\bsuper\b', 'SUPER', x, flags=re.I)
 276     x = re.sub(r'\bti\b', 'Ti', x, flags=re.I)
 277     x = re.sub(r'\bxt\b', 'XT', x, flags=re.I)
 278     if re.match(r'(RTX|GTX|GT) ', x): x = 'GeForce ' + x
 279     if re.match(r'RX ', x): x = 'Radeon ' + x
 280     return re.sub(r'\s+', ' ', x).strip()
 281 
 282 COLOR = {'zwart': 'Black', 'negru': 'Black', 'sort': 'Black', 'noir': 'Black', 'svart': 'Black', 'nero': 'Black',
 283          'schwarz': 'Black', 'siyah': 'Black', 'si̇yah': 'Black', 'blk': 'Black', 'dyb sort': 'Black',
 284          'zilver': 'Silver', 'argento': 'Silver', 'silber': 'Silver', 'silver colour': 'Silver', 'rood': 'Red',
 285          'rouge': 'Red', 'blanc': 'White', 'wit': 'White', 'grijs': 'Grey', 'gray': 'Grey', 'albastru': 'Blue', 'blauw': 'Blue',
 286          'black-on-black': 'Black'}
 287 
 288 def norm_color(x):
 289     x = s(x)
 290     if not x: return None
 291     k = x.lower()
 292     if k in COLOR: return COLOR[k]
 293     return ' '.join(w[:1].upper() + w[1:].lower() if w.isupper() or w.islower() else w for w in x.split())
 294 
 295 CUR = {'лв.': 'BGN', 'LEI': 'RON', '€': 'EUR', '$': 'USD', '£': 'GBP'}
 296 
 297 MN_OK = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._\-/()]*$')
 298 
 299 def norm_mn(x):
 300     x = s(x)
 301     if not x: return None
 302     x = re.sub(r'[^A-Za-z0-9 ._\-/()]', '', x).strip()
 303     x = re.sub(r'^[^A-Za-z0-9]+', '', x)
 304     return x if x and MN_OK.match(x) else None
 305 
 306 def normalize(df):
 307     out = []
 308     for r in df.to_dict('records'):
 309         title = s(r['title']) or ''
 310         desc = s(r['description']) or ''
 311         text = title + ' ' + desc
 312         pt = s(r['product_type'])
 313         pt = pt.upper() if pt and pt.upper() in ('GPU', 'SSD', 'HDD', 'USB_STICK') else None
 314         iface = norm_iface(r['interface_type'])
 315         o = {
 316             'id': r['id'],
 317             'brand': norm_brand(r['brand'], title),
 318             'title': title or None,
 319             'description': desc[:10000] or None,
 320             'price': fnum(r['price']),
 321             'priceCurrency': (lambda c: CUR.get(c, c.upper()) if c else None)(s(r['priceCurrency'])),
 322             'url': s(r['url']),
 323             'model': s(r['model']),
 324             'model_number': norm_mn(r['model_number']),
 325             'product_type': pt,
 326             'chipset_name': norm_chipset(r['chipset_name']) if pt in ('GPU', None) else None,
 327             'vram_gb': norm_vram(r['vram_gb'], title, pt) if pt in ('GPU', None) else None,
 328             'storage_gb': norm_storage(r['storage_gb'], title, desc, pt),
 329             'read_speed_mb_s': norm_speed(r['read_speed_mb_s'], text) if pt != 'GPU' else None,
 330             'write_speed_mb_s': norm_speed(r['write_speed_mb_s'], text) if pt != 'GPU' else None,
 331             'bus_type': norm_bus(r['bus_type'], iface),
 332             'interface_type': iface,
 333             'width_mm': norm_dim(r['width_mm'], text),
 334             'length_mm': norm_dim(r['length_mm'], text),
 335             'height_mm': norm_dim(r['height_mm'], text),
 336             'weight_g': norm_weight(r['weight_g'], text),
 337             'storage_connection_type': norm_conn(r['storage_connection_type']) if pt != 'GPU' else None,
 338             'memory_type': norm_mem(r['memory_type'], pt) if pt in ('GPU', 'SSD', None) else None,
 339             'color': norm_color(r['color']),
 340             'form_factor': norm_form_factor(r['form_factor']),
 341         }
 342         sc = o['storage_connection_type']
 343         if sc in ('2.5-inch', '3.5-inch'):
 344             fam = iface if iface in ('SATA', 'SAS') else (o['bus_type'].split()[0] if o['bus_type'] and o['bus_type'].split()[0] in ('SATA', 'SAS') else None)
 345             if fam: o['storage_connection_type'] = sc + ' ' + fam
 346         if o['priceCurrency'] and not re.match(r'^[A-Z]{3}$', o['priceCurrency']): o['priceCurrency'] = None
 347         if o['url'] and not re.match(r'^(https?://)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(:[0-9]+)?([/?#].*)?$', o['url']): o['url'] = None
 348         # schema ranges
 349         for c, lo, hi in [('vram_gb', 1, 128), ('storage_gb', 1, 100000), ('read_speed_mb_s', 1, 20000), ('write_speed_mb_s', 1, 20000),
 350                           ('width_mm', .1, 1000), ('length_mm', .1, 1000), ('height_mm', .1, 300), ('weight_g', .5, 10000), ('price', 0, 1e12)]:
 351             if o[c] is not None and not (lo <= o[c] <= hi): o[c] = None
 352         out.append(o)
 353     return pd.DataFrame(out, columns=T)
 354 
 355 def to_str(df):
 356     d = df.copy()
 357     for c in NUM: d[c] = d[c].map(lambda v: fmt(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else '')
 358     d = d.rename(columns={'id': 'record_id'})
 359     return d.fillna('')
 360 
 361 if __name__ == '__main__':
 362     os.makedirs(f'{B}/work/norm', exist_ok=True)
 363     os.makedirs(f'{B}/submission/normalization', exist_ok=True)
 364     cov = []
 365     for i in range(1, 5):
 366         sname = f'dataset_{i}'
 367         raw = pd.read_pickle(f'{B}/work/src/{sname}.pkl')
 368         n = normalize(raw)
 369         n.to_pickle(f'{B}/work/norm/{sname}.pkl')
 370         p = f'{B}/submission/normalization/{sname}.csv'
 371         to_str(n).to_csv(p + '.tmp', index=False)
 372         os.replace(p + '.tmp', p)
 373         for c in T[1:]:
 374             cov.append((sname, c, int(raw[c].notna().sum()), int(n[c].notna().sum())))
 375     pd.DataFrame(cov, columns=['source', 'attribute', 'raw_non_null', 'norm_non_null']).to_csv(f'{B}/work/taxonomy_coverage.csv', index=False)
<<<END FILE work/normalize.py>>>
<<<FILE work/sm.py (17 lines)>>>
   1 import json, csv, os, pandas as pd
   2 T=['id','brand','title','description','price','priceCurrency','url','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','width_mm','length_mm','height_mm','weight_g','storage_connection_type','memory_type','color','form_factor']
   3 B=os.path.dirname(os.path.abspath(__file__))+'/..'
   4 rows=[]
   5 for i in range(1,5):
   6     s=f'dataset_{i}'
   7     d=json.load(open(f'{B}/task/input/data/{s}.json'))
   8     cols=list(d[0].keys())
   9     assert len(cols)==len(T)
  10     m=dict(zip(cols,T))
  11     for c,t in m.items():
  12         if t!='id': rows.append((s,c,'target',t,1.0))
  13     df=pd.DataFrame(d).rename(columns=m)[T]
  14     df.to_pickle(f'{B}/work/src/{s}.pkl')
  15 os.makedirs(f'{B}/submission',exist_ok=True)
  16 pd.DataFrame(rows,columns=['source_dataset','source_column','target_dataset','target_column','score']).to_csv(f'{B}/submission/sm_mapping.csv.tmp',index=False)
  17 os.replace(f'{B}/submission/sm_mapping.csv.tmp',f'{B}/submission/sm_mapping.csv')
<<<END FILE work/sm.py>>>
<<<FILE work/train.py (83 lines)>>>
   1 """Train the pair matcher on train split of teacher labels; pick threshold on val split. Saves state/matcher.pkl.
   2 Not part of rebuild.sh (training is excluded there); the saved model is reused."""
   3 import os, glob, pickle, subprocess, sys
   4 import numpy as np, pandas as pd
   5 from sklearn.ensemble import HistGradientBoostingClassifier
   6 from sklearn.linear_model import LogisticRegression
   7 from sklearn.metrics import f1_score, precision_recall_fscore_support
   8 import features
   9 
  10 B = os.path.dirname(os.path.abspath(__file__)) + '/..'
  11 SRC = [f'dataset_{i}' for i in range(1, 5)]
  12 PY = sys.executable
  13 
  14 def main():
  15     labs = []
  16     for f in sorted(glob.glob(f'{B}/work/adl/runs/*/labels_final.csv')):
  17         l = pd.read_csv(f, dtype=str); l['run'] = os.path.basename(os.path.dirname(f)); labs.append(l)
  18     L = pd.concat(labs).drop_duplicates(['id1', 'id2'])
  19     L.to_csv(f'{B}/work/labels_all.csv', index=False)
  20     subprocess.run([PY, f'{B}/scripts/eval_self.py', 'split', '--labels', f'{B}/work/labels_all.csv',
  21                     '--out-train', f'{B}/work/labels_train.csv', '--out-val', f'{B}/work/labels_val.csv'], check=True)
  22     tr = pd.read_csv(f'{B}/work/labels_train.csv', dtype=str); va = pd.read_csv(f'{B}/work/labels_val.csv', dtype=str)
  23     loc = {}
  24     for s in SRC:
  25         d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
  26         for i, r in enumerate(d.id.astype(str)): loc[r] = (s, i)
  27     def mk(df):
  28         rows = []
  29         for r in df.itertuples(index=False):
  30             (s1, r1), (s2, r2) = loc[r.id1], loc[r.id2]
  31             rows.append((r.id1, r.id2, s1, s2, r1, r2, int(str(r.label).strip().upper() in ('1','TRUE','1.0'))))
  32         return pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2', 'r1', 'r2', 'label'])
  33     tr, va = mk(tr), mk(va)
  34     Ftr, Fva = features.build(tr), features.build(va)
  35     cols = list(Ftr.columns)
  36     cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
  37     cs = set(zip(cand.id1.astype(str), cand.id2.astype(str))) | set(zip(cand.id2.astype(str), cand.id1.astype(str)))
  38     allL = pd.concat([tr, va])
  39     pos = allL[allL.label == 1]
  40     print('labels', len(allL), 'pos', len(pos), 'pos in candidates', np.mean([(a, b) in cs for a, b in zip(pos.id1, pos.id2)]))
  41     print('train', len(tr), tr.label.sum(), 'val', len(va), va.label.sum())
  42     best = None
  43     for name, m in [('hgb', HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)),
  44                     ('lr', LogisticRegression(max_iter=2000, C=1.0))]:
  45         m.fit(Ftr[cols], tr.label)
  46         p = m.predict_proba(Fva[cols])[:, 1]
  47         for t in np.arange(0.2, 0.9, 0.05):
  48             pr, rc, f1, _ = precision_recall_fscore_support(va.label, p >= t, average='binary', zero_division=0)
  49             if best is None or f1 > best[0]: best = (f1, name, t, pr, rc)
  50         print(name, 'val best so far', best)
  51     f1, name, t, pr, rc = best
  52     m = {'hgb': HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0),
  53          'lr': LogisticRegression(max_iter=2000, C=1.0)}[name]
  54     m.fit(Ftr[cols], tr.label)
  55     pass
  56     va['p'] = m.predict_proba(Fva[cols])[:, 1]
  57     va.to_pickle(f'{B}/work/state/val_pred.pkl')
  58     ce_tags = os.environ.get('CE_TAG', 'ce').split(',')
  59     ce_tag = '_'.join(ce_tags)
  60     w_best = 0.0
  61     if all(os.path.exists(f'{B}/work/state/{t_}_val.pkl') for t_ in ce_tags):
  62         cvs = [pd.read_pickle(f'{B}/work/state/{t_}_val.pkl')[['id1', 'id2', 'ce']] for t_ in ce_tags]
  63         cv = cvs[0].copy(); cv['ce'] = np.mean([c_.ce.values for c_ in cvs], axis=0)
  64         if len(ce_tags) > 1:
  65             sc = [pd.read_pickle(f'{B}/work/state/{t_}_scores.pkl') for t_ in ce_tags]
  66             s0 = sc[0].copy(); s0['ce'] = np.mean([s_.ce.values for s_ in sc], axis=0)
  67             s0.to_pickle(f'{B}/work/state/{ce_tag}_scores.pkl')
  68         vv = va.merge(cv, on=['id1', 'id2'], how='inner')
  69         print('ce val coverage', len(vv), '/', len(va))
  70         for w in np.arange(0, 1.01, 0.1):
  71             q = w * vv.ce + (1 - w) * vv.p
  72             for th in np.arange(0.1, 0.9, 0.05):
  73                 f = f1_score(vv.label, q >= th)
  74                 if f > best[0] + 1e-9 or (w > 0 and abs(f - best[0]) < 1e-9 and w > w_best):
  75                     best = (f, name, th, None, None); w_best = w
  76         print('combined best', best, 'w', w_best)
  77     t = best[2]
  78     pickle.dump({'model': m, 'cols': cols, 'threshold': float(round(t, 2)), 'name': name, 'val_f1': float(best[0]),
  79                  'ce_weight': float(round(w_best, 2)), 'ce_tag': ce_tag}, open(f'{B}/work/state/matcher.pkl', 'wb'))
  80     print('chosen', best, 'w', w_best)
  81 
  82 if __name__ == '__main__':
  83     main()
<<<END FILE work/train.py>>>
<<<FILE submission/report.md (81 lines)>>>
   1 # Products integration — method report
   2 
   3 Pipeline: `work/rebuild.sh` → `sm.py` → `normalize.py` → `blocking.py` → `features.py` → `match.py` → `fusion.py`.
   4 Training scripts (`train.py`, `ce.py`) are not part of the rebuild; their outputs are cached in `work/state/`
   5 (`matcher.pkl`, `ce3_scores.pkl`). Embeddings live in `work/emb/`. Running the rebuild in a fresh copy of the workspace reproduced every file byte-for-byte after sorting.
   6 
   7 ## Schema matching
   8 All four sources have the same 25 attributes in the same order, under different names
   9 (snake_case, camelCase, PascalCase and abbreviations). I checked the mapping by reading names and example values, e.g.
  10 `depthMm`/`LengthMM`/`l_mm` → `length_mm`, `connector`/`conn` → `storage_connection_type`, `amt` → `price`.
  11 All 96 correspondences are written with score 1.0 because they are rule-based.
  12 
  13 ## Normalization (`work/normalize.py`)
  14 The same functions are applied to every source.
  15 - brand: an alias map that case-folds names, merges subsidiaries/product lines into a manufacturer (e.g. `WD`/`WD_BLACK`/`Western Digital Corporation` → `Western Digital`;
  16   `Hewlett Packard Enterprise` → `HPE`; `XPG`/`A-DATA` → `ADATA`; `BarraCuda`/`IronWolf` → `Seagate`), and fills a missing brand from
  17   brand or product-line words in the record's own title (My Passport → Western Digital, SkyHawk/Exos → Seagate, T7/860 EVO → Samsung, …).
  18 - storage_gb: if the raw value times 1000 appears as a TB capacity in the title (e.g. a raw `6.0` with "6TB" in the title), the value is multiplied by 1000.
  19   If the value is missing, it is taken from the first capacity in the title. 1 TB = 1000 GB.
  20 - vram_gb: values ≥ 256 are treated as MB and divided by 1024; `1.024` becomes 1. If missing, it is parsed from "N GB" in a GPU title.
  21 - speeds: values under 10 are multiplied by 1000 when the text says "GB/s". Dimensions: converted from cm or inch when the record's text shows that unit.
  22   Weight: converted from kg/lb/oz when the text says so; bare values under 5 are treated as kg.
  23 - Values outside the schema min/max ranges are blanked.
  24 - bus_type is canonicalized to the Storage_Interface taxonomy style: `SATA 6Gb/s`, `SATA 3Gb/s`, `SAS 12Gb/s`, `PCIe 3.0 x4`, `PCIe 4.0`,
  25   `USB 3.0` (this also covers 3.1/3.2 Gen 1), `USB 3.1 Gen 2` / `USB 3.2 Gen 2`, `USB 3.2 Gen 2x2`, `Thunderbolt 3`. PCIe generation and lane count are kept only when stated.
  26 - interface_type is reduced to a family: SATA, NVMe, SAS, USB, USB-C, Micro USB, Lightning, mSATA, PCIe, M.2, U.2.
  27 - memory_type follows the GPU_Memory taxonomy variants (GDDR6X, HBM2, …). `DDR6` on a GPU becomes GDDR6. NAND types are reduced to TLC/MLC/QLC/NAND.
  28 - form_factor is mapped to the schema families `2.5-inch`, `3.5-inch`, `M.2`, `mSATA`, `Low Profile`, `ATX`, `External`. Other values are kept as given.
  29 - storage_connection_type becomes `<size> <SATA|SAS>`, `M.2`, `USB`, `USB-C`, …. A bare size gets its interface appended when the record's interface or bus field names one.
  30 - chipset_name is canonicalized, e.g. `GeForce RTX 2070 SUPER`, `Radeon RX 5700 XT`; `GF`→GeForce, `1650S`→`1650 SUPER`.
  31   color: common translations (Zwart/Negru/Sort → Black, Zilver → Silver, …) and case normalization.
  32   currency: `лв.`→BGN, `LEI`→RON. model_number: characters outside the schema pattern are removed.
  33 - Attributes that the schema restricts to certain product types are blanked for other types (e.g. no storage_gb on GPUs).
  34 - Per-attribute non-null counts before and after normalization are in `work/taxonomy_coverage.csv`.
  35 
  36 ## Blocking (`work/blocking.py`)
  37 For every one of the 6 source pairs, restricted to compatible product_type (a missing type is compatible with any):
  38 (a) the top-10 nearest neighbours in each direction over text-embedding-3-small embeddings (brand, title, model, MPN, description);
  39 (b) the top-10 in each direction by char 3–5-gram TF-IDF cosine on brand/title/model/MPN;
  40 (c) shared code tokens (alphanumeric tokens of length ≥ 6 containing digits, and normalized MPNs; tokens shared by more than 5 records are skipped).
  41 The union is 89,048 pairs, about 2.3% of the cross product. 99.7% of the teacher's positive labels fall inside the candidate set. That check is optimistic, because the labeler's own blocking surfaced those pairs.
  42 
  43 ## Matching (`work/features.py`, `train.py`, `ce.py`, `match.py`)
  44 - Labels: 6 labeling runs, one per source pair, with the smaller source on the left. Together they gave 8,105 labeled pairs, 1,485 of them positive.
  45   `scripts/eval_self.py split` divided them into disjoint sets: train 4,863 (891 positive) and val 3,242 (594 positive).
  46 - Features: 31 interpretable features. These cover embedding, TF-IDF and fuzzy title similarity; numeric-token overlap; variant-keyword differences;
  47   shared or conflicting code tokens; MPN and model equality; brand and type equality; relative differences in capacity, VRAM, speed, RPM and cache;
  48   GPU-model token agreement; and equality of categorical attributes. A HistGradientBoosting model on these reaches val F1 0.73.
  49 - Cross-encoder: DeBERTa-v3-large fine-tuned for 4 epochs on the train split only. Pairs were serialized as title plus key attributes plus a short description,
  50   with symmetric augmentation. At scoring time both pair orders are averaged. Val F1 is 0.93 (DeBERTa-v3-base reached 0.91).
  51 - Final score = 0.8·CE + 0.2·GBM. The weight and the threshold (0.2) were chosen on the val split, where pairwise F1 is 0.937.
  52   `scored_pairs.csv` holds every candidate pair with this score and its decision (score ≥ 0.2).
  53 
  54 ## Clustering (`match.py`)
  55 - The one-record-per-source assumption is false here. dataset_1 and dataset_2 have identical product-type counts, but the same product appears
  56   several times in one source (e.g. Samsung 860 EVO 1TB under MZ-76E1T0B/AM and MZ-76E1T0BW). A one-to-one assignment variant I tried
  57   lost recall: val closure F1 0.84.
  58 - Final method: greedy average-linkage over the decided edges, in descending score order. Two clusters merge only if the mean score over all their
  59   cross-source record pairs is ≥ 0.3 (non-candidate pairs count as 0), and only if no explicit colors conflict. The color veto exists because the teacher
  60   labels color variants such as red/black My Passport and T5 Rose Gold as different entities.
  61   A veto on model-number conflicts was also tested and rejected, because it cost recall on val.
  62 - Result: 969 clusters. Sizes: 241 singletons, 113 of size 2, 167 of size 3, 364 of size 4, and 84 larger than 4 (largest 13).
  63 - `correspondences.csv` holds the decided edges (score ≥ 0.2) whose endpoints end up in the same cluster: 3,977 pairs.
  64 - Self-measured on the val labels: correspondences P 0.943, R 0.887, F1 0.914. Closure over membership: P 0.886, R 0.906, F1 0.896.
  65   The val negatives are hard near-misses picked by active learning, so precision there is a lower bound. Recall is optimistic.
  66   Linkage thresholds from 0.25 to 0.5 all scored about the same; I took the recall-leaning end.
  67 
  68 ## Fusion (`work/fusion.py`)
  69 Fusion reads the final `membership.csv` and the normalized tables.
  70 - Categorical and text attributes: majority vote on a canonical key (case-folded; model and model_number with punctuation removed).
  71   Ties go to the more specific (longer) value, then to source order. The most frequent spelling within the winning group is emitted.
  72 - Numeric attributes: the value with the largest support within 2% tolerance; ties go to source order.
  73 - Title and description: the majority value, otherwise the first member in source order. Empty values never vote. Type-inapplicable attributes are blanked.
  74 - `fusion/provenance.csv` lists the member records that support each fused value. `id` is set equal to `_id`.
  75 
  76 ## Known weaknesses
  77 - Teacher labels are inconsistent about different HP/HPE spare and option part numbers, and about regional MPN suffixes.
  78   My clusters follow the teacher's majority behaviour, which merges them; the entity definition may intend them as separate.
  79 - Brand canonical spellings (Western Digital vs WD, HPE) and the canonical forms for form_factor and connection type are my own guesses at the expected vocabulary.
  80 - Dimension and weight unit fixes are heuristic, and these attributes are sparse.
  81 - The cached cross-encoder scores are tied to the current candidate set. Changing normalization or blocking requires rerunning `ce.py` and `train.py`.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (97 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dataset_1,manufacturer,target,brand,1.0
   3 dataset_1,product_name,target,title,1.0
   4 dataset_1,product_description,target,description,1.0
   5 dataset_1,list_price,target,price,1.0
   6 dataset_1,currency_code,target,priceCurrency,1.0
   7 dataset_1,product_url,target,url,1.0
   8 dataset_1,model_name,target,model,1.0
   9 dataset_1,manufacturer_part_number,target,model_number,1.0
  10 dataset_1,category,target,product_type,1.0
  11 dataset_1,gpu_chipset,target,chipset_name,1.0
  12 dataset_1,video_memory_gb,target,vram_gb,1.0
  13 dataset_1,capacity_gb,target,storage_gb,1.0
  14 dataset_1,sequential_read_mb_s,target,read_speed_mb_s,1.0
  15 dataset_1,sequential_write_mb_s,target,write_speed_mb_s,1.0
  16 dataset_1,bus_standard,target,bus_type,1.0
  17 dataset_1,interface,target,interface_type,1.0
  18 dataset_1,width_millimeters,target,width_mm,1.0
  19 dataset_1,length_millimeters,target,length_mm,1.0
  20 dataset_1,height_millimeters,target,height_mm,1.0
  21 dataset_1,weight_grams,target,weight_g,1.0
  22 dataset_1,connector,target,storage_connection_type,1.0
  23 dataset_1,memory_technology,target,memory_type,1.0
  24 dataset_1,colour,target,color,1.0
  25 dataset_1,form_factor,target,form_factor,1.0
  26 dataset_2,brandName,target,brand,1.0
  27 dataset_2,name,target,title,1.0
  28 dataset_2,descriptionText,target,description,1.0
  29 dataset_2,priceAmount,target,price,1.0
  30 dataset_2,currency,target,priceCurrency,1.0
  31 dataset_2,productUrl,target,url,1.0
  32 dataset_2,modelName,target,model,1.0
  33 dataset_2,mpn,target,model_number,1.0
  34 dataset_2,productCategory,target,product_type,1.0
  35 dataset_2,chipset,target,chipset_name,1.0
  36 dataset_2,vramGb,target,vram_gb,1.0
  37 dataset_2,capacityGb,target,storage_gb,1.0
  38 dataset_2,readSpeedMbps,target,read_speed_mb_s,1.0
  39 dataset_2,writeSpeedMbps,target,write_speed_mb_s,1.0
  40 dataset_2,busType,target,bus_type,1.0
  41 dataset_2,interfaceType,target,interface_type,1.0
  42 dataset_2,widthMm,target,width_mm,1.0
  43 dataset_2,depthMm,target,length_mm,1.0
  44 dataset_2,heightMm,target,height_mm,1.0
  45 dataset_2,weightG,target,weight_g,1.0
  46 dataset_2,connectionType,target,storage_connection_type,1.0
  47 dataset_2,memoryType,target,memory_type,1.0
  48 dataset_2,color,target,color,1.0
  49 dataset_2,formFactor,target,form_factor,1.0
  50 dataset_3,Brand,target,brand,1.0
  51 dataset_3,ProductTitle,target,title,1.0
  52 dataset_3,Details,target,description,1.0
  53 dataset_3,Price,target,price,1.0
  54 dataset_3,Currency,target,priceCurrency,1.0
  55 dataset_3,Link,target,url,1.0
  56 dataset_3,Model,target,model,1.0
  57 dataset_3,PartNo,target,model_number,1.0
  58 dataset_3,Type,target,product_type,1.0
  59 dataset_3,Chipset,target,chipset_name,1.0
  60 dataset_3,MemorySizeGB,target,vram_gb,1.0
  61 dataset_3,CapacityGB,target,storage_gb,1.0
  62 dataset_3,ReadMBs,target,read_speed_mb_s,1.0
  63 dataset_3,WriteMBs,target,write_speed_mb_s,1.0
  64 dataset_3,Bus,target,bus_type,1.0
  65 dataset_3,Interface,target,interface_type,1.0
  66 dataset_3,WidthMM,target,width_mm,1.0
  67 dataset_3,LengthMM,target,length_mm,1.0
  68 dataset_3,HeightMM,target,height_mm,1.0
  69 dataset_3,WeightG,target,weight_g,1.0
  70 dataset_3,Connector,target,storage_connection_type,1.0
  71 dataset_3,MemoryType,target,memory_type,1.0
  72 dataset_3,Colour,target,color,1.0
  73 dataset_3,FormFactor,target,form_factor,1.0
  74 dataset_4,mfr,target,brand,1.0
  75 dataset_4,name,target,title,1.0
  76 dataset_4,desc,target,description,1.0
  77 dataset_4,amt,target,price,1.0
  78 dataset_4,cur,target,priceCurrency,1.0
  79 dataset_4,link,target,url,1.0
  80 dataset_4,mdl,target,model,1.0
  81 dataset_4,pn,target,model_number,1.0
  82 dataset_4,cat,target,product_type,1.0
  83 dataset_4,chip,target,chipset_name,1.0
  84 dataset_4,vram,target,vram_gb,1.0
  85 dataset_4,cap_gb,target,storage_gb,1.0
  86 dataset_4,rd_mbs,target,read_speed_mb_s,1.0
  87 dataset_4,wr_mbs,target,write_speed_mb_s,1.0
  88 dataset_4,bus,target,bus_type,1.0
  89 dataset_4,iface,target,interface_type,1.0
  90 dataset_4,w_mm,target,width_mm,1.0
  91 dataset_4,l_mm,target,length_mm,1.0
  92 dataset_4,h_mm,target,height_mm,1.0
  93 dataset_4,wt_g,target,weight_g,1.0
  94 dataset_4,conn,target,storage_connection_type,1.0
  95 dataset_4,mem,target,memory_type,1.0
  96 dataset_4,clr,target,color,1.0
  97 dataset_4,ff,target,form_factor,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 6,
   3  "invocations_left": 6,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 1.3193,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 13.6807
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/12c3ac9e687e.json (49 lines)>>>
   1 {
   2  "id": "12c3ac9e687e",
   3  "left_csv": "work/lab/d1.csv",
   4  "right_csv": "work/lab/d2.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d1.npy",
   7  "right_emb": "d2.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p12"
  49 }
<<<END FILE work/adl/requests/12c3ac9e687e.json>>>
<<<FILE work/adl/requests/2d45b300127c.json (49 lines)>>>
   1 {
   2  "id": "2d45b300127c",
   3  "left_csv": "work/lab/d3.csv",
   4  "right_csv": "work/lab/d1.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d3.npy",
   7  "right_emb": "d1.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p31"
  49 }
<<<END FILE work/adl/requests/2d45b300127c.json>>>
<<<FILE work/adl/requests/a70436afefd4.json (49 lines)>>>
   1 {
   2  "id": "a70436afefd4",
   3  "left_csv": "work/lab/d4.csv",
   4  "right_csv": "work/lab/d2.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d4.npy",
   7  "right_emb": "d2.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p42"
  49 }
<<<END FILE work/adl/requests/a70436afefd4.json>>>
<<<FILE work/adl/requests/c2441454fd82.json (49 lines)>>>
   1 {
   2  "id": "c2441454fd82",
   3  "left_csv": "work/lab/d4.csv",
   4  "right_csv": "work/lab/d3.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d4.npy",
   7  "right_emb": "d3.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p43"
  49 }
<<<END FILE work/adl/requests/c2441454fd82.json>>>
<<<FILE work/adl/requests/ea85c891ea54.json (49 lines)>>>
   1 {
   2  "id": "ea85c891ea54",
   3  "left_csv": "work/lab/d3.csv",
   4  "right_csv": "work/lab/d2.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d3.npy",
   7  "right_emb": "d2.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p32"
  49 }
<<<END FILE work/adl/requests/ea85c891ea54.json>>>
<<<FILE work/adl/requests/ec0c8a0d4c0f.json (49 lines)>>>
   1 {
   2  "id": "ec0c8a0d4c0f",
   3  "left_csv": "work/lab/d4.csv",
   4  "right_csv": "work/lab/d1.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "d4.npy",
   7  "right_emb": "d1.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "model": "model",
  14   "model_number": "model_number",
  15   "product_type": "product_type",
  16   "chipset_name": "chipset_name",
  17   "vram_gb": "vram_gb",
  18   "storage_gb": "storage_gb",
  19   "read_speed_mb_s": "read_speed_mb_s",
  20   "write_speed_mb_s": "write_speed_mb_s",
  21   "bus_type": "bus_type",
  22   "interface_type": "interface_type",
  23   "memory_type": "memory_type",
  24   "color": "color",
  25   "form_factor": "form_factor"
  26  },
  27  "right_schema_map": {
  28   "id": "id",
  29   "brand": "brand",
  30   "title": "title",
  31   "description": "description",
  32   "model": "model",
  33   "model_number": "model_number",
  34   "product_type": "product_type",
  35   "chipset_name": "chipset_name",
  36   "vram_gb": "vram_gb",
  37   "storage_gb": "storage_gb",
  38   "read_speed_mb_s": "read_speed_mb_s",
  39   "write_speed_mb_s": "write_speed_mb_s",
  40   "bus_type": "bus_type",
  41   "interface_type": "interface_type",
  42   "memory_type": "memory_type",
  43   "color": "color",
  44   "form_factor": "form_factor"
  45  },
  46  "target_size": 1000,
  47  "target_positives": 250,
  48  "run_name": "p41"
  49 }
<<<END FILE work/adl/requests/ec0c8a0d4c0f.json>>>
<<<FILE work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they are offers of the same product configuration as sold by its manufacturer.
<<<END FILE work/adl/runs/p12-12c3ac9e687e/entity_definition.txt>>>
<<<FILE work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (1 line)>>>
   1 {"id": "id", "brand": "brand", "title": "title", "description": "description", "model": "model", "model_number": "model_number", "product_type": "product_type", "chipset_name": "chipset_name", "vram_gb": "vram_gb", "storage_gb": "storage_gb", "read_speed_mb_s": "read_speed_mb_s", "write_speed_mb_s": "write_speed_mb_s", "bus_type": "bus_type", "interface_type": "interface_type", "memory_type": "memory_type", "color": "color", "form_factor": "form_factor"}
<<<END FILE work/adl/runs/p12-12c3ac9e687e/left_schema_map.json>>>
<<<FILE work/adl/runs/p12-12c3ac9e687e/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1000,
   4   "final_pos": 250,
   5   "final_neg": 750,
   6   "token_usage": {
   7     "prompt_tokens": 920026,
   8     "completion_tokens": 318063,
   9     "total_tokens": 1238089,
  10     "seed_prompt_tokens": 184624,
  11     "seed_completion_tokens": 57344,
  12     "seed_total_tokens": 241968,
  13     "active_prompt_tokens": 735402,
  14     "active_completion_tokens": 260719,
  15     "active_total_tokens": 996121
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 920026,
  21     "completion_tokens": 318063,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p12-12c3ac9e687e/run_state.json>>>
<<<FILE work/adl/runs/p12-12c3ac9e687e/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1000,
   6   "final_pos": 250,
   7   "final_neg": 750,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 810,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 16200,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 16200,
  22     "unique_pairs_after_cap": 16200,
  23     "source_pair_dedup_before": 16200,
  24     "source_pair_dedup_after": 16200,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 920026,
  31     "completion_tokens": 318063,
  32     "total_tokens": 1238089,
  33     "seed_prompt_tokens": 184624,
  34     "seed_completion_tokens": 57344,
  35     "seed_total_tokens": 241968,
  36     "active_prompt_tokens": 735402,
  37     "active_completion_tokens": 260719,
  38     "active_total_tokens": 996121
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 920026,
  44     "completion_tokens": 318063,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p12-12c3ac9e687e/summary.json>>>
<<<FILE work/adl/runs/p31-2d45b300127c/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1578,
   4   "final_pos": 244,
   5   "final_neg": 1334,
   6   "token_usage": {
   7     "prompt_tokens": 1004607,
   8     "completion_tokens": 343762,
   9     "total_tokens": 1348369,
  10     "seed_prompt_tokens": 223407,
  11     "seed_completion_tokens": 68137,
  12     "seed_total_tokens": 291544,
  13     "active_prompt_tokens": 781200,
  14     "active_completion_tokens": 275625,
  15     "active_total_tokens": 1056825
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1004607,
  21     "completion_tokens": 343762,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p31-2d45b300127c/run_state.json>>>
<<<FILE work/adl/runs/p31-2d45b300127c/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1578,
   6   "final_pos": 244,
   7   "final_neg": 1334,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 750,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 15000,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 15000,
  22     "unique_pairs_after_cap": 15000,
  23     "source_pair_dedup_before": 15000,
  24     "source_pair_dedup_after": 15000,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1004607,
  31     "completion_tokens": 343762,
  32     "total_tokens": 1348369,
  33     "seed_prompt_tokens": 223407,
  34     "seed_completion_tokens": 68137,
  35     "seed_total_tokens": 291544,
  36     "active_prompt_tokens": 781200,
  37     "active_completion_tokens": 275625,
  38     "active_total_tokens": 1056825
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1004607,
  44     "completion_tokens": 343762,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p31-2d45b300127c/summary.json>>>
<<<FILE work/adl/runs/p32-ea85c891ea54/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1000,
   4   "final_pos": 250,
   5   "final_neg": 750,
   6   "token_usage": {
   7     "prompt_tokens": 820468,
   8     "completion_tokens": 299307,
   9     "total_tokens": 1119775,
  10     "seed_prompt_tokens": 174739,
  11     "seed_completion_tokens": 51912,
  12     "seed_total_tokens": 226651,
  13     "active_prompt_tokens": 645729,
  14     "active_completion_tokens": 247395,
  15     "active_total_tokens": 893124
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 820468,
  21     "completion_tokens": 299307,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p32-ea85c891ea54/run_state.json>>>
<<<FILE work/adl/runs/p32-ea85c891ea54/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1000,
   6   "final_pos": 250,
   7   "final_neg": 750,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 753,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 15060,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 15060,
  22     "unique_pairs_after_cap": 15060,
  23     "source_pair_dedup_before": 15060,
  24     "source_pair_dedup_after": 15060,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 820468,
  31     "completion_tokens": 299307,
  32     "total_tokens": 1119775,
  33     "seed_prompt_tokens": 174739,
  34     "seed_completion_tokens": 51912,
  35     "seed_total_tokens": 226651,
  36     "active_prompt_tokens": 645729,
  37     "active_completion_tokens": 247395,
  38     "active_total_tokens": 893124
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 820468,
  44     "completion_tokens": 299307,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p32-ea85c891ea54/summary.json>>>
<<<FILE work/adl/runs/p41-ec0c8a0d4c0f/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1389,
   4   "final_pos": 246,
   5   "final_neg": 1143,
   6   "token_usage": {
   7     "prompt_tokens": 929427,
   8     "completion_tokens": 316529,
   9     "total_tokens": 1245956,
  10     "seed_prompt_tokens": 248828,
  11     "seed_completion_tokens": 76251,
  12     "seed_total_tokens": 325079,
  13     "active_prompt_tokens": 680599,
  14     "active_completion_tokens": 240278,
  15     "active_total_tokens": 920877
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 929427,
  21     "completion_tokens": 316529,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p41-ec0c8a0d4c0f/run_state.json>>>
<<<FILE work/adl/runs/p41-ec0c8a0d4c0f/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1389,
   6   "final_pos": 246,
   7   "final_neg": 1143,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 618,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 12360,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 12360,
  22     "unique_pairs_after_cap": 12360,
  23     "source_pair_dedup_before": 12360,
  24     "source_pair_dedup_after": 12360,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 929427,
  31     "completion_tokens": 316529,
  32     "total_tokens": 1245956,
  33     "seed_prompt_tokens": 248828,
  34     "seed_completion_tokens": 76251,
  35     "seed_total_tokens": 325079,
  36     "active_prompt_tokens": 680599,
  37     "active_completion_tokens": 240278,
  38     "active_total_tokens": 920877
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 929427,
  44     "completion_tokens": 316529,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p41-ec0c8a0d4c0f/summary.json>>>
<<<FILE work/adl/runs/p42-a70436afefd4/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1580,
   4   "final_pos": 246,
   5   "final_neg": 1334,
   6   "token_usage": {
   7     "prompt_tokens": 938653,
   8     "completion_tokens": 343045,
   9     "total_tokens": 1281698,
  10     "seed_prompt_tokens": 147735,
  11     "seed_completion_tokens": 44880,
  12     "seed_total_tokens": 192615,
  13     "active_prompt_tokens": 790918,
  14     "active_completion_tokens": 298165,
  15     "active_total_tokens": 1089083
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 938653,
  21     "completion_tokens": 343045,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p42-a70436afefd4/run_state.json>>>
<<<FILE work/adl/runs/p42-a70436afefd4/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1580,
   6   "final_pos": 246,
   7   "final_neg": 1334,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 619,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 12380,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 12380,
  22     "unique_pairs_after_cap": 12380,
  23     "source_pair_dedup_before": 12380,
  24     "source_pair_dedup_after": 12380,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 938653,
  31     "completion_tokens": 343045,
  32     "total_tokens": 1281698,
  33     "seed_prompt_tokens": 147735,
  34     "seed_completion_tokens": 44880,
  35     "seed_total_tokens": 192615,
  36     "active_prompt_tokens": 790918,
  37     "active_completion_tokens": 298165,
  38     "active_total_tokens": 1089083
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 938653,
  44     "completion_tokens": 343045,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p42-a70436afefd4/summary.json>>>
<<<FILE work/adl/runs/p43-c2441454fd82/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1558,
   4   "final_pos": 249,
   5   "final_neg": 1309,
   6   "token_usage": {
   7     "prompt_tokens": 934644,
   8     "completion_tokens": 316997,
   9     "total_tokens": 1251641,
  10     "seed_prompt_tokens": 172006,
  11     "seed_completion_tokens": 49910,
  12     "seed_total_tokens": 221916,
  13     "active_prompt_tokens": 762638,
  14     "active_completion_tokens": 267087,
  15     "active_total_tokens": 1029725
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 934644,
  21     "completion_tokens": 316997,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/p43-c2441454fd82/run_state.json>>>
<<<FILE work/adl/runs/p43-c2441454fd82/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1558,
   6   "final_pos": 249,
   7   "final_neg": 1309,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 622,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 12440,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 12440,
  22     "unique_pairs_after_cap": 12440,
  23     "source_pair_dedup_before": 12440,
  24     "source_pair_dedup_after": 12440,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 934644,
  31     "completion_tokens": 316997,
  32     "total_tokens": 1251641,
  33     "seed_prompt_tokens": 172006,
  34     "seed_completion_tokens": 49910,
  35     "seed_total_tokens": 221916,
  36     "active_prompt_tokens": 762638,
  37     "active_completion_tokens": 267087,
  38     "active_total_tokens": 1029725
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 934644,
  44     "completion_tokens": 316997,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/p43-c2441454fd82/summary.json>>>
<<<FILE work/ce3.log (9 lines)>>>
   1 /work/aasteine/AgenticDI/.venv-agent-nopydi/lib/python3.12/site-packages/transformers/convert_slow_tokenizer.py:566: UserWarning: The sentencepiece tokenizer that you are converting to a fast tokenizer uses the byte fallback option which is not implemented in the fast tokenizers. In practice this means that the fast version of the tokenizer can produce unknown tokens whereas the sentencepiece version would have converted these unknown tokens into a sequence of byte tokens matching the original piece of text.
   2   warnings.warn(
   3 Some weights of DebertaV2ForSequenceClassification were not initialized from the model checkpoint at microsoft/deberta-v3-large and are newly initialized: ['classifier.bias', 'classifier.weight', 'pooler.dense.bias', 'pooler.dense.weight']
   4 You should probably TRAIN this model on a down-stream task to be able to use it for predictions and inference.
   5 epoch 0 val best f1/thr (np.float64(0.8938740293356342), np.float64(0.1))
   6 epoch 1 val best f1/thr (np.float64(0.9270315091210614), np.float64(0.5000000000000001))
   7 epoch 2 val best f1/thr (np.float64(0.9305785123966942), np.float64(0.15000000000000002))
   8 epoch 3 val best f1/thr (np.float64(0.9325463743676222), np.float64(0.1))
   9 done
<<<END FILE work/ce3.log>>>
<<<FILE work/ce4.log (9 lines)>>>
   1 /work/aasteine/AgenticDI/.venv-agent-nopydi/lib/python3.12/site-packages/transformers/convert_slow_tokenizer.py:566: UserWarning: The sentencepiece tokenizer that you are converting to a fast tokenizer uses the byte fallback option which is not implemented in the fast tokenizers. In practice this means that the fast version of the tokenizer can produce unknown tokens whereas the sentencepiece version would have converted these unknown tokens into a sequence of byte tokens matching the original piece of text.
   2   warnings.warn(
   3 Some weights of DebertaV2ForSequenceClassification were not initialized from the model checkpoint at microsoft/deberta-v3-base and are newly initialized: ['classifier.bias', 'classifier.weight', 'pooler.dense.bias', 'pooler.dense.weight']
   4 You should probably TRAIN this model on a down-stream task to be able to use it for predictions and inference.
   5 epoch 0 val best f1/thr (np.float64(0.8818255908720456), np.float64(0.5000000000000001))
   6 epoch 1 val best f1/thr (np.float64(0.9042904290429042), np.float64(0.5000000000000001))
   7 epoch 2 val best f1/thr (np.float64(0.9124270225187656), np.float64(0.1))
   8 epoch 3 val best f1/thr (np.float64(0.9130801687763713), np.float64(0.1))
   9 done
<<<END FILE work/ce4.log>>>
<<<FILE work/embed_cost.jsonl (4 lines)>>>
   1 {"ts": 1795196240.3282964, "out": "d4.npy", "n": 626, "tokens": 49375, "cost_usd": 0.000988}
   2 {"ts": 1795196240.5478044, "out": "d3.npy", "n": 762, "tokens": 62564, "cost_usd": 0.001251}
   3 {"ts": 1795196240.7276473, "out": "d2.npy", "n": 812, "tokens": 71585, "cost_usd": 0.001432}
   4 {"ts": 1795196241.0921478, "out": "d1.npy", "n": 812, "tokens": 74770, "cost_usd": 0.001495}
<<<END FILE work/embed_cost.jsonl>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 1,577,547 bytes; CSV, 89,048 data rows; header: id1,id2
submission/correspondences.csv: 105,794 bytes; CSV, 3,977 data rows; header: id1,id2,score
submission/fused.csv: 618,589 bytes; CSV, 969 data rows; header: _id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/fusion/provenance.csv: 470,784 bytes; CSV, 13,359 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 2,524,471 bytes; CSV, 89,048 data rows; header: id1,id2,score,decision
submission/membership.csv: 77,897 bytes; CSV, 3,012 data rows; header: record_id,source,cluster_id
submission/normalization/dataset_1.csv: 527,394 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_2.csv: 451,191 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_3.csv: 386,567 bytes; CSV, 762 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_4.csv: 294,487 bytes; CSV, 626 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/responses/12c3ac9e687e.json: 2,252 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/2d45b300127c.json: 2,304 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/a70436afefd4.json: 2,281 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/c2441454fd82.json: 2,277 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/ea85c891ea54.json: 2,237 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/ec0c8a0d4c0f.json: 2,285 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/runs/p12-12c3ac9e687e/active_labels_latest.csv: 141,539 bytes; CSV, 1,478 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p12-12c3ac9e687e/faiss_candidates.csv: 782,548 bytes; CSV, 16,200 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p12-12c3ac9e687e/labels_final.csv: 95,581 bytes; CSV, 1,000 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p12-12c3ac9e687e/left_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p12-12c3ac9e687e/prefiltered_left.csv: 283,993 bytes; CSV, 810 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p12-12c3ac9e687e/prefiltered_left.npy: 829,568 bytes; binary (.npy), not opened
work/adl/runs/p12-12c3ac9e687e/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p12-12c3ac9e687e/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p12-12c3ac9e687e/seed_labels.csv: 6,154 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p12-12c3ac9e687e/seed_labels_internal.csv: 4,396 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/p31-2d45b300127c/active_labels_latest.csv: 151,395 bytes; CSV, 1,578 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p31-2d45b300127c/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (shown once)
work/adl/runs/p31-2d45b300127c/faiss_candidates.csv: 725,276 bytes; CSV, 15,000 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p31-2d45b300127c/labels_final.csv: 151,395 bytes; the same bytes as work/adl/runs/p31-2d45b300127c/active_labels_latest.csv (shown once)
work/adl/runs/p31-2d45b300127c/left_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/p31-2d45b300127c/left_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p31-2d45b300127c/prefiltered_left.csv: 226,027 bytes; CSV, 750 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p31-2d45b300127c/prefiltered_left.npy: 768,128 bytes; binary (.npy), not opened
work/adl/runs/p31-2d45b300127c/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p31-2d45b300127c/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p31-2d45b300127c/seed_labels.csv: 6,184 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p31-2d45b300127c/seed_labels_internal.csv: 4,394 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/p32-ea85c891ea54/active_labels_latest.csv: 128,394 bytes; CSV, 1,343 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p32-ea85c891ea54/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (shown once)
work/adl/runs/p32-ea85c891ea54/faiss_candidates.csv: 728,858 bytes; CSV, 15,060 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p32-ea85c891ea54/labels_final.csv: 95,325 bytes; CSV, 1,000 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p32-ea85c891ea54/left_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/p32-ea85c891ea54/left_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p32-ea85c891ea54/prefiltered_left.csv: 226,326 bytes; CSV, 753 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p32-ea85c891ea54/prefiltered_left.npy: 771,200 bytes; binary (.npy), not opened
work/adl/runs/p32-ea85c891ea54/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p32-ea85c891ea54/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p32-ea85c891ea54/seed_labels.csv: 6,181 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p32-ea85c891ea54/seed_labels_internal.csv: 4,391 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/p41-ec0c8a0d4c0f/active_labels_latest.csv: 132,813 bytes; CSV, 1,389 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p41-ec0c8a0d4c0f/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (shown once)
work/adl/runs/p41-ec0c8a0d4c0f/faiss_candidates.csv: 597,201 bytes; CSV, 12,360 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p41-ec0c8a0d4c0f/labels_final.csv: 132,813 bytes; the same bytes as work/adl/runs/p41-ec0c8a0d4c0f/active_labels_latest.csv (shown once)
work/adl/runs/p41-ec0c8a0d4c0f/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/p41-ec0c8a0d4c0f/left_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p41-ec0c8a0d4c0f/prefiltered_left.csv: 176,438 bytes; CSV, 618 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p41-ec0c8a0d4c0f/prefiltered_left.npy: 632,960 bytes; binary (.npy), not opened
work/adl/runs/p41-ec0c8a0d4c0f/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p41-ec0c8a0d4c0f/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p41-ec0c8a0d4c0f/seed_labels.csv: 6,163 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p41-ec0c8a0d4c0f/seed_labels_internal.csv: 4,380 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/p42-a70436afefd4/active_labels_latest.csv: 151,669 bytes; CSV, 1,580 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p42-a70436afefd4/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (shown once)
work/adl/runs/p42-a70436afefd4/faiss_candidates.csv: 598,831 bytes; CSV, 12,380 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p42-a70436afefd4/labels_final.csv: 151,669 bytes; the same bytes as work/adl/runs/p42-a70436afefd4/active_labels_latest.csv (shown once)
work/adl/runs/p42-a70436afefd4/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/p42-a70436afefd4/left_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p42-a70436afefd4/prefiltered_left.csv: 176,263 bytes; CSV, 619 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p42-a70436afefd4/prefiltered_left.npy: 633,984 bytes; binary (.npy), not opened
work/adl/runs/p42-a70436afefd4/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/p42-a70436afefd4/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p42-a70436afefd4/seed_labels.csv: 6,161 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p42-a70436afefd4/seed_labels_internal.csv: 4,392 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/p43-c2441454fd82/active_labels_latest.csv: 149,496 bytes; CSV, 1,558 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/p43-c2441454fd82/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/entity_definition.txt (shown once)
work/adl/runs/p43-c2441454fd82/faiss_candidates.csv: 601,416 bytes; CSV, 12,440 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/p43-c2441454fd82/labels_final.csv: 149,496 bytes; the same bytes as work/adl/runs/p43-c2441454fd82/active_labels_latest.csv (shown once)
work/adl/runs/p43-c2441454fd82/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/p43-c2441454fd82/left_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p43-c2441454fd82/prefiltered_left.csv: 177,449 bytes; CSV, 622 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/adl/runs/p43-c2441454fd82/prefiltered_left.npy: 637,056 bytes; binary (.npy), not opened
work/adl/runs/p43-c2441454fd82/right_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/p43-c2441454fd82/right_schema_map.json: 458 bytes; the same bytes as work/adl/runs/p12-12c3ac9e687e/left_schema_map.json (shown once)
work/adl/runs/p43-c2441454fd82/seed_labels.csv: 6,184 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/p43-c2441454fd82/seed_labels_internal.csv: 4,391 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/emb/d1.npy: 831,616 bytes; binary (.npy), not opened
work/emb/d2.npy: 831,616 bytes; binary (.npy), not opened
work/emb/d3.npy: 780,416 bytes; binary (.npy), not opened
work/emb/d4.npy: 641,152 bytes; binary (.npy), not opened
work/lab/d1.csv: 284,775 bytes; CSV, 812 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/lab/d2.csv: 264,737 bytes; CSV, 812 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/lab/d3.csv: 228,607 bytes; CSV, 762 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/lab/d4.csv: 178,183 bytes; CSV, 626 data rows; header: id,brand,title,description,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,memory_type,color,form_factor
work/lab/log_p12.txt: 3,188 bytes; text, 68 lines
work/lab/log_p31.txt: 3,240 bytes; text, 68 lines
work/lab/log_p32.txt: 3,173 bytes; text, 68 lines
work/lab/log_p41.txt: 3,221 bytes; text, 68 lines
work/lab/log_p42.txt: 3,217 bytes; text, 68 lines
work/lab/log_p43.txt: 3,213 bytes; text, 68 lines
work/labels_all.csv: 913,653 bytes; CSV, 8,105 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2,run
work/labels_train.csv: 547,791 bytes; CSV, 4,863 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2,run
work/labels_val.csv: 365,949 bytes; CSV, 3,242 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2,run
work/metrics_log.jsonl: 15,671 bytes; text, 9 lines
work/norm/dataset_1.pkl: 574,857 bytes; binary (.pkl), not opened
work/norm/dataset_2.pkl: 498,714 bytes; binary (.pkl), not opened
work/norm/dataset_3.pkl: 431,772 bytes; binary (.pkl), not opened
work/norm/dataset_4.pkl: 331,703 bytes; binary (.pkl), not opened
work/src/dataset_1.pkl: 587,546 bytes; binary (.pkl), not opened
work/src/dataset_2.pkl: 511,127 bytes; binary (.pkl), not opened
work/src/dataset_3.pkl: 443,363 bytes; binary (.pkl), not opened
work/src/dataset_4.pkl: 340,733 bytes; binary (.pkl), not opened
work/state/candidates.pkl: 3,832,546 bytes; binary (.pkl), not opened
work/state/ce2_scores.pkl: 2,289,398 bytes; binary (.pkl), not opened
work/state/ce2_val.pkl: 292,418 bytes; binary (.pkl), not opened
work/state/ce3_ce4_scores.pkl: 2,291,358 bytes; binary (.pkl), not opened
work/state/ce3_scores.pkl: 2,291,324 bytes; binary (.pkl), not opened
work/state/ce3_val.pkl: 292,418 bytes; binary (.pkl), not opened
work/state/ce4_scores.pkl: 2,291,324 bytes; binary (.pkl), not opened
work/state/ce4_val.pkl: 292,418 bytes; binary (.pkl), not opened
work/state/ce_scores.pkl: 2,289,398 bytes; binary (.pkl), not opened
work/state/ce_val.pkl: 108,712 bytes; binary (.pkl), not opened
work/state/features.pkl: 22,085,267 bytes; binary (.pkl), not opened
work/state/matcher.pkl: 549,849 bytes; binary (.pkl), not opened
work/state/pair_scores.csv: 2,346,366 bytes; CSV, 89,048 data rows; header: id1,id2,score
work/state/pair_scores.pkl: 4,251,163 bytes; binary (.pkl), not opened
work/state/val_pred.pkl: 186,133 bytes; binary (.pkl), not opened
work/taxonomy_coverage.csv: 2,776 bytes; CSV, 96 data rows; header: source,attribute,raw_non_null,norm_non_null