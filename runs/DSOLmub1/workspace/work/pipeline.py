#!/usr/bin/env python3
"""Offline, deterministic music-release integration."""
import ast
import csv
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))

import ftfy
import numpy as np
import pycountry
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors
from unidecode import unidecode

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'submission'
ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAP = {
    'discogs': dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'], ['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
    'musicbrainz': dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'], ['id','name','artist','release-date','release-country','duration','tracks'])),
    'lastfm': dict(zip(['item_code','album_title','band','album_length','tracks_track-name'], ['id','name','artist','duration','tracks'])),
}
SOURCES = list(MAP)


def write_csv(path, columns, rows):
    path = OUT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def clean(s):
    return re.sub(r'\s+', ' ', ftfy.fix_text(s or '')).strip()


def key(s):
    s = unidecode(clean(s)).lower().replace('&', ' and ')
    return ' '.join(re.findall(r'[a-z0-9]+', s))


def artist_key(s):
    return ' '.join(sorted(t for t in key(s).split() if t not in ('the','and','a','others','various','artist','artists')))


COUNTRIES = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
    'US': 'United States of America', 'USA': 'United States of America',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
    'North Korea': "Korea, Democratic People’s Republic of",
    'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
    'Taiwan': 'Taiwan, Province of China', 'Iran': 'Iran, Islamic Republic of',
    'Moldova': 'Moldova, Republic of', 'Syria': 'Syrian Arab Republic',
    'Tanzania': 'Tanzania, United Republic of', 'Viet Nam': 'Viet Nam',
    'Macedonia': 'Macedonia, the former Yugoslav Republic of',
    'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
}
GENRES = {
    'Electronic': 'Electronic / Dance', 'Funk / Soul': 'R&B / Soul',
    'Hip Hop': 'Hip Hop / Rap', 'Folk, World, & Country': 'Folk',
    'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score',
    'Latin': 'World Music', 'Non-Music': 'Experimental / Avant-Garde',
    "Children's": 'Pop', 'Brass & Military': 'Classical',
}


