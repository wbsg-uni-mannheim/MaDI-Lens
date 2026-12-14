The files of workspace/work/ and workspace/submission/ as the run left them (129 files; pylibs/, bin/ and __pycache__/ left out). 41 files follow in full, each line with its number; then one line of facts per other file (88).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from cached artifacts (embeddings, industry map, trained matcher). No network, no training.
   3 set -e
   4 export PYTHONHASHSEED=0
   5 cd "$(dirname "$0")/.."
   6 P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   7 mkdir -p submission
   8 $P work/src/sm_mapping.py
   9 $P work/src/normalize.py
  10 $P work/src/blocking.py
  11 $P work/src/features.py
  12 $P work/src/match_cluster.py
  13 $P work/src/fuse.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/blocking.py (44 lines)>>>
   1 """Candidate generation for the 3 source pairs: union of embedding kNN, char-ngram TF-IDF kNN on names, exact name key."""
   2 import pandas as pd, numpy as np, re, os, unicodedata
   3 from sklearn.feature_extraction.text import TfidfVectorizer
   4 K_EMB, K_TF = 10, 10
   5 SRC = ['dbpedia', 'forbes', 'fullcontact']
   6 PAIRS = [('forbes', 'dbpedia'), ('forbes', 'fullcontact'), ('fullcontact', 'dbpedia')]
   7 def key(s):
   8     s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
   9     s = re.sub(r'\b(the|group|holdings?|international|of|and)\b', ' ', s.replace('&', ' and '))
  10     return re.sub(r'[^a-z0-9]', '', s)
  11 def topk(S, k):
  12     k = min(k, S.shape[1]); idx = np.argpartition(-S, k-1, axis=1)[:, :k]; return idx
  13 def main():
  14     N = {s: pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False) for s in SRC}
  15     E = {}
  16     for s in SRC:
  17         e = np.load(f'work/emb/{s}.npy').astype(np.float32); E[s] = e / np.linalg.norm(e, axis=1, keepdims=True)
  18     rows = []
  19     for a, b in PAIRS:
  20         A, B = N[a], N[b]; got = set()
  21         # embedding kNN both directions
  22         S = E[a] @ E[b].T
  23         for i, js in enumerate(topk(S, K_EMB)): got.update((i, j) for j in js)
  24         for j, is_ in enumerate(topk(S.T, K_EMB // 2)): got.update((i, j) for i in is_)
  25         # tfidf char ngrams on names
  26         tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4), min_df=1).fit(list(A.name) + list(B.name))
  27         X, Y = tf.transform(A.name), tf.transform(B.name)
  28         T = (X @ Y.T).toarray()
  29         for i, js in enumerate(topk(T, K_TF)): got.update((i, j) for j in js)
  30         for j, is_ in enumerate(topk(T.T, K_TF // 2)): got.update((i, j) for i in is_)
  31         # exact key
  32         kb = {}
  33         for j, n in enumerate(B.name): kb.setdefault(key(n), []).append(j)
  34         for i, n in enumerate(A.name):
  35             k = key(n)
  36             if k: got.update((i, j) for j in kb.get(k, []))
  37         print(a, b, len(got))
  38         for i, j in got: rows.append((A.record_id[i], B.record_id[j]))
  39     df = pd.DataFrame(rows, columns=['id1', 'id2']).drop_duplicates().sort_values(['id1', 'id2']).reset_index(drop=True)
  40     df.to_csv('work/candidates.csv', index=False)
  41     os.makedirs('submission/blocking', exist_ok=True)
  42     df.to_csv('submission/blocking/candidates.csv.tmp', index=False); os.replace('submission/blocking/candidates.csv.tmp', 'submission/blocking/candidates.csv')
  43     print('total', len(df))
  44 if __name__ == '__main__': main()
<<<END FILE work/src/blocking.py>>>
<<<FILE work/src/features.py (87 lines)>>>
   1 """Pairwise similarity features for all candidate pairs -> work/features.csv"""
   2 import pandas as pd, numpy as np, re, json, unicodedata
   3 from rapidfuzz import fuzz
   4 from rapidfuzz.distance import JaroWinkler
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 SRC = ['dbpedia', 'forbes', 'fullcontact']
   7 def src_of(i):
   8     return 'forbes' if 'forbes.com' in i else 'dbpedia' if 'dbpedia.org' in i else 'fullcontact'
   9 def clean(s):
  10     s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('&', ' and ')
  11     return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', s)).strip()
  12 STOP = {'the','of','and','group','holdings','holding','international','company','corporation','inc','ltd','plc','co','sa','ag'}
  13 def toks(s): return [t for t in clean(s).split() if t not in STOP]
  14 def ppl(v):
  15     if not v: return set()
  16     return {clean(x) for x in json.loads(v)}
  17 def main():
  18     N = {s: pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).set_index('record_id') for s in SRC}
  19     allrec = pd.concat([N[s].assign(src=s) for s in SRC])
  20     E = {}
  21     for s in SRC:
  22         e = np.load(f'work/emb/{s}.npy').astype(np.float32); e /= np.linalg.norm(e, axis=1, keepdims=True)
  23         E.update(dict(zip(N[s].index, e)))
  24     cand = pd.read_csv('work/candidates.csv', dtype=str)
  25     import sys, os; sys.path.insert(0, os.path.dirname(__file__)); from normalize import CMAP, REGIONS
  26     raw = {}
  27     for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
  28         r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
  29     def paren(i):
  30         m = re.findall(r'\(([^)]*)\)', raw.get(i, ''))
  31         if not m: return 0
  32         q = m[-1].strip()
  33         return 2 if (q.lower() in CMAP or q in REGIONS or any(w.lower() in CMAP for w in q.split())) else 1
  34     geo = set(CMAP) | {x.lower() for x in REGIONS}
  35     def geo_tok(n): return {t for t in clean(n).split() if t in geo}
  36     names = allrec.name.to_dict()
  37     # idf over name tokens
  38     from collections import Counter
  39     df_ = Counter(t for n in allrec.name for t in set(toks(n))); Nn = len(allrec)
  40     idf = {t: np.log(Nn / (1 + c)) for t, c in df_.items()}
  41     tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4)).fit(allrec.name)
  42     X1 = tf.transform(cand.id1.map(names)); X2 = tf.transform(cand.id2.map(names))
  43     tfcos = np.asarray(X1.multiply(X2).sum(1)).ravel()
  44     F = []
  45     for r in cand.itertuples():
  46         a, b = allrec.loc[r.id1], allrec.loc[r.id2]
  47         na, nb = a['name'], b['name']; ca, cb = clean(na), clean(nb)
  48         ta, tb = set(toks(na)), set(toks(nb))
  49         inter = ta & tb; uni = ta | tb
  50         wj = sum(idf.get(t, 10) for t in inter) / max(1e-9, sum(idf.get(t, 10) for t in uni))
  51         f = {
  52          'emb': float(E[r.id1] @ E[r.id2]), 'tfcos': 0,
  53          'jw': JaroWinkler.similarity(ca, cb), 'tsr': fuzz.token_set_ratio(ca, cb) / 100, 'tsort': fuzz.token_sort_ratio(ca, cb) / 100,
  54          'ratio': fuzz.ratio(ca, cb) / 100, 'partial': fuzz.partial_ratio(ca, cb) / 100,
  55          'exact': float(''.join(sorted(ta)) == ''.join(sorted(tb)) and len(ta) > 0), 'wjac': wj,
  56          'first_tok': float(bool(toks(na)) and bool(toks(nb)) and toks(na)[0] == toks(nb)[0]),
  57          'len_diff': abs(len(ta) - len(tb)), 'acr': float(''.join(t[0] for t in clean(na).split()) == cb.replace(' ', '') or ''.join(t[0] for t in clean(nb).split()) == ca.replace(' ', '')),
  58         }
  59         for att in ['country', 'city']:
  60             x, y = a[att], b[att]
  61             f[att] = -1 if not x or not y else float(clean(x) == clean(y))
  62         x, y = a['founded'], b['founded']
  63         f['year_diff'] = -1 if not x or not y else min(50, abs(int(x[:4]) - int(y[:4])))
  64         x, y = a['industry'], b['industry']
  65         f['industry'] = -1 if not x or not y else float(x == y)
  66         for att in ['assets', 'revenue']:
  67             x, y = a[att], b[att]
  68             f[att] = -1 if not x or not y else min(5, abs(np.log10((float(x) + 1) / (float(y) + 1))))
  69         pa, pb = ppl(a['keypeople']), ppl(b['keypeople'])
  70         f['people'] = -1 if not pa or not pb else len(pa & pb) / len(pa | pb)
  71         f['pair'] = {('forbes','dbpedia'):0, ('forbes','fullcontact'):1, ('fullcontact','dbpedia'):2}[(a['src'], b['src'])]
  72         pa_, pb_ = paren(r.id1), paren(r.id2)
  73         f['paren_geo'] = float(pa_ == 2 or pb_ == 2); f['paren_any'] = float(pa_ > 0 or pb_ > 0)
  74         ga, gb = geo_tok(raw.get(r.id1, '')), geo_tok(raw.get(r.id2, ''))
  75         f['geo_extra'] = float(ga != gb)
  76         F.append(f)
  77     F = pd.DataFrame(F); F['tfcos'] = tfcos
  78     out = pd.concat([cand, F], axis=1)
  79     # rank features: rank of tfcos/emb among candidates of id1 and id2
  80     for c in ['tfcos', 'emb', 'wjac']:
  81         out[c + '_r1'] = out.groupby('id1')[c].rank(ascending=False, method='min')
  82         out[c + '_r2'] = out.groupby('id2')[c].rank(ascending=False, method='min')
  83         out[c + '_gap1'] = out.groupby('id1')[c].transform('max') - out[c]
  84         out[c + '_gap2'] = out.groupby('id2')[c].transform('max') - out[c]
  85     out.to_pickle('work/features.pkl')
  86     print(out.shape)
  87 if __name__ == '__main__': main()
