#!/usr/bin/env python3
"""Deterministic music-release integration; all paths relative to this workspace."""
import argparse
import ast
import collections
import csv
import datetime as dt
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from functools import lru_cache

os.environ.setdefault('OMP_NUM_THREADS', '6')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '6')
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
import numpy as np
import ftfy
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / 'work'
OUT = ROOT / 'submission'
DATA = ROOT / 'task/input/data'
ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAPS = {
    'discogs': dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'], ['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
    'lastfm': dict(zip(['item_code','album_title','band','album_length','tracks_track-name'], ['id','name','artist','duration','tracks'])),
    'musicbrainz': dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'], ['id','name','artist','release-date','release-country','duration','tracks'])),
}
SOURCES = list(MAPS)
GENRES = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
GENRE_ALIASES = {'Electronic':'Electronic / Dance','Hip Hop':'Hip Hop / Rap','Funk / Soul':'R&B / Soul','Reggae':'Reggae / Dub','Stage & Screen':'Soundtrack / Score','Folk, World, & Country':'Folk','Latin':'World Music'}
COUNTRY_ALIASES = {'UK':'United Kingdom of Great Britain and Northern Ireland','United Kingdom':'United Kingdom of Great Britain and Northern Ireland','US':'United States of America','USA':'United States of America','Russia':'Russian Federation','South Korea':'Korea, Republic of','North Korea':"Korea, Democratic People's Republic of",'Bosnia & Herzegovina':'Bosnia and Herzegovina','Trinidad & Tobago':'Trinidad and Tobago','Taiwan':'Taiwan, Province of China','Venezuela':'Venezuela, Bolivarian Republic of','Bolivia':'Bolivia, Plurinational State of','Reunion':'Réunion','Macedonia':'Macedonia, the former Yugoslav Republic of'}


