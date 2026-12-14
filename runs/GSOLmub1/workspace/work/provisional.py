"""Transparent bootstrap matcher; replaced by saved teacher-trained model when ready."""
import json
import numpy as np
from normalize import ROOT
from match import FEATURES
X=np.load(ROOT/'work/features.npy',mmap_mode='r');f={n:X[:,i] for i,n in enumerate(FEATURES)}
name=np.maximum(f['name_tokens'],f['name_ratio']);artist=np.maximum(f['artist_tokens'],f['artist_ratio']);artist=np.maximum(artist,.95*f['artist_initial'])
track=f['tracks_jaccard'];fuzzy=f['tracks_fuzzy'];nexact=f['name_exact'];duration=f['duration_rel']
base=.52*name+.48*artist
base=np.where((track>.65)&(artist>.6),np.maximum(base,.6*track+.2*name+.2*artist),base)
score=np.clip((base-.7)*3,0,1)
score=np.where((track>.9)&(artist>.8)&(name>.65),np.maximum(score,.95),score)
score=np.where((name>.95)&(artist>.95)&(track<.1)&(f['tracks_present']>0),score*.35,score)
score=np.where((duration>.25)&(f['duration_present']>0)&(track<.8),score*.6,score)
score=np.where((f['year_delta']>2)&(f['pair_discogs_musicbrainz']>0),score*.35,score)
score=np.where((f['country_equal']==0)&(f['pair_discogs_musicbrainz']>0),score*.65,score)
np.save(ROOT/'work/scores.npy',score.astype(np.float32))
(ROOT/'work/model_config.json').write_text(json.dumps({'model':'bootstrap rules','thresholds':{'discogs__lastfm':.73,'discogs__musicbrainz':.7,'lastfm__musicbrainz':.73}},indent=2))