<<<END FILE work/src/features.py>>>
<<<FILE work/src/fuse.py (34 lines)>>>
   1 """Fuse clusters with per-attribute source priority (first non-empty wins), write fused.csv + provenance."""
   2 import pandas as pd, os, json
   3 TGT = ['name', 'founded', 'country', 'city', 'industry', 'assets', 'revenue', 'keypeople']
   4 PRIO = {
   5  'name': ['forbes', 'dbpedia', 'fullcontact'],
   6  'founded': ['dbpedia', 'fullcontact'],
   7  'country': ['forbes', 'dbpedia', 'fullcontact'],
   8  'city': ['dbpedia', 'fullcontact'],
   9  'industry': ['forbes', 'dbpedia'],
  10  'assets': ['forbes', 'dbpedia'],
  11  'revenue': ['forbes', 'dbpedia'],
  12  'keypeople': ['dbpedia', 'fullcontact'],
  13 }
  14 def put(df, path):
  15     os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)
  16 def main():
  17     N = pd.concat([pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).assign(source=s) for s in ['forbes', 'dbpedia', 'fullcontact']])
  18     mem = pd.read_csv('submission/membership.csv', dtype=str)
  19     N = N.merge(mem[['record_id', 'cluster_id']], on='record_id')
  20     rows, prov = [], []
  21     for cid, g in N.groupby('cluster_id', sort=True):
  22         by = {r.source: r for r in g.itertuples()}
  23         out = {'_id': cid}
  24         for a in TGT:
  25             out[a] = ''
  26             for s in PRIO[a]:
  27                 if s in by and getattr(by[s], a):
  28                     out[a] = getattr(by[s], a); prov.append((cid, a, by[s].record_id)); break
  29         rows.append(out)
  30     fused = pd.DataFrame(rows, columns=['_id'] + TGT)
  31     put(fused, 'submission/fused.csv')
  32     put(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'submission/fusion/provenance.csv')
  33     print(len(fused), (fused[TGT] != '').mean().round(3).to_dict())
  34 if __name__ == '__main__': main()
<<<END FILE work/src/fuse.py>>>
<<<FILE work/src/industry_map_build.py (23 lines)>>>
   1 # One-time (network) build of source-industry -> GICS industry map via embeddings NN. Output cached in work/industry_map_auto.csv
   2 import pandas as pd, numpy as np
   3 from openai import OpenAI
   4 cl=OpenAI()
   5 def emb(txt):
   6     out=[]
   7     for i in range(0,len(txt),256):
   8         r=cl.embeddings.create(model='text-embedding-3-small',input=txt[i:i+256])
   9         out+= [x.embedding for x in r.data]
  10     a=np.array(out); return a/np.linalg.norm(a,axis=1,keepdims=True)
  11 g=pd.read_csv('task/input/schemamatching/GICS_Industry_Taxonomy.csv')
  12 anch=[]
  13 for _,r in g.iterrows():
  14     anch.append((r['Industry Name'],r['Industry Name']))
  15     anch.append((r['Sub-Industry Name']+' ('+r['Industry Name']+')',r['Industry Name']))
  16 anch=list(dict.fromkeys(anch))
  17 A=emb([a for a,_ in anch])
  18 vals=set(pd.read_csv('task/input/data/dbpedia.csv',dtype=str).sector.dropna())|set(pd.read_csv('task/input/data/forbes.csv',dtype=str).business_segment.dropna())
  19 vals=sorted(vals)
  20 V=emb(['Company industry: '+v for v in vals])
  21 S=V@A.T
  22 best=S.argmax(1)
  23 pd.DataFrame({'value':vals,'industry':[anch[i][1] for i in best],'anchor':[anch[i][0] for i in best],'sim':S.max(1).round(3)}).to_csv('work/industry_map_auto.csv',index=False)
<<<END FILE work/src/industry_map_build.py>>>
<<<FILE work/src/industry_overrides.py (27 lines)>>>
   1 OVR = {
   2  # forbes
   3  'Diversified Insurance':'Insurance','Investment Services':'Capital Markets','Department Stores':'Broadline Retail',
   4  'Printing & Publishing':'Media','Diversified Utilities':'Multi-Utilities','Household Appliances':'Household Durables',
   5  'Internet & Catalog Retail':'Broadline Retail','Rental & Leasing':'Trading Companies & Distributors','Trucking':'Ground Transportation',
   6  'Furniture & Fixtures':'Household Durables',
   7  # dbpedia
   8  'Automotive industry':'Automobiles','Retail':'Broadline Retail','Video game industry':'Entertainment','Video game':'Entertainment',
   9  'Mobile game':'Entertainment','PC game':'Entertainment','Interactive entertainment':'Entertainment','Animation':'Entertainment',
  10  'Health care':'Health Care Providers & Services','Shipbuilding':'Machinery','Pornography':'Entertainment',
  11  'Internet':'Interactive Media & Services','Firearm':'Leisure Products','Freight transport':'Ground Transportation',
  12  'Public transport':'Ground Transportation','Finance':'Financial Services','Energy':'Oil Gas & Consumable Fuels',
  13  'Energy industry':'Oil Gas & Consumable Fuels','Technology':'IT Services','Watch':'Textiles Apparel & Luxury Goods',
  14  'Watchmaker':'Textiles Apparel & Luxury Goods','Final good':'Household Durables','Fast food':'Hotels Restaurants & Leisure',
  15  'Fast food restaurant':'Hotels Restaurants & Leisure','Mixed martial arts':'Entertainment','Bicycle':'Leisure Products',
  16  'Pottery':'Household Durables','Computer industry':'Technology Hardware Storage & Peripherals','Mail':'Air Freight & Logistics',
  17  'E-commerce':'Broadline Retail','Dairy':'Food Products','Hotel':'Hotels Restaurants & Leisure',
  18  'Mobile phone':'Technology Hardware Storage & Peripherals','Collectable':'Leisure Products',
  19  'Computer':'Technology Hardware Storage & Peripherals','Management consulting':'Professional Services',
  20  'Furniture':'Household Durables','Computer network':'Communications Equipment','Computer security':'Software',
  21  'Musical instrument':'Leisure Products','Internet security':'Software','Digital media':'Media',
  22  'Travel':'Hotels Restaurants & Leisure','Institutional investor':'Capital Markets','Private equity':'Capital Markets',
  23  'Production company':'Entertainment','Customer relationship management':'Software',
  24  '3D printing':'Technology Hardware Storage & Peripherals','Software as a service':'Software','Multimedia':'Media',
  25  'Mass Media Inc.':'Media','HVAC':'Building Products','Network management':'Software','Cinema of China':'Entertainment',
  26  'Consumer electronics':'Household Durables','Arms industry':'Aerospace & Defense','Military':'Aerospace & Defense',
  27 }
