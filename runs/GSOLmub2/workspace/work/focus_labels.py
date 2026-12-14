#!/usr/bin/env python3
"""Prepare source-rich, likely-overlap subsets for teacher label requests."""
import csv
import itertools
from pathlib import Path
import random
import sys
from collections import defaultdict
import numpy as np
from rapidfuzz import fuzz
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import ROOT, WORK, SOURCES, MAP, key, artist_clean, title_clean, write_csv

raw = {}
comparable = {}
for s in SOURCES:
    raw[s] = list(csv.DictReader((ROOT / 'task/input/data' / (s + '.csv')).open()))
    inv = {v: k for k, v in MAP[s].items()}
    comparable[s] = [(key(title_clean(r[inv['name']], artist_clean(r[inv['artist']], s), s)), key(artist_clean(r[inv['artist']], s))) for r in raw[s]]
for left, right in [('musicbrainz', 'lastfm'), ('musicbrainz', 'discogs'), ('lastfm', 'discogs')]:
    titles = defaultdict(list)
    for n, (t, a) in enumerate(comparable[right]):
        titles[t].append((n, a))
    strong, moderate = [], []
    for n, (t, a) in enumerate(comparable[left]):
        matches = titles.get(t, [])
        similarity = max([fuzz.token_set_ratio(a, b) / 100 for _, b in matches], default=0)
        if similarity >= .8:
            strong.append(n)
        elif similarity >= .5:
            moderate.append(n)
    rng = random.Random(171)
    chosen = sorted(rng.sample(strong, min(800, len(strong))) + rng.sample(moderate, min(200, len(moderate))))
    path = WORK / 'label_inputs' / (left + '_for_' + right + '.csv')
    write_csv(path, list(raw[left][0]), [raw[left][i] for i in chosen])
    full = np.load(WORK / 'emb' / (left + '.npy'))
    np.save(WORK / 'emb' / (left + '_for_' + right + '.npy'), full[chosen])
    print(path.relative_to(ROOT), 'rows', len(chosen), 'strong_pool', len(strong), 'moderate_pool', len(moderate))
