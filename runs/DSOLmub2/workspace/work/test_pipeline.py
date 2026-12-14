#!/usr/bin/env python3
"""Input-derived transformation tests and synthetic decision sanity checks.

These are the author's own expectations, not independent benchmark labels.
"""
import collections
import csv
import importlib.util
import json
from pathlib import Path
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('music_pipeline', ROOT / 'work/pipeline.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def read_rows(path):
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def record(source='discogs', title='Echoes of Ageless Flames', artist='Wardaemonic',
           date='', country='', duration='', tracks=()):
    vals = {a: '' for a in p.ATTRS}
    vals.update({'id': source + '_test', 'name': title, 'artist': artist,
                 'release-date': date, 'release-country': country,
                 'duration': str(duration), 'tracks': json.dumps(list(tracks))})
    return {'source': source, 'rid': vals['id'], 'v': vals, 'tracks': list(tracks),
            'nk': p.key(title), 'ak': p.key(artist), 'tk': {p.key(t) for t in tracks},
            'year': int(date[:4] or 0), 'country': country, 'dur': int(duration or 0)}


def score(a, b):
    return float(p.heuristic_scores(np.asarray([p.features_for(a, b)], dtype=np.float32))[0])


class NormalizationTests(unittest.TestCase):
    def test_unicode(self):
        self.assertEqual(p.clean('EinzelgÃƒÂ¤nger'), 'Einzelgänger')
        self.assertEqual(p.clean('Rock &amp; Roll'), 'Rock & Roll')

    def test_annotations(self):
        self.assertEqual(p.title_clean('Album: Tribal Liberation', 'DJ Duke', 'lastfm'), 'Tribal Liberation')
        self.assertEqual(p.title_clean('John B -  Fermats Theorem / Sight Beyond', 'John B', 'lastfm'), 'Fermats Theorem / Sight Beyond')
        self.assertEqual(p.title_clean('Early Burial (album)', 'Evenings', 'musicbrainz'), 'Early Burial')
        self.assertEqual(p.artist_clean('Itoh, Takaaki feat.', 'musicbrainz'), 'Takaaki Itoh')
        self.assertEqual(p.artist_clean('Clair Marlo (and others)', 'musicbrainz'), 'Clair Marlo')

    def test_dates_and_durations(self):
        self.assertEqual(p.date_clean('1999'), '1999-01-01')
        self.assertEqual(p.date_clean('2004-09'), '2004-09-01')
        self.assertEqual(p.date_clean('2004-02-30'), '')
        self.assertEqual(p.duration_clean('0'), '')
        self.assertEqual(p.duration_clean('903.0'), '903')

    def test_markets(self):
        self.assertTrue(p.market_set('Europe') & p.market_set('UK'))
        self.assertTrue(p.market_set('UK & US') & p.market_set('United States of America'))
        self.assertFalse(p.market_set('Germany') & p.market_set('Japan'))


class MatchingTests(unittest.TestCase):
    def test_omitted_word(self):
        a = record()
        b = record(source='lastfm', title='Echoes Ageless Flames')
        self.assertGreaterEqual(score(a, b), .8)

    def test_artist_initials(self):
        self.assertGreater(p.artist_similarity(p.key('D. Alvarado'), p.key('David Alvarado')), .9)
        self.assertLess(p.artist_similarity(p.key('A.K.A.'), p.key('Katrin Achinger')), .8)
        self.assertLess(p.artist_similarity(p.key('D Grove'), p.key('Diverted')), .8)

    def test_edition_modifiers(self):
        a = record(title='Countdown to Extinction', artist='Megadeth')
        b = record(source='lastfm', title='Countdown to Extinction Live', artist='Megadeth')
        self.assertLess(score(a, b), .8)

    def test_issue_metadata(self):
        a = record(date='1999-05-03', country='Germany', duration='2600', tracks=['First', 'Second', 'Third'])
        b = record(source='musicbrainz', date='1999-05-03', country='Germany', duration='2601', tracks=['First', 'Second', 'Third'])
        c = record(source='musicbrainz', date='2011-07-01', country='Japan', duration='2601', tracks=['First', 'Second', 'Third'])
        self.assertGreater(score(a, b), score(a, c))
        self.assertLess(score(a, c), .8)

    def test_assignment(self):
        edges = [(0, 10, 9), (0, 11, 8), (1, 10, 8)]
        self.assertEqual(set(p.maximum_weight_links(edges)), {(0, 11), (1, 10)})


class FusionTests(unittest.TestCase):
    def test_incomplete_disc_duration(self):
        tracks = [f'Track {i}' for i in range(24)]
        d = record(duration='7200', tracks=tracks)
        m = record(source='musicbrainz', duration='3600', tracks=tracks)
        self.assertEqual(p.choose_duration([d, m], ['musicbrainz', 'discogs', 'lastfm'])['source'], 'discogs')
        lf = record(source='lastfm', duration='3602', tracks=tracks)
        self.assertEqual(p.choose_duration([d, m, lf], ['musicbrainz', 'discogs', 'lastfm'])['source'], 'musicbrainz')


class SubmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.members = read_rows(ROOT / 'submission/membership.csv')

    def test_native_coverage(self):
        for source, mapping in p.MAPPING.items():
            id_col = next(c for c, a in mapping.items() if a == 'id')
            native = [r[id_col] for r in read_rows(ROOT / f'task/input/data/{source}.csv')]
            normalized = [r['record_id'] for r in read_rows(ROOT / f'submission/normalization/{source}.csv')]
            member_ids = [r['record_id'] for r in self.members if r['source'] == source]
            self.assertCountEqual(native, normalized)
            self.assertCountEqual(native, member_ids)

    def test_source_uniqueness(self):
        counts = collections.Counter((r['cluster_id'], r['source']) for r in self.members)
        self.assertEqual(max(counts.values()), 1)

    def test_all_candidates_scored(self):
        with (ROOT / 'submission/blocking/candidates.csv').open() as f, (ROOT / 'submission/matching/scored_pairs.csv').open() as g:
            a, b = csv.DictReader(f), csv.DictReader(g)
            import itertools
            for r, s in itertools.zip_longest(a, b):
                self.assertIsNotNone(r)
                self.assertIsNotNone(s)
                self.assertEqual((r['id1'], r['id2']), (s['id1'], s['id2']))

    def test_accepted_edges(self):
        groups = {r['record_id']: r['cluster_id'] for r in self.members}
        corr = {(r['id1'], r['id2']) for r in read_rows(ROOT / 'submission/correspondences.csv')}
        for a, b in corr:
            self.assertEqual(groups[a], groups[b])
        found = set()
        with (ROOT / 'submission/matching/scored_pairs.csv').open() as f:
            for r in csv.DictReader(f):
                pair = r['id1'], r['id2']
                if pair in corr:
                    self.assertEqual(r['decision'], '1')
                    found.add(pair)
        self.assertEqual(corr, found)


if __name__ == '__main__':
    unittest.main(verbosity=2)