<<<END FILE work/src/industry_overrides.py>>>
<<<FILE work/src/match_cluster.py (54 lines)>>>
   1 """Score candidates with saved matcher, write scored_pairs; greedy source-consistent clustering -> correspondences, membership."""
   2 import pandas as pd, numpy as np, pickle, os, json
   3 THR = json.load(open('work/threshold.json'))['threshold'] if os.path.exists('work/threshold.json') else 0.5
   4 def src_of(i): return 'forbes' if 'forbes.com' in i else 'dbpedia' if 'dbpedia.org' in i else 'fullcontact'
   5 def put(df, path):
   6     os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)
   7 def main():
   8     F = pd.read_pickle('work/features.pkl'); M = pickle.load(open('work/matcher.pkl', 'rb'))
   9     # cached cross-encoder scores (work/src/train_stack.py) enter the stacked GBM as feature 'ce'
  10     ce = pd.read_csv('work/ce_scores.csv', dtype={'id1': str, 'id2': str})
  11     F = F.merge(ce, on=['id1', 'id2'], how='left'); assert F.ce.notna().all()
  12     F['score'] = M['model'].predict_proba(F[M['feats']])[:, 1]
  13     F['decision'] = (F.score >= THR).astype(int)
  14     sp = F[['id1', 'id2', 'score', 'decision']].copy(); sp['score'] = sp.score.round(6)
  15     put(sp, 'submission/matching/scored_pairs.csv'); sp.to_csv('work/pair_scores.csv', index=False)
  16     # greedy: highest score first, merge only if clusters share no source
  17     ids = pd.concat([pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False)[['record_id']].assign(source=s) for s in ['forbes', 'dbpedia', 'fullcontact']])
  18     parent = {i: i for i in ids.record_id}; srcs = {i: {s} for i, s in zip(ids.record_id, ids.source)}
  19     def find(x):
  20         while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
  21         return x
  22     # pre-merge exact within-source duplicates: same normalized name, no conflict on country/city/founded
  23     ndup = 0
  24     for s_ in ['fullcontact', 'dbpedia', 'forbes']:
  25         n = pd.read_csv(f'work/norm/{s_}.csv', dtype=str, keep_default_na=False)
  26         n['k'] = n.name.str.lower().str.replace(r'\W', '', regex=True)
  27         for k, g in n[n.k != ''].groupby('k'):
  28             if len(g) < 2: continue
  29             ok = all(len(set(v for v in g[c] if v)) <= 1 for c in ['country', 'city', 'founded'])
  30             if s_ != 'fullcontact':   # dbpedia/forbes: require identical non-empty profile
  31                 ok = ok and all(g[c].nunique() == 1 for c in ['country', 'city', 'founded']) and (g.founded != '').all()
  32             if ok:
  33                 r0 = find(g.record_id.iloc[0])
  34                 for x in g.record_id.iloc[1:]: parent[find(x)] = r0; ndup += 1
  35     print('within-source duplicates merged', ndup)
  36     acc = []
  37     for r in sp[sp.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples():
  38         a, b = find(r.id1), find(r.id2)
  39         if a == b or srcs[a] & srcs[b]: continue
  40         parent[b] = a; srcs[a] |= srcs[b]; acc.append((r.id1, r.id2, r.score))
  41     # emit every accepted cross-source edge lying inside a final cluster (incl. triangle edges)
  42     pos = sp[sp.decision == 1]
  43     inside = [find(a) == find(b) for a, b in zip(pos.id1, pos.id2)]
  44     put(pos[inside][['id1', 'id2', 'score']], 'submission/correspondences.csv')
  45     ids['root'] = ids.record_id.map(find)
  46     # cluster id: deterministic, from smallest member id in priority forbes>dbpedia>fullcontact
  47     pr = {'forbes': 0, 'dbpedia': 1, 'fullcontact': 2}
  48     ids['pr'] = ids.source.map(pr)
  49     rep = ids.sort_values(['pr', 'record_id']).groupby('root').record_id.first()
  50     ids['cluster_id'] = ids.root.map(rep)
  51     put(ids[['record_id', 'source', 'cluster_id']], 'submission/membership.csv')
  52     sz = ids.groupby('cluster_id').size()
  53     print('thr', THR, 'decisions', sp.decision.sum(), 'accepted', len(acc), 'clusters', len(sz), sz.value_counts().to_dict())
  54 if __name__ == '__main__': main()
<<<END FILE work/src/match_cluster.py>>>
<<<FILE work/src/normalize.py (181 lines)>>>
   1 """Normalize the three sources to target schema -> work/norm/<src>.csv and submission/normalization/<src>.csv"""
   2 import pandas as pd, numpy as np, re, json, ast, os, sys, urllib.parse
   3 from collections import Counter
   4 sys.path.insert(0, os.path.dirname(__file__))
   5 from industry_overrides import OVR
   6 D = 'task/input/data/'
   7 TGT = ['name','founded','country','city','industry','assets','revenue','keypeople']
   8 
   9 # ---------- country ----------
  10 cl = pd.read_csv('task/input/schemamatching/CLDR_Country_Taxonomy.csv', dtype=str, keep_default_na=False)
  11 CMAP = {}
  12 for _, r in cl.iterrows():
  13     for c in ['Country Name','Country Short Name','Country Variant Name']:
  14         if r[c]: CMAP[r[c].lower()] = r['Country Name']
  15 CMAP.update({k.lower(): v for k, v in {
  16  'England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom',
  17  'Great Britain':'United Kingdom','United Kingdom of Great Britain and Northern Ireland':'United Kingdom',
  18  'United States of America':'United States','USA':'United States','U.S.':'United States',
  19  'Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Korea, South':'South Korea','Korea':'South Korea',
  20  'Korea, North':'North Korea',"Korea (Democratic People's Republic of)":'North Korea',
  21  'Taiwan, Province of China[a]':'Taiwan','Taiwan, Province of China':'Taiwan','Republic of China':'Taiwan',
  22  "People's Republic of China":'China','Russian Federation':'Russia','Soviet Union':'Russia',
  23  'Venezuela (Bolivarian Republic of)':'Venezuela','Iran (Islamic Republic of)':'Iran',
  24  'Republic of Ireland':'Ireland','Republic of Macedonia':'North Macedonia','Macedonia':'North Macedonia',
  25  'Holland':'Netherlands','The Netherlands':'Netherlands','Bosnia and Herzegovina':'Bosnia & Herzegovina',
  26  'Trinidad and Tobago':'Trinidad & Tobago','Antigua and Barbuda':'Antigua & Barbuda','Saint Kitts and Nevis':'St. Kitts & Nevis',
  27  'Saint Lucia':'St. Lucia','Saint Vincent and the Grenadines':'St. Vincent & Grenadines','Turks and Caicos Islands':'Turks & Caicos Islands',
  28  'Sao Tome and Principe':'São Tomé & Príncipe','Ivory Coast':"Côte d’Ivoire","Côte d'Ivoire":"Côte d’Ivoire",
  29  'Democratic Republic of the Congo':'Congo - Kinshasa','Republic of the Congo':'Congo - Brazzaville',
  30  'Burma':'Myanmar (Burma)','Macau':'Macao SAR China','Vatican City':'Vatican City','State of Palestine':'Palestinian Territories',
  31  'Czech Republic':'Czechia','Slovak Republic':'Slovakia','Viet Nam':'Vietnam','Lao':'Laos','Brunei Darussalam':'Brunei',
  32  'Syrian Arab Republic':'Syria','Federated States of Micronesia':'Micronesia','The Bahamas':'Bahamas','The Gambia':'Gambia',
  33  'Isle of Man':'Isle of Man','Curacao':'Curaçao','Reunion':'Réunion','Kingdom of Denmark':'Denmark',
  34  'Hong Kong':'Hong Kong SAR China','West Germany':'Germany','East Germany':'Germany','Yugoslavia':'Serbia',
  35  'Serbia and Montenegro':'Serbia','Georgia (country)':'Georgia','British Raj':'India','Kingdom of Portugal':'Portugal','Portuguese Empire':'Portugal','Kingdom of England':'United Kingdom','British Empire':'United Kingdom','Peerage of the United Kingdom':'United Kingdom','Empire of Japan':'Japan','German Empire':'Germany','Württemberg':'Germany','Upper Canada':'Canada','Dutch Republic':'Netherlands','Grand Duchy of Finland':'Finland','Banking in the United States':'United States','Socialist Federal Republic of Yugoslavia':'Serbia','Republika Srpska':'Bosnia & Herzegovina','Svalbard':'Svalbard & Jan Mayen','Republic of China (1912–49)':'China','Czechoslovakia':'Czechia','UAE':'United Arab Emirates','U.S.A.':'United States',
  36 }.items()})
  37 CLDR_NAMES = set(cl['Country Name'])
  38 def norm_country(v):
  39     if not isinstance(v, str) or not v.strip(): return ''
  40     v = v.strip()
  41     k = re.sub(r'\[.*?\]', '', v).strip().lower()
  42     if k in CMAP: return CMAP[k]
  43     k2 = k.replace('&', 'and')
  44     for kk, vv in CMAP.items():
  45         if kk.replace('&','and') == k2: return vv
  46     return ''
  47 
  48 # ---------- industry ----------
  49 auto = pd.read_csv('work/industry_map_auto.csv')
  50 IMAP = dict(zip(auto.value, auto.industry)); IMAP.update(OVR)
  51 def norm_industry(v):
  52     if not isinstance(v, str) or not v.strip(): return ''
  53     return IMAP.get(v.strip(), '')
  54 
  55 # ---------- name ----------
  56 LEGAL = r"(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|l\.l\.c|plc|p\.l\.c|se|gmbh|ag|sa|s\.a|sarl|sas|s\.a\.s|s\.p\.a|spa|nv|n\.v|bv|b\.v|oyj|oy|ab|asa|as|a/s|kgaa|kg|pte|pty|lp|l\.p|llp|d\.d|d\.o\.o|s\.r\.l|srl|sab de cv|s\.a\.b\. de c\.v|bhd|berhad|tbk|pcl|k\.k|kk|co\., ltd|holdings? (?=$)xx)"
  57 LEG_RE = re.compile(r"[\s,]+(" + LEGAL + r")\.?$", re.I)
  58 def norm_name(v):
  59     if not isinstance(v, str): return ''
  60     s = re.sub(r'\s*\([^)]*\)', '', v).strip()       # parenthetical disambiguators / suffixes
  61     s = re.sub(r'\s+', ' ', s)
  62     prev = None
  63     while prev != s:
  64         prev = s
  65         s = LEG_RE.sub('', s).strip().rstrip(',').strip()
  66         s = re.sub(r'\s*&\s*$', '', s)
  67     return s or v.strip()
  68 
  69 # ---------- people ----------
  70 def norm_people(v):
  71     if not isinstance(v, str) or not v.strip(): return ''
  72     v = v.strip()
  73     items = None
  74     if v.startswith('['):
  75         try: items = ast.literal_eval(v)
  76         except Exception: items = None
  77     if items is None: items = [v]
  78     out = []
  79     for x in items:
  80         x = re.sub(r'\s*\([^)]*\)', '', str(x)).strip()
  81         if x and x not in out: out.append(x)
  82     return json.dumps(out[:20], ensure_ascii=False) if out else ''
  83 
  84 def norm_date(v):
  85     if not isinstance(v, str): return ''
  86     m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', v.strip())
  87     if not m: 
  88         m2 = re.match(r'^(\d{4})$', v.strip())
  89         if not m2: return ''
  90         y = m2.group(1); v = y + '-01-01'
  91     else: v = m.group(0)
  92     if not ('1700-01-01' <= v <= '2016-12-31'): return ''
  93     return v
  94 
  95 def norm_money(v, scale=1.0):
  96     try: x = float(v)
  97     except Exception: return ''
  98     if not np.isfinite(x) or x < 0: return ''
  99     x = x * scale
 100     return str(int(round(x)))
 101 
 102 # ---------- city ----------
 103 US_STATES = set("""Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois Indiana Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska Nevada Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont Virginia Washington Wisconsin Wyoming""".split()) | {
 104  'New Hampshire','New Jersey','New Mexico','New York','North Carolina','North Dakota','Rhode Island','South Carolina','South Dakota',
 105  'West Virginia','Washington (state)','Georgia (U.S. state)','New York (state)','District of Columbia','Washington, D.C.'}
 106 REGIONS = US_STATES | {'England','Scotland','Wales','Northern Ireland','Ontario','Quebec','British Columbia','Alberta','Manitoba',
 107  'Nova Scotia','Saskatchewan','New South Wales','Victoria','Queensland','Western Australia','South Australia','Bavaria','Schleswig-Holstein','Baden-Württemberg','North Rhine-Westphalia','Hesse','Lower Saxony','Saxony','Tokyo Metropolis','Île-de-France','Lombardy','Catalonia',
 108  'Guangdong','Zhejiang','Jiangsu','Shandong','Fujian','Sichuan','Hubei','Henan','Hunan','Hebei','Liaoning','Anhui',
 109  'Maharashtra','Karnataka','Tamil Nadu','Kerala','Gujarat','Telangana','Andhra Pradesh','West Bengal','Delhi NCR','U.S.','UK','USA','US'}
 110 def split_concat(s):
 111     # 'LondonEngland' -> ['London','England'] ; keep 'McLean', 'DeKalb', 'MacDonald'
 112     s = s.replace('Washington, D.C.', 'Washington').replace('D.C.', '')
 113     parts = re.split(r'(?<=[a-z\)])(?=[A-Z])|(?<=[a-z])(?=\d)', s)
 114     out = []
 115     for p in parts:
 116         if out and re.search(r'(^|\s)(Mc|Mac|De|La|Le|Di|Du|Van|O)$', out[-1]): out[-1] += p
 117         else: out.append(p)
 118     return out
 119 
 120 def build_city_norm(dbp_hq, fc_city):
 121     freq = Counter()
 122     for v in list(dbp_hq.dropna()) + list(fc_city.dropna()):
 123         v = v.strip()
 124         if len(split_concat(v)) == 1: freq[v.split(',')[0].strip()] += 1
 125     def f(v):
 126         if not isinstance(v, str) or not v.strip(): return ''
 127         segs = []
 128         for p in split_concat(v.strip()):
 129             for q in p.split(','):
 130                 q = re.sub(r'\s*\([^)]*\)', '', q).strip()
 131                 if q: segs.append(q)
 132         if not segs: return ''
 133         cands = [s for s in segs if s not in REGIONS and s.lower() not in CMAP and not re.search(r'\d', s)]
 134         if not cands: cands = [s for s in segs if s.lower() not in CMAP] or segs
 135         best = max(cands, key=lambda s: (freq.get(s, 0) > 0, -cands.index(s)))
 136         if best in ('New York City',): best = 'New York City'
 137         return best
 138     return f
 139 
 140 def fc_city_norm(v):
 141     if not isinstance(v, str) or not v.strip(): return ''
 142     s = v.split(',')[0].strip()
 143     if s.isupper() and len(s) > 3: s = s.title()
 144     return s
 145 
 146 def main():
 147     os.makedirs('work/norm', exist_ok=True); os.makedirs('submission/normalization', exist_ok=True)
 148     d = pd.read_csv(D+'dbpedia.csv', dtype=str); f = pd.read_csv(D+'forbes.csv', dtype=str); c = pd.read_csv(D+'fullcontact.csv', dtype=str)
 149     cityf = build_city_norm(d.headquarters, c.Attribute_4)
 150     # dbpedia
 151     def dname(r):
 152         n = r.org_name
 153         if not isinstance(n, str) or '�' in n:
 154             n = urllib.parse.unquote(r.entity_uri.rsplit('/', 1)[1]).replace('_', ' ')
 155         return norm_name(n)
 156     nd = pd.DataFrame({'record_id': d.entity_uri, 'name': [dname(r) for r in d.itertuples()],
 157         'founded': d.established.map(norm_date), 'country': d.nation.map(norm_country), 'city': d.headquarters.map(cityf),
 158         'industry': d.sector.map(norm_industry), 'assets': d.total_assets_val.map(dbp_money), 'revenue': d.annual_income.map(dbp_money),
 159         'keypeople': d.keypeople_name.map(norm_people)})
 160     nf = pd.DataFrame({'record_id': f.forbes_url, 'name': f.company.map(norm_name), 'founded': '', 'country': f.region.map(norm_country),
 161         'city': '', 'industry': f.business_segment.map(norm_industry), 'assets': f.asset_value.map(norm_money),
 162         'revenue': f.sales_figure.map(norm_money), 'keypeople': ''})
 163     nc = pd.DataFrame({'record_id': c.Attribute_1, 'name': c.Attribute_2.map(norm_name), 'founded': c.Attribute_6.map(norm_date),
 164         'country': c.Attribute_3.map(norm_country), 'city': c.Attribute_4.map(fc_city_norm), 'industry': '', 'assets': '', 'revenue': '',
 165         'keypeople': c.Attribute_5.map(norm_people)})
 166     for nm, df in [('dbpedia', nd), ('forbes', nf), ('fullcontact', nc)]:
 167         df = df[['record_id'] + TGT].fillna('')
 168         df.to_csv(f'work/norm/{nm}.csv', index=False)
 169         df.to_csv(f'submission/normalization/{nm}.csv.tmp', index=False)
 170         os.replace(f'submission/normalization/{nm}.csv.tmp', f'submission/normalization/{nm}.csv')
 171         print(nm, len(df), (df[TGT] != '').mean().round(3).to_dict())
 172 
 173 def dbp_money(v):
 174     # dbpedia raw values are mostly USD; checked against matched forbes rows: values < 1000 are billions (e.g. '3.95'),
 175     # values in [1000, 1e6) are millions
 176     try: x = float(v)
 177     except Exception: return ''
 178     return norm_money(x, 1e9 if 0 < x < 1000 else 1e6 if 1000 <= x < 1e6 else 1.0)
 179 
 180 if __name__ == '__main__':
 181     main()
<<<END FILE work/src/normalize.py>>>
<<<FILE work/src/sm_mapping.py (10 lines)>>>
   1 import pandas as pd, os
   2 M = [('dbpedia','entity_uri','id',1.0),('dbpedia','org_name','name',1.0),('dbpedia','established','founded',1.0),('dbpedia','nation','country',0.95),
   3  ('dbpedia','headquarters','city',0.9),('dbpedia','sector','industry',0.9),('dbpedia','keypeople_name','keypeople',0.9),
   4  ('dbpedia','total_assets_val','assets',1.0),('dbpedia','annual_income','revenue',0.8),
   5  ('forbes','forbes_url','id',1.0),('forbes','company','name',1.0),('forbes','region','country',1.0),('forbes','business_segment','industry',0.9),
   6  ('forbes','asset_value','assets',1.0),('forbes','sales_figure','revenue',1.0),
   7  ('fullcontact','Attribute_1','id',1.0),('fullcontact','Attribute_2','name',1.0),('fullcontact','Attribute_3','country',1.0),
   8  ('fullcontact','Attribute_4','city',1.0),('fullcontact','Attribute_5','keypeople',0.9),('fullcontact','Attribute_6','founded',1.0)]
   9 df = pd.DataFrame([(s, c, 'companies', t, sc) for s, c, t, sc in M], columns=['source_dataset','source_column','target_dataset','target_column','score'])
  10 os.makedirs('submission', exist_ok=True); df.to_csv('submission/sm_mapping.csv.tmp', index=False); os.replace('submission/sm_mapping.csv.tmp', 'submission/sm_mapping.csv')
<<<END FILE work/src/sm_mapping.py>>>
<<<FILE work/src/train_ce.py (69 lines)>>>
   1 """Fine-tune a cross-encoder on train-split labels (TRAINING; not part of rebuild). Saves model to work/ce_model and
   2 scores ALL candidates -> work/ce_scores.csv (cached artifact used by rebuild)."""
   3 import pandas as pd, numpy as np, torch, glob, sys, random
   4 from transformers import AutoTokenizer, AutoModelForSequenceClassification
   5 MODEL = sys.argv[1] if len(sys.argv) > 1 else 'roberta-base'
   6 torch.manual_seed(0); random.seed(0); np.random.seed(0)
   7 def recs():
   8     out = {}
   9     raw = {}
  10     for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
  11         r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
  12     for s in ['dbpedia', 'forbes', 'fullcontact']:
  13         n = pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False)
  14         for r in n.itertuples():
  15             nm = raw[r.record_id] if '�' not in raw[r.record_id] else r.name
  16             parts = [nm]
  17             if r.country: parts.append('country ' + r.country)
  18             if r.city: parts.append('city ' + r.city)
  19             if r.founded: parts.append('founded ' + r.founded[:4])
  20             if r.industry: parts.append('industry ' + r.industry)
  21             out[r.record_id] = ' ; '.join(parts)
  22     return out
  23 T = recs()
  24 def load(kind):
  25     l = pd.concat([pd.read_csv(f, dtype=str) for f in sorted(glob.glob(f'work/labels/*_{kind}.csv'))])
  26     l['y'] = (l.label.str.upper() == 'TRUE').astype(int); return l
  27 tr, va = load('train'), load('val')
  28 # easy negatives: candidate pairs the GBM (trained on train split) scores < 0.01; keeps CE calibrated on ordinary candidates
  29 import pickle
  30 F = pd.read_pickle('work/features.pkl'); M = pickle.load(open('work/matcher.pkl', 'rb'))
  31 F['g'] = M['model'].predict_proba(F[M['feats']])[:, 1]
  32 vk = set(zip(va.id1, va.id2)) | set(zip(tr.id1, tr.id2))
  33 easy = F[(F.g < 0.01) & [k not in vk for k in zip(F.id1, F.id2)]].sample(4000, random_state=0)[['id1', 'id2']]
  34 easy['y'] = 0
  35 tr = pd.concat([tr[['id1', 'id2', 'y']], easy])
  36 dev = 'cuda'
  37 tok = AutoTokenizer.from_pretrained(MODEL)
  38 model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=1, ignore_mismatched_sizes=True).to(dev)
  39 def enc(a, b):
  40     return tok([T[x] for x in a], [T[x] for x in b], truncation=True, max_length=128, padding=True, return_tensors='pt').to(dev)
  41 def predict(df, bs=512):
  42     model.eval(); out = []
  43     with torch.no_grad():
  44         for i in range(0, len(df), bs):
  45             d = df.iloc[i:i+bs]
  46             with torch.autocast('cuda', dtype=torch.bfloat16):
  47                 out.append(torch.sigmoid(model(**enc(d.id1, d.id2)).logits.float().squeeze(-1)).cpu().numpy())
  48     return np.concatenate(out)
  49 # augment with swapped order
  50 trs = pd.concat([tr, tr.rename(columns={'id1': 'id2', 'id2': 'id1'})]).reset_index(drop=True)
  51 opt = torch.optim.AdamW(model.parameters(), lr=2e-5, weight_decay=0.01)
  52 EP, BS = 5, 16
  53 steps = EP * (len(trs) // BS + 1); sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-5, total_steps=steps, pct_start=0.1)
  54 lossf = torch.nn.BCEWithLogitsLoss()
  55 from sklearn.metrics import f1_score
  56 for ep in range(EP):
  57     model.train(); idx = np.random.permutation(len(trs))
  58     for i in range(0, len(idx), BS):
  59         d = trs.iloc[idx[i:i+BS]]
  60         with torch.autocast('cuda', dtype=torch.bfloat16):
  61             lo = model(**enc(d.id1, d.id2)).logits.float().squeeze(-1)
  62         loss = lossf(lo, torch.tensor(d.y.values, dtype=torch.float, device=dev))
  63         opt.zero_grad(); loss.backward(); opt.step(); sched.step()
  64     p = predict(va)
  65     print(ep, ' '.join('t%.1f F1 %.3f' % (t, f1_score(va.y, p >= t)) for t in [0.3, 0.5, 0.7]), flush=True)
  66 model.save_pretrained('work/ce_model'); tok.save_pretrained('work/ce_model')
  67 C = pd.read_csv('work/candidates.csv', dtype=str)
  68 C['ce'] = predict(C).round(5)
  69 C.to_csv('work/ce_scores.csv', index=False)
<<<END FILE work/src/train_ce.py>>>
<<<FILE work/src/train_matcher.py (28 lines)>>>
   1 """Train GBM matcher on own LLM-teacher labels (train splits only); report val metrics; save model."""
   2 import pandas as pd, numpy as np, glob, pickle, sys
   3 from sklearn.ensemble import HistGradientBoostingClassifier
   4 from sklearn.linear_model import LogisticRegression
   5 from sklearn.metrics import f1_score, precision_score, recall_score
   6 F = pd.read_pickle('work/features.pkl')
   7 FEATS = [c for c in F.columns if c not in ('id1', 'id2')]
   8 def load(kind):
   9     out = []
  10     for f in sorted(glob.glob(f'work/labels/*_{kind}.csv')):
  11         l = pd.read_csv(f, dtype=str); l['label'] = (l.label.str.upper() == 'TRUE').astype(int); out.append(l)
  12     return pd.concat(out)
  13 tr, va = load('train'), load('val')
  14 Tr = tr.merge(F, on=['id1', 'id2']); Va = va.merge(F, on=['id1', 'id2'], how='left')
  15 print('train', len(tr), 'in cand', len(Tr), 'pos', Tr.label.sum(), '| val', len(va), 'missing-from-cand pos', Va[Va.emb.isna()].label.sum())
  16 m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)
  17 m.fit(Tr[FEATS], Tr.label)
  18 Vi = Va[~Va.emb.isna()].copy(); Vi['p'] = m.predict_proba(Vi[FEATS])[:, 1]
  19 Vm = Va[Va.emb.isna()]
  20 for t in [0.3, 0.4, 0.5, 0.6, 0.7]:
  21     pred = np.r_[(Vi.p >= t).astype(int), np.zeros(len(Vm), int)]; y = np.r_[Vi.label, Vm.label]
  22     print(t, 'P %.3f R %.3f F1 %.3f' % (precision_score(y, pred), recall_score(y, pred), f1_score(y, pred)))
  23     for pr in sorted(Vi.pair.unique()):
  24         s = Vi.pair == pr
  25         print('   pair', int(pr), 'F1 %.3f' % f1_score(Vi.label[s], (Vi.p[s] >= t).astype(int)))
  26 Vi.to_csv('work/val_pred.csv', index=False)
  27 # final model on train only (val kept for threshold choice)
  28 pickle.dump({'model': m, 'feats': FEATS}, open('work/matcher.pkl', 'wb'))
