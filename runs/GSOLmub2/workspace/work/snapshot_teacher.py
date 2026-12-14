#!/usr/bin/env python3
"""Freeze completed seed judgments from this run's own pending teacher requests.

The broker's seed table uses row indices; join them to its saved prefiltered
left CSV and the requested right CSV, and persist only source-native IDs.
This is an explicit saved snapshot, never a dependency of offline rebuild.
"""
import csv
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import ROOT, WORK, write_csv, save_json

REQUESTS = ['a2d9c4720489', 'ca8cbc4293dd', 'bec35b1644c6', '37219b77ad10', 'd65c79256dd2', 'e7788e3e8f23']
rows = []
summary = {}
for rid in REQUESTS:
    request = json.loads((WORK / 'adl/requests' / (rid + '.json')).read_text())
    run_dirs = list((WORK / 'adl/runs').glob('*-' + rid))
    if len(run_dirs) != 1:
        continue
    run_dir = run_dirs[0]
    seed = run_dir / 'seed_labels_internal.csv'
    if not seed.exists():
        continue
    left = list(csv.DictReader((run_dir / 'prefiltered_left.csv').open()))
    right_path = Path(request['right_csv'])
    if not right_path.is_absolute():
        right_path = ROOT / right_path
    right = list(csv.DictReader(right_path.open()))
    lid = request['left_schema_map']['id']
    ridcol = request['right_schema_map']['id']
    n, pos = 0, 0
    for r in csv.DictReader(seed.open()):
        if r.get('label') not in ['TRUE', 'FALSE', '1', '0']:
            continue
        i, j = int(r['id1'].split(':')[-1]), int(r['id2'].split(':')[-1])
        if not (0 <= i < len(left) and 0 <= j < len(right)):
            raise ValueError('Teacher seed row-index alignment failed')
        label = int(r['label'] in ['TRUE', '1'])
        rows.append({'id1': left[i][lid], 'id2': right[j][ridcol], 'label': label, 'request_id': rid})
        n += 1
        pos += label
    summary[rid] = {'seed_judgments_snapshotted': n, 'positive': pos, 'request_still_pending': not (WORK / 'adl/responses' / (rid + '.json')).exists(), 'index_join': 'prefiltered_left.csv row index; requested right CSV row index'}
write_csv(WORK / 'teacher_seed_snapshot.csv', ['id1', 'id2', 'label', 'request_id'], rows)
save_json(WORK / 'teacher_seed_snapshot_info.json', summary)
print(json.dumps(summary, indent=2))
