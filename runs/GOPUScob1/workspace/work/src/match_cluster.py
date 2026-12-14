"""Score candidates with saved matcher, write scored_pairs; greedy source-consistent clustering -> correspondences, membership."""
import pandas as pd, numpy as np, pickle, os, json
THR = json.load(open('work/threshold.json'))['threshold'] if os.path.exists('work/threshold.json') else 0.5
def src_of(i): return 'forbes' if 'forbes.com' in i else 'dbpedia' if 'dbpedia.org' in i else 'fullcontact'
def put(df, path):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)
def main():
    F = pd.read_pickle('work/features.pkl'); M = pickle.load(open('work/matcher.pkl', 'rb'))
    # cached cross-encoder scores (work/src/train_stack.py) enter the stacked GBM as feature 'ce'
    ce = pd.read_csv('work/ce_scores.csv', dtype={'id1': str, 'id2': str})
    F = F.merge(ce, on=['id1', 'id2'], how='left'); assert F.ce.notna().all()
    F['score'] = M['model'].predict_proba(F[M['feats']])[:, 1]
    F['decision'] = (F.score >= THR).astype(int)
    sp = F[['id1', 'id2', 'score', 'decision']].copy(); sp['score'] = sp.score.round(6)
    put(sp, 'submission/matching/scored_pairs.csv'); sp.to_csv('work/pair_scores.csv', index=False)
    # greedy: highest score first, merge only if clusters share no source
    ids = pd.concat([pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False)[['record_id']].assign(source=s) for s in ['forbes', 'dbpedia', 'fullcontact']])
    parent = {i: i for i in ids.record_id}; srcs = {i: {s} for i, s in zip(ids.record_id, ids.source)}
    def find(x):
        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
        return x
    # pre-merge exact within-source duplicates: same normalized name, no conflict on country/city/founded
    ndup = 0
    for s_ in ['fullcontact', 'dbpedia', 'forbes']:
        n = pd.read_csv(f'work/norm/{s_}.csv', dtype=str, keep_default_na=False)
        n['k'] = n.name.str.lower().str.replace(r'\W', '', regex=True)
        for k, g in n[n.k != ''].groupby('k'):
            if len(g) < 2: continue
            ok = all(len(set(v for v in g[c] if v)) <= 1 for c in ['country', 'city', 'founded'])
            if s_ != 'fullcontact':   # dbpedia/forbes: require identical non-empty profile
                ok = ok and all(g[c].nunique() == 1 for c in ['country', 'city', 'founded']) and (g.founded != '').all()
            if ok:
                r0 = find(g.record_id.iloc[0])
                for x in g.record_id.iloc[1:]: parent[find(x)] = r0; ndup += 1
    print('within-source duplicates merged', ndup)
    acc = []
    for r in sp[sp.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples():
        a, b = find(r.id1), find(r.id2)
        if a == b or srcs[a] & srcs[b]: continue
        parent[b] = a; srcs[a] |= srcs[b]; acc.append((r.id1, r.id2, r.score))
    # emit every accepted cross-source edge lying inside a final cluster (incl. triangle edges)
    pos = sp[sp.decision == 1]
    inside = [find(a) == find(b) for a, b in zip(pos.id1, pos.id2)]
    put(pos[inside][['id1', 'id2', 'score']], 'submission/correspondences.csv')
    ids['root'] = ids.record_id.map(find)
    # cluster id: deterministic, from smallest member id in priority forbes>dbpedia>fullcontact
    pr = {'forbes': 0, 'dbpedia': 1, 'fullcontact': 2}
    ids['pr'] = ids.source.map(pr)
    rep = ids.sort_values(['pr', 'record_id']).groupby('root').record_id.first()
    ids['cluster_id'] = ids.root.map(rep)
    put(ids[['record_id', 'source', 'cluster_id']], 'submission/membership.csv')
    sz = ids.groupby('cluster_id').size()
    print('thr', THR, 'decisions', sp.decision.sum(), 'accepted', len(acc), 'clusters', len(sz), sz.value_counts().to_dict())
if __name__ == '__main__': main()
