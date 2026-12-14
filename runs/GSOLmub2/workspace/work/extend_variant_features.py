#!/usr/bin/env python3
"""Extend this run's cached pair matrix with deterministic issue-variant features."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import WORK, ATTRS, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json

records, by_source = normalize()
pairs = np.load(WORK / 'candidate_indices.npy')
with np.load(WORK / 'features.npz') as previous:
    old_names = previous['features'].tolist()
    xold = previous['x']
assert old_names == FEATURES[:-5]
flags = np.array([r['title_flags'] for r in records])
live = np.array([r['live_track_fraction'] for r in records])
extra = np.column_stack([flags[pairs[:, 0]] != flags[pairs[:, 1]], np.abs(live[pairs[:, 0]] - live[pairs[:, 1]]) >= .7]).astype('float32')
x = np.column_stack([xold, extra])
# Verify the optimized extension against the ordinary full feature builder.
rng = np.random.default_rng(971)
selected = rng.choice(len(pairs), 64, replace=False)
_, titlemat, artistmat = lexical_matrix(records)
emb = embedding_matrix(by_source)
fresh = features(records, pairs[selected], emb, titlemat, artistmat)
assert np.allclose(x[selected], fresh, atol=1e-6)
tmp = WORK / 'features.npz.tmp'
with tmp.open('wb') as f:
    np.savez_compressed(f, x=x, features=np.array(FEATURES))
tmp.replace(WORK / 'features.npz')
fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
(WORK / 'feature_fingerprint.txt').write_text(fingerprint + '\n')
save_json(WORK / 'feature_extension_audit.json', {'appended_features': FEATURES[-5:], 'candidates': len(pairs), 'checked_against_full_feature_function': len(selected), 'maximum_absolute_difference': float(np.abs(x[selected] - fresh).max()), 'fingerprint': fingerprint})
print('Extended and verified', x.shape)
