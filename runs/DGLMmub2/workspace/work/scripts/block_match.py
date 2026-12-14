#!/usr/bin/env python
"""Stage 2: blocking + pair scoring + clustering (cross-source only)."""
import csv
import json
import os
import re
import sys
import unicodedata

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUB = os.path.join(WS, 'submission')

STOP = {'the', 'a', 'an', 'and', 'of', 'de', 'da', 'di', 'le', 'la', 'el'}


def fix_mojibake(s):
    if 'â' in s or 'Ã' in s or 'Â' in s:
        try:
            fixed = s.encode('latin-1', 'ignore').decode('utf-8', 'ignore')
            if len(fixed) >= 1:
                s = fixed
        except Exception:
            pass
    return s


def stem(t):
    for suf in ("'s", "s"):
        if t.endswith(suf) and len(t) > 3:
            t = t[:-len(suf)]
            break
    return t


def toks(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return [stem(t) for t in re.split(r'[^0-9a-z]+', s.lower()) if t]


def key_toks(s):
    return frozenset(t for t in toks(s) if t not in STOP)


def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def load_norm(name):
    with open(os.path.join(SUB, 'normalization', name + '.csv'),
              newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r['tt'] = key_toks(r['name'])
        r['at'] = key_toks(r['artist'])
        try:
            tr = json.loads(r['tracks'])
            r['tr'] = {fix_mojibake(t.strip().lower()) for t in tr}
        except Exception:
            r['tr'] = set()
        r['src'] = name
    return rows


def block(records):
    blocks = {}
    for r in records:
        tk = ' '.join(sorted(r['tt']))
        ak = ' '.join(sorted(r['at']))
        if tk and ak:
            blocks.setdefault(('ta', tk, ak), []).append(r['record_id'])
        if ak and r['tt']:
            blocks.setdefault(('a', ak, sorted(r['tt'])[0]), []).append(r['record_id'])
        if tk:
            blocks.setdefault(('t', tk, ''), []).append(r['record_id'])
    pairs = set()
    for k, ids in blocks.items():
        if k[0] == 't' and len(ids) > 150:
            continue  # title-only blocks only for reasonably specific titles
        if len(ids) > 2000:
            continue
        ids = sorted(ids)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                pairs.add((ids[i], ids[j]))
    return pairs


def score(a, b):
    ts = jac(a['tt'], b['tt'])
    asim = jac(a['at'], b['at'])
    # fallback fuzzy string similarity for title/artist
    import difflib
    ts = max(ts, difflib.SequenceMatcher(
        None, ''.join(sorted(a['tt'])), ''.join(sorted(b['tt']))).ratio())
    asim = max(asim, difflib.SequenceMatcher(
        None, ''.join(sorted(a['at'])), ''.join(sorted(b['at']))).ratio())

    tr = None
    if a['tr'] or b['tr']:
        tr = jac(a['tr'], b['tr'])
        # one tracklist may be a subset of the other (truncated lists)
        if a['tr'] and b['tr'] and (a['tr'] <= b['tr'] or b['tr'] <= a['tr']):
            tr = max(tr, 0.9)

    da, db = a['duration'], b['duration']
    dok = None
    if da and db:
        x, y = int(da), int(db)
        dok = 1.0 if abs(x - y) <= max(30, 0.15 * max(x, y)) else 0.0

    # edition words present in one title but not the other -> different issue
    EDITION = {'live', 'deluxe', 'remastered', 'remaster', 'edition', 'limited',
               'bonus', 'cd1', 'cd2', 'disc1', 'disc2', 'reissue', 'expanded',
               'remix', 'remixes', 'special', 'unplugged', 'explicit', 'clean'}
    extra_a, extra_b = a['tt'] - b['tt'], b['tt'] - a['tt']
    edition_conflict = bool((extra_a & EDITION and not extra_b)
                            or (extra_b & EDITION and not extra_a))

    ya, yb = a['release-date'][:4], b['release-date'][:4]
    date_conflict = bool(ya and yb and ya != yb)

    s = 0.45 * ts + 0.25 * asim
    if tr is not None:
        s += 0.20 * tr
    else:
        s += 0.10
    if dok is not None:
        s += 0.08 * dok
    else:
        s += 0.04
    if edition_conflict:
        s -= 0.15
    if date_conflict:
        s -= 0.25
    s = max(0.0, min(1.0, s))

    decision = 0
    if ts >= 0.85 and asim >= 0.75 and not date_conflict and not edition_conflict:
        if tr is None or tr >= 0.5 or dok == 1.0 or dok is None:
            decision = 1
        elif dok == 0.0:
            # both durations known and far apart: only strong track agreement
            # can still indicate the same issue
            decision = 1 if tr >= 0.4 else 0
        else:
            decision = 1
    return s, decision, ts, asim


def main():
    recs = []
    for src in ('discogs', 'lastfm', 'musicbrainz'):
        recs += load_norm(src)
    by_id = {r['record_id']: r for r in recs}

    pairs = block(recs)
    # keep only cross-source pairs
    pairs = [(i, j) for (i, j) in pairs
             if by_id[i]['src'] != by_id[j]['src']]
    pairs.sort()

    tmp = os.path.join(SUB, 'blocking', 'candidates.csv') + '.tmp'
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2'])
        w.writerows(pairs)
    os.replace(tmp, os.path.join(SUB, 'blocking', 'candidates.csv'))

    os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
    tmp = os.path.join(SUB, 'matching', 'scored_pairs.csv') + '.tmp'
    accepted = []
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score', 'decision'])
        for i, j in pairs:
            s, d, _, _ = score(by_id[i], by_id[j])
            w.writerow([i, j, f'{s:.4f}', d])
            if d == 1:
                accepted.append((i, j, s))
    os.replace(tmp, os.path.join(SUB, 'matching', 'scored_pairs.csv'))

    tmp = os.path.join(SUB, 'correspondences.csv') + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score'])
        for i, j, s in accepted:
            w.writerow([i, j, f'{s:.4f}'])
    os.replace(tmp, os.path.join(SUB, 'correspondences.csv'))

    print('candidates:', len(pairs), 'accepted:', len(accepted))


if __name__ == '__main__':
    sys.exit(main())