<<<END FILE work/src/train_matcher.py>>>
<<<FILE work/src/train_stack.py (80 lines)>>>
   1 """TRAINING (not in rebuild). Cross-fitted stack: 5-fold CE -> out-of-fold CE score as GBM feature.
   2 Outputs: work/ce_scores.csv (final CE on all labels, every candidate), work/matcher.pkl (GBM incl. 'ce' feature),
   3 work/stack_oof.csv (out-of-fold stacked predictions on all labeled pairs, for self-evaluation)."""
   4 import pandas as pd, numpy as np, torch, glob, random, pickle, hashlib
   5 from transformers import AutoTokenizer, AutoModelForSequenceClassification
   6 from sklearn.ensemble import HistGradientBoostingClassifier
   7 from sklearn.metrics import f1_score, precision_score, recall_score
   8 MODEL = 'roberta-base'; dev = 'cuda'
   9 raw = {}
  10 for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
  11     r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
  12 T = {}
  13 for s in ['dbpedia', 'forbes', 'fullcontact']:
  14     for r in pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).itertuples():
  15         parts = [raw[r.record_id] if '�' not in raw[r.record_id] else r.name]
  16         for k, v in [('country', r.country), ('city', r.city), ('founded', r.founded[:4]), ('industry', r.industry)]:
  17             if v: parts.append(f'{k} {v}')
  18         T[r.record_id] = ' ; '.join(parts)
  19 L = pd.concat([pd.read_csv(f, dtype=str)[['id1', 'id2', 'label']] for f in sorted(glob.glob('work/labels/*_train.csv')) + sorted(glob.glob('work/labels/*_val.csv'))])
  20 L = L.drop_duplicates(['id1', 'id2']).reset_index(drop=True)
  21 L['y'] = (L.label.str.upper() == 'TRUE').astype(int)
  22 L['fold'] = [int(hashlib.md5((a + '|' + b).encode()).hexdigest(), 16) % 5 for a, b in zip(L.id1, L.id2)]
  23 F = pd.read_pickle('work/features.pkl')
  24 FEATS = [c for c in F.columns if c not in ('id1', 'id2')]
  25 lk = set(zip(L.id1, L.id2))
  26 def gbm():
  27     return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)
  28 # easy negatives from a no-CE GBM trained on all labels
  29 LF = L.merge(F, on=['id1', 'id2'])
  30 g0 = gbm().fit(LF[FEATS], LF.y)
  31 F['g0'] = g0.predict_proba(F[FEATS])[:, 1]
  32 easy = F[(F.g0 < 0.01) & [k not in lk for k in zip(F.id1, F.id2)]].sample(4000, random_state=0)[['id1', 'id2']].copy()
  33 easy['y'] = 0; easy['fold'] = [int(hashlib.md5((a + '|' + b).encode()).hexdigest(), 16) % 5 for a, b in zip(easy.id1, easy.id2)]
  34 tok = AutoTokenizer.from_pretrained(MODEL)
  35 def enc(a, b): return tok([T[x] for x in a], [T[x] for x in b], truncation=True, max_length=128, padding=True, return_tensors='pt').to(dev)
  36 def train_ce(tr, seed=0):
  37     torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
  38     m = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=1).to(dev)
  39     trs = pd.concat([tr, tr.rename(columns={'id1': 'id2', 'id2': 'id1'})]).reset_index(drop=True)
  40     EP, BS = 5, 16; opt = torch.optim.AdamW(m.parameters(), lr=2e-5, weight_decay=0.01)
  41     sch = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-5, total_steps=EP * (len(trs) // BS + 1), pct_start=0.1)
  42     lf = torch.nn.BCEWithLogitsLoss()
  43     for ep in range(EP):
  44         m.train(); idx = np.random.permutation(len(trs))
  45         for i in range(0, len(idx), BS):
  46             d = trs.iloc[idx[i:i+BS]]
  47             with torch.autocast('cuda', dtype=torch.bfloat16): lo = m(**enc(d.id1, d.id2)).logits.float().squeeze(-1)
  48             loss = lf(lo, torch.tensor(d.y.values, dtype=torch.float, device=dev)); opt.zero_grad(); loss.backward(); opt.step(); sch.step()
  49     return m
  50 def pred(m, df, bs=512):
  51     m.eval(); out = []
  52     with torch.no_grad():
  53         for i in range(0, len(df), bs):
  54             d = df.iloc[i:i+bs]
  55             with torch.autocast('cuda', dtype=torch.bfloat16): out.append(torch.sigmoid(m(**enc(d.id1, d.id2)).logits.float().squeeze(-1)).cpu().numpy())
  56     return np.concatenate(out)
  57 L['ce'] = np.nan
  58 for k in range(5):
  59     tr = pd.concat([L[L.fold != k][['id1', 'id2', 'y']], easy[easy.fold != k][['id1', 'id2', 'y']]])
  60     m = train_ce(tr); L.loc[L.fold == k, 'ce'] = pred(m, L[L.fold == k]); del m; torch.cuda.empty_cache()
  61     print('fold', k, 'CE F1 %.3f' % f1_score(L.y[L.fold == k], L.ce[L.fold == k] >= 0.5), flush=True)
  62 # stacked GBM, cross-fitted evaluation
  63 LF = L.merge(F[['id1', 'id2'] + FEATS], on=['id1', 'id2'], how='left')
  64 inC = LF.emb.notna()
  65 SF = FEATS + ['ce']
  66 LF['oof'] = 0.0
  67 for k in range(5):
  68     tr = LF[inC & (LF.fold != k)]; te = inC & (LF.fold == k)
  69     LF.loc[te, 'oof'] = gbm().fit(tr[SF], tr.y).predict_proba(LF.loc[te, SF])[:, 1]
  70     LF.loc[te, 'oof_nostack'] = gbm().fit(tr[FEATS], tr.y).predict_proba(LF.loc[te, FEATS])[:, 1]
  71 LF['oof_nostack'] = LF.oof_nostack.fillna(0)
  72 for nm in ['oof', 'oof_nostack', 'ce']:
  73     print(nm, ' '.join('%.1f:%.3f' % (t, f1_score(LF.y, LF[nm] >= t)) for t in [0.3, 0.4, 0.5, 0.6, 0.7]))
  74 LF[['id1', 'id2', 'y', 'fold', 'ce', 'oof', 'oof_nostack']].to_csv('work/stack_oof.csv', index=False)
  75 final_gbm = gbm().fit(LF[inC][SF], LF[inC].y)
  76 pickle.dump({'model': final_gbm, 'feats': SF}, open('work/matcher.pkl', 'wb'))
  77 m = train_ce(pd.concat([L[['id1', 'id2', 'y']], easy[['id1', 'id2', 'y']]]))
  78 m.save_pretrained('work/ce_model'); tok.save_pretrained('work/ce_model')
  79 C = pd.read_csv('work/candidates.csv', dtype=str); C['ce'] = pred(m, C).round(5); C.to_csv('work/ce_scores.csv', index=False)
  80 print('done')
<<<END FILE work/src/train_stack.py>>>
<<<FILE submission/report.md (82 lines)>>>
   1 # Companies integration — method report
   2 
   3 Sources: dbpedia (10,085), forbes (2,000), fullcontact (1,931). Entry point: `work/rebuild.sh`
   4 (sm_mapping → normalize → blocking → features → match_cluster → fuse). Rebuild uses only cached artifacts
   5 (embeddings `work/emb/*.npy`, embedding-based industry map `work/industry_map_auto.csv`, cross-encoder scores
   6 `work/ce_scores.csv`, GBM `work/matcher.pkl`, threshold `work/threshold.json`); no network, no training.
   7 Training scripts (not in rebuild): `work/src/industry_map_build.py`, `work/src/train_stack.py`.
   8 
   9 ## Schema matching
  10 Rule-based from the metadata files and value inspection (`work/src/sm_mapping.py`). fullcontact's anonymous
  11 columns: Attribute_1 id, 2 name, 3 country, 4 city, 5 key people, 6 founding date. dbpedia `annual_income` →
  12 revenue with lower confidence (0.8): when checked against matched forbes rows it is often net income or in another currency.
  13 
  14 ## Normalization (`work/src/normalize.py`)
  15 - name: legal-form suffixes stripped iteratively (Inc, Corp, Corporation, Company, Ltd, Limited, PLC, AG, SA, S.p.A., NV, …),
  16   parenthetical qualifiers stripped ("Kenzo (brand)" → "Kenzo"). Broken dbpedia names (U+FFFD) are rebuilt from the URI.
  17 - country: CLDR canonical name using the Country Name, Short Name and Variant columns plus a manual alias table
  18   (United States of America, United Kingdom of Great Britain…, England/Scotland/Wales → United Kingdom, Korea (Republic of),
  19   "Taiwan, Province of China[a]", Russian Federation, Hong Kong → Hong Kong SAR China, historic states…). Unmapped values → empty.
  20 - city: dbpedia headquarters strings are run-together ("ColoradoDenver", "Frisco, TexasTexas"). They are split at
  21   lower→Upper and letter→digit boundaries and at commas. Segments that are states, countries or regions, or contain
  22   digits, are dropped, and the segment that most often appears as a standalone city value wins. fullcontact city: the
  23   part before the first comma, with ALL-CAPS converted to title case.
  24 - industry: GICS Industry Name (an exhaustive taxonomy). Each distinct source value is mapped to its nearest GICS
  25   industry or sub-industry by embedding similarity (text-embedding-3-small), with about 70 manual overrides for frequent
  26   or obviously wrong values (`work/src/industry_overrides.py`).
  27 - founded: YYYY-MM-DD; dates outside 1700-01-01..2016-12-31 are dropped.
  28 - assets/revenue: integer USD. forbes values are already absolute. dbpedia scaling was measured against matched forbes
  29   rows: values < 1000 are billions (×1e9), values in [1000, 1e6) are millions (×1e6), larger values are kept as they are.
  30 - keypeople: python-list strings parsed into a JSON list, with parenthetical disambiguators removed.
  31 
  32 ## Blocking (`work/src/blocking.py`)
  33 For each of the 3 source pairs, the union of: embedding kNN (k=10 left→right, 5 right→left; OpenAI 256-d on name+country),
  34 char 2–4-gram TF-IDF kNN on normalized names (k=10 / 5), and exact normalized-name-key matches. 262,520 candidates.
  35 Every LLM-labeled positive (all three label sets) is in the candidate set; label recall is optimistic
  36 because the labeler surfaced its pairs with similar embeddings.
  37 
  38 ## Matching (`work/src/features.py`, `work/src/match_cluster.py`)
  39 Labels: the harness LLM teacher (committee active learning). forbes↔fullcontact: 1,200 pairs (300 positive);
  40 fullcontact↔dbpedia: 1,425 (248); forbes↔dbpedia: 1,044 (140). The first forbes↔dbpedia run timed out (its seed
  41 labels were kept); a smaller rerun completed. Each set was split into train and validation with `eval_self.py split`.
  42 Features: embedding cosine, TF-IDF cosine, Jaro-Winkler, token set/sort ratios, IDF-weighted Jaccard, acronym,
  43 first-token match, country/city/industry equality (−1 = unknown), founding-year difference, log ratio of assets and
  44 revenue, key-people overlap, parenthetical/geographic-qualifier flags (e.g. "Safeway (Canada)"), and per-record rank
  45 and gap features. Model: a stack.
  46 1. RoBERTa-base cross-encoder fine-tuned on serialized records (raw name; country; city; year; industry). Its training
  47    data adds 4,000 easy negatives (candidates with GBM score < 0.01), because without them it gave score 0.99 to
  48    unrelated same-country pairs.
  49 2. A HistGradientBoosting classifier on the features plus the out-of-fold cross-encoder score (5-fold cross-fitting).
  50 
  51 Self-measured (5-fold cross-fitted, pair level, all labels): stacked F1 0.856 at threshold 0.3 and 0.860 at 0.4;
  52 GBM alone 0.846; cross-encoder alone 0.843. The final models are trained on all labels (train and validation), so
  53 `eval_self.py score` on the validation split is optimistic (it reports 0.97 after clustering) and is not an honest
  54 estimate. Threshold 0.3 was chosen deliberately below the CV-best 0.4: the CV curve is flat between them (0.856 vs
  55 0.860); committee-selected negatives understate precision; and a manual audit of the 0.2–0.4 band found many true
  56 matches (Gentiva, Saks, JouleX, Femsa, SETEC). A random audit of 30 accepted edges found 1 clear error.
  57 
  58 ## Clustering
  59 - Exact within-source duplicates are merged first: fullcontact has repeated records such as Google ×3 and
  60   HugeDomains ×10. Records are merged when they share a normalized name and do not conflict on
  61   country/city/founding year; for dbpedia/forbes the full profile must be identical. 37 merges.
  62 - Accepted edges (score ≥ 0.3) are then merged greedily in descending score order. A merge is refused when the
  63   cluster would contain two records from the same source. This enforces one record per source per company, so
  64   subsidiaries or regional arms with similar names cannot chain together.
  65 - correspondences.csv contains every accepted cross-source edge whose two ends fall in the same final cluster,
  66   including triangle edges.
  67 - Result: 12,378 entities; cluster sizes {1: 10,929, 2: 1,275, 3: 166, 4+: 8}.
  68 
  69 ## Fusion (`work/src/fuse.py`)
  70 For each attribute, the first non-empty value in a fixed source priority, with provenance in `fusion/provenance.csv`:
  71 name forbes > dbpedia > fullcontact; country forbes > dbpedia > fullcontact; city dbpedia > fullcontact;
  72 founded dbpedia > fullcontact; industry forbes > dbpedia; assets/revenue forbes > dbpedia (dbpedia money is
  73 unreliable in units and currency); keypeople dbpedia > fullcontact (dbpedia holds founders, fullcontact holds executives).
  74 Diagnostics: city agrees in 71% of dbpedia/fullcontact pairs (exact) and founding year in 77% (82% within ±1 year).
  75 Coverage of fused attributes: name 100%, country 98%, founded 86%, city 83%, industry 68%, revenue 31%, assets 20%, keypeople 9%.
  76 
  77 ## Known weaknesses
  78 - Teacher labels are noisy (the same Prudential pair is labelled inconsistently, for example), so parent-vs-subsidiary
  79   decisions remain uncertain.
  80 - The source priorities are judgments, not measured. City choice is ambiguous ("New York City" vs "New York";
  81   multi-city HQ strings), and dbpedia-only money values may still be in local currency or be net income.
  82 - The industry mapping for long-tail dbpedia sectors relies on embedding nearest neighbour.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,entity_uri,companies,id,1.0
   3 dbpedia,org_name,companies,name,1.0
   4 dbpedia,established,companies,founded,1.0
   5 dbpedia,nation,companies,country,0.95
   6 dbpedia,headquarters,companies,city,0.9
   7 dbpedia,sector,companies,industry,0.9
   8 dbpedia,keypeople_name,companies,keypeople,0.9
   9 dbpedia,total_assets_val,companies,assets,1.0
  10 dbpedia,annual_income,companies,revenue,0.8
  11 forbes,forbes_url,companies,id,1.0
  12 forbes,company,companies,name,1.0
  13 forbes,region,companies,country,1.0
  14 forbes,business_segment,companies,industry,0.9
  15 forbes,asset_value,companies,assets,1.0
  16 forbes,sales_figure,companies,revenue,1.0
  17 fullcontact,Attribute_1,companies,id,1.0
  18 fullcontact,Attribute_2,companies,name,1.0
  19 fullcontact,Attribute_3,companies,country,1.0
  20 fullcontact,Attribute_4,companies,city,1.0
  21 fullcontact,Attribute_5,companies,keypeople,0.9
  22 fullcontact,Attribute_6,companies,founded,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 1,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.4522,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.5478
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/89d3375d42bc.json (21 lines)>>>
   1 {
   2  "id": "89d3375d42bc",
   3  "left_csv": "work/lab/forbes.csv",
   4  "right_csv": "work/lab/fullcontact.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "forbes.npy",
   7  "right_emb": "fullcontact.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "country": "country"
  12  },
  13  "right_schema_map": {
  14   "id": "id",
  15   "name": "name",
  16   "country": "country"
  17  },
  18  "target_size": 1200,
  19  "target_positives": 300,
  20  "run_name": "forbes_fullcontact"
  21 }
