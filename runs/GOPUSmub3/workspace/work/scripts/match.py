"""Stage: matching + one-to-one + clustering.
Scores every candidate with saved LightGBM (work/model.txt), writes scored_pairs (decision = p>=TH),
then greedy one-to-one per source pair (score-descending, each record used once per partner source),
then cluster merge with at most one record per source (score-descending union, conflicting merges skipped)."""
import pandas as pd, numpy as np, lightgbm as lgb, os, json
TH = float(os.environ.get('MATCH_TH', 0.3))
SRC_OF = lambda i: 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'

def wr(df, path):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)

def main():
    c = pd.read_pickle('work/candidates.pkl'); F = pd.read_pickle('work/features.pkl')
    m = lgb.Booster(model_file='work/model.txt')
    c['score'] = m.predict(F[m.feature_name()])
    c['decision'] = (c.score >= TH).astype(int)
    c['score'] = c['score'].round(6)
    wr(c[['id1', 'id2', 'score', 'decision']], 'submission/matching/scored_pairs.csv')
    # greedy one-to-one per source pair
    acc = c[c.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
    used = set(); keep = []
    for r in acc.itertuples():
        k1, k2 = (r.id1, r.s2), (r.id2, r.s1)
        if k1 in used or k2 in used: continue
        used.add(k1); used.add(k2); keep.append(r.Index)
    e = acc.loc[keep]
    # clustering: union-find with one-record-per-source constraint
    par = {}; members = {}
    def find(x):
        while par.get(x, x) != x: x = par[x]
        return x
    final = []
    for r in e.sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples():
        a, b = find(r.id1), find(r.id2)
        if a == b: final.append(r.Index); continue
        ma, mb = members.get(a, {r.id1}), members.get(b, {r.id2})
        if {SRC_OF(i) for i in ma} & {SRC_OF(i) for i in mb}: continue
        par[b] = a; members[a] = ma | mb; members.pop(b, None); final.append(r.Index)
    e = e.loc[final]
    wr(e[['id1', 'id2', 'score']], 'submission/correspondences.csv')
    e[['id1', 'id2', 'score']].to_pickle('work/edges.pkl')
    # membership
    rows = []
    for s in ['discogs', 'lastfm', 'musicbrainz']:
        for rid in pd.read_pickle(f'work/norm/{s}.pkl')['record_id']:
            rows.append((rid, s, find(rid)))
    mem = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
    roots = mem.groupby('root')['record_id'].transform(lambda x: sorted(x, key=lambda i: ('musicbrainz', 'discogs', 'lastfm').index(SRC_OF(i)))[0])
    mem['cluster_id'] = 'c_' + roots
    mem[['record_id', 'source', 'cluster_id']].to_pickle('work/membership.pkl')
    sz = mem.groupby('cluster_id').size()
    print('scored', len(c), 'decided', c.decision.sum(), '1:1', len(keep), 'final edges', len(e))
    print('by pair', e.assign(p=e.s1 + '-' + e.s2).p.value_counts().to_dict())
    print('cluster sizes', sz.value_counts().sort_index().to_dict())

if __name__ == '__main__':
    main()
