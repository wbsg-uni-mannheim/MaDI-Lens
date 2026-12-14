"""Stage 4: clustering (greedy constrained union-find) + fusion.

Clustering: accepted edges (decision=1) processed score-descending; an edge is
rejected if merging would put two records of the same source in one cluster
(each source holds one row per company).
Fusion: deterministic per-attribute resolvers with source-priority tie-breaks
(dbpedia names, forbes industry/financials, fullcontact contact/date fields),
majority votes for categorical fields, set-union for keypeople.
"""
import csv, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SUB, write_csv, read_csv

WORK = os.path.dirname(os.path.abspath(__file__))
TARGET_COLS = ['id', 'name', 'founded', 'country', 'city', 'industry',
               'assets', 'revenue', 'keypeople']
PRIORITY = {'name': ['dbpedia', 'forbes', 'fullcontact'],
            'founded': ['fullcontact', 'dbpedia'],
            'country': ['fullcontact', 'dbpedia', 'forbes'],
            'city': ['fullcontact', 'dbpedia'],
            'industry': ['forbes', 'dbpedia'],
            'assets': ['forbes', 'dbpedia'],
            'revenue': ['forbes', 'dbpedia']}

def cluster(scored):
    edges = [(float(r['score']), r['id1'], r['id2'])
             for r in scored if r['decision'] == '1']
    edges.sort(reverse=True)
    parent = {}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def members(x):
        root = find(x)
        return {r for r, p in root_members.items() if p == root}
    root_members = {}
    accepted = []
    for s, a, b in edges:
        if a not in parent:
            parent[a] = a; root_members[a] = {a}
        if b not in parent:
            parent[b] = b; root_members[b] = {b}
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        ma, mb = root_members[ra], root_members[rb]
        srcs = {}
        for m in ma | mb:
            srcs.setdefault(SRC[m], set()).add(m)
        if any(len(v) > 1 for v in srcs.values()):
            continue  # one row per company per source
        merged = ma | mb
        root_members[ra] = merged
        del root_members[rb]
        parent[rb] = ra
        accepted.append((a, b, s))
    clusters = {}
    for root, mem in root_members.items():
        clusters[root] = mem
    membership = []
    for root, mem in clusters.items():
        for m in sorted(mem):
            membership.append((m, SRC[m], ''))
    return accepted, clusters, membership

def fuse(clusters):
    with open(os.path.join(WORK, 'normalized.json'), encoding='utf-8') as fh:
        raw = json.load(fh)
    norm = {s: recs for s, recs in raw.items()}
    rows, membership, prov = [], [], []
    for cid, (root, mem) in enumerate(sorted(clusters.items(), key=lambda kv: sorted(kv[1]))):
        eid = f'ent-{cid:05d}'
        srcs = {m: SRC[m] for m in mem}
        vals = {}
        for attr in TARGET_COLS:
            if attr == 'keypeople':
                vals[attr] = []
                for m in sorted(mem):
                    vals[attr].extend(norm[srcs[m]][m]['keypeople'])
                seen, kp = set(), []
                for p in vals[attr]:
                    k = p.casefold()
                    if k not in seen:
                        seen.add(k); kp.append(p)
                vals[attr] = kp
                continue
            if attr == 'id':
                pri = ['fullcontact', 'forbes', 'dbpedia']
            else:
                pri = PRIORITY.get(attr, list(PRIORITY))
            cands = []
            for s in pri:
                for m in sorted(mem):
                    if srcs[m] == s:
                        v = norm[s][m].get(attr)
                        if v not in (None, '', []):
                            cands.append(v)
            if attr in ('founded', 'country', 'city', 'industry'):
                votes, best_rank = {}, {}
                for s in pri:
                    for m in sorted(mem):
                        if srcs[m] != s:
                            continue
                        v = norm[s][m].get(attr)
                        if v in (None, '', []):
                            continue
                        votes[v] = votes.get(v, 0) + 1
                        best_rank.setdefault(v, pri.index(s))
                if votes:
                    vals[attr] = max(votes, key=lambda v: (votes[v], -best_rank[v]))
                else:
                    vals[attr] = ''
            else:
                vals[attr] = cands[0] if cands else ('' if attr == 'name' else None)
        # serialize
        row = {'_id': eid}
        row['id'] = vals['id'] or eid
        row['name'] = vals['name']
        row['founded'] = vals['founded'] or ''
        row['country'] = vals['country'] or ''
        row['city'] = vals['city'] or ''
        row['industry'] = vals['industry'] or ''
        row['assets'] = vals['assets'] if vals['assets'] is not None else ''
        row['revenue'] = vals['revenue'] if vals['revenue'] is not None else ''
        row['keypeople'] = json.dumps(vals['keypeople'], ensure_ascii=False) if vals['keypeople'] else ''
        rows.append(row)
        for m in sorted(mem):
            membership.append((m, SRC[m], eid))
        for attr in TARGET_COLS + ['name']:
            if attr == 'keypeople':
                contributors = [m for m in sorted(mem) if norm[srcs[m]][m]['keypeople']]
            else:
                contributors = [m for m in sorted(mem)
                                if norm[srcs[m]][m].get(attr) not in (None, '', [])]
            if contributors:
                prov.append((eid, attr, '|'.join(contributors)))
    return rows, membership, prov

def main():
    global SRC
    with open(os.path.join(WORK, 'normalized.json'), encoding='utf-8') as fh:
        raw = json.load(fh)
    SRC = {}
    for s, recs in raw.items():
        for rid in recs:
            SRC[rid] = s
    scored = read_csv(os.path.join(SUB, 'matching', 'scored_pairs.csv'))
    accepted, clusters, membership = cluster(scored)
    # unmatched records become singleton entities
    clustered = set()
    for mem in clusters.values():
        clustered |= mem
    for rid, s in SRC.items():
        if rid not in clustered:
            clusters[rid] = {rid}
            membership.append((rid, s, ''))
    print(f'clusters: {len(clusters)} (from {len(SRC)} records), accepted edges: {len(accepted)}')
    sizes = {}
    for mem in clusters.values():
        sizes[len(mem)] = sizes.get(len(mem), 0) + 1
    print('cluster sizes:', dict(sorted(sizes.items())))
    write_csv(os.path.join(SUB, 'correspondences.csv'), ['id1', 'id2', 'score'],
              [[a, b, f'{s:.4f}'] for a, b, s in accepted])
    rows, membership, prov = fuse(clusters)
    header = ['_id'] + TARGET_COLS
    write_csv(os.path.join(SUB, 'fused.csv'), header,
              [[r[c] for c in header] for r in rows])
    write_csv(os.path.join(SUB, 'membership.csv'), ['record_id', 'source', 'cluster_id'],
              sorted(membership))
    write_csv(os.path.join(SUB, 'fusion', 'provenance.csv'),
              ['_id', 'attribute', 'record_ids'], prov)
    # multi-source sample check
    multi = [r for r in rows if len(r['_id'] or '') >= 0]
    print('fused rows:', len(rows))

if __name__ == '__main__':
    main()