def read_csv(path):
    with Path(path).open(newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    tmp.replace(path)


def clean(s):
    return re.sub(r'\s+', ' ', ftfy.fix_text(str(s or ''))).strip()


def key(s):
    s = unicodedata.normalize('NFKD', s.casefold())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', s, re.UNICODE))


def artist_name(s, source):
    s = clean(s)
    # MusicBrainz uses a sort-name convention, unlike the other sources.
    if source == 'musicbrainz' and ', ' in s:
        parts = s.split(', ')
        if len(parts) == 2 and not re.search(r'&|\band\b', parts[1], re.I):
            s = parts[1] + ' ' + parts[0]
        elif len(parts) == 3 and parts[-1] in ('Jr.', 'Jr', 'III', 'II', 'Sr.'):
            s = parts[1] + ' ' + parts[0] + ' ' + parts[2]
    return s


def title_name(s, artist):
    s = clean(s)
    s = re.sub(r'^(?:Album:\s*|\*popular\*\s*|\[explicit\]\s*|-\s*new\s*-\s*)', '', s, flags=re.I)
    s = re.sub(r'\s*\((?:album|release|orig\.)\)$', '', s, flags=re.I)
    # Remove a redundant artist credit, not meaningful edition/remix qualifiers.
    for separator in (' - ', ' – ', ' — ', ': '):
        if separator in s:
            prefix, rest = s.split(separator, 1)
            if key(prefix) == key(artist):
                s = rest.strip()
                break
    return s


def date_value(s):
    s = clean(s)
    if not s:
        return ''
    if re.fullmatch(r'\d{4}', s):
        s += '-01-01'
    elif re.fullmatch(r'\d{4}-\d{2}', s):
        s += '-01'
    try:
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        return ''


def track_values(s):
    if not s:
        return []
    try:
        values = ast.literal_eval(s)
    except (ValueError, SyntaxError):
        try:
            values = json.loads(s)
        except (ValueError, TypeError):
            return []
    if not isinstance(values, list):
        return []
    return [clean(v) for v in values if isinstance(v, str) and clean(v)]


def duration_value(s):
    try:
        n = int(round(float(s)))
        return str(n) if 0 < n <= 86400 else ''
    except (ValueError, TypeError):
        return ''


def normalize():
    mapping = []
    inventory = []
    coverage = []
    profile = {}
    for source, schema in MAPS.items():
        raw = read_csv(DATA / (source + '.csv'))
        rows = []
        for r in raw:
            x = {a: '' for a in ATTRS}
            x.update({target:r[col] for col,target in schema.items()})
            x['artist'] = artist_name(x['artist'], source)
            x['name'] = title_name(x['name'], x['artist'])
            x['release-date'] = date_value(x['release-date'])
            x['release-country'] = COUNTRY_ALIASES.get(clean(x['release-country']), clean(x['release-country']))
            x['duration'] = duration_value(x['duration'])
            x['label'] = '|'.join(clean(v) for v in x['label'].split('|') if clean(v))
            gs = [GENRE_ALIASES.get(clean(g),clean(g)) for g in x['genre'].split('|')]
            x['genre'] = next((g for g in gs if g in GENRES), '')
            tracks = track_values(x['tracks'])
            x['tracks'] = json.dumps(tracks,ensure_ascii=False) if tracks else ''
            rows.append({'record_id':x['id'], **x})
        write_csv(OUT / 'normalization' / (source + '.csv'), ['record_id'] + ATTRS, rows)
        transformations={'id':'native identifier, unchanged','name':'Unicode/whitespace repair; remove explicit retrieval decorations and redundant exact artist prefix','artist':'Unicode/whitespace repair; recognize MusicBrainz inverted sort names','release-date':'ISO calendar parse; pad partial dates with month/day 01','release-country':'long-form country aliases; retain regional markets','duration':'seconds, integer; zero and out-of-range are missing','label':'Unicode/whitespace repair; preserve pipe-separated label sets','genre':'first recognized source-ordered genre through supplied closed taxonomy','tracks':'safe Python-list parse, Unicode/whitespace repair, JSON serialization'}
        for col,target in schema.items():
            mapping.append(dict(source_dataset=source,source_column=col,target_dataset='music_release',target_column=target,score='1'))
            inventory.append(dict(source=source,source_column=col,target_column=target,transformation=transformations[target],reason='Source metadata description and populated value examples agree with target meaning; duration metadata explicitly specifies seconds.' if target=='duration' else 'Source metadata description and populated value examples agree with target meaning.'))
        profile[source] = {'rows':len(rows),'columns':{k:{'non_null':sum(bool(r[k]) for r in raw),'null_rate':sum(not bool(r[k]) for r in raw)/len(raw),'physical_type':'CSV string','semantic_target':schema[k],'examples':[r[k] for r in raw[:3]]} for k in raw[0]}}
        for target in ['genre','release-country']:
            col = next((c for c,t in schema.items() if t == target), None)
            non_null = sum(bool(r[col]) for r in raw) if col else 0
            canonical = sum(bool(r[target]) for r in rows)
            coverage.append(dict(source=source,attribute=target,non_null=non_null,canonical=canonical,unmapped=non_null-canonical,canonical_rate=canonical/non_null if non_null else ''))
    write_csv(OUT / 'sm_mapping.csv', ['source_dataset','source_column','target_dataset','target_column','score'], mapping)
    write_csv(WORK / 'mapping_inventory.csv', ['source','source_column','target_column','transformation','reason'], inventory)
    write_csv(WORK / 'taxonomy_coverage.csv', ['source','attribute','non_null','canonical','unmapped','canonical_rate'], coverage)
    write_json(WORK / 'source_profile.json',profile)
    write_json(WORK / 'taxonomy_plan.json', {'path':'task/input/schemamatching/Music_Genres_Taxonomy.csv','canonical_column':'Genre Name','exhaustive':True,'aliases':GENRE_ALIASES,'multi_genre_policy':'first recognized source-ordered primary genre','unmapped_policy':'leave empty, do not invent a class','tracks_serialization':'JSON list','country_aliases':COUNTRY_ALIASES,'partial_dates':'year and year-month completed with January/day 1; a precision convention, not an observed exact date'})
    # Read the materialized files, rather than accidentally blocking on raw values.
    normalized = load_records()
    assert all(not r['genre'] or r['genre'] in GENRES for rows in normalized.values() for r in rows)
    print('normalized', {s:len(r) for s,r in normalized.items()}, flush=True)


def load_records():
    return {s:read_csv(OUT / 'normalization' / (s+'.csv')) for s in SOURCES}


EUROPE = set('Albania|Andorra|Austria|Belarus|Belgium|Bosnia and Herzegovina|Bulgaria|Croatia|Cyprus|Czech Republic|Czechoslovakia|Denmark|Estonia|Faroe Islands|Finland|France|Germany|German Democratic Republic (GDR)|Greece|Hungary|Iceland|Ireland|Italy|Latvia|Liechtenstein|Lithuania|Luxembourg|Macedonia, the former Yugoslav Republic of|Malta|Monaco|Netherlands|Norway|Poland|Portugal|Romania|San Marino|Serbia|Serbia and Montenegro|Slovakia|Slovenia|Spain|Sweden|Switzerland|Ukraine|United Kingdom of Great Britain and Northern Ireland|Yugoslavia'.split('|'))


@lru_cache(maxsize=512)
def market_members(country):
    country=COUNTRY_ALIASES.get(country,country)
    regions={'Europe':EUROPE|{'Russian Federation','Turkey','Armenia','Georgia'},'Benelux':{'Belgium','Netherlands','Luxembourg'},'Scandinavia':{'Denmark','Norway','Sweden'},'Australasia':{'Australia','New Zealand'},'North America (inc Mexico)':{'United States of America','Canada','Mexico'},'Asia':set('China|Japan|Hong Kong|India|Indonesia|Malaysia|Nepal|Pakistan|Philippines|Singapore|Taiwan, Province of China|Thailand|Korea, Republic of|Korea, Democratic People\'s Republic of|Lebanon|Israel|Saudi Arabia|United Arab Emirates|Turkey|Russian Federation|Armenia|Georgia'.split('|')),'South East Asia':set('Indonesia|Malaysia|Philippines|Singapore|Thailand|Vietnam|Cambodia|Laos|Myanmar|Brunei Darussalam|Timor-Leste'.split('|')),'South America':set('Argentina|Bolivia, Plurinational State of|Brazil|Chile|Colombia|Ecuador|Guyana|Paraguay|Peru|Suriname|Uruguay|Venezuela, Bolivarian Republic of'.split('|')),'Africa':set('Algeria|Egypt|Ghana|Kenya|Morocco|Mozambique|Nigeria|South Africa|Tunisia|Zimbabwe'.split('|'))}
    if country in regions:return frozenset(regions[country])
    if ' & ' in country or country.startswith(('UK,','USA,','Germany, Austria')):
        parts=re.split(r',?\s*&\s*|,\s*',country)
        return frozenset().union(*(market_members(part.strip()) for part in parts if part.strip()))
    return frozenset([country]) if country else frozenset()


def prepare(records):
    date_precision={}
    for source,schema in MAPS.items():
        datecol=next((c for c,t in schema.items() if t=='release-date'),None)
        if datecol:
            idcol=next(c for c,t in schema.items() if t=='id')
            for raw in read_csv(DATA/(source+'.csv')):
                value=raw[datecol]
                date_precision[raw[idcol]]=3 if len(value)==10 else 2 if len(value)==7 else 1 if len(value)==4 else 0
    for source,rows in records.items():
        for r in rows:
            r['_source'] = source
            r['_title'] = key(r['name'])
            r['_artist'] = key(r['artist'])
            r['_artist_tokens'] = set(r['_artist'].split())
            r['_artists'] = [key(re.sub(r'\s*\(\d+\)', '', a)) for a in r['artist'].split('|')]
            r['_artist_core'] = ' '.join(r['_artists'])
            r['_title_core'] = ' '.join(w for w in r['_title'].split() if w not in {'the','a','an','and','of'})
            r['_title_tokens'] = set(r['_title'].split())
            r['_tracks_raw'] = json.loads(r['tracks']) if r['tracks'] else []
            r['_tracks'] = [key(t) for t in r['_tracks_raw']]
            r['_trackset'] = set(r['_tracks'])
            r['_tracktext'] = ' | '.join(r['_tracks'])
            r['_duration'] = int(r['duration']) if r['duration'] else 0
            r['_year'] = int(r['release-date'][:4]) if r['release-date'] else 0
            r['_date_precision'] = date_precision.get(r['id'],0)
            r['_markets'] = market_members(r['release-country'])
    return records


def block(records):
    import faiss
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sparse_dot_topn import sp_matmul_topn
    faiss.omp_set_num_threads(6)
    sets = {}
    stats = {}
    embeddings = {s:np.load(WORK/'emb'/(s+'.npy')) for s in SOURCES}
    for v in embeddings.values():
        faiss.normalize_L2(v)
    allrows = [r for s in SOURCES for r in records[s]]
    # Separate title and artist lexical views avoid long tracklists drowning names.
    views = {}
    for field in ['_title','_artist']:
        vectorizer = TfidfVectorizer(analyzer='char_wb',ngram_range=(2,4),min_df=2,sublinear_tf=True,dtype=np.float32)
        matrix = vectorizer.fit_transform(r[field] for r in allrows)
        start = 0
        views[field] = {}
        for s in SOURCES:
            views[field][s] = matrix[start:start+len(records[s])]
            start += len(records[s])
    for s,t in itertools.combinations(SOURCES,2):
        left,right = records[s],records[t]
        pairs = set()
        counts = {}
        def add(i,j):
            pairs.add((int(i),int(j)))
        for a,b,rev,k in [(s,t,False,12),(t,s,True,30)]:
            index = faiss.IndexFlatIP(256)
            index.add(embeddings[b])
            sims,indices = index.search(embeddings[a],k)
            for i,neighbors in enumerate(indices):
                for j in neighbors:
                    add(j,i) if rev else add(i,j)
        counts['embedding'] = len(pairs)
        for field,k,threshold in [('_title',18,.16),('_artist',8,.32)]:
            m = sp_matmul_topn(views[field][s],views[field][t].T,top_n=k,threshold=threshold,sort=True,n_threads=6)
            coo = m.tocoo()
            for i,j in zip(coo.row,coo.col):
                add(i,j)
            counts[field] = len(pairs)-sum(counts.values())
        for field in ['_artist','_title','_tracktext']:
            li,ri = collections.defaultdict(list),collections.defaultdict(list)
            for i,r in enumerate(left):
                if r[field]:li[r[field]].append(i)
            for j,r in enumerate(right):
                if r[field]:ri[r[field]].append(j)
            before = len(pairs)
            for value in li.keys() & ri.keys():
                if field == '_tracktext' and (len(value)<15 or set(value.split()) <= {'untitled','silence','intro','outro'}):
                    continue
                if len(li[value])*len(ri[value]) <= 18000:
                    pairs.update(itertools.product(li[value],ri[value]))
            counts['exact'+field] = len(pairs)-before
        a = np.asarray(sorted(pairs),dtype=np.int32)
        np.savez_compressed(WORK / f'candidates_{s}_{t}.npz', pairs=a)
        sets[(s,t)] = a
        lc = np.bincount(a[:,0],minlength=len(left))
        rc = np.bincount(a[:,1],minlength=len(right))
        stats[f'{s}:{t}'] = {'candidates':len(a),'full_cross_product':len(left)*len(right),'reduction_ratio':1-len(a)/(len(left)*len(right)),'contributions':counts,'left_zero':int((lc==0).sum()),'right_zero':int((rc==0).sum()),'left_degree_quantiles':np.quantile(lc,[0,.5,.9,.99,1]).tolist(),'right_degree_quantiles':np.quantile(rc,[0,.5,.9,.99,1]).tolist()}
        print('blocked',s,t,len(a),flush=True)
    export_candidates(records,sets)
    write_json(WORK/'blocking_diagnostics.json',stats)
    return sets


def export_candidates(records,sets):
    write_csv(OUT/'blocking/candidates.csv',['id1','id2'],(dict(id1=records[s][i]['id'],id2=records[t][j]['id']) for (s,t),pairs in sets.items() for i,j in pairs))


def cache_signature():
    files=[Path(__file__),ROOT/'task/input/schemamatching/target_schema.json',ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv']
    files.extend(DATA/(s+'.csv') for s in SOURCES)
    files.extend(WORK/'emb'/(s+'.npy') for s in SOURCES)
    for s,t in itertools.combinations(SOURCES,2):
        files.extend([WORK/f'candidates_{s}_{t}.npz',WORK/f'features_{s}_{t}.npy'])
    hashes={}
    for path in files:
        hasher=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(8*1024*1024),b''):hasher.update(chunk)
        hashes[str(path.relative_to(ROOT))]=hasher.hexdigest()
    return hashes


def overlap(a,b):
    return len(a&b)/len(a|b) if a and b else -1.


@lru_cache(maxsize=500000)
def abbreviated_name(a,b):
    """Ordered name-token alignment allowing a full word to match its initial."""
    aa,bb=a.split(),b.split()
    if not aa or not bb:return 0.,0.
    dp=[[0.]*(len(bb)+1) for _ in range(len(aa)+1)]
    exact=0
    for i,u in enumerate(aa,1):
        for j,v in enumerate(bb,1):
            same=u==v or (u[0]==v[0] and min(len(u),len(v))==1)
            score=1. if same else 0.
            dp[i][j]=max(dp[i-1][j],dp[i][j-1],dp[i-1][j-1]+score)
    matched=dp[-1][-1]
    return matched/max(len(aa),len(bb)),matched/min(len(aa),len(bb))


def features(a,b,embedding=0):
    at,bt,aa,ba = a['_title'],b['_title'],a['_artist'],b['_artist']
    title_ratio = fuzz.ratio(at,bt)/100
    artist_ratio = fuzz.ratio(aa,ba)/100
    ta,tb = a['_tracks'],b['_tracks']
    sa,sb = a['_trackset'],b['_trackset']
    da,db = a['_duration'],b['_duration']
    ya,yb = a['_year'],b['_year']
    exact_track = overlap(sa,sb)
    fuzzy_tracks = -1.
    track_sequence = -1.
    if ta and tb and (title_ratio>.35 or artist_ratio>.45 or exact_track>.1):
        if exact_track == 1:
            fuzzy_tracks = 1.
        else:
            smaller,larger = (ta,tb) if len(ta)<=len(tb) else (tb,ta)
            fuzzy_tracks = sum(max(fuzz.ratio(t,u) for u in larger) for t in smaller)/len(smaller)/100
        track_sequence = fuzz.ratio(a['_tracktext'],b['_tracktext'])/100
    title_tokens = overlap(a['_title_tokens'],b['_title_tokens'])
    artist_tokens = overlap(a['_artist_tokens'],b['_artist_tokens'])
    n1,n2 = len(ta),len(tb)
    name_align=max((abbreviated_name(u,v) for u in a['_artists'] for v in b['_artists']),default=(0.,0.))
    informative={t for t in sa&sb if t and t not in {'intro','outro','untitled','silence','introduction','interlude','unknown'}}
    return [
        title_ratio, fuzz.token_sort_ratio(at,bt)/100,fuzz.token_set_ratio(at,bt)/100,
        float(at==bt),title_tokens,min(len(at),len(bt))/max(len(at),len(bt),1),
        artist_ratio,fuzz.token_sort_ratio(aa,ba)/100,fuzz.token_set_ratio(aa,ba)/100,
        float(aa==ba),artist_tokens,min(len(aa),len(ba))/max(len(aa),len(ba),1),
        float(bool(ta)),float(bool(tb)),exact_track,fuzzy_tracks,track_sequence,
        min(n1,n2)/max(n1,n2) if n1 and n2 else -1,
        abs(n1-n2) if n1 and n2 else -1,
        overlap(set(ta[:2]),set(tb[:2])),overlap(set(ta[-2:]),set(tb[-2:])),
        float(bool(da and db)), min(da,db)/max(da,db) if da and db else -1,
        min(abs(da-db),10000) if da and db else -1,
        float(abs(da-db)<=5) if da and db else -1,
        float(bool(ya and yb)),min(abs(ya-yb),100) if ya and yb else -1,
        float(a['release-date']==b['release-date']) if ya and yb else -1,
        float(a['release-country']==b['release-country']) if a['release-country'] and b['release-country'] else -1,
        float(a['release-date'].endswith('-01-01')) if ya else -1,
        float(b['release-date'].endswith('-01-01')) if yb else -1,
        embedding,
        float('various' in aa or 'various' in ba),
        len(at.split()),len(bt.split()),min(n1,n2),max(n1,n2),
        SOURCES.index(a['_source']), SOURCES.index(b['_source']),
        name_align[0],name_align[1],
        fuzz.ratio(a['_artist_core'],b['_artist_core'])/100,
        fuzz.token_sort_ratio(a['_title_core'],b['_title_core'])/100,
        len(informative),len(informative)/max(len(sa|sb),1),
        sum(u==v for u,v in zip(ta,tb))/max(n1,n2) if n1 and n2 else -1,
        sum(fuzz.ratio(u,v) for u,v in zip(ta,tb))/100/max(n1,n2) if n1 and n2 else -1,
        float(bool(a['_markets']&b['_markets'])) if a['_markets'] and b['_markets'] else -1,
        a['_date_precision'], b['_date_precision'],
    ]


FEATURE_NAMES = ['title_ratio','title_sort','title_set','title_exact','title_jaccard','title_length_ratio', 'artist_ratio','artist_sort','artist_set','artist_exact','artist_jaccard','artist_length_ratio','tracks_left','tracks_right','track_jaccard','track_fuzzy','track_sequence','track_count_ratio','track_count_difference','track_first','track_last','duration_both','duration_ratio','duration_difference','duration_exact5','year_both','year_difference','date_exact','country_exact','left_jan1','right_jan1','embedding','various_artist','title_words_left','title_words_right','tracks_min','tracks_max','source_left','source_right','artist_initial_alignment','artist_initial_containment','artist_core_ratio','title_stopword_ratio','informative_shared_tracks','informative_track_jaccard','track_order_exact','track_order_fuzzy','country_market_overlap','date_precision_left','date_precision_right']


def compute_features(records,sets):
    embeddings = {s:np.load(WORK/'emb'/(s+'.npy')) for s in SOURCES}
    import faiss
    for v in embeddings.values():faiss.normalize_L2(v)
    for (s,t),pairs in sets.items():
        path = WORK/f'features_{s}_{t}.npy'
        matrix = np.lib.format.open_memmap(str(path)+'.tmp',mode='w+',dtype=np.float32,shape=(len(pairs),len(FEATURE_NAMES)))
        es = np.einsum('ij,ij->i',embeddings[s][pairs[:,0]],embeddings[t][pairs[:,1]])
        for k,((i,j),cos) in enumerate(zip(pairs,es)):
            matrix[k] = features(records[s][i],records[t][j],float(cos))
            if k and k%200000==0:print('features',s,t,k,flush=True)
        matrix.flush()
        del matrix
        Path(str(path)+'.tmp').replace(path)
        print('features done',s,t,len(pairs),flush=True)
    write_json(WORK/'feature_names.json',FEATURE_NAMES)


def initial_score(x):
    title,artist,tracks=x[1],x[7],x[14]
    if title>.94 and artist>.94:
        return .98 if tracks<0 or tracks>.5 else .6
    if tracks>.7 and title>.65 and artist>.7:return .94
    return min(.8,.35*title+.35*artist+.3*max(tracks,0))


def apply_issue_constraints(scores,x):
    # Explicit conflicting markets or distant release years describe different
    # issues even when title, performer and recordings are the same.
    conflict=(x[:,FEATURE_NAMES.index('country_market_overlap')]==0)|(x[:,FEATURE_NAMES.index('year_difference')]>1)
    return np.where(conflict,np.minimum(scores,.001),scores)


def match(records,sets):
    config_path=WORK/'model_config.json'
    config=json.loads(config_path.read_text()) if config_path.exists() else {}
    models={}
    if config:
        from catboost import CatBoostClassifier
        for name in config['models']:
            model=CatBoostClassifier()
            model.load_model(str(WORK/name))
            models[name]=model
    results={}
    for (s,t),pairs in sets.items():
        x=np.load(WORK/f'features_{s}_{t}.npy',mmap_mode='r')
        if models:
            scores=np.mean([m.predict_proba(x)[:,1] for m in models.values()],axis=0)
            threshold=config['threshold']
        else:
            scores=np.array([initial_score(r) for r in x])
            threshold=.9
        scores=apply_issue_constraints(scores,x)
        decision=scores>=threshold
        results[(s,t)]=(pairs,scores,decision)
    write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],(dict(id1=records[s][i]['id'],id2=records[t][j]['id'],score=f'{p:.8f}',decision=int(d)) for (s,t),(pairs,scores,decisions) in results.items() for (i,j),p,d in zip(pairs,scores,decisions)))
    return results


