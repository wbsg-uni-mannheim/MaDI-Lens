import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from normalize import ROOT, OUT, ATTRS, MAP, key, write_csv, normalize, PARENTS
import csv, json, re, itertools, math, hashlib, collections
import numpy as np
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
import joblib

def title_text(t):
 t=t.casefold().replace('&',' and ')
 t=re.sub(r'\((?:[^)]*video game[^)]*|[^)]*computer game[^)]*)\)',' ',t)
 t=re.sub(r'[^\w\s]',' ',t)
 roman={'ii':'2','iii':'3','iv':'4','v':'5','vi':'6','vii':'7','viii':'8','ix':'9','x':'10','xi':'11','xii':'12','xiii':'13','xiv':'14','xv':'15','xvi':'16'}
 t=re.sub(r'^(?:disney(?: s)?(?: pixar)?|dreamworks|tom clancy s)\s+','',t)
 ts=[roman.get(w,w) for w in t.split() if w not in ['the','a','an']]
 return ' '.join(ts)
def load():
 records=[]
 for source in MAP:
  raw=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()))
  emb=np.load(ROOT/f'work/emb/{source}.npy')
  emb=emb/np.maximum(np.linalg.norm(emb,axis=1,keepdims=True),1e-12)
  for row_index,(n,r) in enumerate(zip(csv.DictReader((OUT/f'normalization/{source}.csv').open()),raw)):
   n['_embedding']=emb[row_index]
   n['_source']=source
   n['_rawtitle']=r[next(c for c,a in MAP[source].items() if a=='name')]
   n['_identity']=key(n['_rawtitle'])
   n['_title']=title_text(n['name']); n['_compact']=key(n['_title'])
   n['_dev']=key(n['developer']); n['_tokens']=set(n['_title'].split())
   n['_nums']=set(re.findall(r'\d+',n['_title']))
   n['_number_ids']={int(v)%100 if int(v)>=1900 else int(v) for v in n['_nums']}
   n['_alpha']=key(re.sub(r'\d+','',n['_title']))
   n['_episode']=bool(n['_tokens']&{'episode','chapter'})
   n['_collection']=bool(n['_tokens']&{'collection','trilogy','anthology','compilation'})
   n['_genres']=set(json.loads(n['genres'])) if n['genres'] else set()
   n['_year']=int(n['releaseYear'][:4]) if n['releaseYear'] else 0
   n['_wiki_year']=int(m[1]) if (m:=re.search(r'\((\d{4})(?: video game)?\)',n['_rawtitle'])) else 0
   n['_aggregate']=bool(re.search(r'^List of |\((?:video game |game )?series\)|video game collections$',n['_rawtitle'],re.I))
   records.append(n)
 return records

