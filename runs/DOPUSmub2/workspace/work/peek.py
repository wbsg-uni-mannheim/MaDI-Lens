import pandas as pd, numpy as np, sys
F=pd.read_pickle('cache/features.pkl')
N=pd.concat([pd.read_csv('../submission/normalization/%s.csv'%s,dtype=str,keep_default_na=False) for s in ['discogs','lastfm','musicbrainz']]).set_index('record_id')
F['pair']=F.id1.str[:2]+'-'+F.id2.str[:2]
F['ts']=np.maximum(F.t_ratio,F.t_core)
def show(x,n=20):
    for r in x.sample(min(n,len(x)),random_state=1).itertuples():
        a,b=N.loc[r.id1],N.loc[r.id2]
        print(f'{r.ts:.2f} {r.artist:.2f} {r.tr_min:.2f} {r.dur_rel:.2f}|', a['name'][:35],'/',a.artist[:22],'||',b['name'][:35],'/',b.artist[:22], '|', a.tracks[:40],'||',b.tracks[:40])
