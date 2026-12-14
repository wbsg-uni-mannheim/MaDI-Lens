import csv,json,re,os,html,unicodedata,collections
from pathlib import Path
import ftfy,pycountry
ROOT=Path(__file__).resolve().parents[1]
ATTR=list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAP={
'discogs':dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'],['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
'musicbrainz':dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'],['id','name','artist','release-date','release-country','duration','tracks'])),
'lastfm':dict(zip(['item_code','album_title','band','album_length','tracks_track-name'],['id','name','artist','duration','tracks']))}
def write_csv(path,fields,rows):
 path=ROOT/path;path.parent.mkdir(parents=True,exist_ok=True)
 with open(str(path)+'.tmp','w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 os.replace(str(path)+'.tmp',path)
def clean(x):
 return re.sub(r'\s+',' ',html.unescape(ftfy.fix_text(str(x)))).strip()
def key(x):
 return re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKD',clean(x)).encode('ascii','ignore').decode().lower()).strip()
def artist(x,source=''):
 x=clean(x);x=re.sub(r'\s*\(\d+\)(?=\s*(?:$|\|))','',x)
 x=re.sub(r'\s*\(and others\)$','',x,flags=re.I)
 if ',' in x and '|' not in x:
  p=x.split(', ')
  if len(p)==2 and (source=='musicbrainz' or p[1] in ('The','A','An')): x=p[1]+' '+p[0]
 return x
COUNTRIES={'UK':'United Kingdom of Great Britain and Northern Ireland','US':'United States of America','USA':'United States of America','Russia':'Russian Federation','South Korea':'Korea, Republic of','North Korea':"Korea, Democratic People's Republic of",'Taiwan':'Taiwan, Province of China','Venezuela':'Venezuela, Bolivarian Republic of','Bolivia':'Bolivia, Plurinational State of','Iran':'Iran, Islamic Republic of','Vietnam':'Viet Nam','Moldova':'Moldova, Republic of','Tanzania':'Tanzania, United Republic of','Syria':'Syrian Arab Republic','Czech Republic':'Czechia','Macedonia':'North Macedonia','Reunion':'Réunion','Bosnia & Herzegovina':'Bosnia and Herzegovina'}
GENRE={'Electronic':'Electronic / Dance','Hip Hop':'Hip Hop / Rap','Funk / Soul':'R&B / Soul','Reggae':'Reggae / Dub','Stage & Screen':'Soundtrack / Score','Folk, World, & Country':'Folk','Non-Music':'','Brass & Military':'Classical',"Children's":''}
def normalize():
 import ast,datetime
 tax=list(csv.DictReader((ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open()));canon={r['Genre Name'] for r in tax}
 (ROOT/'work/taxonomy_plan.json').write_text(json.dumps({'path':'task/input/schemamatching/Music_Genres_Taxonomy.csv','canonical_column':'Genre Name','aliases':GENRE,'list_serialization':'JSON','multi_genre':'first listed primary genre','unmapped':'empty, no forced category'},indent=2))
 mapping=[];coverage=[]
 for source,mp in MAP.items():
  rows=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()));out=[]
  for c,t in mp.items():mapping.append(dict(source_dataset=source,source_column=c,target_dataset='Music Release',target_column=t,score=1))
  for raw in rows:
   r={a:'' for a in ATTR}
   for c,t in mp.items():r[t]=clean(raw[c])
   r['record_id']=r['id'];r['artist']=artist(r['artist'],source)
   title=r['name']
   # Remove source presentation wrappers, retaining edition and remix qualifiers.
   title=re.sub(r'^(?:Album:|\*popular\*|\[album\]|\[explicit\]|- new -)\s*','',title,flags=re.I)
   if source=='musicbrainz':title=re.sub(r'\s*\((?:release|album|orig\.)\)$','',title,flags=re.I)
   if ' - ' in title:
    prefix,rest=title.split(' - ',1)
    if key(artist(prefix))==key(r['artist']):title=rest.strip()
   r['name']=title
   r['release-country']=COUNTRIES.get(r['release-country'],r['release-country'])
   d=r['release-date']
   if re.fullmatch(r'\d{4}',d):d+='-01-01'
   elif re.fullmatch(r'\d{4}-\d{2}',d):d+='-01'
   try:datetime.date.fromisoformat(d)
   except ValueError:d=''
   r['release-date']=d
   try:v=int(float(r['duration']));r['duration']=str(v) if 0<v<=86400 else ''
   except ValueError:r['duration']=''
   g=r['genre'].split('|')[0];r['genre']=GENRE.get(g,g) if GENRE.get(g,g) in canon else ''
   try:tracks=ast.literal_eval(raw.get('tracks_track-name',raw.get('Attribute_9','[]')))
   except (ValueError,SyntaxError):tracks=[]
   tracks=[clean(t) for t in tracks if clean(t)]
   r['tracks']=json.dumps(tracks,ensure_ascii=False) if tracks else ''
   out.append(r)
  write_csv(f'submission/normalization/{source}.csv',['record_id']+ATTR,out)
  # Friendly shared columns give the labeler every available discriminative field.
  if not (ROOT/f'work/label_input/{source}.csv').exists():
   write_csv(f'work/label_input/{source}.csv',ATTR,[{a:r[a] for a in ATTR} for r in out])
  nn=sum(bool(raw.get('category','')) for raw in rows);ca=sum(bool(r['genre']) for r in out)
  coverage.append(dict(source=source,attribute='genre',non_null=nn,canonical=ca,unmapped=nn-ca,canonical_rate=ca/nn if nn else 1))
 write_csv('submission/sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 write_csv('work/taxonomy_coverage.csv',list(coverage[0]),coverage)
if __name__=='__main__':normalize()
