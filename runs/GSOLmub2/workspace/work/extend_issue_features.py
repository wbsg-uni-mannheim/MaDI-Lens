#!/usr/bin/env python3
"""Append base-program size and explicit numeric issue contrasts to saved features."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import WORK, ATTRS, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json

records, by_source = normalize()
pairs = np.load(WORK / 'candidate_indices.npy')
with np.load(WORK / 'features.npz') as previous:
    assert previous['features'].tolist() == FEATURES[:-2]
    xold = previous['x']
counts = np.array([len(r['track_base_set']) for r in records])
numbers = [r['title_numbers'] for r in records]
numeric_conflict = np.fromiter((int(bool(numbers[i] and numbers[j] and not (numbers[i] & numbers[j]))) for i, j in pairs), dtype='float32', count=len(pairs))
x = np.column_stack([xold, np.minimum(counts[pairs[:, 0]], counts[pairs[:, 1]]), numeric_conflict]).astype('float32')
rng = np.random.default_rng(1971)
selected = rng.choice(len(pairs), 64, replace=False)
_, titlemat, artistmat = lexical_matrix(records)
emb = embedding_matrix(by_source)
fresh = features(records, pairs[selected], emb, titlemat, artistmat)
assert np.allclose(x[selected], fresh, atol=1e-6)
tmp = WORK / 'features.npz.tmp'
with tmp.open('wb') as f:
    np.savez(f, x=x, features=np.array(FEATURES))
tmp.replace(WORK / 'features.npz')
fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
(WORK / 'feature_fingerprint.txt').write_text(fingerprint + '\n')
save_json(WORK / 'issue_feature_extension_audit.json', {'appended_features': FEATURES[-2:], 'candidates': len(pairs), 'checked_against_full_feature_function': len(selected), 'maximum_absolute_difference': float(np.abs(x[selected] - fresh).max()), 'fingerprint': fingerprint})
print('Extended and verified', x.shape, flush=True)