def block(records):
 cache=ROOT/'work/candidate_indices.npy'
 # Rebuild all blocks deterministically; cache is only for diagnosis, never a hidden input.
 groups=collections.defaultdict(list)
 for i,r in enumerate(records): groups[(r['_source'],r['platform'],r['_title'])].append(i)
 pairs=set(); methods=collections.Counter()
 def add(gs,hs,method):
  before=len(pairs)
  for a in gs:
   for b in hs:
    if records[a]['_source']!=records[b]['_source']: pairs.add((min(a,b),max(a,b)))
  methods[method]+=len(pairs)-before
 exact=collections.defaultdict(list)
 for i,r in enumerate(records):
  if r['_compact']: exact[r['_compact']].append(i)
 for vals in exact.values():
  by=collections.defaultdict(list)
  for i in vals: by[records[i]['_source']].append(i)
  for s,t in itertools.combinations(sorted(by),2): add(by[s],by[t],'exact_title_any_platform')
 titles=sorted({r['_title'] for r in records if r['_title']}); ti={t:i for i,t in enumerate(titles)}
 vectorizer=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=1,sublinear_tf=True,dtype=np.float32)
 matrix=vectorizer.fit_transform(titles)
 bysp=collections.defaultdict(list)
 for g in groups:
  if g[1] and g[2]: bysp[g[:2]].append(g)
 platforms=sorted({r['platform'] for r in records if r['platform']})
 for s,t in itertools.combinations(MAP,2):
  print('Blocking',s,t,flush=True)
  for p in platforms:
   lg=bysp.get((s,p),[]); rg=bysp.get((t,p),[])
   if not lg or not rg: continue
   lm=matrix[[ti[g[2]] for g in lg]]; rm=matrix[[ti[g[2]] for g in rg]]
   # Symmetric top-12 character neighbors within each exact canonical platform.
   for left,right,mat in [(lg,rg,lm@rm.T),(rg,lg,rm@lm.T)]:
    mat=mat.tocsr()
    for j,g in enumerate(left):
     start,end=mat.indptr[j:j+2]; data=mat.data[start:end]; ids=mat.indices[start:end]
     sel=np.argsort(-data,kind='stable')[:12]
     for k in sel:
      if data[k]>=.12: add(groups[g],groups[right[int(ids[k])]],'platform_char_neighbors')
 # Independent semantic route, using cached row-aligned embeddings only.
 import faiss
 faiss.omp_set_num_threads(4)
 for s,t in itertools.combinations(MAP,2):
  for p in platforms:
   left=[i for g in bysp.get((s,p),[]) for i in groups[g]]
   right=[i for g in bysp.get((t,p),[]) for i in groups[g]]
   if not left or not right:continue
   lm=np.stack([records[i]['_embedding'] for i in left]); rm=np.stack([records[i]['_embedding'] for i in right])
   for li,ri,lmat,rmat in [(left,right,lm,rm),(right,left,rm,lm)]:
    index=faiss.IndexFlatIP(256);index.add(rmat)
    distances,neighbors=index.search(lmat,min(8,len(ri)))
    for q,i in enumerate(li):
     for d,j in zip(distances[q],neighbors[q]):
      if d>=.45:add([i],[ri[int(j)]],'platform_embedding_neighbors')
 # Extra lexical route ignoring platform for records with no platform.
 missing=[i for i,r in enumerate(records) if not r['platform'] and r['_title']]
 for i in missing:
  sim=(matrix[ti[records[i]['_title']]]@matrix.T).tocsr()
  chosen=np.argsort(-sim.data)[:8]
  for j in chosen:
   if sim.data[j]>=.45:
    title=titles[int(sim.indices[j])]
    for g, vals in groups.items():
     if g[0]!=records[i]['_source'] and g[2]==title: add([i],vals,'missing_platform_title')
 pairs=np.array(sorted(pairs),dtype=np.int32)
 np.save(cache,pairs)
 print('Candidates',len(pairs),methods,flush=True)
 write_csv(OUT/'blocking/candidates.csv',['id1','id2'],({'id1':records[a]['record_id'],'id2':records[b]['record_id']} for a,b in pairs))
 counts=collections.Counter(i for pair in pairs for i in pair)
 universe=sum(sum(r['_source']==s for r in records)*sum(r['_source']==t for r in records) for s,t in itertools.combinations(MAP,2))
 stats={'count':len(pairs),'full_cross_source_universe':universe,'reduction_ratio':1-len(pairs)/universe,'method_unique_additions':dict(methods),'per_source':{s:{'zero_candidates':sum(i not in counts for i,r in enumerate(records) if r['_source']==s),'candidate_count_quantiles':np.quantile([counts[i] for i,r in enumerate(records) if r['_source']==s],[0,.5,.9,.99,1]).tolist()} for s in MAP},'by_source_pair':dict(collections.Counter(records[a]['_source']+'--'+records[b]['_source'] for a,b in pairs))}
 (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps(stats,indent=2))
 return pairs