<<<END FILE work/adl/requests/89d3375d42bc.json>>>
<<<FILE work/adl/requests/907d8b6ed2af.json (23 lines)>>>
   1 {
   2  "id": "907d8b6ed2af",
   3  "left_csv": "work/lab/forbes.csv",
   4  "right_csv": "work/lab/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "forbes.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "country": "country",
  12   "industry": "industry"
  13  },
  14  "right_schema_map": {
  15   "id": "id",
  16   "name": "name",
  17   "country": "country",
  18   "industry": "industry"
  19  },
  20  "target_size": 600,
  21  "target_positives": 150,
  22  "run_name": "forbes_dbpedia2"
  23 }
<<<END FILE work/adl/requests/907d8b6ed2af.json>>>
<<<FILE work/adl/requests/9de6bac26e7d.json (27 lines)>>>
   1 {
   2  "id": "9de6bac26e7d",
   3  "left_csv": "work/lab/fullcontact.csv",
   4  "right_csv": "work/lab/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "fullcontact.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "country": "country",
  12   "city": "city",
  13   "founded": "founded",
  14   "keypeople": "keypeople"
  15  },
  16  "right_schema_map": {
  17   "id": "id",
  18   "name": "name",
  19   "country": "country",
  20   "city": "city",
  21   "founded": "founded",
  22   "keypeople": "keypeople"
  23  },
  24  "target_size": 1200,
  25  "target_positives": 300,
  26  "run_name": "fullcontact_dbpedia"
  27 }