def normalize(source, raw):
    r = {a: '' for a in ATTRS}
    for src, dst in MAP[source].items():
        r[dst] = clean(raw[src])
    r['artist'] = re.sub(r'\s*\(\d+\)', '', r['artist'])
    r['artist'] = re.sub(r'\s*\(and others\)', '', r['artist'])
    r['artist'] = re.sub(r'\s+feat\.$', '', r['artist'])
    if source == 'musicbrainz' and ', ' in r['artist']:
        parts = r['artist'].split(', ')
        if len(parts) == 2:
            r['artist'] = parts[1] + ' ' + parts[0]
        else:
            article = 'The ' if 'The' in parts[2:] else ''
            suffix = [v for v in parts[2:] if v != 'The']
            r['artist'] = article + parts[1] + ' ' + parts[0] + (' ' + ' '.join(suffix) if suffix else '')
    if source == 'lastfm':
        r['name'] = re.sub(r'^(?:\*popular\*|\[explicit\]|- new -|Album:)\s*', '', r['name'], flags=re.I)
        # Retrieval sometimes prepends the artist to an album title.
        if ' - ' in r['name']:
            prefix, rest = r['name'].split(' - ', 1)
            if artist_similarity(artist_key(prefix), artist_key(r['artist'])) >= .9:
                r['name'] = rest.strip()
    if source == 'musicbrainz':
        r['name'] = re.sub(r'\s*\((?:orig\.|album|release)\)\s*$', '', r['name'], flags=re.I)
    d = r['release-date']
    if re.fullmatch(r'\d{4}', d):
        d += '-01-01'
    elif re.fullmatch(r'\d{4}-\d{2}', d):
        d += '-01'
    if d:
        try:
            from datetime import date
            dt = date.fromisoformat(d)
            if not 1900 <= dt.year <= 2016:
                d = ''
        except ValueError:
            d = ''
    r['release-date'] = d
    r['release-country'] = COUNTRIES.get(r['release-country'], r['release-country'])
    r['genre'] = GENRES.get(r['genre'].split('|')[0], r['genre'].split('|')[0])
    dur = r['duration']
    r['duration'] = str(int(dur)) if dur and dur.isdigit() and 0 < int(dur) <= 86400 else ''
    tracks = ast.literal_eval(raw.get('tracks_track-name', raw.get('Attribute_9', '[]')))
    tracks = [clean(str(t)) for t in tracks if str(t).strip() and str(t).strip() != '0']
    r['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
    return r


def artist_similarity(a, b):
    if a == b and a:
        return 1.
    if not a or not b:
        return 0.
    aa, bb = a.split(), b.split()
    # Initials in either the first or last position are common in Last.fm.
    if len(aa) == len(bb):
        used = set()
        match = 0
        for x in sorted(aa, key=lambda x: -len(x)):
            opts = [(1. if x == y else .94 if (len(x) == 1 or len(y) == 1) and x[0] == y[0] else fuzz.ratio(x,y)/100, j) for j,y in enumerate(bb) if j not in used]
            if opts:
                v,j = max(opts)
                used.add(j)
                match += v
        abbr = match / len(aa)
    else:
        abbr = 0
    base = max(fuzz.ratio(a,b), fuzz.ratio(a.replace(' ',''),b.replace(' ','')))/100
    subset = 0
    aset, bset = set(aa), set(bb)
    if min(len(aset),len(bset)) and (aset <= bset or bset <= aset):
        subset = .9 if min(len(a),len(b)) >= 5 else .75
    return max(base, abbr, subset)


def track_key(s):
    s = key(s)
    s = re.sub(r'\b(?:digitally )?remaster(?:ed)?(?: version)?(?: \d{4})?\b', '', s)
    s = re.sub(r'\b(?:album version|album explicit|explicit version|explicit|original album version)\b', '', s)
    s = re.sub(r'\b(?:feat|featuring|ft)\b.*$', '', s)
    return ' '.join(s.split())


def prepare(r, source):
    tracks = json.loads(r['tracks']) if r['tracks'] else []
    tk = [key(t) for t in tracks]
    informative = {t for t in tk if t not in ('untitled','intro','outro','introduction','0','silence','')}
    components = [artist_key(c) for c in r['artist'].split('|')]
    return dict(r=r, source=source, title=key(r['name']), artist=artist_key(r['artist']),
                artist_parts=components, softtracks=[track_key(t) for t in tracks],
                trackkeys=tk, trackset=informative, duration=int(r['duration'] or 0),
                date=r['release-date'], country=r['release-country'])


def candidates(records, source_indices):
    pairs = set()
    def add(a,b):
        if records[a]['source'] != records[b]['source']:
            pairs.add((min(a,b),max(a,b)))
    for field in ('title','artist'):
        idx = defaultdict(list)
        for i,r in enumerate(records):
            if r[field]: idx[r[field]].append(i)
        for v in idx.values():
            if len(v) > (800 if field=='title' else 180): continue
            for n,a in enumerate(v):
                for b in v[n+1:]: add(a,b)
    ti = defaultdict(list)
    for i,r in enumerate(records):
        for t in r['trackset']:
            if len(t)>=5: ti[t].append(i)
    counts = Counter()
    for ids in ti.values():
        if len(ids) > 90: continue
        for n,a in enumerate(ids):
            for b in ids[n+1:]:
                if records[a]['source'] != records[b]['source']:
                    counts[(min(a,b),max(a,b))] += 1
    pairs.update(p for p,n in counts.items() if n>=2)
    # Sparse character retrieval recovers typos, missing words and abbreviated artists.
    texts = [r['title'] + ' ' + r['artist'] for r in records]
    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(2,5), min_df=2, sublinear_tf=True, dtype=np.float32)
    matrix = vec.fit_transform(texts)
    for source, ids in source_indices.items():
        ids = np.array(ids)
        other = np.array([i for i,r in enumerate(records) if r['source'] != source])
        nn = NearestNeighbors(n_neighbors=12, metric='cosine', algorithm='brute', n_jobs=4).fit(matrix[ids])
        for start in range(0,len(other),700):
            q = other[start:start+700]
            ds, js = nn.kneighbors(matrix[q])
            for i,drow,jrow in zip(q,ds,js):
                for d,j in zip(drow,jrow):
                    if d <= .83: add(int(i),int(ids[j]))
    return sorted(pairs)


