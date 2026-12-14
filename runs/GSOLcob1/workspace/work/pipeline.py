#!/usr/bin/env python3
"""Offline, deterministic company integration; training is a separate command."""
import argparse
import ast
import collections
import csv
import datetime
import hashlib
import html
import itertools
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote

import joblib
import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler, Levenshtein
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / 'work'
SUB = ROOT / 'submission'
DATA = ROOT / 'task/input/data'
TAX = ROOT / 'task/input/schemamatching'
SOURCES = ['dbpedia', 'forbes', 'fullcontact']
MAPPING = {
    'dbpedia': {'entity_uri':'id','org_name':'name','established':'founded','nation':'country','headquarters':'city','sector':'industry','total_assets_val':'assets','annual_income':'revenue','keypeople_name':'keypeople'},
    'forbes': {'forbes_url':'id','company':'name','region':'country','business_segment':'industry','asset_value':'assets','sales_figure':'revenue'},
    'fullcontact': {'Attribute_1':'id','Attribute_2':'name','Attribute_3':'country','Attribute_4':'city','Attribute_5':'keypeople','Attribute_6':'founded'},
}
ATTRS = list(json.loads((TAX/'target_schema.json').read_text())['properties'])
LEGAL = r'(?:incorporated|inc|corporation|corp|limited|ltd|llc|l\.?l\.?p|plc|p\.?l\.?c|gmbh|aktiengesellschaft|ag|sarl|sas|s\.?a\.?b?\.?\s+de\s+c\.?v\.?|s\.?p\.?a\.?|s\.?r\.?l\.?|s\.?a\.?|s\.?e\.?|n\.?v\.?|b\.?v\.?|pte|pty|co\.?|company|sdn\s+bhd|bhd|berhad|ab|a/s|a\.s\.|as|asa|oyj?|k\.?k\.?|kg|kgaa|pcl|tbk)'
GENERIC = {'the','and','of','group','holdings','holding','international','company','companies','inc','corporation','corp','limited','ltd','plc','co','sa','ag','se','nv'}
NULLS = {'', 'null', 'none', 'n/a', 'nan', 'unknown'}


