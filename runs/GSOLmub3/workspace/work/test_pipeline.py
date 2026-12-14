#!/usr/bin/env python3
"""Behavioral checks on declared normalization and fusion rules, not gold tests."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
import numpy as np
records=p.prepare(p.load_records())
byid={r['id']:r for rows in records.values() for r in rows}
assert byid['lastFM_1']['name']=='Fermats Theorem / Sight Beyond'
assert byid['discogs_3']['duration']==''
assert byid['discogs_3']['release-country']==byid['mbrainz_1']['release-country']
assert p.date_value('1999')=='1999-01-01'
assert p.date_value('1999-06')=='1999-06-01'
assert p.date_value('1999-02-30')==''
assert p.key('Déjà Vu')==p.key('deja-vu')
assert p.abbreviated_name('r trent','ron trent')==(1.,1.)
assert p.abbreviated_name('federico g','federico romanzi')[0]<1
assert p.market_members('UK')&p.market_members('Europe')
assert not p.market_members('US')&p.market_members('UK')
assert p.market_members('USA & Canada')&p.market_members('Canada')
assert p.market_members('France & Benelux')&p.market_members('Belgium')
assert p.market_members('Asia')&p.market_members('Japan')
tracks,owners=p.resolve('tracks',[byid['discogs_5'],byid['mbrainz_3']])
assert len(p.json.loads(tracks))==6,tracks
assert all('File Brazillia' not in t for t in p.json.loads(tracks))
assert set(owners)<={'discogs_5','mbrainz_3'}
date,owners=p.resolve('release-date',[byid['discogs_4'],byid['mbrainz_2']])
assert date=='1998-12-14'
duration,owners=p.resolve('duration',[byid['discogs_6'],byid['mbrainz_4'],byid['lastFM_4']])
assert duration=='1626'
x=np.zeros((4,len(p.FEATURE_NAMES)),dtype=np.float32)
x[:,p.FEATURE_NAMES.index('country_market_overlap')]=[1,0,-1,1]
x[:,p.FEATURE_NAMES.index('year_difference')]=[0,0,-1,10]
assert np.allclose(p.apply_issue_constraints(np.array([.9,.9,.9,.9]),x),[.9,.001,.9,.001])
print('All normalization, market, issue-gate, and source-supported fusion behavior checks passed.')