def features(a,b):
    title = fuzz.ratio(a['title'],b['title'])/100
    title_sort = fuzz.token_sort_ratio(a['title'],b['title'])/100
    title_set = fuzz.token_set_ratio(a['title'],b['title'])/100
    artist = artist_similarity(a['artist'],b['artist'])
    sa,sb = a['trackset'],b['trackset']
    inter = len(sa&sb)
    union = len(sa|sb)
    jac = inter/union if union else 0
    cover = inter/min(len(sa),len(sb)) if sa and sb else 0
    size = min(len(sa),len(sb))/max(len(sa),len(sb)) if sa and sb else 0
    track = 2*inter/(len(sa)+len(sb)) if sa and sb else 0
    da,db = a['duration'],b['duration']
    dd = abs(da-db) if da and db else -1
    dr = min(da,db)/max(da,db) if da and db else -1
    date = int(a['date']==b['date']) if a['date'] and b['date'] else -1
    year = abs(int(a['date'][:4])-int(b['date'][:4])) if a['date'] and b['date'] else -1
    country = int(a['country']==b['country']) if a['country'] and b['country'] else -1
    return [title,title_sort,title_set,artist,jac,cover,size,track,inter,dd,dr,date,year,country]


def soft_track_similarity(a,b):
    aa=list(dict.fromkeys(t for t in a['softtracks'] if t not in ('untitled','intro','outro','silence','')))
    bb=list(dict.fromkeys(t for t in b['softtracks'] if t not in ('untitled','intro','outro','silence','')))
    if not aa or not bb: return 0.
    options=[]
    for i,x in enumerate(aa):
        for j,y in enumerate(bb):
            sim=max(fuzz.ratio(x,y),fuzz.token_sort_ratio(x,y))/100
            if x==y: sim=1.
            elif min(len(x),len(y))>=5 and (x in y or y in x):
                sim=max(sim,.90)
            version = lambda z: {w for w in ('live','remix','instrumental','acoustic','dub','acappella') if w in z.split()}
            if version(x) != version(y): sim *= .68
            if sim>=.80: options.append((sim,i,j))
    useda=set(); usedb=set(); total=0
    for sim,i,j in sorted(options,reverse=True):
        if i not in useda and j not in usedb:
            useda.add(i);usedb.add(j);total+=sim
    return 2*total/(len(aa)+len(bb))


