"""Stage 2: blocking — cross-source candidate generation.

Methods (union, deduplicated):
  1. exact normalized-name key
  2. sorted-token key (handles word reordering)
  3. first-token + first-2-token keys
  4. embedding nearest neighbors (cosine >= 0.55, top 12 per record)
Only cross-source pairs are kept (matching is cross-source by contract).
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SUB, norm_name, read_csv, write_csv

WORK = os.path.dirname(os.path.abspath(__file__))
SOURCES = ['dbpedia', 'forbes', 'fullcontact']

def load_normalized():
    with open(os.path.join(WORK, 'normalized.json'), encoding='utf-8') as fh:
        return json.load(fh)

def keys_for(name, nkey):
    ks = set()
    if not nkey:
        return ks
    toks = sorted(nkey.split())
    ks.add('E|' + ' '.join(toks))
    if len(toks) > 1:
        ks.add('S|' + '|'.join(toks))
    for t in toks[:4]:
        ks.add('T|' + t)
    return ks

def main():
    norm = load_normalized()
    pairs = set()
    for i, s1 in enumerate(SOURCES):
        for s2 in SOURCES[i + 1:]:
            r1 = norm[s1]; r2 = norm[s2]
            # 1-3: shared key blocks
            blocks = {}
            for src, recs in ((s1, r1), (s2, r2)):
                for rid, v in recs.items():
                    for k in keys_for(v.get('name', ''), norm_name(v.get('name', ''))):
                        blocks.setdefault(k, {}).setdefault(src, []).append(rid)
            n = 0
            for k, b in blocks.items():
                if len(b) == 2 and max(len(b[s1]), len(b[s2])) <= 30:
                    for a in b[s1]:
                        for c in b[s2]:
                            pairs.add((a, c) if a < c else (c, a))
                    n += 1
            print(f'{s1}-{s2}: block pairs after keys {len(pairs)}')
    # 4: embedding NN
    ids = {}
    embs = {}
    for s in SOURCES:
        rows = read_csv(f'task/input/data/{s}.csv')
        idc = {'dbpedia': 'entity_uri', 'forbes': 'forbes_url', 'fullcontact': 'Attribute_1'}[s]
        ids[s] = [r[idc] for r in rows]
        embs[s] = np.load(os.path.join(WORK, 'emb', s + '.npy'))
    for s1, s2 in (('forbes', 'dbpedia'), ('fullcontact', 'dbpedia'), ('fullcontact', 'forbes')):
        A = embs[s1] / np.linalg.norm(embs[s1], axis=1, keepdims=True)
        B = embs[s2] / np.linalg.norm(embs[s2], axis=1, keepdims=True)
        sim = A @ B.T
        for i in range(sim.shape[0]):
            row = sim[i]
            idx = np.argpartition(-row, 12)[:12]
            for j in idx:
                if row[j] >= 0.55:
                    a, c = ids[s1][i], ids[s2][j]
                    pairs.add((a, c) if a < c else (c, a))
        print(f'{s1}-{s2}: pairs after emb {len(pairs)}')
    os.makedirs(os.path.join(SUB, 'blocking'), exist_ok=True)
    write_csv(os.path.join(SUB, 'blocking', 'candidates.csv'),
              ['id1', 'id2'], sorted(pairs))
    print('total candidate pairs:', len(pairs))
    # coverage diagnostic: records with zero candidates
    seen = set()
    for a, b in pairs:
        seen.add(a); seen.add(b)
    for s in SOURCES:
        tot = len(norm[s])
        z = sum(1 for rid in norm[s] if rid not in seen)
        print(f'{s}: {tot} records, {z} zero-candidate ({z / tot:.1%})')

if __name__ == '__main__':
    main()
