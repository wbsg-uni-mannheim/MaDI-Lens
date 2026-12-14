#!/usr/bin/env python3
"""Check cached features against fresh computation on reviewed edge cases."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import WORK, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json

records, by_source = normalize()
ids = {r['id']: i for i, r in enumerate(records)}
pairs = np.load(WORK / 'candidate_indices.npy')
cache = np.load(WORK / 'features.npz')
assert cache['features'].tolist() == FEATURES
x = cache['x']
examples = [('discogs_76197', 'lastFM_35433'), ('discogs_26337', 'lastFM_14101'),
            ('discogs_20083', 'lastFM_69792'), ('discogs_48213', 'lastFM_22709'),
            ('discogs_58596', 'mbrainz_12753'), ('discogs_10850', 'lastFM_27337'),
            ('discogs_194367', 'lastFM_63348'), ('lastFM_59417', 'mbrainz_23422')]
indices = []
for a, b in examples:
    i, j = sorted((ids[a], ids[b]))
    found = np.flatnonzero((pairs[:, 0] == i) & (pairs[:, 1] == j))
    assert len(found) == 1
    indices.append(int(found[0]))
_, titlemat, artistmat = lexical_matrix(records)
emb = embedding_matrix(by_source)
fresh = features(records, pairs[indices], emb, titlemat, artistmat)
assert np.allclose(x[indices], fresh, atol=1e-6)
assert fresh[0, FEATURES.index('title_numeric_conflict')] == 1
assert fresh[2, FEATURES.index('track_base_min_count')] == 7
assert fresh[2, FEATURES.index('track_intersection')] == 0
assert fresh[2, FEATURES.index('track_base_overlap')] == 1
save_json(WORK / 'targeted_feature_cache_check.json', {'ok': True, 'reviewed_pairs_checked': len(indices), 'feature_count': len(FEATURES), 'maximum_absolute_difference': float(np.abs(x[indices] - fresh).max())})
print('Targeted feature-cache consistency checks passed.')
