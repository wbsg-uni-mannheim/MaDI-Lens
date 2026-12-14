"""Stage: fusion. Per attribute: group member values by a comparison key, pick the group with most
member support, tie-break by per-attribute source priority; representative value from the
highest-priority source in the winning group. Writes membership, fused, provenance."""
import pandas as pd, json, re, unicodedata, os
SRC = ['discogs', 'lastfm', 'musicbrainz']
TGT = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
PRIO = {  # earlier = preferred on ties
    'name': ['discogs', 'musicbrainz', 'lastfm'], 'artist': ['discogs', 'musicbrainz', 'lastfm'],
    'release-date': ['musicbrainz', 'discogs'], 'release-country': ['musicbrainz', 'discogs'],
    'label': ['discogs'], 'genre': ['discogs'], 'tracks': ['musicbrainz', 'discogs', 'lastfm'],
    'duration': ['musicbrainz', 'discogs', 'lastfm'],
}
def tok(s):
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower()
    return ' '.join(sorted(re.sub(r'[^a-z0-9 ]+', ' ', s).split()))
def key(attr, v):
    if attr in ('name', 'artist', 'release-country'): return tok(v)
    if attr == 'tracks': return tuple(sorted(set(t.lower().strip() for t in json.loads(v))))
    if attr == 'label': return tuple(sorted(x.strip().lower() for x in v.split('|')))
    return v

def resolve(attr, vals):
    """vals: list of (source, record_id, value) non-null."""
    vals = [v for v in vals if v[0] in PRIO[attr]]
    if not vals: return None, []
    pr = lambda s: PRIO[attr].index(s)
    groups = {}
    if attr == 'duration':
        for s, r, v in vals:
            sup = [x for x in vals if abs(int(x[2]) - int(v)) <= 5]
            groups[(s, r)] = sup
        best = max(groups.values(), key=lambda g: (len(g), -min(pr(x[0]) for x in g)))
    elif attr == 'release-date':
        # exact-date groups; specific dates (not -01-01 placeholders) win over year-only placeholders
        for x in vals: groups.setdefault(x[2], []).append(x)
        best = max(groups.values(), key=lambda g: (not g[0][2].endswith('-01-01'), len(g), -min(pr(x[0]) for x in g)))
    else:
        for x in vals: groups.setdefault(key(attr, x[2]), []).append(x)
        best = max(groups.values(), key=lambda g: (len(g), -min(pr(x[0]) for x in g)))
    rep = min(best, key=lambda x: (pr(x[0]), x[1]))
    return rep[2], sorted(x[1] for x in best)

def main():
    N = pd.concat([pd.read_pickle(f'work/norm/{s}.pkl').assign(source=s) for s in SRC])
    mem = pd.read_pickle('work/membership.pkl')
    N = N.merge(mem[['record_id', 'cluster_id']], on='record_id')
    assert len(N) == len(mem)
    N['duration'] = N['duration'].astype(object).where(N['duration'].notna(), None)
    fused, prov = [], []
    groups = {}
    for r in N.to_dict('records'): groups.setdefault(r['cluster_id'], []).append(r)
    for cid in sorted(groups):
        g = groups[cid]; row = {'_id': cid}
        for a in TGT:
            vals = [(r['source'], r['record_id'], r[a]) for r in g if r[a] is not None and r[a] == r[a]]
            v, ids = resolve(a, vals)
            row[a] = v
            if v is not None: prov.append((cid, a, '|'.join(ids)))
        fused.append(row)
    f = pd.DataFrame(fused)
    f['duration'] = f['duration'].map(lambda x: '' if x is None or x != x else str(int(x)))
    def wr(df, p):
        os.makedirs(os.path.dirname(p) or '.', exist_ok=True); df.to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    wr(f[['_id'] + TGT], 'submission/fused.csv')
    wr(mem[['record_id', 'source', 'cluster_id']], 'submission/membership.csv')
    wr(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'submission/fusion/provenance.csv')
    print('fused', len(f)); print(f[TGT].notna().mean().round(3).to_dict())

if __name__ == '__main__':
    main()