def score_pair(a,b,f):
    t,ts,tset,ar,jac,cov,size,tr,inter,dd,dr,de,yr,co = map(float,f)
    component_ar=max(artist_similarity(x,y) for x in a['artist_parts'] for y in b['artist_parts'])
    ar=max(ar,component_ar*.98 if len(a['artist_parts'])+len(b['artist_parts'])>2 else component_ar)
    if (t>.55 or ts>.65 or tr>.3) and ar>.35 and a['trackset'] and b['trackset']:
        tr=max(tr,soft_track_similarity(a,b))
    title = max(t,ts*.98)
    # Token containment covers omitted words without confusing unrelated short titles.
    if tset == 1 and (title >= .55 or (ar>=.9 and tr>=.55)):
        title = max(title,.86)
    track = tr
    if inter >= 2 and cov >= .8: track = max(track, .8 * cov + .2 * tr)
    if ar < .48 and not (inter>=3 and cov>=.7):
        return min(.4, .25*title+.15*ar)
    evidence = .55*title+.45*ar
    if inter:
        evidence = max(evidence, .3*title+.25*ar+.45*track)
    if dd>=0:
        if dd<=5: evidence += .035
        elif dd<=20: evidence += .02
        elif dr < .7: evidence -= .07
    if a['trackset'] and b['trackset']:
        if tr < .15: evidence -= .22
        elif tr < .4: evidence -= .09
        evidence += .06*(tr-.5)
    if de == 1: evidence += .035
    if co == 1: evidence += .035
    elif co == 0: evidence -= .065
    if yr > 1: evidence -= min(.18,.04+.015*yr)
    elif yr == 1: evidence -= .025
    if ar < .78 and tr < .4: evidence -= .07
    # Distinguish edition/volume numbers, but not track titles with missing numbers.
    nums_a=set(re.findall(r'\b(?:[0-9]+|ii|iii|iv|vi|vii|viii|ix)\b',a['title']))
    nums_b=set(re.findall(r'\b(?:[0-9]+|ii|iii|iv|vi|vii|viii|ix)\b',b['title']))
    if nums_a and nums_b and nums_a!=nums_b: evidence -= .16
    # Explicit edition descriptors are not interchangeable, even with shared recordings.
    def edition_words(title):
        words=set(title.split())
        return {w for w in ('live','tour','remix','remixes','instrumental','instrumentals','sampler','demo','acoustic') if w in words}
    ea,eb=edition_words(a['title']),edition_words(b['title'])
    if ea!=eb:
        evidence -= .18 if tr<.9 else .07
    core=a['source']!='lastfm' and b['source']!='lastfm'
    if core:
        if yr>=2: evidence-=.13
        elif co==0 and size<.6: evidence-=.08
    elif ar<.9 and tr<.4: evidence-=.07
    if title<.9 and tr<.4: evidence-=.04
    # Preserve ranking even for overwhelming title evidence; no saturation ties.
    return max(0.,min(.9999,.85+.48*(evidence-.85)))


def cluster(records, scored):
    parent = list(range(len(records)))
    members = {i:[i] for i in range(len(records))}
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]; i=parent[i]
        return i
    def merge(i,j):
        a,b=root(i),root(j)
        if a==b: return
        if {records[x]['source'] for x in members[a]} & {records[x]['source'] for x in members[b]}: return
        parent[b]=a
        members[a]+=members.pop(b)
    core=[]; other=[]
    for edge in scored:
        i,j,s,d=edge
        if not d: continue
        if records[i]['source']!='lastfm' and records[j]['source']!='lastfm': core.append(edge)
        else: other.append(edge)
    # First resolve issue-bearing catalogues, then attach the less specific Last.fm rows.
    for i,j,s,d in sorted(core,key=lambda x:(-x[2],x[0],x[1])): merge(i,j)
    edge_scores={(i,j):s for i,j,s,d in scored}
    def attachment_rank(edge):
        i,j,s,d=edge
        lf=i if records[i]['source']=='lastfm' else j
        target=j if lf==i else i
        group=members[root(target)]
        vals=[edge_scores.get((min(lf,k),max(lf,k)),0.) for k in group]
        return .6*max(vals)+.4*sum(vals)/len(vals)
    for i,j,s,d in sorted(other,key=lambda x:(-attachment_rank(x),x[0],x[1])): merge(i,j)
    accepted=[(i,j,s) for i,j,s,d in scored if d and root(i)==root(j)]
    groups=sorted(members.values(),key=lambda ids:min(ids))
    return groups,accepted


def fuse(records,groups):
    fused=[]; membership=[]; provenance=[]
    pref={'musicbrainz':3,'discogs':2,'lastfm':1}
    for ids in groups:
        cid='release_' + records[min(ids)]['r']['id']
        out={'_id':cid}
        for i in ids:
            membership.append(dict(record_id=records[i]['r']['id'],source=records[i]['source'],cluster_id=cid))
        for attr in ATTRS:
            choices=[i for i in ids if records[i]['r'][attr]]
            if not choices:
                out[attr]=''; continue
            if attr=='id':
                chosen=min(ids)
            elif attr in ('label','genre'):
                chosen=max(choices,key=lambda i:(records[i]['source']=='discogs',pref[records[i]['source']]))
            elif attr=='tracks':
                chosen=max(choices,key=lambda i:(pref[records[i]['source']],len(records[i]['trackkeys'])))
            elif attr=='duration':
                def duration_quality(i):
                    d=records[i]['duration']
                    support=sum(abs(d-records[j]['duration'])<=5 for j in choices)
                    return support,pref[records[i]['source']]
                chosen=max(choices,key=duration_quality)
            elif attr=='release-date':
                chosen=max(choices,key=lambda i:(not records[i]['date'].endswith('-01-01'),pref[records[i]['source']] ))
            else:
                chosen=max(choices,key=lambda i:pref[records[i]['source']])
            out[attr]=records[chosen]['r'][attr]
            provenance.append(dict(_id=cid,attribute=attr,record_ids=records[chosen]['r']['id']))
        fused.append(out)
    return fused,membership,provenance