def cluster_and_fuse(records,results):
    allrecords={r['id']:r for s in SOURCES for r in records[s]}
    parent={rid:rid for rid in allrecords}
    members={rid:{rid} for rid in allrecords}
    source_sets={rid:{allrecords[rid]['_source']} for rid in allrecords}
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    accepted=[]
    rejected=[]
    positions={r['id']:i for rows in records.values() for i,r in enumerate(rows)}
    packed={pair:arrays[0][:,0].astype(np.int64)*len(records[pair[1]])+arrays[0][:,1] for pair,arrays in results.items()}
    def pair_score(a,b):
        s,t=allrecords[a]['_source'],allrecords[b]['_source']
        if SOURCES.index(s)>SOURCES.index(t):a,b,s,t=b,a,t,s
        if s==t:return None
        query=positions[a]*len(records[t])+positions[b]
        keys=packed[(s,t)]
        k=int(np.searchsorted(keys,query))
        return float(results[(s,t)][1][k]) if k<len(keys) and keys[k]==query else None
    def source_compatible(ra,rb):
        overlap_sources=source_sets[ra]&source_sets[rb]
        if not overlap_sources:return True
        if overlap_sources!={'lastfm'}:return False
        # Permit only rich, indistinguishable Last.fm duplicate observations;
        # never use this exception for different Discogs issues or sparse titles.
        duplicates=[allrecords[rid] for rid in members[ra]|members[rb] if allrecords[rid]['_source']=='lastfm']
        signatures={(r['_title'],r['_artist_core'],tuple(r['_tracks']),r['_duration']) for r in duplicates}
        return len(signatures)==1 and bool(duplicates[0]['_tracks']) and bool(duplicates[0]['_duration'])
    edges=[]
    for (s,t),(pairs,scores,decisions) in results.items():
        edges.extend((float(p),records[s][i]['id'],records[t][j]['id']) for (i,j),p,d in zip(pairs,scores,decisions) if d)
    # Keep issue-table sources exclusive, and veto strong negative cross-links
    # before a sparse third-source record can bridge incompatible releases.
    for p,a,b in sorted(edges,key=lambda e:(-e[0],e[1],e[2])):
        ra,rb=find(a),find(b)
        if ra==rb:
            accepted.append(dict(id1=a,id2=b,score=f'{p:.8f}'))
            continue
        if not source_compatible(ra,rb):
            rejected.append((a,b,p,'source_conflict'))
            continue
        negative_bridge=False
        if len(members[ra])+len(members[rb])>2:
            for u,v in itertools.product(members[ra],members[rb]):
                q=pair_score(u,v)
                if q is not None and q<.15:
                    negative_bridge=True
                    break
        if negative_bridge:
            rejected.append((a,b,p,'strong_negative_cross_link'))
            continue
        parent[rb]=ra
        members[ra]|=members.pop(rb)
        source_sets[ra]|=source_sets.pop(rb)
        accepted.append(dict(id1=a,id2=b,score=f'{p:.8f}'))
    write_csv(OUT/'correspondences.csv',['id1','id2','score'],accepted)
    groups=collections.defaultdict(list)
    for rid in allrecords:groups[find(rid)].append(allrecords[rid])
    membership=[]
    fused=[]
    provenance=[]
    disagreements=collections.Counter()
    for group in sorted(groups.values(),key=lambda g:min(r['id'] for r in g)):
        rid=min(r['id'] for r in group)
        cid='release_'+hashlib.sha1('|'.join(sorted(r['id'] for r in group)).encode()).hexdigest()[:16]
        for r in group:membership.append(dict(record_id=r['id'],source=r['_source'],cluster_id=cid))
        row={'_id':cid,'id':rid}
        provenance.append(dict(_id=cid,attribute='id',record_ids=rid))
        for attr in ATTRS:
            if attr=='id':continue
            value,contributors=resolve(attr,group)
            row[attr]=value
            if value:provenance.append(dict(_id=cid,attribute=attr,record_ids='|'.join(sorted(contributors))))
            if len({r[attr] for r in group if r[attr]})>1:disagreements[attr]+=1
        fused.append(row)
    write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
    write_csv(OUT/'fused.csv',['_id']+ATTRS,fused)
    write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
    write_csv(WORK/'cluster_rejected.csv',['id1','id2','score','reason'],(dict(zip(['id1','id2','score','reason'],r)) for r in rejected))
    stats={'records':len(allrecords),'clusters':len(fused),'accepted_edges':len(accepted),'positive_pair_decisions':len(edges),'rejected_edges':len(rejected),'cluster_sizes':dict(collections.Counter(len(g) for g in groups.values())),'source_combinations':dict(collections.Counter('+'.join(sorted(r['_source'] for r in g)) for g in groups.values())),'attribute_disagreements':dict(disagreements),'fused_nonempty':{a:sum(bool(r[a]) for r in fused) for a in ATTRS}}
    write_json(WORK/'integration_diagnostics.json',stats)
    print('integrated',stats,flush=True)


