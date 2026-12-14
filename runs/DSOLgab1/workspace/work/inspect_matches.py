import csv
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from rapidfuzz import fuzz

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('pipeline', root/'work/pipeline.py')
p = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = p
spec.loader.exec_module(p)
records = {}
for source in p.SOURCES:
    with (root/f'submission/normalization/{source}.csv').open() as handle:
        records[source] = list(csv.DictReader(handle))
groups = p.make_groups(records)
lookup = {row['id']: g for g in groups for row in g.members}
membership = {r['record_id']: r['cluster_id'] for r in csv.DictReader((root/'submission/membership.csv').open())}
labels = list(csv.DictReader((root/'work/review_labels.csv').open()))
confusion = defaultdict(int)
print('REVIEW DISAGREEMENTS')
for r in labels:
    a, b = lookup[r['id1']], lookup[r['id2']]
    score, decision = p.score_pair(a, b)
    label = r['label'] == '1'
    predicted = membership[r['id1']] == membership[r['id2']]
    confusion['TP' if label and predicted else 'FN' if label else 'FP' if predicted else 'TN'] += 1
    if label != predicted:
        print(r['id1'], r['id2'], r['label'], f'{score:.4f}', decision, a.title, ' / ', b.title)
print(dict(confusion))
# Strong metadata agreements for inspecting potential regional naming variants.
index = defaultdict(list)
for a in groups:
    if a.source == 'metacritic':
        for dev in a.devs:
            for year in a.years:
                index[a.platform, dev, year].append(a)
potential = []
seen = set()
for b in groups:
    if b.source != 'sales':
        continue
    br = b.members[0]
    bc = int(br['criticScore'])
    for dev in b.devs:
        for year in b.years:
            for a in index[b.platform, dev, year]:
                ar = a.members[0]
                if not ar['criticScore'] or abs(int(ar['criticScore'])-bc) > 1:
                    continue
                if ar['userScore'] and br['userScore'] and abs(float(ar['userScore'])-float(br['userScore'])) > .5:
                    continue
                if membership[ar['id']] == membership[br['id']]:
                    continue
                score, decision = p.score_pair(a,b)
                if score > .9:
                    continue
                pair = (ar['id'], br['id'])
                if pair in seen:
                    continue
                seen.add(pair)
                potential.append({'id1': ar['id'], 'id2': br['id'], 'title1': a.title, 'title2': b.title, 'platform': a.platform,
                    'year': str(year), 'developer': dev, 'critic1': ar['criticScore'], 'critic2': br['criticScore'],
                    'user1': ar['userScore'], 'user2': br['userScore'], 'score': f'{score:.4f}'})
p.atomic_csv(root/'work/metadata_alias_review.csv', list(potential[0]) if potential else ['id1','id2'], potential)
print('POTENTIAL ALIASES',len(potential))
for r in potential:
    print(r)
