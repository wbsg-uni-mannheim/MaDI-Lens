"""Fuse clusters with per-attribute source priority (first non-empty wins), write fused.csv + provenance."""
import pandas as pd, os, json
TGT = ['name', 'founded', 'country', 'city', 'industry', 'assets', 'revenue', 'keypeople']
PRIO = {
 'name': ['forbes', 'dbpedia', 'fullcontact'],
 'founded': ['dbpedia', 'fullcontact'],
 'country': ['forbes', 'dbpedia', 'fullcontact'],
 'city': ['dbpedia', 'fullcontact'],
 'industry': ['forbes', 'dbpedia'],
 'assets': ['forbes', 'dbpedia'],
 'revenue': ['forbes', 'dbpedia'],
 'keypeople': ['dbpedia', 'fullcontact'],
}
def put(df, path):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)
def main():
    N = pd.concat([pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).assign(source=s) for s in ['forbes', 'dbpedia', 'fullcontact']])
    mem = pd.read_csv('submission/membership.csv', dtype=str)
    N = N.merge(mem[['record_id', 'cluster_id']], on='record_id')
    rows, prov = [], []
    for cid, g in N.groupby('cluster_id', sort=True):
        by = {r.source: r for r in g.itertuples()}
        out = {'_id': cid}
        for a in TGT:
            out[a] = ''
            for s in PRIO[a]:
                if s in by and getattr(by[s], a):
                    out[a] = getattr(by[s], a); prov.append((cid, a, by[s].record_id)); break
        rows.append(out)
    fused = pd.DataFrame(rows, columns=['_id'] + TGT)
    put(fused, 'submission/fused.csv')
    put(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'submission/fusion/provenance.csv')
    print(len(fused), (fused[TGT] != '').mean().round(3).to_dict())
if __name__ == '__main__': main()
