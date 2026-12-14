#!/usr/bin/env python3
"""Fit a matcher from this run's requested teacher judgments, not benchmark labels."""
import csv
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
import numpy as np
from catboost import CatBoostClassifier
from sklearn.metrics import precision_recall_fscore_support, average_precision_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import ROOT, WORK, FEATURES, normalize, features, lexical_matrix, embedding_matrix, save_json, write_csv

REQUESTS = ['a2d9c4720489', 'ca8cbc4293dd', 'bec35b1644c6', '37219b77ad10', 'd65c79256dd2', 'e7788e3e8f23']


def metrics(y, s, threshold):
    p, r, f, _ = precision_recall_fscore_support(y, s >= threshold, average='binary', zero_division=0)
    return {'threshold': float(threshold), 'precision': float(p), 'recall': float(r), 'f1': float(f), 'predicted_positive': int((s >= threshold).sum())}


def main():
    records, by_source = normalize()
    ids = {r['id']: i for i, r in enumerate(records)}
    labels = {}
    origins = {}
    paths = []
    for request in REQUESTS:
        response = WORK / 'adl/responses' / (request + '.json')
        if not response.exists():
            continue
        res = json.loads(response.read_text())
        if not res.get('ok'):
            continue
        p = Path(res['labels_csv'])
        if not p.is_absolute():
            p = ROOT / p
        paths.append(str(p.relative_to(ROOT)))
        for r in csv.DictReader(p.open()):
            if r['id1'] not in ids or r['id2'] not in ids:
                continue
            i, j = sorted((ids[r['id1']], ids[r['id2']]))
            label = int(str(r['label']).casefold() in ['true', '1', 'yes'])
            if (i, j) in labels and labels[(i, j)] != label:
                raise ValueError('Contradictory repeated teacher label')
            labels[(i, j)] = label
            origins[(i, j)] = request
    seed_snapshot = WORK / 'teacher_seed_snapshot.csv'
    if seed_snapshot.exists():
        paths.append(str(seed_snapshot.relative_to(ROOT)))
        for r in csv.DictReader(seed_snapshot.open()):
            pair = tuple(sorted((ids[r['id1']], ids[r['id2']])))
            if pair not in labels:
                labels[pair] = int(r['label'])
                origins[pair] = r['request_id'] + ':completed_seed_snapshot'
    teacher_pairs = set(labels)
    manual_path = WORK / 'manual_labels.csv'
    if manual_path.exists():
        for r in csv.DictReader(manual_path.open()):
            pair = tuple(sorted((ids[r['id1']], ids[r['id2']])))
            if pair not in labels:
                labels[pair] = int(r['label'])
                origins[pair] = 'own_manual_review'
    if len(labels) < 50 or sum(labels.values()) < 10:
        raise RuntimeError(f'Insufficient generated labels yet: {len(labels)} total / {sum(labels.values())} positive')
    label_pairs = np.array(sorted(labels), dtype=np.int32)
    y = np.array([labels[tuple(p)] for p in label_pairs], dtype=np.int8)
    pairs = np.load(WORK / 'candidate_indices.npy')
    x = np.load(WORK / 'features.npz')['x']
    pair_lookup = {(int(i), int(j)): n for n, (i, j) in enumerate(pairs)}
    xlabels = np.empty((len(label_pairs), x.shape[1]), dtype=np.float32)
    extra, extra_indices = [], []
    for n, p in enumerate(label_pairs):
        if tuple(p) in pair_lookup:
            xlabels[n] = x[pair_lookup[tuple(p)]]
        else:
            extra.append(p)
            extra_indices.append(n)
    if extra:
        _, titlemat, artistmat = lexical_matrix(records)
        emb = embedding_matrix(by_source)
        xlabels[extra_indices] = features(records, np.array(extra), emb, titlemat, artistmat)
    np.savez_compressed(WORK / 'labeled_features.npz', x=xlabels, y=y, pairs=label_pairs)
    # Split by the smaller-source record, so its alternatives cannot leak across splits.
    def split_record(pair):
        i, j = pair
        if len(by_source[records[i]['source']]) <= len(by_source[records[j]['source']]):
            return records[i]['id']
        return records[j]['id']
    val = np.array([int(hashlib.sha256(('music-val-v1:' + split_record(p)).encode()).hexdigest()[:8], 16) % 5 == 0 for p in label_pairs])
    for name, mask in [('train', ~val), ('val', val)]:
        write_csv(WORK / ('labels_' + name + '.csv'), ['id1', 'id2', 'label'],
                  ({'id1': records[i]['id'], 'id2': records[j]['id'], 'label': int(l)} for (i, j), l in zip(label_pairs[mask], y[mask])))
    # Low-weight, explicitly self-judged examples cover easy regions which an
    # active-learning committee deliberately under-samples. They are not truth.
    rng = np.random.default_rng(171)
    col = {c: x[:, k] for k, c in enumerate(FEATURES)}
    artist = np.maximum(col['artist_token_sort'], col['artist_alignment'])
    title = np.maximum(col['title_ratio'], col['title_token_sort'])
    catalog_conflict = (col['pair_dm'] == 1) & (((col['country_present'] == 1) & (col['country_compatible'] == 0)) | ((col['dates_present'] == 1) & (col['year_difference'] >= 3)))
    strong_pos = ((title >= .93) & (artist >= .9) & (col['track_f1'] >= .85) & (col['track_min_count'] >= 2)) | ((title >= .8) & (artist >= .75) & (col['track_f1'] >= .95) & (col['track_min_count'] >= 3)) | ((title >= .98) & (artist >= .94) & (col['tracks_present'] == 0))
    strong_pos |= (title >= .93) & (artist >= .75) & (col['track_base_f1'] >= .75) & (col['track_base_overlap'] >= .9) & (col['track_base_min_count'] >= 4) & (col['title_live_conflict'] == 0) & (col['title_extended_conflict'] == 0) & (col['title_remix_conflict'] == 0)
    strong_pos |= (title >= .95) & (col['track_f1'] >= .95) & (col['informative_shared_tracks'] >= 3)
    performance_conflict = ((col['title_tribute_conflict'] == 1) & (artist < .75) & (col['track_base_f1'] >= .7)) | ((col['title_live_conflict'] == 1) & (artist >= .75) & (col['title_token_set'] >= .8) & ((col['track_live_conflict'] == 1) | ((col['track_base_min_count'] >= 3) & (col['track_f1'] < .8)))) | ((col['title_extended_conflict'] == 1) & (artist >= .75) & (col['title_token_set'] >= .8) & (col['tracks_present'] == 1) & (col['track_count_difference'] >= 3) & (col['track_f1'] < .8))
    numbered_issue_conflict = (col['title_numeric_conflict'] == 1) & (artist >= .8) & (title >= .8)
    different_compilation = (artist >= .8) & (title < .5) & (col['title_token_set'] < .65) & (col['track_intersection'] >= 2) & (col['track_f1'] < .8) & (col['track_base_f1'] < .9)
    redundant_single = (title >= .95) & (artist < .5) & (col['artist_token_set'] < .5) & (col['single_track_title_redundancy'] == 1)
    strong_pos &= ~(catalog_conflict | performance_conflict | different_compilation | redundant_single | numbered_issue_conflict)
    nonmatch = ((col['title_token_set'] < .3) & (col['artist_token_set'] < .3) & (col['track_intersection'] == 0))
    different_artist = (title >= .95) & (col['artist_token_set'] < .5) & (artist < .7) & (col['non_title_shared_tracks'] == 0)
    different_title = (artist >= .85) & (col['title_token_set'] < .5) & (title < .55) & (col['track_intersection'] == 0) & (col['track_base_overlap'] < .2)
    different_program = (title >= .85) & (artist >= .8) & (col['tracks_present'] == 1) & (col['track_overlap'] < .2) & (col['track_token_jaccard'] < .35) & (col['track_max_count'] >= 4)
    def held_out(pair):
        return int(hashlib.sha256(('music-val-v1:' + split_record(pair)).encode()).hexdigest()[:8], 16) % 5 == 0
    weak_rows, weak_labels, weak_categories = [], [], []
    weak_seen = set()
    for category, mask, label, count in [('high_evidence_positive', strong_pos, 1, 3200), ('catalog_issue_conflict', catalog_conflict & (title >= .7) & (artist >= .6), 0, 1000), ('different_performance_or_extended_issue', performance_conflict, 0, 700), ('different_numbered_issue', numbered_issue_conflict, 0, 400), ('different_compilation', different_compilation, 0, 400), ('same_single_title_different_artist', redundant_single, 0, 700), ('different_track_program', different_program, 0, 400), ('different_artist', different_artist, 0, 1000), ('same_artist_different_title', different_title, 0, 2400), ('obvious_lexical_nonmatch', nonmatch, 0, 1500)]:
        pool = np.flatnonzero(mask & (~strong_pos if label == 0 else True))
        pool = rng.choice(pool, min(len(pool), count * 3), replace=False)
        chosen = [int(n) for n in pool if int(n) not in weak_seen and tuple(pairs[n]) not in labels and not held_out(pairs[n])][:count]
        weak_seen.update(chosen)
        weak_rows.extend(chosen)
        weak_labels.extend([label] * len(chosen))
        weak_categories.extend([category] * len(chosen))
    weak_rows = np.array(weak_rows, dtype=np.int32)
    weak_labels = np.array(weak_labels, dtype=np.int8)
    write_csv(WORK / 'labels_weak_train.csv', ['id1', 'id2', 'label', 'category'], ({'id1': records[pairs[n, 0]]['id'], 'id2': records[pairs[n, 1]]['id'], 'label': int(l), 'category': c} for n, l, c in zip(weak_rows, weak_labels, weak_categories)))
    xtrain = np.vstack([xlabels[~val], x[weak_rows]])
    ytrain = np.concatenate([y[~val], weak_labels])
    label_weights = np.array([3. if origins[tuple(p)] == 'own_manual_review' else 1. for p in label_pairs])
    weights = np.concatenate([label_weights[~val], np.full(len(weak_rows), .15)])
    model = CatBoostClassifier(iterations=1400, depth=6, learning_rate=.035, l2_leaf_reg=7,
                               loss_function='Logloss', eval_metric='Logloss', random_seed=171,
                               thread_count=6, verbose=100, allow_writing_files=False)
    model.fit(xtrain, ytrain, sample_weight=weights, eval_set=(xlabels[val], y[val]), early_stopping_rounds=140)
    prob = model.predict_proba(xlabels[val])[:, 1]
    sweep = [metrics(y[val], prob, t) for t in np.arange(.10, .951, .025)]
    # Maximize validation F1; choose the more precise threshold when F1 is tied.
    best = max(sweep, key=lambda m: (m['f1'], m['precision'], -abs(m['threshold'] - .5)))
    threshold = best['threshold']
    model.save_model(str(WORK / 'matcher.cbm'))
    info = {'method': 'CatBoost classifier over interpretable pair features, CPU; fitted only on training split',
            'teacher_request_ids': REQUESTS, 'teacher_label_files': paths, 'teacher_labels': len(teacher_pairs), 'teacher_positives': sum(labels[p] for p in teacher_pairs),
            'own_manually_reviewed_labels_used': sum(origin == 'own_manual_review' for origin in origins.values()), 'all_nonweak_labels': len(y),
            'train_labels': int((~val).sum()), 'train_positives': int(y[~val].sum()), 'val_labels': int(val.sum()), 'val_positives': int(y[val].sum()),
            'split': 'deterministic 80/20 hash of smaller-source native record ID, separating alternatives',
            'self_judged_weak_training_examples': len(weak_rows), 'weak_training_positives': int(weak_labels.sum()), 'weak_example_weight': .15, 'manual_example_weight': 3.,
            'threshold': threshold, 'threshold_selection': 'maximize F1 on our generated-label validation split; precision then proximity to 0.5 break ties',
            'validation_metrics': best, 'validation_average_precision': float(average_precision_score(y[val], prob)),
            'iterations': model.tree_count_, 'feature_importance': {FEATURES[k]: float(v) for k, v in enumerate(model.feature_importances_)},
            'labeled_positive_block_retention': float(sum(tuple(p) in pair_lookup for p in label_pairs[y == 1]) / max(1, (y == 1).sum())),
            'caution': 'All labels are generated judgments, including our manual reviews and low-weight rule labels. Validation excludes weak labels but is selected and not independent benchmark ground truth; recall is optimistic.'}
    bypair = {}
    valpairs = label_pairs[val]
    for a, b in [('discogs', 'lastfm'), ('discogs', 'musicbrainz'), ('lastfm', 'musicbrainz')]:
        mask = np.array([records[i]['source'] == a and records[j]['source'] == b for i, j in valpairs])
        if mask.sum():
            bypair[a + ':' + b] = {'n': int(mask.sum()), 'positives': int(y[val][mask].sum()), **metrics(y[val][mask], prob[mask], threshold)}
    info['validation_by_source_pair'] = bypair
    save_json(WORK / 'model_info.json', info)
    save_json(WORK / 'threshold_sweep.json', sweep)
    write_csv(WORK / 'validation_predictions.csv', ['id1', 'id2', 'label', 'score', 'decision'],
              ({'id1': records[i]['id'], 'id2': records[j]['id'], 'label': int(l), 'score': f'{float(s):.8f}', 'decision': int(s >= threshold)} for (i, j), l, s in zip(valpairs, y[val], prob)))
    print(json.dumps(info, indent=2))


if __name__ == '__main__':
    main()