def resolve(attr,group):
    vals=[r for r in group if r[attr]]
    if not vals:return '',[]
    if attr=='label':
        labels=list(dict.fromkeys(v for r in vals for v in r[attr].split('|') if v))
        return '|'.join(labels),[r['id'] for r in vals]
    if attr=='tracks':
        from scipy.optimize import linear_sum_assignment
        counts=collections.Counter(len(r['_tracks']) for r in vals)
        template=max(vals,key=lambda r:(counts[len(r['_tracks'])],len(r['_tracks']),-SOURCES.index(r['_source'])))
        buckets=[[(track,template)] for track in template['_tracks_raw']]
        for r in vals:
            if r is template:continue
            similarity=np.asarray([[fuzz.ratio(a,b)/100 for b in r['_tracks']] for a in template['_tracks']],dtype=np.float32)
            ia,ib=linear_sum_assignment(-similarity)
            positional=(len(r['_tracks'])==len(template['_tracks']) and np.trace(similarity)/len(buckets)>.85)
            for i,j in zip(ia,ib):
                if similarity[i,j]>=.84 or (positional and i==j and similarity[i,j]>=.65):
                    buckets[i].append((r['_tracks_raw'][j],r))
        tracks=[]
        contributors=set()
        for bucket in buckets:
            votes=collections.Counter(track.casefold() for track,r in bucket)
            track,owner=max(bucket,key=lambda item:(votes[item[0].casefold()],-SOURCES.index(item[1]['_source'])))
            if track.casefold() not in {t.casefold() for t in tracks}:tracks.append(track)
            contributors.update(r['id'] for t,r in bucket if t.casefold()==track.casefold())
        return json.dumps(tracks,ensure_ascii=False),sorted(contributors)
    if attr=='release-date':
        # Prefer a real month/day over a likely year-only January 1 placeholder
        # when all evidence refers to the same calendar year.
        years=collections.Counter(r[attr][:4] for r in vals)
        year=max(years,key=lambda y:(years[y],-int(y)))
        same=[r for r in vals if r[attr][:4]==year]
        precision=max(r['_date_precision'] for r in same)
        precise=[r for r in same if r['_date_precision']==precision]
        # Some sources already encode year-only dates as January 1.
        non_placeholder=[r for r in precise if not r[attr].endswith('-01-01')]
        vals=non_placeholder or precise
    if attr=='duration':
        # Choose an observed duration supported by the most members within 5 s.
        best=max(vals,key=lambda r:(sum(abs(int(r[attr])-int(q[attr]))<=5 for q in vals),-SOURCES.index(r['_source'])))
        return best[attr],[q['id'] for q in vals if q[attr]==best[attr]]
    def vote_key(r):
        return ' '.join(sorted(key(r[attr]).split())) if attr in ['name','artist','release-country'] else r[attr]
    votes=collections.Counter(vote_key(r) for r in vals)
    def quality(r):
        return votes[vote_key(r)],-SOURCES.index(r['_source'])
    best=max(vals,key=quality)
    return best[attr],[r['id'] for r in vals if r[attr]==best[attr]]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage',choices=['all','cached','normalize','block','features','match'],default='all')
    args=parser.parse_args()
    if args.stage=='cached':
        expected=json.loads((WORK/'cache_manifest.json').read_text())
        actual=cache_signature()
        if expected!=actual:raise RuntimeError('Cached feature manifest does not match this pipeline and its inputs; regenerate with --stage all.')
    if args.stage in ['all','cached','normalize']:normalize()
    if args.stage=='normalize':return
    records=prepare(load_records())
    if args.stage in ['all','block']:sets=block(records)
    else:sets={(s,t):np.load(WORK/f'candidates_{s}_{t}.npz')['pairs'] for s,t in itertools.combinations(SOURCES,2)}
    if args.stage=='block':return
    if args.stage=='cached':export_candidates(records,sets)
    if args.stage in ['all','features']:
        compute_features(records,sets)
        write_json(WORK/'cache_manifest.json',cache_signature())
    if args.stage=='features':return
    results=match(records,sets)
    cluster_and_fuse(records,results)


if __name__=='__main__':main()