<<<END FILE work/adl/requests/9de6bac26e7d.json>>>
<<<FILE work/adl/requests/ad2e1db34339.json (27 lines)>>>
   1 {
   2  "id": "ad2e1db34339",
   3  "left_csv": "work/lab/forbes.csv",
   4  "right_csv": "work/lab/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "forbes.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "country": "country",
  12   "industry": "industry",
  13   "assets": "assets",
  14   "revenue": "revenue"
  15  },
  16  "right_schema_map": {
  17   "id": "id",
  18   "name": "name",
  19   "country": "country",
  20   "industry": "industry",
  21   "assets": "assets",
  22   "revenue": "revenue"
  23  },
  24  "target_size": 1200,
  25  "target_positives": 300,
  26  "run_name": "forbes_dbpedia"
  27 }
<<<END FILE work/adl/requests/ad2e1db34339.json>>>
<<<FILE work/adl/responses/89d3375d42bc.json (49 lines)>>>
   1 {
   2  "id": "89d3375d42bc",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_fullcontact-89d3375d42bc/labels_final.csv",
   6  "n_labeled": 1200,
   7  "n_positive": 300,
   8  "cost_usd": 0.10314038,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/forbes.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_fullcontact-89d3375d42bc/left_full.npy",
  13    "n_rows": 2000,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/fullcontact.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_fullcontact-89d3375d42bc/right_full.npy",
  19    "n_rows": 1931,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 2000,
  26   "n_left_kept": 928,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.464
  29  },
  30  "label_composition": {
  31   "n_positives": 300,
  32   "agreement": {
  33    "name": 0.19,
  34    "country": 0.36097560975609755
  35   }
  36  },
  37  "note": "label composition (n=300 positives scored): attribute agreement name 19%, country 36%",
  38  "invocation": 1,
  39  "quota": {
  40   "invocations_used": 3,
  41   "invocations_left": 9,
  42   "max_invocations": 12,
  43   "quota_refunds_used": 0,
  44   "max_quota_refunds": 3,
  45   "teacher_spend_usd": 0.1031,
  46   "max_teacher_usd": 15.0,
  47   "teacher_usd_left": 14.8969
  48  }
  49 }
<<<END FILE work/adl/responses/89d3375d42bc.json>>>
<<<FILE work/adl/responses/907d8b6ed2af.json (52 lines)>>>
   1 {
   2  "id": "907d8b6ed2af",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia2-907d8b6ed2af/labels_final.csv",
   6  "n_labeled": 1042,
   7  "n_positive": 140,
   8  "cost_usd": 0.13503014,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/forbes.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia2-907d8b6ed2af/left_full.npy",
  13    "n_rows": 2000,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/dbpedia.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia2-907d8b6ed2af/right_full.npy",
  19    "n_rows": 10085,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 2000,
  26   "n_left_kept": 1045,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.522
  29  },
  30  "label_composition": {
  31   "n_positives": 140,
  32   "agreement": {
  33    "assets": 0.0,
  34    "revenue": 0.012195121951219513,
  35    "industry": 0.0967741935483871,
  36    "name": 0.15714285714285714,
  37    "country": 0.5681818181818182
  38   }
  39  },
  40  "note": "label composition (n=140 positives scored): attribute agreement assets 0%, revenue 1%, industry 10%, name 16%, country 57%",
  41  "invocation": 3,
  42  "quota": {
  43   "invocations_used": 3,
  44   "invocations_left": 9,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 1,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.4522,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.5478
  51  }
  52 }