def write_csv(path, fields, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.tmp')
    with tmp.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    tmp.replace(path)


def text(s):
    return re.sub(r'\s+', ' ', html.unescape(str(s or '')).strip())


def key(s):
    s = text(s).translate(str.maketrans({'ı':'i','Ł':'L','ł':'l','Ø':'O','ø':'o','Đ':'D','đ':'d','ß':'ss','Æ':'AE','æ':'ae','Œ':'OE','œ':'oe'}))
    s = unicodedata.normalize('NFKD', s).encode('ascii','ignore').decode().lower()
    s = s.replace("'", '').replace('’', '').replace('&',' and ').replace('+',' plus ')
    return ' '.join(re.findall('[a-z0-9]+', s))


def strip_legal(s):
    s = text(s)
    s = re.sub(r'\s*\((?:the|DEL|company|software company|software|retailer|conglomerate|electronics company|film company|clothing line|brand|construction firm)\)$','',s,flags=re.I)
    old = None
    while old != s:
        old = s
        s = re.sub(r'(?:[,\s_]+|^)' + LEGAL + r'[.,\s]*$', '', s, flags=re.I).strip(' ,.&')
    return s or text(old)


def namekey(s):
    return key(strip_legal(s))


def core(s):
    return ' '.join(t for t in namekey(s).split() if t not in GENERIC)


def load_sources():
    return {s:list(csv.DictReader((DATA/f'{s}.csv').open())) for s in SOURCES}


def normalize(raw):
    countries = list(csv.DictReader((TAX/'CLDR_Country_Taxonomy.csv').open()))
    country_map = {key(v):r['Country Name'] for r in countries for v in r.values() if v}
    aliases = {
        'United States of America':'United States','USA':'United States','U.S.A.':'United States',
        'United Kingdom of Great Britain and Northern Ireland':'United Kingdom',
        'England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom',
        'Republic of Ireland':'Ireland','Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Korea, North':'North Korea','Korea, South':'South Korea',
        'Taiwan, Province of China[a]':'Taiwan','Taiwan, Province of China':'Taiwan','Russian Federation':'Russia',
        'Venezuela (Bolivarian Republic of)':'Venezuela','Iran, Islamic Republic of':'Iran',
        'Georgia (country)':'Georgia','Republic of Macedonia':'North Macedonia','Macedonia':'North Macedonia',
        'Burma':'Myanmar (Burma)','The Bahamas':'Bahamas','Bosnia and Herzegovina':'Bosnia & Herzegovina',
        'Democratic Republic of the Congo':'Congo - Kinshasa','Republic of the Congo':'Congo - Brazzaville',
        'British Raj':'India','Kingdom of Portugal':'Portugal','Portuguese Empire':'Portugal',
        'Upper Canada':'Canada','Dutch Republic':'Netherlands','West Germany':'Germany','German Empire':'Germany',
        'Württemberg':'Germany','Kingdom of England':'United Kingdom','British Empire':'United Kingdom',
        'Empire of Japan':'Japan','Grand Duchy of Finland':'Finland','Soviet Union':'Russia',
        'Republic of China (1912–49)':'China','Republika Srpska':'Bosnia & Herzegovina',
        'Northern Cyprus':'Cyprus','Spanish protectorate in Morocco':'Morocco','Svalbard':'Svalbard & Jan Mayen',
        'Guanxi, Hsinchu':'Taiwan','Mailiao, Yunlin':'Taiwan','Canton Road':'Hong Kong SAR China',
        'Banking in the United States':'United States','Peerage of the United Kingdom':'United Kingdom',
    }
    country_map.update({key(a):b for a,b in aliases.items()})
    industry_rows = list(csv.DictReader((TAX/'GICS_Industry_Taxonomy.csv').open()))
    industry_map = {}
    for r in industry_rows:
        for c in ['Industry Name','Sub-Industry Name']:
            industry_map[key(r[c])] = r['Industry Name']
    for target, vals in json.loads((WORK/'industry_rules.json').read_text()).items():
        assert target in {r['Industry Name'] for r in industry_rows}, target
        for val in vals:
            industry_map[key(val)] = target
    if (WORK/'industry_extra.json').exists():
        industry_map.update({key(a):b for a,b in json.loads((WORK/'industry_extra.json').read_text()).items()})
    states = ('Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York State|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington State|West Virginia|Wisconsin|Wyoming|Ontario|Quebec|British Columbia|Alberta')
    city_alias = {'New York City':'New York','NYC':'New York','City of London':'London','Zürich':'Zurich','München':'Munich','Köln':'Cologne','København':'Copenhagen','Bengaluru':'Bangalore','Bombay':'Mumbai','Peking':'Beijing','Roma':'Rome','Milano':'Milan','St. Louis':'St Louis','Saint Louis':'St Louis'}
    city_map = {key(a):b for a,b in city_alias.items()}
    regions = states.split('|') + ['England','Scotland','Wales','Bavaria','Hesse','North Rhine-Westphalia','New South Wales','Victoria','Queensland','Western Australia','Northern Territory','South Australia','Tasmania','Auckland Region','Stockholm County','Osaka Prefecture','Tokyo Prefecture','Guangdong','Shandong','Zhejiang','Jiangsu','Fujian','Hubei','Hebei','Heilongjiang','Sichuan','Hunan','Henan','Liaoning','Shanxi','Shaanxi','Anhui','Jiangxi','Gyeonggi Province','South Gyeongsang Province','Maharashtra','Karnataka','Kerala','Tamil Nadu','Warwickshire','Merseyside','County Durham','West Midlands','Greater Manchester']
    regions += ['Washington','New York','Somerset','Hampshire','Dorset','Devon','Cornwall','Kent','Cambridgeshire','Hertfordshire','Bedfordshire','Buckinghamshire','Oxfordshire','Northamptonshire','Lincolnshire','North Lincolnshire','Yorkshire','North Yorkshire','West Yorkshire','South Yorkshire','Lancashire','Nottinghamshire','Derbyshire','Leicestershire','Worcestershire','Shropshire','Staffordshire','Surrey','Sussex','West Sussex','East Sussex','Gloucestershire','Wiltshire','Cumbria','Northumberland','Durham','Shizuoka Prefecture','Fukuoka Prefecture','Hyogo Prefecture','Kanagawa Prefecture','South Gyeongsang','Saskatchewan','Manitoba','Nova Scotia','New Brunswick','Prince Edward Island','Newfoundland and Labrador','Northwest Territories']
    regions += ['Moravia','Hatay Province','Orientale Province','Quintana Roo','Savoie','Berkshire','Gard','Languedoc-Roussillon','Veneto','Tuscany','Styria','Selangor','Arizona Territory','Inner Mongolia','Jutland','Punjab region','Punjab','Lower Saxony','Alsace','Sarawak','Yunnan','West Dunbartonshire','Essex','Isfahan Province','Piedmont','Schleswig-Holstein','Cagayan Valley','Renfrewshire','Catalonia','North Somerset','Thuringia','Orust Municipality','Mecklenburg-Vorpommern','Vale of Glamorgan','Haryana','Nunavut','Vaud','Jilin','Giza Governorate','Perak','Guizhou','Rhône-Alpes','Drôme','County Cavan','Guangxi','Terengganu','Värmland','Banten','Valencian Community','Emilia-Romagna','Dhofar Governorate','Qinghai','Andhra Pradesh','North Holland','Sicily','Kedah','Jalisco','Nakhon Pathom Province','County Donegal','Bashkortostan','Cundinamarca Department','Thurgau','Province of La Spezia','Quảng Ninh Province','Xinjiang']
    country_fragments = collections.defaultdict(set)
    for name, canonical in country_map.items():
        if len(name)>3:
            country_fragments[canonical].add(name)
    geographic_noise = {key(v) for v in regions + [r['Country Name'] for r in countries]} - {'new york','washington'}
    gazetteer = collections.defaultdict(collections.Counter)
    city_forms = {}
    for source, source_rows in raw.items():
        cols = {a:c for c,a in MAPPING[source].items()}
        if 'city' not in cols: continue
        for row in source_rows:
            v = text(row[cols['city']]).split(',')[0].strip()
            if not v or v.lower() in NULLS or len(v)>40 or re.search(r'[0-9()]|[a-z][A-Z]',v) or key(v) in geographic_noise: continue
            c = country_map.get(key(row[cols['country']]),'')
            gazetteer[c][v] += 1
            if not v.isupper(): city_forms.setdefault(key(v),v)
    city_patterns={c:re.compile('|'.join(re.escape(v) for v in sorted(vals,key=lambda v:(-len(v),v))),re.I) for c,vals in gazetteer.items() if vals}
    def city_norm(v, country):
        v = text(v)
        if v.lower() in NULLS:
            return ''
        original=v
        v = v.split(',')[0].strip()
        v = re.sub(r'^.*?\((?:district|state|Cairo suburb)\)(?=\S)', '', v)
        v = re.sub(r'^(?:Province|State|County) of [A-Z][a-z]+(?=[A-Z])', '', v)
        v = re.sub(r'\s*\([^)]*\)', '', v)
        for fragment in sorted(country_fragments[country],key=lambda word:-len(word)):
            if v[:len(fragment)].lower()==fragment and len(v)>len(fragment)+2 and v[len(fragment)].isupper():
                v=v[len(fragment):].strip()
            if v[-len(fragment):].lower()==fragment and len(v)>len(fragment)+2:
                v=v[:-len(fragment)].strip()
        for region in sorted(regions,key=lambda word:-len(word)):
            if v.startswith(region) and len(v)>len(region)+2 and v[len(region)].isupper() and not v[len(region):].startswith(' City'):
                v=v[len(region):].strip()
            if v.endswith(region) and len(v)>len(region)+2:
                v=v[:-len(region)].strip()
        suspicious = bool(re.search(r'[a-z][A-Z]|[0-9]',v))
        if suspicious and country in city_patterns:
            hits=[]
            for m in city_patterns[country].finditer(v):
                before=v[m.start()-1:m.start()]
                after=v[m.end():m.end()+1]
                if before and before.islower() and m.group()[0].islower(): continue
                if after and after.islower(): continue
                form=city_forms.get(key(m.group()),m.group())
                count=sum(n for word,n in gazetteer[country].items() if key(word)==key(form))
                hits.append((4*math.log1p(count)+min(len(form),20)*0.2-m.start()*0.002,form))
            if hits: v=max(hits)[1]
        if v==original.split(',')[0].strip():
            v = re.sub(r'(?<=[a-z])(?:'+states+r'|United States|United Kingdom|England|Scotland|Wales|Canada|Germany|France|Japan|India|China|Australia)\b.*$', '', v)
        v = re.sub(r'\s*\([^)]*\)', '', v)
        v = re.sub(r'\s+(?:United States|United Kingdom|England|Canada)$','',v).strip()
        v = city_map.get(key(v),city_forms.get(key(v),v))
        if len(v)>3 and v.isupper(): v=v.title()
        return v[:128]
    def founder_norm(v):
        if text(v).lower() in NULLS:
            return ''
        try:
            vals = ast.literal_eval(v) if v.startswith('[') else [v]
        except (ValueError,SyntaxError):
            vals = [v]
        if not isinstance(vals, list): vals = [str(vals)]
        clean=[]
        for val in vals:
            val=re.sub(r'\s*\([^)]*\)', '', text(val))
            val=re.sub(r'^(?:Dr\.?|Mr\.?|Mrs\.?)\s+', '', val)
            if key(val) in {'chief executive officer','president','doctor of medicine','founder','ceo','chairman'}: continue
            if val and len(val)<=120 and key(val) not in {key(x) for x in clean}: clean.append(val)
        return json.dumps(clean[:20],ensure_ascii=False) if clean else ''
    normalized={}
    coverage=[]
    for source, rows in raw.items():
        normalized[source]=[]
        for original in rows:
            row={a:'' for a in ATTRS}
            for c,a in MAPPING[source].items(): row[a]=text(original[c])
            row['record_id']=original[next(c for c,a in MAPPING[source].items() if a=='id')]
            row['id']=row['record_id']
            if source=='dbpedia' and ('�' in row['name'] or '�?' in row['name']):
                row['name']=re.sub(r'\s*\([^)]*\)$','',unquote(row['id'].rsplit('/',1)[-1]).replace('_',' '))
            row['name']=strip_legal(row['name'])
            row['country']=country_map.get(key(row['country']),'')
            row['industry']=industry_map.get(key(row['industry']),'')
            row['city']=city_norm(row['city'],row['country'])
            row['keypeople']=founder_norm(row['keypeople'])
            try:
                d=datetime.date.fromisoformat(row['founded'])
                row['founded']=d.isoformat() if datetime.date(1700,1,1)<=d<=datetime.date(2016,12,31) else ''
            except ValueError:
                m=re.fullmatch(r'(\d{4})',row['founded'])
                row['founded']=m[1]+'-01-01' if m and 1700<=int(m[1])<=2016 else ''
            for attr,bound in [('assets',4e12),('revenue',1e12)]:
                try:
                    v=float(row[attr].replace(',',''))
                    row[attr]=str(round(v)) if math.isfinite(v) and 0<=v<=bound else ''
                except ValueError: row[attr]=''
            normalized[source].append(row)
        write_csv(SUB/'normalization'/f'{source}.csv',['record_id']+ATTRS,normalized[source])
        for attr in ['country','industry']:
            col=next((c for c,a in MAPPING[source].items() if a==attr),None)
            nonnull=sum(bool(text(r[col])) for r in rows) if col else 0
            canonical=sum(bool(r[attr]) for r in normalized[source])
            coverage.append(dict(source=source,attribute=attr,non_null=nonnull,canonical=canonical,unmapped=nonnull-canonical,canonical_rate=canonical/nonnull if nonnull else ''))
    write_csv(SUB/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],[dict(source_dataset=s,source_column=c,target_dataset='companies',target_column=a,score=1) for s,m in MAPPING.items() for c,a in m.items()])
    write_csv(WORK/'taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
    write_json(WORK/'taxonomy_plan.json',{'country':{'path':'task/input/schemamatching/CLDR_Country_Taxonomy.csv','canonical':'Country Name','aliases':['Country Short Name','Country Variant Name','Territory Code'],'exhaustive':True},'industry':{'path':'task/input/schemamatching/GICS_Industry_Taxonomy.csv','canonical':'Industry Name','aliases':['Sub-Industry Name'],'exhaustive':True},'unmapped':'empty; no forced category for semantically ambiguous values','list_serialization':'JSON','money':'Already in absolute dollars in both CSVs; do not multiply Forbes values by 1e9 despite metadata description.'})
    return normalized


def prepare(normalized):
    records=[]
    offsets={}
    raw_sources=load_sources()
    for source, rows in normalized.items():
        offsets[source]=(len(records),len(records)+len(rows))
        cols={a:c for c,a in MAPPING[source].items()}
        for row,original in zip(rows,raw_sources[source]):
            records.append(dict(row,source=source,_raw_name=original[cols['name']],_raw_city=original.get(cols.get('city',''),'')))
    names=[r['name'] for r in records]
    nk=[namekey(n) for n in names]
    ck=[core(n) for n in names]
    aliases=[]
    for r in records:
        val=unquote(r['id'].rsplit('/',1)[-1]).replace('_',' ') if r['source']=='dbpedia' else r['name']
        aliases.append(namekey(re.sub(r'\s*\([^)]*\)$','',val)))
    vectorizer=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=1,sublinear_tf=True,dtype=np.float32)
    tf=vectorizer.fit_transform(nk)
    em=np.concatenate([np.load(WORK/'emb'/f'{s}.npy') for s in SOURCES])
    em/=np.maximum(np.linalg.norm(em,axis=1,keepdims=True),1e-8)
    df=collections.Counter(t for n in ck for t in set(n.split()))
    idf={t:math.log((len(records)+1)/(v+1)) for t,v in df.items()}
    return records, offsets,nk,ck,aliases,tf,em,idf


