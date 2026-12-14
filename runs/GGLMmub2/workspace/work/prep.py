import csv, re, ast, json, sys

DATA='task/input/data'
def parse_tracks(s):
    if not s or not s.strip(): return []
    try:
        v=ast.literal_eval(s)
        if isinstance(v,list): return [str(x).strip() for x in v if str(x).strip()]
    except Exception: pass
    return [s.strip()] if s.strip() else []

def mojibake(s):
    if not s: return s
    for _ in range(3):
        try:
            fixed = s.encode('cp1252','strict').decode('utf-8','strict')
        except Exception:
            break
        if fixed == s:
            break
            break
        s = fixed
    return s

def clean(s):
    if s is None: return ''
    return mojibake(s.strip())

def load(name, cols):
    rows=[]
    with open(f'{DATA}/{name}.csv',newline='',encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            rows.append({c: r[c] for c in cols})
    return rows

d=load('discogs',['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'])
out=[['id','name','artist','date','country','duration','label','genre','tracks']]
for r in d:
    dur=r['duration'].strip()
    dur='' if dur in ('','0') else dur
    out.append([r['rec_uid'],clean(r['title_str']),clean(r['performer']),clean(r['pub_dt']),clean(r['origin_loc']),dur,clean(r['imprint']),clean(r['category']),'|'.join(parse_tracks(r['tracks_track-name']))])
with open('work/discogs_flat.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerows(out)

l=load('lastfm',['item_code','album_title','band','album_length','tracks_track-name'])
out=[['id','name','artist','date','country','duration','label','genre','tracks']]
for r in l:
    dur=r['album_length'].strip()
    dur='' if dur in ('','0') else dur
    title=clean(r['album_title'])
    art=clean(r['band'])
    # strip "Artist - " prefix pattern like "John B -  Fermats Theorem"
    m=re.match(r'^(.*?)\s+[-–—]\s+(.*)$',title)
    if m and art and m.group(1).strip().lower().replace('.','')==art.lower().replace('.',''):
        title=m.group(2).strip()
    out.append([r['item_code'],title,art,'','',dur,'','', '|'.join(parse_tracks(r['tracks_track-name']))])
with open('work/lastfm_flat.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerows(out)

m=load('musicbrainz',['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'])
out=[['id','name','artist','date','country','duration','label','genre','tracks']]
for r in m:
    dur=r['Attribute_6'].strip()
    dur='' if dur in ('','0') else dur
    out.append([r['Attribute_1'],clean(r['Attribute_2']),clean(r['Attribute_3']),clean(r['Attribute_4']),clean(r['Attribute_5']),dur,'','', '|'.join(parse_tracks(r['Attribute_9']))])
with open('work/musicbrainz_flat.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerows(out)
print("done")
