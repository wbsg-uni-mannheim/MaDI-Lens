#!/usr/bin/env python3
"""Development-only TF-IDF index preparation; never invoked by rebuild.sh."""
import csv
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
import numpy as np
from scipy.sparse import save_npz
from sklearn.feature_extraction.text import TfidfVectorizer

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('pipeline', root/'work/pipeline.py')
pipeline = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pipeline
spec.loader.exec_module(pipeline)
attrs = list(json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties'])
records = {}
for source in pipeline.SOURCES:
    with (root/f'task/input/data/{source}.csv').open() as handle:
        records[source] = [pipeline.normalize(row, source, attrs) for row in csv.DictReader(handle)]
groups = pipeline.make_groups(records)
titles = [g.tkey for g in groups]
fingerprint = hashlib.sha256(json.dumps(titles, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(2,5), sublinear_tf=True, dtype=np.float32)
matrix = vectorizer.fit_transform(titles)
path = root/'work/blocking_index.npz'
tmp = path.with_name(path.name + '.tmp')
with tmp.open('wb') as handle:
    save_npz(handle, matrix)
os.replace(tmp, path)
pipeline.atomic_text(root/'work/blocking_index_meta.json', json.dumps({'titles_sha256': fingerprint, 'shape': list(matrix.shape), 'analyzer': 'char_wb', 'ngrams': [2,5], 'sublinear_tf': True, 'dtype': 'float32'}, indent=2))
print('Prepared cached source-title TF-IDF matrix', matrix.shape, fingerprint)