def main():
    OUT.mkdir(exist_ok=True)
    write_csv('sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],
              [dict(source_dataset=s,source_column=c,target_dataset='music_release',target_column=t,score='1.0') for s,mp in MAP.items() for c,t in mp.items()])
    records=[]; source_indices=defaultdict(list)
    normalized_sources={}
    for s in SOURCES:
        normalized_sources[s]=[normalize(s,raw) for raw in csv.DictReader((ROOT/f'task/input/data/{s}.csv').open())]
    # Expand abbreviated artist credits only when the supplied catalogue and title agree.
    title_artists=defaultdict(set)
    for s in ('discogs','musicbrainz'):
        for r in normalized_sources[s]:
            if '|' not in r['artist']: title_artists[key(r['name'])].add(r['artist'])
    for r in normalized_sources['lastfm']:
        ak=artist_key(r['artist'])
        if re.search(r'\b\w\.',r['artist']):
            opts=[a for a in title_artists[key(r['name'])] if artist_similarity(ak,artist_key(a))>=.92]
            distinct={artist_key(a) for a in opts}
            if len(distinct)==1:
                r['artist']=max(opts,key=lambda a:(len(a),a))
    for s in SOURCES:
        for r in normalized_sources[s]:
            source_indices[s].append(len(records)); records.append(prepare(r,s))
        write_csv(f'normalization/{s}.csv',['record_id']+ATTRS,[dict(record_id=r['id'],**r) for r in normalized_sources[s]])
    print('Normalized',len(records),flush=True)
    cache=ROOT/'work/candidates_final.npz'
    if cache.exists(): pairs=np.load(cache)['pairs'].tolist()
    else:
        pairs=candidates(records,source_indices)
        np.savez_compressed(cache,pairs=np.array(pairs,dtype=np.int32))
    write_csv('blocking/candidates.csv',['id1','id2'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id']) for i,j in pairs))
    print('Candidates',len(pairs),flush=True)
    feature_cache=ROOT/'work/features_final.npz'
    if feature_cache.exists(): ff=np.load(feature_cache)['features']
    else:
        ff=np.array([features(records[i],records[j]) for i,j in pairs],dtype=np.float32)
        np.savez_compressed(feature_cache,features=ff)
    scored=[]
    for (i,j),f in zip(pairs,ff):
        score=round(score_pair(records[i],records[j],f),6)
        scored.append((i,j,score,int(score>=.85)))
    write_csv('matching/scored_pairs.csv',['id1','id2','score','decision'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id'],score=s,decision=d) for i,j,s,d in scored))
    groups,accepted=cluster(records,scored)
    write_csv('correspondences.csv',['id1','id2','score'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id'],score=s) for i,j,s in accepted))
    fused,membership,provenance=fuse(records,groups)
    write_csv('fused.csv',['_id']+ATTRS,fused)
    write_csv('membership.csv',['record_id','source','cluster_id'],membership)
    write_csv('fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
    stats={'records':len(records),'candidates':len(pairs),'decisions':sum(x[3] for x in scored),'accepted_edges':len(accepted),'entities':len(groups),'cluster_sizes':dict(Counter(map(len,groups)))}
    (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
    print(stats,flush=True)
    report=ROOT/'work/report.md'
    if report.exists():
        temp=OUT/'report.md.tmp'; temp.write_text(report.read_text()+'\n\n## Final run counts\n\n```json\n'+json.dumps(stats,indent=2)+'\n```\n'); temp.replace(OUT/'report.md')


if __name__=='__main__': main()
