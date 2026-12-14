"""Fuse clusters from submission/membership.csv using normalized tables. Writes fused.csv + fusion/provenance.csv."""
import os, re, math
from collections import defaultdict
import pandas as pd
from normalize import T, NUM, fmt

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
TYPE_ATTRS = {'chipset_name': {'GPU'}, 'vram_gb': {'GPU'}, 'storage_gb': {'SSD', 'HDD', 'USB_STICK'},
              'read_speed_mb_s': {'SSD', 'HDD', 'USB_STICK'}, 'write_speed_mb_s': {'SSD', 'HDD', 'USB_STICK'},
              'storage_connection_type': {'SSD', 'HDD', 'USB_STICK'}, 'memory_type': {'GPU', 'SSD'}}

def empty(v):
    return v is None or (isinstance(v, float) and math.isnan(v)) or v == ''

def key(attr, v):
    if attr in ('model', 'model_number'): return re.sub(r'[^a-z0-9]', '', str(v).lower())
    return str(v).strip().lower()

def vote_cat(attr, vals):
    """vals: list of (value, rid, order). Majority over canonical key; tie -> more specific (longer) value, then source order."""
    groups = defaultdict(list)
    for v, rid, o in vals: groups[key(attr, v)].append((v, rid, o))
    best = max(groups.values(), key=lambda g: (len(g), len(str(g[0][0])), -min(x[2] for x in g)))
    spell = defaultdict(int)
    for v, _, _ in best: spell[v] += 1
    rep = max(spell, key=lambda s_: (spell[s_], -min(x[2] for x in best if x[0] == s_)))
    return rep, [x[1] for x in best]

def vote_num(vals, tol=0.02):
    best = None
    for v, rid, o in vals:
        sup = [x for x in vals if abs(x[0] - v) <= tol * max(abs(v), abs(x[0]))]
        k = (len(sup), -o)
        if best is None or k > best[0]: best = (k, v, sup)
    _, v, sup = best
    return v, [x[1] for x in sup]

def main():
    norm = {}
    for i, s in enumerate(SRC):
        d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
        for o, r in enumerate(d.to_dict('records')):
            norm[str(r['id'])] = (i * 10000 + o, r)
    mem = pd.read_csv(f'{B}/submission/membership.csv', dtype=str)
    rows, prov = [], []
    for cid, g in mem.groupby('cluster_id', sort=True):
        members = sorted((norm[r] for r in g.record_id), key=lambda x: x[0])
        out = {'_id': cid, 'id': cid}
        for attr in T[1:]:
            vals = [(r[attr], str(r['id']), o) for o, r in members if not empty(r[attr])]
            if not vals:
                out[attr] = ''; continue
            if attr in NUM:
                v, src = vote_num(vals); out[attr] = fmt(v)
            elif attr in ('title', 'description'):
                v, src = vote_cat(attr, vals)
                if len(src) == 1:  # no agreement: first by source order
                    v, src = vals[0][0], [vals[0][1]]
                out[attr] = v
            else:
                v, src = vote_cat(attr, vals); out[attr] = v
            prov.append((cid, attr, '|'.join(src)))
        pt = out.get('product_type')
        for attr, ok in TYPE_ATTRS.items():
            if pt and pt not in ok and out[attr] != '':
                out[attr] = ''
                prov = [p for p in prov if not (p[0] == cid and p[1] == attr)]
        rows.append(out)
    fused = pd.DataFrame(rows, columns=['_id'] + T)
    p = f'{B}/submission/fused.csv'
    fused.to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    os.makedirs(f'{B}/submission/fusion', exist_ok=True)
    p = f'{B}/submission/fusion/provenance.csv'
    pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']).to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    print('fused rows', len(fused))

if __name__ == '__main__':
    main()