def block(prepared):
    records,offsets,nk,ck,aliases,tf,em,idf=prepared
    pairs=set()
    stats={}
    def add_top(mat, a0,b0,k,threshold=0):
        if hasattr(mat,'toarray'): mat=mat.toarray()
        k=min(k,mat.shape[1])
        idx=np.argpartition(mat,-k,axis=1)[:,-k:]
        rr=np.repeat(np.arange(mat.shape[0]),k)
        cc=idx.ravel()
        for i,j in zip(rr,cc):
            if mat[i,j]>threshold: pairs.add((a0+int(i),b0+int(j)))
    for sa,sb in itertools.combinations(SOURCES,2):
        a0,a1=offsets[sa]; b0,b1=offsets[sb]
        before=len(pairs)
        for start in range(a0,a1,256):
            end=min(a1,start+256)
            add_top(tf[start:end]@tf[b0:b1].T,start,b0,12,0.08)
            add_top(em[start:end]@em[b0:b1].T,start,b0,15)
        for start in range(b0,b1,256):
            end=min(b1,start+256)
            local=set()
            # Reverse neighbors are reoriented into source order below.
            old=pairs; pairs=local
            add_top(tf[start:end]@tf[a0:a1].T,start,a0,12,0.08)
            add_top(em[start:end]@em[a0:a1].T,start,a0,20)
            pairs=old
            pairs.update((j,i) for i,j in local)
        for vals in [nk,ck,aliases]:
            index=collections.defaultdict(list)
            for j in range(b0,b1):
                if vals[j]: index[vals[j].replace(' ','')].append(j)
            for i in range(a0,a1):
                for j in index.get(vals[i].replace(' ',''),[]): pairs.add((i,j))
        ai=collections.defaultdict(list); bi=collections.defaultdict(list)
        for i in range(a0,a1):
            for t in set(ck[i].split()):
                if len(t)>2: ai[t].append(i)
        for j in range(b0,b1):
            for t in set(ck[j].split()):
                if len(t)>2: bi[t].append(j)
        for t in ai.keys()&bi.keys():
            if len(ai[t])*len(bi[t])<=1500:
                pairs.update(itertools.product(ai[t],bi[t]))
        stats[f'{sa}:{sb}']={'possible':(a1-a0)*(b1-b0),'candidates':len(pairs)-before}
    arr=np.array(sorted(pairs),dtype=np.int32)
    counts=np.bincount(arr.ravel(),minlength=len(records))
    stats['per_record']={'min':int(counts.min()),'median':float(np.median(counts)),'p95':float(np.percentile(counts,95)),'max':int(counts.max()),'zero':int(sum(counts==0))}
    write_json(WORK/'blocking_metrics.json',stats)
    write_csv(SUB/'blocking/candidates.csv',['id1','id2'],({'id1':records[i]['id'],'id2':records[j]['id']} for i,j in arr))
    print('Blocking',len(arr),stats,flush=True)
    return arr