FEATURES=['title_exact','compact_exact','ratio','wratio','token_sort','token_set','jaccard','containment','length_ratio','number_equal','number_conflict','year_equal','year_close','year_diff','year_missing','developer_equal','developer_ratio','developer_token','developer_missing','platform_equal','platform_conflict','platform_missing','genre_jaccard','critic_diff','user_diff','esrb_equal','wiki_year_diff','dbpedia_pair','sales_metacritic','embedding_cosine','alpha_stem_exact','numeric_identity_equal','episode_mismatch','collection_mismatch','tail_ratio']
def features(a,b):
 ta,tb=a['_title'],b['_title']; sa,sb=a['_tokens'],b['_tokens']; inter=len(sa&sb)
 ya,yb=a['_year'],b['_year']; yd=abs(ya-yb) if ya and yb else 0
 da,db=a['_dev'],b['_dev']; pa,pb=a['platform'],b['platform']
 ga,gb=a['_genres'],b['_genres']
 def diff(c,scale):
  return abs(float(a[c])-float(b[c]))/scale if a[c] and b[c] else -1
 wy=max(abs(a['_wiki_year']-yb) if a['_wiki_year'] and yb else 0,abs(b['_wiki_year']-ya) if b['_wiki_year'] and ya else 0)
 return [ta==tb,a['_compact']==b['_compact'],fuzz.ratio(ta,tb)/100,fuzz.WRatio(ta,tb)/100,fuzz.token_sort_ratio(ta,tb)/100,fuzz.token_set_ratio(ta,tb)/100,inter/max(1,len(sa|sb)),inter/max(1,min(len(sa),len(sb))),min(len(ta),len(tb))/max(1,len(ta),len(tb)),a['_nums']==b['_nums'],bool(a['_nums']!=b['_nums'] and (a['_nums'] or b['_nums'])),bool(ya and yb and yd==0),bool(ya and yb and yd<=1),min(yd,30)/30,not(ya and yb),bool(da and db and da==db),fuzz.ratio(da,db)/100 if da and db else 0,fuzz.token_set_ratio(a['developer'],b['developer'])/100 if da and db else 0,not(da and db),bool(pa and pb and pa==pb),bool(pa and pb and pa!=pb),not(pa and pb),len(ga&gb)/max(1,len(ga|gb)),diff('criticScore',100),diff('userScore',10),bool(a['ESRB'] and a['ESRB']==b['ESRB']),min(wy,30)/30,'dbpedia' in (a['_source'],b['_source']),set([a['_source'],b['_source']])=={'sales','metacritic'},float(np.dot(a['_embedding'],b['_embedding'])),a['_alpha']==b['_alpha'],a['_number_ids']==b['_number_ids'],a['_episode']!=b['_episode'],a['_collection']!=b['_collection'],fuzz.ratio(' '.join(ta.split()[-2:]),' '.join(tb.split()[-2:]))/100]

def score(records,pairs):
 xs=[]
 for j,(a,b) in enumerate(pairs):
  xs.append(features(records[a],records[b]))
  if j and j%300000==0: print('Features',j,flush=True)
 x=np.asarray(xs,dtype=np.float32); del xs
 np.save(ROOT/'work/candidate_features.npy',x)
 modelpath=ROOT/'work/matcher.joblib'
 if modelpath.exists():
  saved=joblib.load(modelpath); scores=saved['model'].predict_proba(x)[:,1]; threshold=saved['threshold']
 else:
  scores=np.clip(.06+.65*x[:,0]+.1*x[:,15]+.1*x[:,11]+.08*x[:,2],0,.999)
  scores=np.where((x[:,2]>.87)&(x[:,16]>.7)&(x[:,12]>0),np.maximum(scores,.91),scores)
  threshold=.85
 scores=constrain(records,pairs,x,scores)
 decisions=scores>=threshold
 np.savez(ROOT/'work/final_pair_scores.npz',scores=scores,decisions=decisions)
 write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'score':f'{scores[j]:.8f}','decision':int(decisions[j])} for j,(a,b) in enumerate(pairs)))
 print('Matches before clustering',int(decisions.sum()),'threshold',threshold,flush=True)
 return scores,decisions

def constrain(records,pairs,x,scores):
 # Different actual platforms are different entities, regardless of a learned score.
 scores=np.where((x[:,20]>0)|(x[:,21]>0),np.minimum(scores,.001),scores)
 # Compact-exact names with platform agreement are strong identity evidence;
 # source dates/studios can be Cartesian DBpedia noise, not distinct games.
 exact=(x[:,1]>0)&(x[:,19]>0)
 # Do not allow this bypass when the same source contains homonymous games.
 amb=collections.defaultdict(set)
 for r in records: amb[(r['_source'],r['platform'],r['_compact'])].add(r['_identity'])
 for j,(a,b) in enumerate(pairs):
  if exact[j] and any(len(amb[(records[k]['_source'],records[k]['platform'],records[k]['_compact'])])>1 for k in [a,b]):
   exact[j]=False
 scores=np.where(exact,1.0,np.minimum(scores,.999))
 # Reviewed optional franchise numbering is an exception to the otherwise
 # discriminative same-stem sequel rule, not an automatic positive label.
 reviewed=set(); byid={r['record_id']:r for r in records}
 for row in csv.DictReader((ROOT/'work/matching_aliases.csv').open()):
  if row['label']=='1':
   a,b=byid[row['id1']],byid[row['id2']]
   reviewed.add((a['platform'],tuple(sorted([a['_compact'],b['_compact']]))))
 for j,(a,b) in enumerate(pairs):
  ra,rb=records[a],records[b]
  bad_number=bool(x[j,30] and not x[j,31])
  variant_mismatch=bool(x[j,32] or x[j,33])
  exception=(ra['platform'],tuple(sorted([ra['_compact'],rb['_compact']]))) in reviewed
  if ra['_aggregate'] or rb['_aggregate'] or ((bad_number or variant_mismatch) and not exception):
   scores[j]=min(scores[j],.001)
 return scores