<<<END FILE work/adl/responses/907d8b6ed2af.json>>>
<<<FILE work/adl/responses/9de6bac26e7d.json (52 lines)>>>
   1 {
   2  "id": "9de6bac26e7d",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/labels_final.csv",
   6  "n_labeled": 1425,
   7  "n_positive": 248,
   8  "cost_usd": 0.14900732,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/fullcontact.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/left_full.npy",
  13    "n_rows": 1931,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/dbpedia.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/right_full.npy",
  19    "n_rows": 10085,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 1931,
  26   "n_left_kept": 1062,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.55
  29  },
  30  "label_composition": {
  31   "n_positives": 248,
  32   "agreement": {
  33    "keypeople": 0.0,
  34    "name": 0.24596774193548387,
  35    "city": 0.31875,
  36    "founded": 0.5409836065573771,
  37    "country": 0.9195402298850575
  38   }
  39  },
  40  "note": "label composition (n=248 positives scored): attribute agreement keypeople 0%, name 25%, city 32%, founded 54%, country 92%",
  41  "invocation": 2,
  42  "quota": {
  43   "invocations_used": 3,
  44   "invocations_left": 9,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 0,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.2521,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.7479
  51  }
  52 }
<<<END FILE work/adl/responses/9de6bac26e7d.json>>>
<<<FILE work/adl/responses/ad2e1db34339.json (35 lines)>>>
   1 {
   2  "id": "ad2e1db34339",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/forbes.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-ad2e1db34339/left_full.npy",
  12    "n_rows": 2000,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-ad2e1db34339/right_full.npy",
  18    "n_rows": 10085,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.065063,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.3172,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.6828
  34  }
  35 }