def acronym(n):
    return ''.join(t[0] for t in n.split() if t not in {'the','and','of','for','de','a'} and t)


def features(prepared,pairs):
    records,offsets,nk,ck,aliases,tf,em,idf=prepared
    toks=[set(n.split()) for n in ck]
    city=[key(r['city']) for r in records]
    country=[r['country'] for r in records]
    ac=[acronym(n) for n in ck]
    raw_names=[key(r['_raw_name']) for r in records]
    founders=[set(key(x) for x in json.loads(r['keypeople'])) if r['keypeople'] else set() for r in records]
    uri_names=[key(unquote(r['id'].rsplit('/',1)[-1]).replace('_',' ')) if r['source']=='dbpedia' else key(r['_raw_name']) for r in records]
    def compare(a,b):
        return float(a==b) if a and b else -1.
    sims=np.asarray(tf[pairs[:,0]].multiply(tf[pairs[:,1]]).sum(axis=1)).ravel()
    esims=np.einsum('ij,ij->i',em[pairs[:,0]],em[pairs[:,1]])
    vals=[]
    for p,(i,j) in enumerate(pairs):
        a,b=nk[i],nk[j]; x,y=ck[i],ck[j]
        ti,tj=toks[i],toks[j]; both=ti&tj; union=ti|tj
        wi=sum(idf[t] for t in ti); wj=sum(idf[t] for t in tj); wb=sum(idf[t] for t in both)
        ai,aj=ac[i],ac[j]
        extras=(ti^tj)
        v=[float(a==b),float(x==y),float(a.replace(' ','')==b.replace(' ','')),fuzz.ratio(a,b)/100,fuzz.WRatio(a,b)/100,fuzz.token_sort_ratio(a,b)/100,fuzz.token_set_ratio(a,b)/100,fuzz.partial_ratio(a,b)/100,JaroWinkler.normalized_similarity(a,b),Levenshtein.normalized_similarity(a,b),fuzz.ratio(x,y)/100,fuzz.token_sort_ratio(x,y)/100,fuzz.token_set_ratio(x,y)/100,len(both)/max(len(union),1),len(both)/max(min(len(ti),len(tj)),1),wb/max(wi+wj-wb,1e-6),wb/max(min(wi,wj),1e-6),max([idf[t] for t in both] or [0]),min(len(a),len(b))/max(len(a),len(b),1),min(len(ti),len(tj))/max(len(ti),len(tj),1),float(bool(x and y) and (x in y or y in x)),float(len(ai)>1 and ai==aj),float(len(ai)>1 and ai==y.replace(' ','')),float(len(aj)>1 and aj==x.replace(' ','')),float(len(ai)>1 and ai in tj),float(len(aj)>1 and aj in ti),sims[p],esims[p],max(fuzz.ratio(aliases[i],b),fuzz.ratio(a,aliases[j]))/100,compare(country[i],country[j]),compare(city[i],city[j]),fuzz.ratio(city[i],city[j])/100 if city[i] and city[j] else -1,compare(records[i]['industry'],records[j]['industry'])]
        for attr in ['founded','assets','revenue']:
            va,vb=records[i][attr],records[j][attr]
            if va and vb:
                if attr=='founded':
                    diff=abs(int(va[:4])-int(vb[:4])); v.extend([float(diff==0),float(diff<=2),min(diff,100)/100])
                else:
                    va,vb=float(va),float(vb); ratio=min(va,vb)/max(va,vb,1); v.extend([ratio,float(ratio>=0.95),min(abs(math.log1p(va)-math.log1p(vb)),20)/20])
            else: v.extend([-1,-1,-1])
        v += [float(records[i]['source']=='dbpedia' and records[j]['source']=='forbes'),float(records[i]['source']=='dbpedia' and records[j]['source']=='fullcontact'),float(records[i]['source']=='forbes' and records[j]['source']=='fullcontact'),float(any(t in extras for t in ['bank','insurance','securities','financial','holdings','group','pharmaceuticals','electronics','mobile','telecom','power','energy','resources','steel','mining','petroleum','capital','motor','motors','america','europe','asia','india','china','canada','uk','usa','australia'])),float('bank' in ti and 'bank' in tj),float(bool(ti-tj)),float(bool(tj-ti)),len(a),len(b)]
        fi,fj=founders[i],founders[j]
        full_extras=set(a.split())^set(b.split())
        regional={'america','americas','europe','asia','india','china','canada','uk','usa','australia','germany','france','singapore','japan','africa','east','west','north','south','regional','division','subsidiary'}
        v += [fuzz.ratio(raw_names[i],raw_names[j])/100,fuzz.token_sort_ratio(raw_names[i],raw_names[j])/100,fuzz.ratio(uri_names[i],b)/100,fuzz.ratio(a,uri_names[j])/100,float(bool(full_extras&regional)),float('international' in full_extras),float('holdings' in full_extras or 'holding' in full_extras),float('group' in full_extras),float(fi==fj) if fi and fj else -1,float(bool(fi&fj)) if fi and fj else -1,len(fi&fj)/len(fi|fj) if fi and fj else -1,max([fuzz.ratio(u,w)/100 for u in fi for w in fj] or [-1])]
        vals.append(v)
    return np.asarray(vals,dtype=np.float32)