def cluster_and_fuse(records,pairs,scores,decisions):
 parent=list(range(len(records))); members={i:[i] for i in parent}
 def find(i):
  while parent[i]!=i: parent[i]=parent[parent[i]]; i=parent[i]
  return i
 def merge(a,b):
  a,b=find(a),find(b)
  if a==b:return True
  if len(members[a])<len(members[b]):a,b=b,a
  parent[b]=a; members[a].extend(members.pop(b)); return True
 # DBpedia has repeated projections of the same title-platform entity.
 same=collections.defaultdict(list)
 for i,r in enumerate(records):
  if r['platform'] and not r['_aggregate']: same[(r['_source'],r['platform'],r['_identity'])].append(i)
 for vals in same.values():
  for i in vals[1:]:merge(vals[0],i)
 accepted=[]; blocked=collections.Counter()
 for j in sorted(np.flatnonzero(decisions),key=lambda j:(-scores[j],int(pairs[j,0]),int(pairs[j,1]))):
  a,b=map(int,pairs[j]); ra,rb=find(a),find(b)
  if ra!=rb:
   # Permit duplicate source projections, but never join two distinct titles
   # from one source by a weak transitive bridge.
   by=collections.defaultdict(set)
   for i in members[ra]+members[rb]: by[records[i]['_source']].add(records[i]['_identity'])
   if any(len(v)>1 for v in by.values()):blocked['same_source_distinct_title']+=1; continue
   platforms={records[i]['platform'] for i in members[ra]+members[rb] if records[i]['platform']}
   if len(platforms)>1: blocked['platform_conflict']+=1; continue
   merge(ra,rb)
  accepted.append({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'score':f'{scores[j]:.8f}'})
 write_csv(OUT/'correspondences.csv',['id1','id2','score'],accepted)
 # Voting is source-balanced so repeated DBpedia projections do not overwhelm
 # agreement between independent tables. Tie order is explicit, not inferred accuracy.
 priority={'metacritic':0,'sales':1,'dbpedia':2}
 def resolve(rs,attr):
  vals=collections.defaultdict(list)
  for r in rs:
   if r[attr]:vals[r[attr]].append(r)
  if not vals:return '',[]
  value=min(vals,key=lambda v:(-len({r['_source'] for r in vals[v]}),min(priority[r['_source']] for r in vals[v]),-len(vals[v]),v))
  return value,[r['record_id'] for r in vals[value]]
 membership=[]; fused=[]; prov=[]; conflicts=collections.Counter()
 for inds in sorted(members.values(),key=lambda v:min(v)):
  rs=[records[i] for i in inds]; cid='game_'+hashlib.sha1('|'.join(sorted(r['record_id'] for r in rs)).encode()).hexdigest()[:16]
  row={'_id':cid}
  for attr in ATTRS:
   if attr=='id': val=cid; ids=[r['record_id'] for r in rs]
   elif attr=='genres':
    vals=sorted(set().union(*(r['_genres'] for r in rs)))
    # Broad parent categories add supported taxonomy context without losing subgenres.
    vals=sorted(set(vals)|{PARENTS[v] for v in vals if v in PARENTS})
    for generic in ['General','Miscellaneous','Vehicle','Modern','Historic','First-Person','Third-Person','2D','3D','Tactics','Arcade']:
     if len(vals)>10 and generic in vals: vals.remove(generic)
    vals=vals[:10]
    val=json.dumps(vals,ensure_ascii=False) if vals else ''; ids=[r['record_id'] for r in rs if r['genres']]
   else: val,ids=resolve(rs,attr)
   row[attr]=val
   if val:prov.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(ids)})
   if len({r[attr] for r in rs if r[attr]})>1:conflicts[attr]+=1
  fused.append(row)
  membership.extend({'record_id':r['record_id'],'source':r['_source'],'cluster_id':cid} for r in rs)
 write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
 write_csv(OUT/'fused.csv',['_id']+ATTRS,fused)
 write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],prov)
 diag={'records':len(records),'entities':len(fused),'accepted_edges':len(accepted),'blocked_merges':dict(blocked),'cluster_sizes':dict(collections.Counter(map(len,members.values()))),'attribute_conflicts':dict(conflicts),'missing_fused':{a:sum(not r[a] for r in fused) for a in ATTRS},'multisource_entities':sum(len({records[i]['_source'] for i in v})>1 for v in members.values()),'platform_conflicting_clusters':sum(len({records[i]['platform'] for i in v if records[i]['platform']})>1 for v in members.values())}
 (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
 print(json.dumps(diag,indent=2),flush=True)

def report():
 block=json.loads((ROOT/'work/blocking_diagnostics.json').read_text()); diag=json.loads((ROOT/'work/final_diagnostics.json').read_text())
 validation=json.loads((ROOT/'work/model_validation.json').read_text()) if (ROOT/'work/model_validation.json').exists() else {'status':'Initial deterministic matcher; teacher labels pending.'}
 text='''# Video game integration\n\n## Entity definition and schema alignment\nAn entity is one game on one canonical platform. All native record ids are preserved. Source metadata and value profiles establish explicit semantic mappings (in `sm_mapping.csv`); sales `units_sold_mm` is intentionally unmapped because the target has no sales attribute. Source ids map to target `id`, while fused ids are stable hashes of member ids. Profiles are in `work/source_profile.json`.\n\n## Normalization\nDates are ISO year-start dates because these inputs provide year precision. Critic scores become integers and user scores remain on 0–10. No unit scaling is needed. Platform aliases are applied symmetrically using the supplied taxonomy (PC/Windows to Windows PC, console abbreviations, Mac and Linux aliases). ESRB K-A maps to E and invalid closed-vocabulary values become missing. Genre aliases use canonical taxonomy labels at appropriate levels; unsupported descriptors are retained because the vocabulary is non-exhaustive. Lists are JSON arrays with stable deduplication. Wikipedia video-game disambiguation suffixes are removed from display titles but original titles and disambiguating years remain matching evidence. Developer company disambiguators are removed, not corporate names. Extracted studio cells that exactly name a known console/OS are treated as missing rather than as developers. Missing fields remain missing. `work/taxonomy_plan.json` records aliases and policy; `work/taxonomy_coverage.csv` measures canonical coverage.\n\n## Blocking\nThe union contains all cross-source compact-exact titles regardless of platform, symmetric top-12 character TF-IDF title neighbors within platform (2–5 character word-boundary ngrams, minimum cosine .12), symmetric top-8 cached embedding neighbors per platform (minimum cosine .45), and a title fallback for absent platforms. The 256-dimensional embeddings were generated once from a saved normalized source snapshot and are reused without network calls. The full candidate set, not a sample, is exported. Different-platform exact-title candidates remain visible negatives. Diagnostics below are label-free and do not estimate true pair completeness.\n\n## Matching\nInterpretable features include normalized title, edit/token similarities, title numbers, alphabetic stems, title-tail similarity, episode/collection markers, year, studio, platform, genres, ESRB and score differences. Comparison titles additionally remove leading Disney, DreamWorks, and Tom Clancy branding without changing the normalized display values. Missing values are unknown, not agreement. LLM-teacher labels are requested for all three source pairs using record-rich inputs and 256-dimensional embeddings; these judgments are not independent ground truth. Available teacher judgments are supplemented by manually reviewed title aliases/sequels and explicit weak-label rules: unambiguous exact-title/platform/date agreement, very different titles, incompatible platforms, and same-title-stem conflicting sequel numbers. Teacher and manually reviewed labels are split together into 25% held-out query-title groups across platforms; rule-derived labels are train-only and exclude titles from both held-out endpoints. This replaces a provisional teacher-only split whose 31 easy seed pairs concealed fuzzy-title errors. Extra Trees, random forest and XGBoost models are compared on that held-out split, with threshold selected by F1 and precision tie-break. The validation JSON identifies partial versus completed teacher artifacts and sample sizes; small seed-only validation is especially optimistic. A saved train-only fitted model is loaded without retraining by rebuild. Platform conflicts and missing platforms are conservative nonmatches. Compact-exact title/platform evidence has a deterministic positive rule unless homonymous source titles exist; these anchors score 1.0 and precede fuzzy edges capped at .999. Same alphabetic title stems with different numeric identities, collection/member mismatches, and individual episode/chapter versus complete-game mismatches are conservative negatives. Year-number aliases such as 2007/07 agree. Manually reviewed optional-number/port exceptions are frozen in work/matching_aliases.csv using train-only examples outside held-out title groups; an exception removes only that veto and never forces a match. Additional manual reviews of weak accepted links supplied clear sequel/expansion/compilation and unrelated-title negatives, and port/branding/regional positives. Their later inclusion in the grouped split makes this an internal development validation set, not a pristine external test. All scores and pre-clustering decisions are exported. Validation details below describe only our own judged sample.\n\n## Refinement and clustering\nRepeated same-source DBpedia title/platform projections are consolidated directly, preserving raw disambiguating years; this is important because DBpedia has many Cartesian combinations of developers, dates and genres. Sales duplicates are treated similarly. Accepted cross-source edges are processed by descending confidence. Distinct titles within one source and conflicting platforms block transitive merges. Multiple DBpedia rows for one title are permitted, not arbitrarily discarded by one-to-one matching. Explicit list/series/collection-page records lack individual-game identity and remain singletons rather than being merged across unrelated releases. All records, including unmatched records, receive membership. Correspondences are accepted scored edges, not transitive closure pairs.\n\n## Fusion\nFusion reads the exact normalized cluster members. Scalar values use a source-balanced vote; duplicate projections cannot outvote independent sources. Ties resolve deterministically in Metacritic, sales, DBpedia order, then frequency and lexical value. This is a tie convention, not a claim of measured source accuracy. Genres use set union and supported taxonomy parents. To honor the schema limit of 10 genres, rare overflow lists first drop generic viewpoint/setting descriptors, then use a stable lexical limit. Absent values are not invented, nor are records enriched from other platforms. Provenance identifies supporting members; derived genre parents are supported by their child taxonomy categories. No fusion correctness labels exist.\n\n## Limitations and reproducibility\nDBpedia includes aggregate series/list pages, erroneous studios and release-year projections. These cannot always be resolved to individual releases; conservative unmatched groups are retained. Exact-title homonyms and regional naming variants remain difficult. Platforms absent from the non-exhaustive taxonomy remain source-supported strings. The three teacher request commands reached their time limits without final label files, so only the preserved partial seed labels are used; no request was resubmitted. Teacher validation is tiny, candidate-biased and can overstate recall. Manual review and weak-label rules provide development coverage, not independent validation. Some manual examples were selected after inspecting earlier models, so reported held-out metrics remain development estimates. Conservative episode and collection distinctions can miss ambiguous catalog conventions. Genre union can preserve noisy source descriptors. All scripts and frozen model artifacts are local; `work/rebuild.sh` regenerates every submission data file without network or training.\n\n'''
 text+='## Blocking diagnostics\n```json\n'+json.dumps(block,indent=2)+'\n```\n\n## Matching validation\n```json\n'+json.dumps(validation,indent=2)+'\n```\n\n## Final diagnostics\n```json\n'+json.dumps(diag,indent=2)+'\n```\n'
 audit=json.loads((ROOT/'work/audit.json').read_text())
 text+='\n## Exhaustive internal audit\nThese are format, source-coverage, graph-coherence and provenance checks, not benchmark accuracy measurements. The offline rebuild also runs scripts/self_check.py.\n```json\n'+json.dumps(audit,indent=2)+'\n```\n'
 artifacts=['work/pipeline.py','work/normalize.py','work/audit.py','work/rebuild.sh','work/matcher.joblib','work/matching_aliases.csv']+[f'work/emb/{s}.npy' for s in MAP]
 text+='\n## Frozen artifact SHA-256\n```json\n'+json.dumps({p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in artifacts},indent=2)+'\n```\n'
 path=OUT/'report.md'; tmp=path.with_suffix('.md.tmp'); tmp.write_text(text); tmp.replace(path)

def main():
 normalize(); records=load()
 if '--reuse-blocks' in sys.argv:
  pairs=np.load(ROOT/'work/candidate_indices.npy')
 else:pairs=block(records)
 scores,decisions=score(records,pairs); cluster_and_fuse(records,pairs,scores,decisions)
 from audit import main as audit_main
 audit_main();report()
if __name__=='__main__':main()
