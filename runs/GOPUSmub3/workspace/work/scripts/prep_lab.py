import pandas as pd, ftfy, ast
D='task/input/data/'
def fx(s): return ftfy.fix_text(s) if isinstance(s,str) else s
def tr(s):
    try: return ' | '.join(ast.literal_eval(s))
    except Exception: return ''
m={'discogs':dict(id='rec_uid',name='title_str',artist='performer',date='pub_dt',country='origin_loc',duration='duration',label='imprint',genre='category',tracks='tracks_track-name'),
   'lastfm':dict(id='item_code',name='album_title',artist='band',duration='album_length',tracks='tracks_track-name'),
   'musicbrainz':dict(id='Attribute_1',name='Attribute_2',artist='Attribute_3',date='Attribute_4',country='Attribute_5',duration='Attribute_6',tracks='Attribute_9')}
for s,mp in m.items():
    d=pd.read_csv(D+s+'.csv',dtype=str)
    o=pd.DataFrame({k:d[v] for k,v in mp.items()})
    for c in o.columns:
        if c!='id': o[c]=o[c].map(fx)
    o['tracks']=o['tracks'].map(tr).str.slice(0,1500)
    o.to_csv(f'work/lab/{s}.csv',index=False)