def score(prepared,pairs,X):
    path=WORK/'matcher.joblib'
    if path.exists():
        model=joblib.load(path)
        scores=sum(w*m.predict_proba(X)[:,1] for w,m in model['models'])
        threshold=model['threshold']
    else:
        scores=np.clip(0.04+0.93*X[:,0]+0.85*(X[:,3]>0.93)*(X[:,29]!=0)+0.9*X[:,1],0,0.995)
        threshold=0.8
    decisions=scores>=threshold
    records=prepared[0]
    overrides_path=WORK/'pair_overrides.csv'
    if overrides_path.exists():
        overrides={(r['id1'],r['id2']):int(r['label']) for r in csv.DictReader(overrides_path.open())}
        overrides.update({(b,a):v for (a,b),v in list(overrides.items())})
        for k,(i,j) in enumerate(pairs):
            v=overrides.get((records[i]['id'],records[j]['id']))
            if v is not None: scores[k]=0.9999 if v else 0.0001; decisions[k]=bool(v)
    write_csv(SUB/'matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':records[i]['id'],'id2':records[j]['id'],'score':f'{scores[k]:.7f}','decision':int(decisions[k])} for k,(i,j) in enumerate(pairs)))
    return scores,decisions


def cluster(prepared,pairs,scores,decisions):
    records=prepared[0]
    parent=list(range(len(records)))
    members={i:[i] for i in parent}
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]; i=parent[i]
        return i
    accepted=[]; rejected=[]
    index={r['id']:i for i,r in enumerate(records)}
    cannot_link=set()
    if (WORK/'pair_overrides.csv').exists():
        for row in csv.DictReader((WORK/'pair_overrides.csv').open()):
            if row['label']=='0': cannot_link.add(tuple(sorted((index[row['id1']],index[row['id2']]))))
    order=sorted(np.flatnonzero(decisions),key=lambda p:(-float(scores[p]),int(pairs[p,0]),int(pairs[p,1])))
    for p in order:
        i,j=map(int,pairs[p]); a,b=root(i),root(j)
        if a==b:
            accepted.append(p); continue
        # Duplicate FullContact profiles are real; DBpedia and Forbes are entity catalogs.
        overlap={records[k]['source'] for k in members[a]}&{records[k]['source'] for k in members[b]}
        conflict=bool(overlap-{'fullcontact'})
        if any(tuple(sorted((k,l))) in cannot_link for k in members[a] for l in members[b]): conflict=True
        if 'fullcontact' in overlap:
            left=[k for k in members[a] if records[k]['source']=='fullcontact']
            right=[k for k in members[b] if records[k]['source']=='fullcontact']
            if any(fuzz.ratio(core(records[k]['name']),core(records[l]['name']))<88 for k in left for l in right): conflict=True
        if conflict:
            rejected.append(p); continue
        parent[b]=a; members[a]+=members.pop(b); accepted.append(p)
    groups=collections.defaultdict(list)
    for i in range(len(records)): groups[root(i)].append(i)
    clusters=sorted(groups.values(),key=lambda group:min(records[i]['id'] for i in group))
    write_csv(SUB/'correspondences.csv',['id1','id2','score'],({'id1':records[pairs[p,0]]['id'],'id2':records[pairs[p,1]]['id'],'score':f'{scores[p]:.7f}'} for p in sorted(accepted)))
    write_csv(WORK/'clustering_rejected.csv',['id1','id2','score'],({'id1':records[pairs[p,0]]['id'],'id2':records[pairs[p,1]]['id'],'score':f'{scores[p]:.7f}'} for p in rejected))
    return clusters