<<<END FILE work/adl/responses/ad2e1db34339.json>>>
<<<FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same individually listed company, not to a group member, part, subsidiary, or brand of it.
<<<END FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/entity_definition.txt>>>
<<<FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "country": "country", "industry": "industry", "assets": "assets", "revenue": "revenue"}
<<<END FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/left_schema_map.json>>>
<<<FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 962,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 65,
  10   "queries_with_matches": 28,
  11   "token_usage": {
  12     "prompt_tokens": 223272,
  13     "completion_tokens": 120732,
  14     "total_tokens": 344004,
  15     "seed_prompt_tokens": 223272,
  16     "seed_completion_tokens": 120732,
  17     "seed_total_tokens": 344004,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/forbes_dbpedia-ad2e1db34339/run_state.json>>>
<<<FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "country": "country", "industry": "industry"}
<<<END FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/left_schema_map.json>>>
<<<FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1042,
   4   "final_pos": 140,
   5   "final_neg": 902,
   6   "token_usage": {
   7     "prompt_tokens": 430183,
   8     "completion_tokens": 267159,
   9     "total_tokens": 697342,
  10     "seed_prompt_tokens": 217495,
  11     "seed_completion_tokens": 113479,
  12     "seed_total_tokens": 330974,
  13     "active_prompt_tokens": 212688,
  14     "active_completion_tokens": 153680,
  15     "active_total_tokens": 366368
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 430183,
  21     "completion_tokens": 267159,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/run_state.json>>>
<<<FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1042,
   6   "final_pos": 140,
   7   "final_neg": 902,
   8   "target_total": 600,
   9   "target_pos": 150,
  10   "target_neg": 450,
  11   "faiss": {
  12     "faiss_queries": 1045,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 20900,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 20900,
  22     "unique_pairs_after_cap": 20900,
  23     "source_pair_dedup_before": 20900,
  24     "source_pair_dedup_after": 20900,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 430183,
  31     "completion_tokens": 267159,
  32     "total_tokens": 697342,
  33     "seed_prompt_tokens": 217495,
  34     "seed_completion_tokens": 113479,
  35     "seed_total_tokens": 330974,
  36     "active_prompt_tokens": 212688,
  37     "active_completion_tokens": 153680,
  38     "active_total_tokens": 366368
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 430183,
  44     "completion_tokens": 267159,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/forbes_dbpedia2-907d8b6ed2af/summary.json>>>
<<<FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "country": "country"}
<<<END FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/left_schema_map.json>>>
<<<FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1200,
   4   "final_pos": 300,
   5   "final_neg": 900,
   6   "token_usage": {
   7     "prompt_tokens": 327213,
   8     "completion_tokens": 204752,
   9     "total_tokens": 531965,
  10     "seed_prompt_tokens": 84337,
  11     "seed_completion_tokens": 41241,
  12     "seed_total_tokens": 125578,
  13     "active_prompt_tokens": 242876,
  14     "active_completion_tokens": 163511,
  15     "active_total_tokens": 406387
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 327213,
  21     "completion_tokens": 204752,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/run_state.json>>>
<<<FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1200,
   6   "final_pos": 300,
   7   "final_neg": 900,
   8   "target_total": 1200,
   9   "target_pos": 300,
  10   "target_neg": 900,
  11   "faiss": {
  12     "faiss_queries": 928,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 18560,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 18560,
  22     "unique_pairs_after_cap": 18560,
  23     "source_pair_dedup_before": 18560,
  24     "source_pair_dedup_after": 18560,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 327213,
  31     "completion_tokens": 204752,
  32     "total_tokens": 531965,
  33     "seed_prompt_tokens": 84337,
  34     "seed_completion_tokens": 41241,
  35     "seed_total_tokens": 125578,
  36     "active_prompt_tokens": 242876,
  37     "active_completion_tokens": 163511,
  38     "active_total_tokens": 406387
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 327213,
  44     "completion_tokens": 204752,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/forbes_fullcontact-89d3375d42bc/summary.json>>>
<<<FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "country": "country", "city": "city", "founded": "founded", "keypeople": "keypeople"}
<<<END FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/left_schema_map.json>>>
<<<FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1425,
   4   "final_pos": 248,
   5   "final_neg": 1177,
   6   "token_usage": {
   7     "prompt_tokens": 446030,
   8     "completion_tokens": 309154,
   9     "total_tokens": 755184,
  10     "seed_prompt_tokens": 140229,
  11     "seed_completion_tokens": 68601,
  12     "seed_total_tokens": 208830,
  13     "active_prompt_tokens": 305801,
  14     "active_completion_tokens": 240553,
  15     "active_total_tokens": 546354
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 446030,
  21     "completion_tokens": 309154,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/run_state.json>>>
<<<FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1425,
   6   "final_pos": 248,
   7   "final_neg": 1177,
   8   "target_total": 1200,
   9   "target_pos": 300,
  10   "target_neg": 900,
  11   "faiss": {
  12     "faiss_queries": 1062,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 21240,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 21240,
  22     "unique_pairs_after_cap": 21240,
  23     "source_pair_dedup_before": 21240,
  24     "source_pair_dedup_after": 21240,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 446030,
  31     "completion_tokens": 309154,
  32     "total_tokens": 755184,
  33     "seed_prompt_tokens": 140229,
  34     "seed_completion_tokens": 68601,
  35     "seed_total_tokens": 208830,
  36     "active_prompt_tokens": 305801,
  37     "active_completion_tokens": 240553,
  38     "active_total_tokens": 546354
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 446030,
  44     "completion_tokens": 309154,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/summary.json>>>
<<<FILE work/ce_model/config.json (32 lines)>>>
   1 {
   2   "architectures": [
   3     "RobertaForSequenceClassification"
   4   ],
   5   "attention_probs_dropout_prob": 0.1,
   6   "bos_token_id": 0,
   7   "classifier_dropout": null,
   8   "dtype": "float32",
   9   "eos_token_id": 2,
  10   "hidden_act": "gelu",
  11   "hidden_dropout_prob": 0.1,
  12   "hidden_size": 768,
  13   "id2label": {
  14     "0": "LABEL_0"
  15   },
  16   "initializer_range": 0.02,
  17   "intermediate_size": 3072,
  18   "label2id": {
  19     "LABEL_0": 0
  20   },
  21   "layer_norm_eps": 1e-05,
  22   "max_position_embeddings": 514,
  23   "model_type": "roberta",
  24   "num_attention_heads": 12,
  25   "num_hidden_layers": 12,
  26   "pad_token_id": 1,
  27   "position_embedding_type": "absolute",
  28   "transformers_version": "4.57.6",
  29   "type_vocab_size": 1,
  30   "use_cache": true,
  31   "vocab_size": 50265
  32 }
<<<END FILE work/ce_model/config.json>>>
<<<FILE work/ce_model/special_tokens_map.json (15 lines)>>>
   1 {
   2   "bos_token": "<s>",
   3   "cls_token": "<s>",
   4   "eos_token": "</s>",
   5   "mask_token": {
   6     "content": "<mask>",
   7     "lstrip": true,
   8     "normalized": false,
   9     "rstrip": false,
  10     "single_word": false
  11   },
  12   "pad_token": "<pad>",
  13   "sep_token": "</s>",
  14   "unk_token": "<unk>"
  15 }
<<<END FILE work/ce_model/special_tokens_map.json>>>
<<<FILE work/ce_model/tokenizer_config.json (58 lines)>>>
   1 {
   2   "add_prefix_space": false,
   3   "added_tokens_decoder": {
   4     "0": {
   5       "content": "<s>",
   6       "lstrip": false,
   7       "normalized": true,
   8       "rstrip": false,
   9       "single_word": false,
  10       "special": true
  11     },
  12     "1": {
  13       "content": "<pad>",
  14       "lstrip": false,
  15       "normalized": true,
  16       "rstrip": false,
  17       "single_word": false,
  18       "special": true
  19     },
  20     "2": {
  21       "content": "</s>",
  22       "lstrip": false,
  23       "normalized": true,
  24       "rstrip": false,
  25       "single_word": false,
  26       "special": true
  27     },
  28     "3": {
  29       "content": "<unk>",
  30       "lstrip": false,
  31       "normalized": true,
  32       "rstrip": false,
  33       "single_word": false,
  34       "special": true
  35     },
  36     "50264": {
  37       "content": "<mask>",
  38       "lstrip": true,
  39       "normalized": false,
  40       "rstrip": false,
  41       "single_word": false,
  42       "special": true
  43     }
  44   },
  45   "bos_token": "<s>",
  46   "clean_up_tokenization_spaces": false,
  47   "cls_token": "<s>",
  48   "eos_token": "</s>",
  49   "errors": "replace",
  50   "extra_special_tokens": {},
  51   "mask_token": "<mask>",
  52   "model_max_length": 512,
  53   "pad_token": "<pad>",
  54   "sep_token": "</s>",
  55   "tokenizer_class": "RobertaTokenizer",
  56   "trim_offsets": true,
  57   "unk_token": "<unk>"
  58 }
<<<END FILE work/ce_model/tokenizer_config.json>>>
<<<FILE work/embed_cost.jsonl (4 lines)>>>
   1 {"ts": 1795708801.7098856, "out": "dbpedia.npy", "n": 10085, "tokens": 100187, "cost_usd": 0.002004}
   2 {"ts": 1795708823.7711608, "out": "dbpedia.npy", "n": 10085, "tokens": 55996, "cost_usd": 0.00112}
   3 {"ts": 1795708828.4779096, "out": "forbes.npy", "n": 2000, "tokens": 11858, "cost_usd": 0.000237}
   4 {"ts": 1795708832.8101366, "out": "fullcontact.npy", "n": 1931, "tokens": 10306, "cost_usd": 0.000206}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/lab/log_forbes_dbpedia.txt (38 lines)>>>
   1 labeling request ad2e1db34339 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL timed out after 7200s (spend below is from its checkpoint)
   4 {
   5  "id": "ad2e1db34339",
   6  "ok": false,
   7  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/forbes.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-ad2e1db34339/left_full.npy",
  15    "n_rows": 2000,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/lab/dbpedia.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-ad2e1db34339/right_full.npy",
  21    "n_rows": 10085,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.065063,
  26  "quota_refunded": true,
  27  "invocation": 3,
  28  "quota": {
  29   "invocations_used": 2,
  30   "invocations_left": 10,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 1,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.3172,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 14.6828
  37  }
  38 }
<<<END FILE work/lab/log_forbes_dbpedia.txt>>>
<<<FILE work/threshold.json (1 line)>>>
   1 {"threshold": 0.3}
<<<END FILE work/threshold.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 19,690,060 bytes; the same bytes as work/candidates.csv (shown once)
submission/correspondences.csv: 135,286 bytes; CSV, 1,763 data rows; header: id1,id2,score
submission/fused.csv: 1,393,607 bytes; CSV, 12,378 data rows; header: _id,name,founded,country,city,industry,assets,revenue,keypeople
submission/fusion/provenance.csv: 5,900,466 bytes; CSV, 61,332 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 22,547,206 bytes; the same bytes as work/pair_scores.csv (shown once)
submission/membership.csv: 1,323,933 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 1,148,559 bytes; the same bytes as work/norm/dbpedia.csv (shown once)
submission/normalization/forbes.csv: 234,189 bytes; the same bytes as work/norm/forbes.csv (shown once)
submission/normalization/fullcontact.csv: 117,747 bytes; the same bytes as work/norm/fullcontact.csv (shown once)
work/adl/runs/forbes_dbpedia-ad2e1db34339/faiss_candidates.csv: 2,610,687 bytes; CSV, 20,900 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/forbes_dbpedia-ad2e1db34339/left_full.npy: 2,048,128 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-ad2e1db34339/prefiltered_left.csv: 124,558 bytes; CSV, 1,045 data rows; header: id,name,country,industry,assets,revenue
work/adl/runs/forbes_dbpedia-ad2e1db34339/prefiltered_left.npy: 1,070,208 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-ad2e1db34339/right_full.npy: 10,327,168 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-ad2e1db34339/right_schema_map.json: 116 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/left_schema_map.json (shown once)
work/adl/runs/forbes_dbpedia-ad2e1db34339/seed_labels.csv: 13,914 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/forbes_dbpedia-ad2e1db34339/seed_labels_internal.csv: 4,470 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/active_labels_latest.csv: 183,510 bytes; CSV, 1,042 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/entity_definition.txt: 154 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/entity_definition.txt (shown once)
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/faiss_candidates.csv: 2,610,687 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/faiss_candidates.csv (shown once)
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/labels_final.csv: 183,510 bytes; the same bytes as work/adl/runs/forbes_dbpedia2-907d8b6ed2af/active_labels_latest.csv (shown once)
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/left_full.npy: 2,048,128 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/prefiltered_left.csv: 124,558 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/prefiltered_left.csv (shown once)
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/prefiltered_left.npy: 1,070,208 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/right_full.npy: 10,327,168 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/right_schema_map.json: 74 bytes; the same bytes as work/adl/runs/forbes_dbpedia2-907d8b6ed2af/left_schema_map.json (shown once)
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/seed_labels.csv: 13,869 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/forbes_dbpedia2-907d8b6ed2af/seed_labels_internal.csv: 4,473 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/forbes_fullcontact-89d3375d42bc/active_labels_latest.csv: 178,597 bytes; CSV, 1,275 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/forbes_fullcontact-89d3375d42bc/entity_definition.txt: 154 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/entity_definition.txt (shown once)
work/adl/runs/forbes_fullcontact-89d3375d42bc/faiss_candidates.csv: 1,718,458 bytes; CSV, 18,560 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/forbes_fullcontact-89d3375d42bc/labels_final.csv: 168,207 bytes; CSV, 1,200 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/forbes_fullcontact-89d3375d42bc/left_full.npy: 2,048,128 bytes; binary (.npy), not opened
work/adl/runs/forbes_fullcontact-89d3375d42bc/prefiltered_left.csv: 108,923 bytes; CSV, 928 data rows; header: id,name,country,industry,assets,revenue
work/adl/runs/forbes_fullcontact-89d3375d42bc/prefiltered_left.npy: 950,400 bytes; binary (.npy), not opened
work/adl/runs/forbes_fullcontact-89d3375d42bc/right_full.npy: 1,977,472 bytes; binary (.npy), not opened
work/adl/runs/forbes_fullcontact-89d3375d42bc/right_schema_map.json: 50 bytes; the same bytes as work/adl/runs/forbes_fullcontact-89d3375d42bc/left_schema_map.json (shown once)
work/adl/runs/forbes_fullcontact-89d3375d42bc/seed_labels.csv: 10,411 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/forbes_fullcontact-89d3375d42bc/seed_labels_internal.csv: 4,424 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/active_labels_latest.csv: 201,154 bytes; CSV, 1,425 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/entity_definition.txt: 154 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/entity_definition.txt (shown once)
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/faiss_candidates.csv: 1,969,622 bytes; CSV, 21,240 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/labels_final.csv: 201,154 bytes; the same bytes as work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/active_labels_latest.csv (shown once)
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/left_full.npy: 1,977,472 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/prefiltered_left.csv: 65,741 bytes; CSV, 1,062 data rows; header: id,name,country,city,keypeople,founded
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/prefiltered_left.npy: 1,087,616 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/right_full.npy: 10,327,168 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/right_schema_map.json: 114 bytes; the same bytes as work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/left_schema_map.json (shown once)
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/seed_labels.csv: 10,500 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/seed_labels_internal.csv: 4,495 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/candidates.csv: 19,690,060 bytes; CSV, 262,520 data rows; header: id1,id2
work/ce_model/merges.txt: 456,318 bytes; text, 50,001 lines
work/ce_model/model.safetensors: 498,609,748 bytes; binary (.safetensors), not opened
work/ce_model/tokenizer.json: 3,558,896 bytes; JSON object of 9 keys, the first key "version", values list / null / object / string
work/ce_model/vocab.json: 798,293 bytes; JSON object of 50,265 keys, the first key "<s>", values number
work/ce_scores.csv: 21,717,559 bytes; CSV, 262,520 data rows; header: id1,id2,ce
work/ce_scores_roberta.csv: 21,723,720 bytes; CSV, 262,520 data rows; header: id1,id2,ce
work/emb/dbpedia.npy: 10,327,168 bytes; binary (.npy), not opened
work/emb/forbes.npy: 2,048,128 bytes; binary (.npy), not opened
work/emb/fullcontact.npy: 1,977,472 bytes; binary (.npy), not opened
work/features.pkl: 76,676,742 bytes; binary (.pkl), not opened
work/industry_map_auto.csv: 97,894 bytes; CSV, 1,202 data rows; header: value,industry,anchor,sim
work/lab/dbpedia.csv: 1,171,555 bytes; CSV, 10,085 data rows; header: id,name,founded,country,city,industry,keypeople,assets,revenue
work/lab/forbes.csv: 238,966 bytes; CSV, 2,000 data rows; header: id,name,country,industry,assets,revenue
work/lab/fullcontact.csv: 115,102 bytes; CSV, 1,931 data rows; header: id,name,country,city,keypeople,founded
work/lab/log_forbes_dbpedia2.txt: 2,875 bytes; text, 57 lines
work/lab/log_forbes_fullcontact.txt: 2,758 bytes; text, 54 lines
work/lab/log_fullcontact_dbpedia.txt: 2,894 bytes; text, 57 lines
work/labels/forbes_dbpedia.csv: 108,434 bytes; CSV, 1,044 data rows; header: id1,id2,label
work/labels/forbes_dbpedia_seed_raw.csv: 13,914 bytes; the same bytes as work/adl/runs/forbes_dbpedia-ad2e1db34339/seed_labels.csv (shown once)
work/labels/forbes_dbpedia_train.csv: 56,485 bytes; CSV, 543 data rows; header: id1,id2,label
work/labels/forbes_dbpedia_val.csv: 51,963 bytes; CSV, 501 data rows; header: id1,id2,label
work/labels/forbes_fullcontact.csv: 168,207 bytes; the same bytes as work/adl/runs/forbes_fullcontact-89d3375d42bc/labels_final.csv (shown once)
work/labels/forbes_fullcontact_train.csv: 98,250 bytes; CSV, 700 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/forbes_fullcontact_val.csv: 70,040 bytes; CSV, 500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/fullcontact_dbpedia.csv: 201,154 bytes; the same bytes as work/adl/runs/fullcontact_dbpedia-9de6bac26e7d/active_labels_latest.csv (shown once)
work/labels/fullcontact_dbpedia_train.csv: 120,235 bytes; CSV, 854 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/fullcontact_dbpedia_val.csv: 81,002 bytes; CSV, 571 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels_val_all.csv: 125,083 bytes; CSV, 1,572 data rows; header: id1,id2,label
work/matcher.pkl: 558,071 bytes; binary (.pkl), not opened
work/metrics_log.jsonl: 38,233 bytes; text, 22 lines
work/norm/dbpedia.csv: 1,148,559 bytes; CSV, 10,085 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
work/norm/forbes.csv: 234,189 bytes; CSV, 2,000 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
work/norm/fullcontact.csv: 117,747 bytes; CSV, 1,931 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
work/pair_scores.csv: 22,547,206 bytes; CSV, 262,520 data rows; header: id1,id2,score,decision
work/stack_log.txt: 2,936 bytes; text, 23 lines
work/stack_oof.csv: 509,035 bytes; CSV, 3,669 data rows; header: id1,id2,y,fold,ce,oof,oof_nostack
work/val_pred.csv: 477,735 bytes; CSV, 1,088 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2,emb,tfcos,jw,tsr,tsort,ratio,partial,exact,wjac,first_tok,len_diff,acr,country,city,year_diff,industry,assets,revenue,people,pair,paren_geo,paren_any,geo_extra,tfcos_r1,tfcos_r2,tfcos_gap1,tfcos_gap2,emb_r1,emb_r2,emb [...]