def fuse(prepared,clusters):
    records=prepared[0]
    membership=[]; fused=[]; provenance=[]
    conflicts=collections.Counter(); populated=collections.Counter()
    priority={'name':['forbes','dbpedia','fullcontact'],'founded':['dbpedia','fullcontact','forbes'],'country':['forbes','dbpedia','fullcontact'],'city':['dbpedia','fullcontact','forbes'],'industry':['forbes','dbpedia','fullcontact'],'assets':['forbes','dbpedia','fullcontact'],'revenue':['forbes','dbpedia','fullcontact'],'keypeople':['dbpedia','fullcontact','forbes']}
    for group in clusters:
        rows=[records[i] for i in group]
        cid='company_'+hashlib.sha1(min(r['id'] for r in rows).encode()).hexdigest()[:16]
        out={'_id':cid,'id':cid}
        for row in rows: membership.append({'record_id':row['id'],'source':row['source'],'cluster_id':cid})
        for attr in ATTRS:
            if attr=='id': continue
            candidates=[r for r in rows if r[attr]]
            if not candidates: out[attr]=''; continue
            populated[attr]+=1
            def equivalent(v):
                if attr=='founded': return v[:4]
                if attr=='keypeople': return tuple(sorted(key(x) for x in json.loads(v)))
                if attr in ['name','city','country']: return key(v)
                return v
            votes=collections.Counter(equivalent(r[attr]) for r in candidates)
            if len(votes)>1: conflicts[attr]+=1
            # For financial values use the complete, standardized Forbes reporting table;
            # averaging observations from different years/units creates an unsupported value.
            candidates.sort(key=lambda r:(-votes[equivalent(r[attr])] if attr in ['country','founded','city'] else 0,priority[attr].index(r['source']),r['id']))
            chosen=candidates[0]
            if attr=='keypeople':
                # A source-supported strict superset can complete a partial founder list;
                # conflicting lists are never blindly unioned.
                base=set(equivalent(chosen[attr]))
                supersets=[r for r in candidates if base < set(equivalent(r[attr]))]
                if supersets:
                    supersets.sort(key=lambda r:(-len(equivalent(r[attr])),priority[attr].index(r['source']),r['id']))
                    chosen=supersets[0]
            if attr=='city':
                # Prefer a clean profile city to a concatenated DBpedia location when both
                # agree on country. Do not let a regional-office location override global HQ.
                fc=[r for r in candidates if r['source']=='fullcontact' and r['country'] and r['country']==out.get('country')]
                db=[r for r in candidates if r['source']=='dbpedia']
                if fc and db and (key(fc[0]['city']) in key(db[0]['_raw_city']) or len(db[0]['city'])>45): chosen=fc[0]
            out[attr]=chosen[attr]
            supporters=[r['id'] for r in candidates if equivalent(r[attr])==equivalent(chosen[attr])]
            provenance.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(sorted(supporters))})
        fused.append(out)
    write_csv(SUB/'membership.csv',['record_id','source','cluster_id'],membership)
    write_csv(SUB/'fused.csv',['_id']+ATTRS,fused)
    write_csv(SUB/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
    stats={'records':len(records),'entities':len(clusters),'cluster_sizes':dict(collections.Counter(map(len,clusters))),'populated':dict(populated),'conflicting_clusters':dict(conflicts),'missing':{a:sum(not r.get(a) for r in fused) for a in ATTRS if a!='id'}}
    write_json(WORK/'fusion_metrics.json',stats)
    print('Fusion',stats,flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--refresh',action='store_true')
    args=parser.parse_args()
    raw=load_sources()
    normalized=normalize(raw)
    prepared=prepare(normalized)
    # Cache keys include all evidence and configuration that influence candidates/features.
    signature=hashlib.sha256(json.dumps(normalized,sort_keys=True).encode()+b'features-v3-block-v1').hexdigest()
    cp=WORK/'candidate_features.npz'
    if cp.exists() and not args.refresh:
        cache=np.load(cp)
        if str(cache['signature'])==signature:
            pairs=cache['pairs']; X=cache['X']
            write_csv(SUB/'blocking/candidates.csv',['id1','id2'],({'id1':prepared[0][i]['id'],'id2':prepared[0][j]['id']} for i,j in pairs))
        else: cp=None
    else: cp=None
    if cp is None:
        pairs=block(prepared)
        X=features(prepared,pairs)
        np.savez_compressed(WORK/'candidate_features.npz',signature=signature,pairs=pairs,X=X)
    print('Features',X.shape,flush=True)
    scores,decisions=score(prepared,pairs,X)
    clusters=cluster(prepared,pairs,scores,decisions)
    fuse(prepared,clusters)
    if (WORK/'report.md').exists():
        tmp=SUB/'report.md.tmp'; tmp.write_text((WORK/'report.md').read_text()); tmp.replace(SUB/'report.md')

if __name__=='__main__': main()
