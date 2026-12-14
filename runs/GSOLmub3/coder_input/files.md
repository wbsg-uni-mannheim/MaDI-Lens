The files of workspace/work/ and workspace/submission/ as the run left them (129 files; pylibs/, bin/ and __pycache__/ left out). 55 files follow in full, each line with its number; then one line of facts per other file (74).
<<<FILE work/rebuild.sh (11 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 export OMP_NUM_THREADS=6 OPENBLAS_NUM_THREADS=6
   6 "$PYTHON" -I "$ROOT/work/pipeline.py" --stage cached
   7 "$PYTHON" -I "$ROOT/work/test_pipeline.py"
   8 "$PYTHON" -I "$ROOT/work/audit.py"
   9 "$PYTHON" -I "$ROOT/work/evaluate_final.py"
  10 "$PYTHON" -I "$ROOT/work/make_report.py"
  11 "$PYTHON" -I "$ROOT/scripts/self_check.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (64 lines)>>>
   1 #!/usr/bin/env python3
   2 import sys
   3 from pathlib import Path
   4 sys.path.insert(0,str(Path(__file__).resolve().parent))
   5 import pipeline as p
   6 
   7 
   8 def main():
   9     records=p.prepare(p.load_records())
  10     allrows={r['id']:r for rows in records.values() for r in rows}
  11     schema=p.json.loads((p.ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
  12     invalid=[]
  13     normalization={}
  14     for s,rows in records.items():
  15         normalization[s]={a:sum(bool(r[a]) for r in rows) for a in p.ATTRS}
  16         for r in rows:
  17             for attr,spec in schema.items():
  18                 value=r[attr]
  19                 if not value:continue
  20                 if spec['type']=='string':
  21                     if len(value)>spec.get('maxLength',float('inf')):invalid.append((r['id'],attr,'length',len(value)))
  22                 elif spec['type']=='integer':
  23                     if not str(value).isdigit() or not spec['minimum']<=int(value)<=spec['maximum']:invalid.append((r['id'],attr,'integer',value))
  24                 elif spec['type']=='array':
  25                     vs=p.json.loads(value)
  26                     if not spec['minItems']<=len(vs)<=spec['maxItems']:invalid.append((r['id'],attr,'items',len(vs)))
  27             if r['release-date'] and not '1900-01-01'<=r['release-date']<='2016-12-31':invalid.append((r['id'],'release-date','range',r['release-date']))
  28     result={'normalization_nonempty':normalization,'invalid_normalized_cells':invalid,'native_ids_unique':len(allrows)==sum(map(len,records.values()))}
  29     if (p.OUT/'membership.csv').exists():
  30         membership=p.read_csv(p.OUT/'membership.csv')
  31         fused=p.read_csv(p.OUT/'fused.csv')
  32         result['all_records_represented']=set(r['record_id'] for r in membership)==set(allrows)
  33         result['each_record_exactly_once']=len(membership)==len(allrows)
  34         result['cluster_ids_exactly_aligned']=set(r['cluster_id'] for r in membership)==set(r['_id'] for r in fused)
  35         groups=p.collections.defaultdict(set)
  36         for r in membership:groups[r['cluster_id']].add(r['record_id'])
  37         provenance=p.read_csv(p.OUT/'fusion/provenance.csv')
  38         result['provenance_resolves_to_actual_members']=all(set(r['record_ids'].split('|'))<=groups[r['_id']] for r in provenance)
  39         result['all_nonempty_cells_have_provenance']=sum(bool(r[a]) for r in fused for a in p.ATTRS)==len(provenance)
  40         unsupported=[]
  41         issue_conflicts=p.collections.Counter()
  42         for row in fused:
  43             members=[allrows[rid] for rid in groups[row['_id']]]
  44             for attr in p.ATTRS:
  45                 value=row[attr]
  46                 if not value:continue
  47                 if attr=='label':
  48                     valid=set(value.split('|'))<=set(v for r in members for v in r[attr].split('|') if v)
  49                 elif attr=='tracks':
  50                     valid={t.casefold() for t in p.json.loads(value)}<={t.casefold() for r in members for t in r['_tracks_raw']}
  51                 else:
  52                     valid=value in {r[attr] for r in members}
  53                 if not valid:unsupported.append([row['_id'],attr,value])
  54             for a,b in p.itertools.combinations(members,2):
  55                 if a['_source']==b['_source']:continue
  56                 if a['_year'] and b['_year'] and abs(a['_year']-b['_year'])>1:issue_conflicts['year_difference_over_1']+=1
  57                 if a['_markets'] and b['_markets'] and not a['_markets']&b['_markets']:issue_conflicts['disjoint_release_markets']+=1
  58         result['unsupported_fused_values']=unsupported
  59         result['issue_conflict_panel']=dict(issue_conflicts)
  60     p.write_json(p.WORK/'audit.json',result)
  61     print(p.json.dumps(result,indent=2))
  62 
  63 
  64 if __name__=='__main__':main()
<<<END FILE work/audit.py>>>
<<<FILE work/check_reproducibility.py (54 lines)>>>
   1 #!/usr/bin/env python3
   2 """Exercise the declared rebuild with submission absent and API env unset."""
   3 import hashlib
   4 import json
   5 import os
   6 from pathlib import Path
   7 import shutil
   8 import subprocess
   9 import tempfile
  10 
  11 ROOT=Path(__file__).resolve().parent.parent
  12 OUT=ROOT/'submission'
  13 WORK=ROOT/'work'
  14 
  15 
  16 def signature(folder):
  17     result={}
  18     for path in sorted(folder.rglob('*.csv')):
  19         h=hashlib.sha256()
  20         with path.open('rb') as f:
  21             for chunk in iter(lambda:f.read(8*1024*1024),b''):h.update(chunk)
  22         result[str(path.relative_to(folder))]=h.hexdigest()
  23     return result
  24 
  25 
  26 def main():
  27     before=signature(OUT)
  28     assert len(before)>=9,'A complete submission must exist before this test.'
  29     staging=Path(tempfile.mkdtemp(prefix='repro-',dir=WORK))
  30     saved=staging/'submission'
  31     OUT.rename(saved)
  32     env=dict(os.environ)
  33     env.pop('OPENAI_API_KEY',None)
  34     env.pop('OPENAI_BASE_URL',None)
  35     try:
  36         subprocess.run([str(WORK/'rebuild.sh')],cwd=ROOT,env=env,check=True)
  37         after=signature(OUT)
  38         if before!=after:
  39             changed=[name for name in sorted(before.keys()|after.keys()) if before.get(name)!=after.get(name)]
  40             raise AssertionError('Rebuild differed: '+', '.join(changed))
  41     except BaseException:
  42         if OUT.exists():OUT.rename(staging/'failed_submission')
  43         saved.rename(OUT)
  44         raise
  45     proof={'missing_submission_rebuilt':True,'api_environment_unset':True,'all_csv_sha256_identical':True,'csv_files':len(before),'data_sha256':before,'pipeline_sha256':hashlib.sha256((WORK/'pipeline.py').read_bytes()).hexdigest(),'model_hashes':{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(WORK.glob('matcher_*.cbm'))}}
  46     tmp=WORK/'reproducibility.json.tmp'
  47     tmp.write_text(json.dumps(proof,indent=2))
  48     tmp.replace(WORK/'reproducibility.json')
  49     # Only remove the temporary duplicate after proving every data file identical.
  50     shutil.rmtree(staging)
  51     print('Verified: a fresh submission rebuilt offline with identical SHA-256 for every CSV.')
  52 
  53 
  54 if __name__=='__main__':main()
<<<END FILE work/check_reproducibility.py>>>
<<<FILE work/evaluate_final.py (51 lines)>>>
   1 #!/usr/bin/env python3
   2 """Evaluate only our saved held-out teacher judgments; no independent gold."""
   3 import csv
   4 import json
   5 from pathlib import Path
   6 ROOT=Path(__file__).resolve().parent.parent
   7 WORK=ROOT/'work'
   8 OUT=ROOT/'submission'
   9 
  10 
  11 def pair(a,b):return tuple(sorted((a,b)))
  12 
  13 
  14 def metrics(truth,pred):
  15     tp=sum(label==1 and pred.get(key,False) for key,label in truth.items())
  16     fp=sum(label==0 and pred.get(key,False) for key,label in truth.items())
  17     fn=sum(label==1 and not pred.get(key,False) for key,label in truth.items())
  18     precision=tp/(tp+fp) if tp+fp else 0
  19     recall=tp/(tp+fn) if tp+fn else 0
  20     return dict(tp=tp,fp=fp,fn=fn,precision=precision,recall=recall,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)
  21 
  22 
  23 def main():
  24     label_path=WORK/'labels_val.csv'
  25     if not label_path.exists():return
  26     with label_path.open() as f:
  27         truth={pair(r['id1'],r['id2']):int(r['label'].upper() in ['TRUE','1','1.0']) for r in csv.DictReader(f)}
  28     candidates=set()
  29     decisions={}
  30     with (OUT/'matching/scored_pairs.csv').open() as f:
  31         for r in csv.DictReader(f):
  32             k=pair(r['id1'],r['id2'])
  33             if k in truth:
  34                 candidates.add(k)
  35                 decisions[k]=r['decision']=='1'
  36     accepted={}
  37     with (OUT/'correspondences.csv').open() as f:
  38         for r in csv.DictReader(f):
  39             k=pair(r['id1'],r['id2'])
  40             if k in truth:accepted[k]=True
  41     with (OUT/'membership.csv').open() as f:
  42         membership={r['record_id']:r['cluster_id'] for r in csv.DictReader(f)}
  43     closure={k:membership[k[0]]==membership[k[1]] for k in truth}
  44     result=dict(validation_pairs=len(truth),validation_positives=sum(truth.values()),candidate_retention_all=sum(k in candidates for k in truth)/len(truth),candidate_retention_positive=sum(label and k in candidates for k,label in truth.items())/max(sum(truth.values()),1),preclustering_decisions=metrics(truth,decisions),accepted_edges=metrics(truth,accepted),same_final_cluster=metrics(truth,closure),interpretation='Own teacher/manual-label split only, selected during development; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct.')
  45     temp=WORK/'final_validation_metrics.json.tmp'
  46     temp.write_text(json.dumps(result,indent=2))
  47     temp.replace(WORK/'final_validation_metrics.json')
  48     print(json.dumps(result,indent=2))
  49 
  50 
  51 if __name__=='__main__':main()
<<<END FILE work/evaluate_final.py>>>
<<<FILE work/inspect_aliases.py (27 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 import pipeline as p
   5 records=p.prepare(p.load_records())
   6 index=p.collections.defaultdict(dict)
   7 for s,rows in records.items():
   8     for r in rows:
   9         for artist in r['artist'].split('|'):
  10             core=p.clean(p.re.sub(r'\s*\(\d+\)', '',artist))
  11             tokens=p.key(core).split()
  12             if len(tokens)<2 or any(len(w)==1 for w in tokens):continue
  13             signature=tuple(w[0] for w in tokens)
  14             index[signature][p.key(core)]=core
  15 suggestions={}
  16 ambiguous=0
  17 for rows in records.values():
  18     for r in rows:
  19         artist=r['artist']
  20         if not p.re.search(r'\b[A-Za-z]\.',artist) or '|' in artist:continue
  21         tokens=p.key(artist).split()
  22         if len(tokens)<2:continue
  23         candidates=[v for k,v in index[tuple(w[0] for w in tokens)].items() if all(a==b or (len(a)==1 and a==b[0]) for a,b in zip(tokens,k.split()))]
  24         if len(candidates)==1 and artist!=candidates[0]:suggestions[artist]=candidates[0]
  25         elif len(candidates)>1:ambiguous+=1
  26 print('unique aliases',len(suggestions),'records',sum(r['artist'] in suggestions for rows in records.values() for r in rows),'ambiguous',ambiguous)
  27 print(*list(suggestions.items())[:150],sep='\n')
<<<END FILE work/inspect_aliases.py>>>
<<<FILE work/make_report.py (82 lines)>>>
   1 import hashlib
   2 import json
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parent.parent
   5 work=ROOT/'work'
   6 out=ROOT/'submission'
   7 stats=json.loads((work/'integration_diagnostics.json').read_text())
   8 blocking=json.loads((work/'blocking_diagnostics.json').read_text())
   9 config=json.loads((work/'model_config.json').read_text()) if (work/'model_config.json').exists() else {}
  10 validation=json.loads((work/'validation_metrics.json').read_text()) if (work/'validation_metrics.json').exists() else {}
  11 audit=json.loads((work/'audit.json').read_text()) if (work/'audit.json').exists() else {}
  12 final_validation=json.loads((work/'final_validation_metrics.json').read_text()) if (work/'final_validation_metrics.json').exists() else {}
  13 text=f'''# Music release integration
  14 
  15 ## Scope and reproducibility
  16 One entity is a specific release issue, not an album work. All {stats['records']:,} source rows retain native identifiers and are represented exactly once, including unmatched singletons. `work/rebuild.sh` regenerates every submitted data file from source tables, saved complete candidate/feature intermediates, saved embeddings, and (when available) saved classifiers; it performs no network access or training, including no TF-IDF refit. A SHA-256 manifest binds the intermediates to the exact pipeline, source tables, schema, taxonomy, and embeddings. `work/pipeline.py --stage all` is the development entrypoint that freshly recomputes those intermediates. Outputs are written to temporary files and atomically renamed. Source tables are never modified.
  17 
  18 ## Schema matching
  19 Metadata descriptions, actual column types, examples, and missingness establish all correspondences. `rec_uid`, `item_code`, and `Attribute_1` map to `id`; release titles, performers, country, release date, duration, imprint, category, and tracklists map by meaning. Last.fm has no date, country, label, or genre; MusicBrainz has no label or genre. These remain missing rather than being imputed during normalization. All source columns contribute. Detailed source profiles (non-null counts, null rates, physical types, semantic targets, and examples) are in `work/source_profile.json`; `work/mapping_inventory.csv` records every transformation and its rationale.
  20 
  21 ## Normalization
  22 Unicode/encoding repair, whitespace canonicalization, and source-native ids are applied symmetrically. Comparison keys additionally ignore case, punctuation and diacritics, without destroying displayed edition qualifiers. Synthetic Last.fm title decorations (`Album:`, `*popular*`, `[explicit]`, `- new -`), redundant exact artist prefixes, and MusicBrainz suffixes `(album)`, `(release)`, `(orig.)` are removed. MusicBrainz inverted sort names are restored to display order when structurally recognizable. Real remix, live, deluxe, and other issue qualifiers remain.
  23 
  24 Durations are already seconds in all three metadata files; zero and out-of-domain durations are missing. Tracklists are parsed with `ast.literal_eval` (never `eval`) and serialized as JSON arrays. Partial release dates are expanded with month/day 01; this is a documented precision convention, not evidence of an observed January release. Countries are harmonized to long-form aliases while regional release markets remain valid. Genres use only the exhaustive `Genre Name` column of the supplied taxonomy: aliases map Electronic to Electronic / Dance, Hip Hop to Hip Hop / Rap, Funk / Soul to R&B / Soul, Reggae to Reggae / Dub, etc. For multi-genre source values, the first recognized source-ordered genre is primary; unsupported categories remain empty. This loses the original broad Folk/World/Country distinction. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` document choices and coverage. Materialized normalized tables are reloaded by subsequent stages.
  25 
  26 ## Blocking
  27 The complete union includes normalized exact artist/title/tracklist blocks, independent title and artist character-TFIDF neighbors, and bidirectional 256-dimensional embedding neighbors. Empty keys never block together; generic tracklists and extremely large exact blocks are excluded from that blocking view, not from other views. No candidate is dropped merely to fit an output size. Embeddings were obtained through the provided embeddings endpoint and saved locally. Counts and degree distributions are label-free diagnostics, not measured pair completeness.
  28 
  29 ```json
  30 {json.dumps(blocking,indent=2)}
  31 ```
  32 
  33 ## Entity matching
  34 Pair features include title/artist edit and token similarities; ordered token alignment allowing full-name/initial matches; artist comparison copies without database numeric suffixes; exact, fuzzy, informative, and order-sensitive tracklist agreement and track counts; duration agreement and difference; calendar-year/date agreement; country agreement; missingness; and embedding similarity. Artist abbreviations are not blindly expanded in displayed normalization: even an apparently unique full-name expansion can corrupt genuine stage names. Missing values are unknown, not agreements. Release-specific evidence is separate from generic album title agreement. Explicit disjoint release markets or known release years more than one year apart cap the match score at 0.001, rather than collapsing a reissue into the original album; broad/composite market labels are expanded only for compatibility comparisons, not fused output. This conservative gate can miss true links when a source country or year is wrong. The teacher labeling service is used only to create our own judgments; its labels are not independent ground truth. Matching configuration:
  35 
  36 ```json
  37 {json.dumps(config or {'matcher':'initial conservative evidence rules','threshold':0.9},indent=2)}
  38 ```
  39 
  40 Self-labeled held-out measurements (not benchmark correctness):
  41 
  42 ```json
  43 {json.dumps(validation,indent=2)}
  44 ```
  45 
  46 The submitted scored-pairs file contains every candidate and its pre-clustering decision, including rejected pairs. End-to-end checks on the same held-out own teacher/manual judgments distinguish candidate retention, pair decisions, accepted edges, and final cluster closure:
  47 
  48 ```json
  49 {json.dumps(final_validation,indent=2)}
  50 ```
  51 
  52 These teacher judgments and the focused request selection are correlated with the features; additional manual judgments in `work/manual_judgments.csv` were selected by inspecting ambiguous model scores and have explicit per-pair rationales. Both kinds are our own labels. The manual review exposed different compilations, numbered volumes, remix issues, and a five-track English single versus a ten-track English/Finnish double-disc issue despite identical recorded durations. Validation is development-selected, not independent benchmark correctness; pair partitioning remains stable, but record-level overlap and using earlier model scores for sample selection can make the measurements optimistic.
  53 
  54 ## Refinement and clustering
  55 Positive edges are considered in descending score with deterministic id tie-breaks. Discogs and MusicBrainz remain source-exclusive to prevent a sparse Last.fm title from bridging multiple issues. An observed exception permits rich Last.fm duplicates only when normalized title, artist core, complete ordered nonempty tracklist, and nonzero duration are identical. Sparse Last.fm duplicates remain separate. Before joining larger clusters, any scored cross-link below 0.15 vetoes the merge; unknown cross-links are not treated as negative. Same-component accepted edges are retained; source-conflicting merges are rejected. These are conservative issue-level assumptions, not proven universal uniqueness constraints; some genuine within-source duplicates can therefore remain separate. All rejected alternatives remain available in scored candidates, and rejected positive edges are logged in `work/cluster_rejected.csv`. Cluster identifiers are stable hashes of sorted native member ids. Correspondences contain accepted edges, not all closure-implied pairs.
  56 
  57 ## Fusion
  58 Fusion reads final membership and normalized member values only. Text and country values use normalized majority vote with a deterministic source-order tie-break, not learned claims of source accuracy. Dates prefer supported non-placeholder month/day values in the majority year. Duration is an observed value with most support within 5 seconds; unsupported numerical averages are avoided. Labels are source-supported set unions. Tracklists choose a template by modal member track-count, breaking ties toward completeness, then align other lists by maximum-weight track-title assignment. Near-equivalent spellings vote within each slot (case-insensitive), with deterministic source-order tie-breaks. This avoids a naive union introducing both a misspelling and its corrected version. No unsupported tracks are invented, but unresolved edits and source omissions remain possible. Genre is a controlled canonical member value. Every nonempty fused cell has member-id provenance in `fusion/provenance.csv`.
  59 
  60 ## Diagnostics and limitations
  61 ```json
  62 {json.dumps(stats,indent=2)}
  63 ```
  64 Materialized-output audit:
  65 
  66 ```json
  67 {json.dumps(audit,indent=2)}
  68 ```
  69 
  70 These are coverage, density, graph, provenance-support, and disagreement measurements, not fusion accuracy. The supplied checker validates contracts and joins, not identity correctness. No reference mappings, judged fusion values, external answers, or evaluation artifacts were used. Ambiguous short/common titles, sparse Last.fm rows, copied metadata, same-title release issues, fuzzy track differences, and day-01 date conventions remain limitations. GPU availability was checked and was true; embedding search and tabular matching do not require it.
  71 '''
  72 proof_path=work/'reproducibility.json'
  73 if proof_path.exists():
  74     proof=json.loads(proof_path.read_text())
  75     current_models={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(work.glob('matcher_*.cbm'))}
  76     same_pipeline=proof.get('pipeline_sha256')==hashlib.sha256((work/'pipeline.py').read_bytes()).hexdigest()
  77     same_data=all((out/name).exists() and hashlib.sha256((out/name).read_bytes()).hexdigest()==value for name,value in proof.get('data_sha256',{}).items())
  78     if same_pipeline and proof.get('model_hashes')==current_models and same_data:
  79         text+='\n## Offline rebuild verification\nA test temporarily removed `submission/`, unset both embedding API environment variables, and executed the complete declared rebuild. Every regenerated CSV was byte-identical by SHA-256, including complete candidates and scores. The proof in `work/reproducibility.json` matches the current pipeline, classifiers, and submitted CSVs.\n'
  80 p=out/'report.md.tmp'
  81 p.write_text(text)
  82 p.replace(out/'report.md')
<<<END FILE work/make_report.py>>>
<<<FILE work/pipeline.py (614 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic music-release integration; all paths relative to this workspace."""
   3 import argparse
   4 import ast
   5 import collections
   6 import csv
   7 import datetime as dt
   8 import hashlib
   9 import itertools
  10 import json
  11 import math
  12 import os
  13 from pathlib import Path
  14 import re
  15 import unicodedata
  16 from functools import lru_cache
  17 
  18 os.environ.setdefault('OMP_NUM_THREADS', '6')
  19 os.environ.setdefault('OPENBLAS_NUM_THREADS', '6')
  20 import sys
  21 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  22 import numpy as np
  23 import ftfy
  24 from rapidfuzz import fuzz
  25 
  26 ROOT = Path(__file__).resolve().parent.parent
  27 WORK = ROOT / 'work'
  28 OUT = ROOT / 'submission'
  29 DATA = ROOT / 'task/input/data'
  30 ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
  31 MAPS = {
  32     'discogs': dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'], ['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
  33     'lastfm': dict(zip(['item_code','album_title','band','album_length','tracks_track-name'], ['id','name','artist','duration','tracks'])),
  34     'musicbrainz': dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'], ['id','name','artist','release-date','release-country','duration','tracks'])),
  35 }
  36 SOURCES = list(MAPS)
  37 GENRES = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
  38 GENRE_ALIASES = {'Electronic':'Electronic / Dance','Hip Hop':'Hip Hop / Rap','Funk / Soul':'R&B / Soul','Reggae':'Reggae / Dub','Stage & Screen':'Soundtrack / Score','Folk, World, & Country':'Folk','Latin':'World Music'}
  39 COUNTRY_ALIASES = {'UK':'United Kingdom of Great Britain and Northern Ireland','United Kingdom':'United Kingdom of Great Britain and Northern Ireland','US':'United States of America','USA':'United States of America','Russia':'Russian Federation','South Korea':'Korea, Republic of','North Korea':"Korea, Democratic People's Republic of",'Bosnia & Herzegovina':'Bosnia and Herzegovina','Trinidad & Tobago':'Trinidad and Tobago','Taiwan':'Taiwan, Province of China','Venezuela':'Venezuela, Bolivarian Republic of','Bolivia':'Bolivia, Plurinational State of','Reunion':'Réunion','Macedonia':'Macedonia, the former Yugoslav Republic of'}
  40 
  41 
  42 def read_csv(path):
  43     with Path(path).open(newline='') as f:
  44         return list(csv.DictReader(f))
  45 
  46 
  47 def write_csv(path, fields, rows):
  48     path = Path(path)
  49     path.parent.mkdir(parents=True, exist_ok=True)
  50     tmp = path.with_name(path.name + '.tmp')
  51     with tmp.open('w', newline='') as f:
  52         writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
  53         writer.writeheader()
  54         writer.writerows(rows)
  55     tmp.replace(path)
  56 
  57 
  58 def write_json(path, obj):
  59     path = Path(path)
  60     path.parent.mkdir(parents=True, exist_ok=True)
  61     tmp = path.with_name(path.name + '.tmp')
  62     tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
  63     tmp.replace(path)
  64 
  65 
  66 def clean(s):
  67     return re.sub(r'\s+', ' ', ftfy.fix_text(str(s or ''))).strip()
  68 
  69 
  70 def key(s):
  71     s = unicodedata.normalize('NFKD', s.casefold())
  72     s = ''.join(c for c in s if not unicodedata.combining(c))
  73     return ' '.join(re.findall(r'[^\W_]+', s, re.UNICODE))
  74 
  75 
  76 def artist_name(s, source):
  77     s = clean(s)
  78     # MusicBrainz uses a sort-name convention, unlike the other sources.
  79     if source == 'musicbrainz' and ', ' in s:
  80         parts = s.split(', ')
  81         if len(parts) == 2 and not re.search(r'&|\band\b', parts[1], re.I):
  82             s = parts[1] + ' ' + parts[0]
  83         elif len(parts) == 3 and parts[-1] in ('Jr.', 'Jr', 'III', 'II', 'Sr.'):
  84             s = parts[1] + ' ' + parts[0] + ' ' + parts[2]
  85     return s
  86 
  87 
  88 def title_name(s, artist):
  89     s = clean(s)
  90     s = re.sub(r'^(?:Album:\s*|\*popular\*\s*|\[explicit\]\s*|-\s*new\s*-\s*)', '', s, flags=re.I)
  91     s = re.sub(r'\s*\((?:album|release|orig\.)\)$', '', s, flags=re.I)
  92     # Remove a redundant artist credit, not meaningful edition/remix qualifiers.
  93     for separator in (' - ', ' – ', ' — ', ': '):
  94         if separator in s:
  95             prefix, rest = s.split(separator, 1)
  96             if key(prefix) == key(artist):
  97                 s = rest.strip()
  98                 break
  99     return s
 100 
 101 
 102 def date_value(s):
 103     s = clean(s)
 104     if not s:
 105         return ''
 106     if re.fullmatch(r'\d{4}', s):
 107         s += '-01-01'
 108     elif re.fullmatch(r'\d{4}-\d{2}', s):
 109         s += '-01'
 110     try:
 111         return dt.date.fromisoformat(s).isoformat()
 112     except ValueError:
 113         return ''
 114 
 115 
 116 def track_values(s):
 117     if not s:
 118         return []
 119     try:
 120         values = ast.literal_eval(s)
 121     except (ValueError, SyntaxError):
 122         try:
 123             values = json.loads(s)
 124         except (ValueError, TypeError):
 125             return []
 126     if not isinstance(values, list):
 127         return []
 128     return [clean(v) for v in values if isinstance(v, str) and clean(v)]
 129 
 130 
 131 def duration_value(s):
 132     try:
 133         n = int(round(float(s)))
 134         return str(n) if 0 < n <= 86400 else ''
 135     except (ValueError, TypeError):
 136         return ''
 137 
 138 
 139 def normalize():
 140     mapping = []
 141     inventory = []
 142     coverage = []
 143     profile = {}
 144     for source, schema in MAPS.items():
 145         raw = read_csv(DATA / (source + '.csv'))
 146         rows = []
 147         for r in raw:
 148             x = {a: '' for a in ATTRS}
 149             x.update({target:r[col] for col,target in schema.items()})
 150             x['artist'] = artist_name(x['artist'], source)
 151             x['name'] = title_name(x['name'], x['artist'])
 152             x['release-date'] = date_value(x['release-date'])
 153             x['release-country'] = COUNTRY_ALIASES.get(clean(x['release-country']), clean(x['release-country']))
 154             x['duration'] = duration_value(x['duration'])
 155             x['label'] = '|'.join(clean(v) for v in x['label'].split('|') if clean(v))
 156             gs = [GENRE_ALIASES.get(clean(g),clean(g)) for g in x['genre'].split('|')]
 157             x['genre'] = next((g for g in gs if g in GENRES), '')
 158             tracks = track_values(x['tracks'])
 159             x['tracks'] = json.dumps(tracks,ensure_ascii=False) if tracks else ''
 160             rows.append({'record_id':x['id'], **x})
 161         write_csv(OUT / 'normalization' / (source + '.csv'), ['record_id'] + ATTRS, rows)
 162         transformations={'id':'native identifier, unchanged','name':'Unicode/whitespace repair; remove explicit retrieval decorations and redundant exact artist prefix','artist':'Unicode/whitespace repair; recognize MusicBrainz inverted sort names','release-date':'ISO calendar parse; pad partial dates with month/day 01','release-country':'long-form country aliases; retain regional markets','duration':'seconds, integer; zero and out-of-range are missing','label':'Unicode/whitespace repair; preserve pipe-separated label sets','genre':'first recognized source-ordered genre through supplied closed taxonomy','tracks':'safe Python-list parse, Unicode/whitespace repair, JSON serialization'}
 163         for col,target in schema.items():
 164             mapping.append(dict(source_dataset=source,source_column=col,target_dataset='music_release',target_column=target,score='1'))
 165             inventory.append(dict(source=source,source_column=col,target_column=target,transformation=transformations[target],reason='Source metadata description and populated value examples agree with target meaning; duration metadata explicitly specifies seconds.' if target=='duration' else 'Source metadata description and populated value examples agree with target meaning.'))
 166         profile[source] = {'rows':len(rows),'columns':{k:{'non_null':sum(bool(r[k]) for r in raw),'null_rate':sum(not bool(r[k]) for r in raw)/len(raw),'physical_type':'CSV string','semantic_target':schema[k],'examples':[r[k] for r in raw[:3]]} for k in raw[0]}}
 167         for target in ['genre','release-country']:
 168             col = next((c for c,t in schema.items() if t == target), None)
 169             non_null = sum(bool(r[col]) for r in raw) if col else 0
 170             canonical = sum(bool(r[target]) for r in rows)
 171             coverage.append(dict(source=source,attribute=target,non_null=non_null,canonical=canonical,unmapped=non_null-canonical,canonical_rate=canonical/non_null if non_null else ''))
 172     write_csv(OUT / 'sm_mapping.csv', ['source_dataset','source_column','target_dataset','target_column','score'], mapping)
 173     write_csv(WORK / 'mapping_inventory.csv', ['source','source_column','target_column','transformation','reason'], inventory)
 174     write_csv(WORK / 'taxonomy_coverage.csv', ['source','attribute','non_null','canonical','unmapped','canonical_rate'], coverage)
 175     write_json(WORK / 'source_profile.json',profile)
 176     write_json(WORK / 'taxonomy_plan.json', {'path':'task/input/schemamatching/Music_Genres_Taxonomy.csv','canonical_column':'Genre Name','exhaustive':True,'aliases':GENRE_ALIASES,'multi_genre_policy':'first recognized source-ordered primary genre','unmapped_policy':'leave empty, do not invent a class','tracks_serialization':'JSON list','country_aliases':COUNTRY_ALIASES,'partial_dates':'year and year-month completed with January/day 1; a precision convention, not an observed exact date'})
 177     # Read the materialized files, rather than accidentally blocking on raw values.
 178     normalized = load_records()
 179     assert all(not r['genre'] or r['genre'] in GENRES for rows in normalized.values() for r in rows)
 180     print('normalized', {s:len(r) for s,r in normalized.items()}, flush=True)
 181 
 182 
 183 def load_records():
 184     return {s:read_csv(OUT / 'normalization' / (s+'.csv')) for s in SOURCES}
 185 
 186 
 187 EUROPE = set('Albania|Andorra|Austria|Belarus|Belgium|Bosnia and Herzegovina|Bulgaria|Croatia|Cyprus|Czech Republic|Czechoslovakia|Denmark|Estonia|Faroe Islands|Finland|France|Germany|German Democratic Republic (GDR)|Greece|Hungary|Iceland|Ireland|Italy|Latvia|Liechtenstein|Lithuania|Luxembourg|Macedonia, the former Yugoslav Republic of|Malta|Monaco|Netherlands|Norway|Poland|Portugal|Romania|San Marino|Serbia|Serbia and Montenegro|Slovakia|Slovenia|Spain|Sweden|Switzerland|Ukraine|United Kingdom of Great Britain and Northern Ireland|Yugoslavia'.split('|'))
 188 
 189 
 190 @lru_cache(maxsize=512)
 191 def market_members(country):
 192     country=COUNTRY_ALIASES.get(country,country)
 193     regions={'Europe':EUROPE|{'Russian Federation','Turkey','Armenia','Georgia'},'Benelux':{'Belgium','Netherlands','Luxembourg'},'Scandinavia':{'Denmark','Norway','Sweden'},'Australasia':{'Australia','New Zealand'},'North America (inc Mexico)':{'United States of America','Canada','Mexico'},'Asia':set('China|Japan|Hong Kong|India|Indonesia|Malaysia|Nepal|Pakistan|Philippines|Singapore|Taiwan, Province of China|Thailand|Korea, Republic of|Korea, Democratic People\'s Republic of|Lebanon|Israel|Saudi Arabia|United Arab Emirates|Turkey|Russian Federation|Armenia|Georgia'.split('|')),'South East Asia':set('Indonesia|Malaysia|Philippines|Singapore|Thailand|Vietnam|Cambodia|Laos|Myanmar|Brunei Darussalam|Timor-Leste'.split('|')),'South America':set('Argentina|Bolivia, Plurinational State of|Brazil|Chile|Colombia|Ecuador|Guyana|Paraguay|Peru|Suriname|Uruguay|Venezuela, Bolivarian Republic of'.split('|')),'Africa':set('Algeria|Egypt|Ghana|Kenya|Morocco|Mozambique|Nigeria|South Africa|Tunisia|Zimbabwe'.split('|'))}
 194     if country in regions:return frozenset(regions[country])
 195     if ' & ' in country or country.startswith(('UK,','USA,','Germany, Austria')):
 196         parts=re.split(r',?\s*&\s*|,\s*',country)
 197         return frozenset().union(*(market_members(part.strip()) for part in parts if part.strip()))
 198     return frozenset([country]) if country else frozenset()
 199 
 200 
 201 def prepare(records):
 202     date_precision={}
 203     for source,schema in MAPS.items():
 204         datecol=next((c for c,t in schema.items() if t=='release-date'),None)
 205         if datecol:
 206             idcol=next(c for c,t in schema.items() if t=='id')
 207             for raw in read_csv(DATA/(source+'.csv')):
 208                 value=raw[datecol]
 209                 date_precision[raw[idcol]]=3 if len(value)==10 else 2 if len(value)==7 else 1 if len(value)==4 else 0
 210     for source,rows in records.items():
 211         for r in rows:
 212             r['_source'] = source
 213             r['_title'] = key(r['name'])
 214             r['_artist'] = key(r['artist'])
 215             r['_artist_tokens'] = set(r['_artist'].split())
 216             r['_artists'] = [key(re.sub(r'\s*\(\d+\)', '', a)) for a in r['artist'].split('|')]
 217             r['_artist_core'] = ' '.join(r['_artists'])
 218             r['_title_core'] = ' '.join(w for w in r['_title'].split() if w not in {'the','a','an','and','of'})
 219             r['_title_tokens'] = set(r['_title'].split())
 220             r['_tracks_raw'] = json.loads(r['tracks']) if r['tracks'] else []
 221             r['_tracks'] = [key(t) for t in r['_tracks_raw']]
 222             r['_trackset'] = set(r['_tracks'])
 223             r['_tracktext'] = ' | '.join(r['_tracks'])
 224             r['_duration'] = int(r['duration']) if r['duration'] else 0
 225             r['_year'] = int(r['release-date'][:4]) if r['release-date'] else 0
 226             r['_date_precision'] = date_precision.get(r['id'],0)
 227             r['_markets'] = market_members(r['release-country'])
 228     return records
 229 
 230 
 231 def block(records):
 232     import faiss
 233     from sklearn.feature_extraction.text import TfidfVectorizer
 234     from sparse_dot_topn import sp_matmul_topn
 235     faiss.omp_set_num_threads(6)
 236     sets = {}
 237     stats = {}
 238     embeddings = {s:np.load(WORK/'emb'/(s+'.npy')) for s in SOURCES}
 239     for v in embeddings.values():
 240         faiss.normalize_L2(v)
 241     allrows = [r for s in SOURCES for r in records[s]]
 242     # Separate title and artist lexical views avoid long tracklists drowning names.
 243     views = {}
 244     for field in ['_title','_artist']:
 245         vectorizer = TfidfVectorizer(analyzer='char_wb',ngram_range=(2,4),min_df=2,sublinear_tf=True,dtype=np.float32)
 246         matrix = vectorizer.fit_transform(r[field] for r in allrows)
 247         start = 0
 248         views[field] = {}
 249         for s in SOURCES:
 250             views[field][s] = matrix[start:start+len(records[s])]
 251             start += len(records[s])
 252     for s,t in itertools.combinations(SOURCES,2):
 253         left,right = records[s],records[t]
 254         pairs = set()
 255         counts = {}
 256         def add(i,j):
 257             pairs.add((int(i),int(j)))
 258         for a,b,rev,k in [(s,t,False,12),(t,s,True,30)]:
 259             index = faiss.IndexFlatIP(256)
 260             index.add(embeddings[b])
 261             sims,indices = index.search(embeddings[a],k)
 262             for i,neighbors in enumerate(indices):
 263                 for j in neighbors:
 264                     add(j,i) if rev else add(i,j)
 265         counts['embedding'] = len(pairs)
 266         for field,k,threshold in [('_title',18,.16),('_artist',8,.32)]:
 267             m = sp_matmul_topn(views[field][s],views[field][t].T,top_n=k,threshold=threshold,sort=True,n_threads=6)
 268             coo = m.tocoo()
 269             for i,j in zip(coo.row,coo.col):
 270                 add(i,j)
 271             counts[field] = len(pairs)-sum(counts.values())
 272         for field in ['_artist','_title','_tracktext']:
 273             li,ri = collections.defaultdict(list),collections.defaultdict(list)
 274             for i,r in enumerate(left):
 275                 if r[field]:li[r[field]].append(i)
 276             for j,r in enumerate(right):
 277                 if r[field]:ri[r[field]].append(j)
 278             before = len(pairs)
 279             for value in li.keys() & ri.keys():
 280                 if field == '_tracktext' and (len(value)<15 or set(value.split()) <= {'untitled','silence','intro','outro'}):
 281                     continue
 282                 if len(li[value])*len(ri[value]) <= 18000:
 283                     pairs.update(itertools.product(li[value],ri[value]))
 284             counts['exact'+field] = len(pairs)-before
 285         a = np.asarray(sorted(pairs),dtype=np.int32)
 286         np.savez_compressed(WORK / f'candidates_{s}_{t}.npz', pairs=a)
 287         sets[(s,t)] = a
 288         lc = np.bincount(a[:,0],minlength=len(left))
 289         rc = np.bincount(a[:,1],minlength=len(right))
 290         stats[f'{s}:{t}'] = {'candidates':len(a),'full_cross_product':len(left)*len(right),'reduction_ratio':1-len(a)/(len(left)*len(right)),'contributions':counts,'left_zero':int((lc==0).sum()),'right_zero':int((rc==0).sum()),'left_degree_quantiles':np.quantile(lc,[0,.5,.9,.99,1]).tolist(),'right_degree_quantiles':np.quantile(rc,[0,.5,.9,.99,1]).tolist()}
 291         print('blocked',s,t,len(a),flush=True)
 292     export_candidates(records,sets)
 293     write_json(WORK/'blocking_diagnostics.json',stats)
 294     return sets
 295 
 296 
 297 def export_candidates(records,sets):
 298     write_csv(OUT/'blocking/candidates.csv',['id1','id2'],(dict(id1=records[s][i]['id'],id2=records[t][j]['id']) for (s,t),pairs in sets.items() for i,j in pairs))
 299 
 300 
 301 def cache_signature():
 302     files=[Path(__file__),ROOT/'task/input/schemamatching/target_schema.json',ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv']
 303     files.extend(DATA/(s+'.csv') for s in SOURCES)
 304     files.extend(WORK/'emb'/(s+'.npy') for s in SOURCES)
 305     for s,t in itertools.combinations(SOURCES,2):
 306         files.extend([WORK/f'candidates_{s}_{t}.npz',WORK/f'features_{s}_{t}.npy'])
 307     hashes={}
 308     for path in files:
 309         hasher=hashlib.sha256()
 310         with path.open('rb') as f:
 311             for chunk in iter(lambda:f.read(8*1024*1024),b''):hasher.update(chunk)
 312         hashes[str(path.relative_to(ROOT))]=hasher.hexdigest()
 313     return hashes
 314 
 315 
 316 def overlap(a,b):
 317     return len(a&b)/len(a|b) if a and b else -1.
 318 
 319 
 320 @lru_cache(maxsize=500000)
 321 def abbreviated_name(a,b):
 322     """Ordered name-token alignment allowing a full word to match its initial."""
 323     aa,bb=a.split(),b.split()
 324     if not aa or not bb:return 0.,0.
 325     dp=[[0.]*(len(bb)+1) for _ in range(len(aa)+1)]
 326     exact=0
 327     for i,u in enumerate(aa,1):
 328         for j,v in enumerate(bb,1):
 329             same=u==v or (u[0]==v[0] and min(len(u),len(v))==1)
 330             score=1. if same else 0.
 331             dp[i][j]=max(dp[i-1][j],dp[i][j-1],dp[i-1][j-1]+score)
 332     matched=dp[-1][-1]
 333     return matched/max(len(aa),len(bb)),matched/min(len(aa),len(bb))
 334 
 335 
 336 def features(a,b,embedding=0):
 337     at,bt,aa,ba = a['_title'],b['_title'],a['_artist'],b['_artist']
 338     title_ratio = fuzz.ratio(at,bt)/100
 339     artist_ratio = fuzz.ratio(aa,ba)/100
 340     ta,tb = a['_tracks'],b['_tracks']
 341     sa,sb = a['_trackset'],b['_trackset']
 342     da,db = a['_duration'],b['_duration']
 343     ya,yb = a['_year'],b['_year']
 344     exact_track = overlap(sa,sb)
 345     fuzzy_tracks = -1.
 346     track_sequence = -1.
 347     if ta and tb and (title_ratio>.35 or artist_ratio>.45 or exact_track>.1):
 348         if exact_track == 1:
 349             fuzzy_tracks = 1.
 350         else:
 351             smaller,larger = (ta,tb) if len(ta)<=len(tb) else (tb,ta)
 352             fuzzy_tracks = sum(max(fuzz.ratio(t,u) for u in larger) for t in smaller)/len(smaller)/100
 353         track_sequence = fuzz.ratio(a['_tracktext'],b['_tracktext'])/100
 354     title_tokens = overlap(a['_title_tokens'],b['_title_tokens'])
 355     artist_tokens = overlap(a['_artist_tokens'],b['_artist_tokens'])
 356     n1,n2 = len(ta),len(tb)
 357     name_align=max((abbreviated_name(u,v) for u in a['_artists'] for v in b['_artists']),default=(0.,0.))
 358     informative={t for t in sa&sb if t and t not in {'intro','outro','untitled','silence','introduction','interlude','unknown'}}
 359     return [
 360         title_ratio, fuzz.token_sort_ratio(at,bt)/100,fuzz.token_set_ratio(at,bt)/100,
 361         float(at==bt),title_tokens,min(len(at),len(bt))/max(len(at),len(bt),1),
 362         artist_ratio,fuzz.token_sort_ratio(aa,ba)/100,fuzz.token_set_ratio(aa,ba)/100,
 363         float(aa==ba),artist_tokens,min(len(aa),len(ba))/max(len(aa),len(ba),1),
 364         float(bool(ta)),float(bool(tb)),exact_track,fuzzy_tracks,track_sequence,
 365         min(n1,n2)/max(n1,n2) if n1 and n2 else -1,
 366         abs(n1-n2) if n1 and n2 else -1,
 367         overlap(set(ta[:2]),set(tb[:2])),overlap(set(ta[-2:]),set(tb[-2:])),
 368         float(bool(da and db)), min(da,db)/max(da,db) if da and db else -1,
 369         min(abs(da-db),10000) if da and db else -1,
 370         float(abs(da-db)<=5) if da and db else -1,
 371         float(bool(ya and yb)),min(abs(ya-yb),100) if ya and yb else -1,
 372         float(a['release-date']==b['release-date']) if ya and yb else -1,
 373         float(a['release-country']==b['release-country']) if a['release-country'] and b['release-country'] else -1,
 374         float(a['release-date'].endswith('-01-01')) if ya else -1,
 375         float(b['release-date'].endswith('-01-01')) if yb else -1,
 376         embedding,
 377         float('various' in aa or 'various' in ba),
 378         len(at.split()),len(bt.split()),min(n1,n2),max(n1,n2),
 379         SOURCES.index(a['_source']), SOURCES.index(b['_source']),
 380         name_align[0],name_align[1],
 381         fuzz.ratio(a['_artist_core'],b['_artist_core'])/100,
 382         fuzz.token_sort_ratio(a['_title_core'],b['_title_core'])/100,
 383         len(informative),len(informative)/max(len(sa|sb),1),
 384         sum(u==v for u,v in zip(ta,tb))/max(n1,n2) if n1 and n2 else -1,
 385         sum(fuzz.ratio(u,v) for u,v in zip(ta,tb))/100/max(n1,n2) if n1 and n2 else -1,
 386         float(bool(a['_markets']&b['_markets'])) if a['_markets'] and b['_markets'] else -1,
 387         a['_date_precision'], b['_date_precision'],
 388     ]
 389 
 390 
 391 FEATURE_NAMES = ['title_ratio','title_sort','title_set','title_exact','title_jaccard','title_length_ratio', 'artist_ratio','artist_sort','artist_set','artist_exact','artist_jaccard','artist_length_ratio','tracks_left','tracks_right','track_jaccard','track_fuzzy','track_sequence','track_count_ratio','track_count_difference','track_first','track_last','duration_both','duration_ratio','duration_difference','duration_exact5','year_both','year_difference','date_exact','country_exact','left_jan1','right_jan1','embedding','various_artist','title_words_left','title_words_right','tracks_min','tracks_max','source_left','source_right','artist_initial_alignment','artist_initial_containment','artist_core_ratio','title_stopword_ratio','informative_shared_tracks','informative_track_jaccard','track_order_exact','track_order_fuzzy','country_market_overlap','date_precision_left','date_precision_right']
 392 
 393 
 394 def compute_features(records,sets):
 395     embeddings = {s:np.load(WORK/'emb'/(s+'.npy')) for s in SOURCES}
 396     import faiss
 397     for v in embeddings.values():faiss.normalize_L2(v)
 398     for (s,t),pairs in sets.items():
 399         path = WORK/f'features_{s}_{t}.npy'
 400         matrix = np.lib.format.open_memmap(str(path)+'.tmp',mode='w+',dtype=np.float32,shape=(len(pairs),len(FEATURE_NAMES)))
 401         es = np.einsum('ij,ij->i',embeddings[s][pairs[:,0]],embeddings[t][pairs[:,1]])
 402         for k,((i,j),cos) in enumerate(zip(pairs,es)):
 403             matrix[k] = features(records[s][i],records[t][j],float(cos))
 404             if k and k%200000==0:print('features',s,t,k,flush=True)
 405         matrix.flush()
 406         del matrix
 407         Path(str(path)+'.tmp').replace(path)
 408         print('features done',s,t,len(pairs),flush=True)
 409     write_json(WORK/'feature_names.json',FEATURE_NAMES)
 410 
 411 
 412 def initial_score(x):
 413     title,artist,tracks=x[1],x[7],x[14]
 414     if title>.94 and artist>.94:
 415         return .98 if tracks<0 or tracks>.5 else .6
 416     if tracks>.7 and title>.65 and artist>.7:return .94
 417     return min(.8,.35*title+.35*artist+.3*max(tracks,0))
 418 
 419 
 420 def apply_issue_constraints(scores,x):
 421     # Explicit conflicting markets or distant release years describe different
 422     # issues even when title, performer and recordings are the same.
 423     conflict=(x[:,FEATURE_NAMES.index('country_market_overlap')]==0)|(x[:,FEATURE_NAMES.index('year_difference')]>1)
 424     return np.where(conflict,np.minimum(scores,.001),scores)
 425 
 426 
 427 def match(records,sets):
 428     config_path=WORK/'model_config.json'
 429     config=json.loads(config_path.read_text()) if config_path.exists() else {}
 430     models={}
 431     if config:
 432         from catboost import CatBoostClassifier
 433         for name in config['models']:
 434             model=CatBoostClassifier()
 435             model.load_model(str(WORK/name))
 436             models[name]=model
 437     results={}
 438     for (s,t),pairs in sets.items():
 439         x=np.load(WORK/f'features_{s}_{t}.npy',mmap_mode='r')
 440         if models:
 441             scores=np.mean([m.predict_proba(x)[:,1] for m in models.values()],axis=0)
 442             threshold=config['threshold']
 443         else:
 444             scores=np.array([initial_score(r) for r in x])
 445             threshold=.9
 446         scores=apply_issue_constraints(scores,x)
 447         decision=scores>=threshold
 448         results[(s,t)]=(pairs,scores,decision)
 449     write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],(dict(id1=records[s][i]['id'],id2=records[t][j]['id'],score=f'{p:.8f}',decision=int(d)) for (s,t),(pairs,scores,decisions) in results.items() for (i,j),p,d in zip(pairs,scores,decisions)))
 450     return results
 451 
 452 
 453 def cluster_and_fuse(records,results):
 454     allrecords={r['id']:r for s in SOURCES for r in records[s]}
 455     parent={rid:rid for rid in allrecords}
 456     members={rid:{rid} for rid in allrecords}
 457     source_sets={rid:{allrecords[rid]['_source']} for rid in allrecords}
 458     def find(i):
 459         while parent[i]!=i:
 460             parent[i]=parent[parent[i]]
 461             i=parent[i]
 462         return i
 463     accepted=[]
 464     rejected=[]
 465     positions={r['id']:i for rows in records.values() for i,r in enumerate(rows)}
 466     packed={pair:arrays[0][:,0].astype(np.int64)*len(records[pair[1]])+arrays[0][:,1] for pair,arrays in results.items()}
 467     def pair_score(a,b):
 468         s,t=allrecords[a]['_source'],allrecords[b]['_source']
 469         if SOURCES.index(s)>SOURCES.index(t):a,b,s,t=b,a,t,s
 470         if s==t:return None
 471         query=positions[a]*len(records[t])+positions[b]
 472         keys=packed[(s,t)]
 473         k=int(np.searchsorted(keys,query))
 474         return float(results[(s,t)][1][k]) if k<len(keys) and keys[k]==query else None
 475     def source_compatible(ra,rb):
 476         overlap_sources=source_sets[ra]&source_sets[rb]
 477         if not overlap_sources:return True
 478         if overlap_sources!={'lastfm'}:return False
 479         # Permit only rich, indistinguishable Last.fm duplicate observations;
 480         # never use this exception for different Discogs issues or sparse titles.
 481         duplicates=[allrecords[rid] for rid in members[ra]|members[rb] if allrecords[rid]['_source']=='lastfm']
 482         signatures={(r['_title'],r['_artist_core'],tuple(r['_tracks']),r['_duration']) for r in duplicates}
 483         return len(signatures)==1 and bool(duplicates[0]['_tracks']) and bool(duplicates[0]['_duration'])
 484     edges=[]
 485     for (s,t),(pairs,scores,decisions) in results.items():
 486         edges.extend((float(p),records[s][i]['id'],records[t][j]['id']) for (i,j),p,d in zip(pairs,scores,decisions) if d)
 487     # Keep issue-table sources exclusive, and veto strong negative cross-links
 488     # before a sparse third-source record can bridge incompatible releases.
 489     for p,a,b in sorted(edges,key=lambda e:(-e[0],e[1],e[2])):
 490         ra,rb=find(a),find(b)
 491         if ra==rb:
 492             accepted.append(dict(id1=a,id2=b,score=f'{p:.8f}'))
 493             continue
 494         if not source_compatible(ra,rb):
 495             rejected.append((a,b,p,'source_conflict'))
 496             continue
 497         negative_bridge=False
 498         if len(members[ra])+len(members[rb])>2:
 499             for u,v in itertools.product(members[ra],members[rb]):
 500                 q=pair_score(u,v)
 501                 if q is not None and q<.15:
 502                     negative_bridge=True
 503                     break
 504         if negative_bridge:
 505             rejected.append((a,b,p,'strong_negative_cross_link'))
 506             continue
 507         parent[rb]=ra
 508         members[ra]|=members.pop(rb)
 509         source_sets[ra]|=source_sets.pop(rb)
 510         accepted.append(dict(id1=a,id2=b,score=f'{p:.8f}'))
 511     write_csv(OUT/'correspondences.csv',['id1','id2','score'],accepted)
 512     groups=collections.defaultdict(list)
 513     for rid in allrecords:groups[find(rid)].append(allrecords[rid])
 514     membership=[]
 515     fused=[]
 516     provenance=[]
 517     disagreements=collections.Counter()
 518     for group in sorted(groups.values(),key=lambda g:min(r['id'] for r in g)):
 519         rid=min(r['id'] for r in group)
 520         cid='release_'+hashlib.sha1('|'.join(sorted(r['id'] for r in group)).encode()).hexdigest()[:16]
 521         for r in group:membership.append(dict(record_id=r['id'],source=r['_source'],cluster_id=cid))
 522         row={'_id':cid,'id':rid}
 523         provenance.append(dict(_id=cid,attribute='id',record_ids=rid))
 524         for attr in ATTRS:
 525             if attr=='id':continue
 526             value,contributors=resolve(attr,group)
 527             row[attr]=value
 528             if value:provenance.append(dict(_id=cid,attribute=attr,record_ids='|'.join(sorted(contributors))))
 529             if len({r[attr] for r in group if r[attr]})>1:disagreements[attr]+=1
 530         fused.append(row)
 531     write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
 532     write_csv(OUT/'fused.csv',['_id']+ATTRS,fused)
 533     write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 534     write_csv(WORK/'cluster_rejected.csv',['id1','id2','score','reason'],(dict(zip(['id1','id2','score','reason'],r)) for r in rejected))
 535     stats={'records':len(allrecords),'clusters':len(fused),'accepted_edges':len(accepted),'positive_pair_decisions':len(edges),'rejected_edges':len(rejected),'cluster_sizes':dict(collections.Counter(len(g) for g in groups.values())),'source_combinations':dict(collections.Counter('+'.join(sorted(r['_source'] for r in g)) for g in groups.values())),'attribute_disagreements':dict(disagreements),'fused_nonempty':{a:sum(bool(r[a]) for r in fused) for a in ATTRS}}
 536     write_json(WORK/'integration_diagnostics.json',stats)
 537     print('integrated',stats,flush=True)
 538 
 539 
 540 def resolve(attr,group):
 541     vals=[r for r in group if r[attr]]
 542     if not vals:return '',[]
 543     if attr=='label':
 544         labels=list(dict.fromkeys(v for r in vals for v in r[attr].split('|') if v))
 545         return '|'.join(labels),[r['id'] for r in vals]
 546     if attr=='tracks':
 547         from scipy.optimize import linear_sum_assignment
 548         counts=collections.Counter(len(r['_tracks']) for r in vals)
 549         template=max(vals,key=lambda r:(counts[len(r['_tracks'])],len(r['_tracks']),-SOURCES.index(r['_source'])))
 550         buckets=[[(track,template)] for track in template['_tracks_raw']]
 551         for r in vals:
 552             if r is template:continue
 553             similarity=np.asarray([[fuzz.ratio(a,b)/100 for b in r['_tracks']] for a in template['_tracks']],dtype=np.float32)
 554             ia,ib=linear_sum_assignment(-similarity)
 555             positional=(len(r['_tracks'])==len(template['_tracks']) and np.trace(similarity)/len(buckets)>.85)
 556             for i,j in zip(ia,ib):
 557                 if similarity[i,j]>=.84 or (positional and i==j and similarity[i,j]>=.65):
 558                     buckets[i].append((r['_tracks_raw'][j],r))
 559         tracks=[]
 560         contributors=set()
 561         for bucket in buckets:
 562             votes=collections.Counter(track.casefold() for track,r in bucket)
 563             track,owner=max(bucket,key=lambda item:(votes[item[0].casefold()],-SOURCES.index(item[1]['_source'])))
 564             if track.casefold() not in {t.casefold() for t in tracks}:tracks.append(track)
 565             contributors.update(r['id'] for t,r in bucket if t.casefold()==track.casefold())
 566         return json.dumps(tracks,ensure_ascii=False),sorted(contributors)
 567     if attr=='release-date':
 568         # Prefer a real month/day over a likely year-only January 1 placeholder
 569         # when all evidence refers to the same calendar year.
 570         years=collections.Counter(r[attr][:4] for r in vals)
 571         year=max(years,key=lambda y:(years[y],-int(y)))
 572         same=[r for r in vals if r[attr][:4]==year]
 573         precision=max(r['_date_precision'] for r in same)
 574         precise=[r for r in same if r['_date_precision']==precision]
 575         # Some sources already encode year-only dates as January 1.
 576         non_placeholder=[r for r in precise if not r[attr].endswith('-01-01')]
 577         vals=non_placeholder or precise
 578     if attr=='duration':
 579         # Choose an observed duration supported by the most members within 5 s.
 580         best=max(vals,key=lambda r:(sum(abs(int(r[attr])-int(q[attr]))<=5 for q in vals),-SOURCES.index(r['_source'])))
 581         return best[attr],[q['id'] for q in vals if q[attr]==best[attr]]
 582     def vote_key(r):
 583         return ' '.join(sorted(key(r[attr]).split())) if attr in ['name','artist','release-country'] else r[attr]
 584     votes=collections.Counter(vote_key(r) for r in vals)
 585     def quality(r):
 586         return votes[vote_key(r)],-SOURCES.index(r['_source'])
 587     best=max(vals,key=quality)
 588     return best[attr],[r['id'] for r in vals if r[attr]==best[attr]]
 589 
 590 
 591 def main():
 592     parser=argparse.ArgumentParser()
 593     parser.add_argument('--stage',choices=['all','cached','normalize','block','features','match'],default='all')
 594     args=parser.parse_args()
 595     if args.stage=='cached':
 596         expected=json.loads((WORK/'cache_manifest.json').read_text())
 597         actual=cache_signature()
 598         if expected!=actual:raise RuntimeError('Cached feature manifest does not match this pipeline and its inputs; regenerate with --stage all.')
 599     if args.stage in ['all','cached','normalize']:normalize()
 600     if args.stage=='normalize':return
 601     records=prepare(load_records())
 602     if args.stage in ['all','block']:sets=block(records)
 603     else:sets={(s,t):np.load(WORK/f'candidates_{s}_{t}.npz')['pairs'] for s,t in itertools.combinations(SOURCES,2)}
 604     if args.stage=='block':return
 605     if args.stage=='cached':export_candidates(records,sets)
 606     if args.stage in ['all','features']:
 607         compute_features(records,sets)
 608         write_json(WORK/'cache_manifest.json',cache_signature())
 609     if args.stage=='features':return
 610     results=match(records,sets)
 611     cluster_and_fuse(records,results)
 612 
 613 
 614 if __name__=='__main__':main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/prepare_focused_labels.py (24 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 import pipeline as p
   5 import numpy as np
   6 records=p.load_records()
   7 folder=p.WORK/'label_inputs'
   8 folder.mkdir(exist_ok=True)
   9 for source,rows in records.items():
  10     p.write_csv(folder/(source+'.csv'),['record_id']+p.ATTRS,rows)
  11 for s,t in p.itertools.combinations(p.SOURCES,2):
  12     pairs=np.load(p.WORK/f'candidates_{s}_{t}.npz')['pairs']
  13     x=np.load(p.WORK/f'features_{s}_{t}.npy',mmap_mode='r')
  14     mask=(x[:,1]>.82)&((x[:,7]>.78)|(x[:,39]>.75))&((x[:,14]>.3)|(x[:,15]>.86)|(x[:,14]<0))
  15     mask &= (x[:,47]!=0)&(x[:,26]<=1)
  16     # Smaller supported-query table on the left; the other source remains full.
  17     left=t
  18     eligible=np.unique(pairs[mask,1])
  19     rng=np.random.default_rng(2026)
  20     selected=np.sort(rng.choice(eligible,min(1000,len(eligible)),replace=False))
  21     name=f'{s}_{t}_supported'
  22     p.write_csv(folder/(name+'.csv'),['record_id']+p.ATTRS,[records[left][i] for i in selected])
  23     np.save(p.WORK/'emb'/(name+'.npy'),np.load(p.WORK/'emb'/(left+'.npy'))[selected])
  24     print(name,'left',left,'right',s,'selected',len(selected),'eligible',len(eligible),flush=True)
<<<END FILE work/prepare_focused_labels.py>>>
<<<FILE work/review_matcher.py (30 lines)>>>
   1 #!/usr/bin/env python3
   2 """Inspect unlabeled score strata without treating them as truth."""
   3 import sys
   4 from pathlib import Path
   5 sys.path.insert(0,str(Path(__file__).resolve().parent))
   6 import pipeline as p
   7 import numpy as np
   8 
   9 records=p.prepare(p.load_records())
  10 byid={r['id']:r for rows in records.values() for r in rows}
  11 strata=p.collections.defaultdict(list)
  12 counts=p.collections.Counter()
  13 for row in p.read_csv(p.OUT/'matching/scored_pairs.csv'):
  14     a,b=byid[row['id1']],byid[row['id2']]
  15     score=float(row['score'])
  16     pair=a['_source']+':'+b['_source']
  17     sparse=any(r['_source']=='lastfm' and not r['_tracks'] for r in (a,b))
  18     for threshold in [.3,.5,.7,.95]:
  19         if score>=threshold:counts[(pair,'sparse' if sparse else 'rich',threshold)]+=1
  20     if .3<=score<.95:
  21         strata[(pair,'sparse' if sparse else 'rich')].append((score,a,b))
  22 print('Score counts:',dict(counts))
  23 rng=np.random.default_rng(2026)
  24 for stratum,rows in strata.items():
  25     print('\nSTRATUM',stratum,'pairs',len(rows))
  26     for i in rng.choice(len(rows),min(len(rows),12),replace=False):
  27         score,a,b=rows[i]
  28         print('SCORE',round(score,4))
  29         for r in (a,b):
  30             print(r['id'],' | '.join(r[k] for k in ['name','artist','release-date','release-country','duration']),f"tracks={len(r['_tracks'])}",repr(r['_tracks_raw'][:4]))
<<<END FILE work/review_matcher.py>>>
<<<FILE work/review_pairs.py (33 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 import pipeline as p
   5 import numpy as np
   6 records=p.prepare(p.load_records())
   7 accepted=set()
   8 for row in p.read_csv(p.OUT/'correspondences.csv'):
   9     accepted.add((row['id1'],row['id2']))
  10 mode=sys.argv[1] if len(sys.argv)>1 else 'uncertain'
  11 selected=[]
  12 for s,t in p.itertools.combinations(p.SOURCES,2):
  13     pairs=np.load(p.WORK/f'candidates_{s}_{t}.npz')['pairs']
  14     x=np.load(p.WORK/f'features_{s}_{t}.npy',mmap_mode='r')
  15     if mode=='uncertain':
  16         mask=((x[:,1]>.9)&(x[:,7]>.6)&(x[:,7]<.94)&(x[:,14]<0)) | ((x[:,14]>.75)&(x[:,7]>.6)&(x[:,1]>.6))
  17     elif mode=='issues':
  18         mask=(x[:,1]>.94)&(x[:,7]>.94)&((x[:,26]>0)|(x[:,28]==0))
  19     else:
  20         mask=(x[:,1]>.94)&(x[:,7]>.8)&(x[:,17]>.2)&(x[:,17]<.8)
  21     ii=np.flatnonzero(mask)
  22     rng=np.random.default_rng(42)
  23     rng.shuffle(ii)
  24     for k in ii:
  25         a,b=pairs[k]
  26         ra,rb=records[s][a],records[t][b]
  27         if mode=='uncertain' and (ra['id'],rb['id']) in accepted:continue
  28         selected.append((ra,rb,x[k]))
  29         if len(selected)>90:break
  30 for a,b,x in selected[:90]:
  31     print(a['id'],b['id'],'features',np.round(x[[1,7,14,15,17,22,26,28]],2).tolist())
  32     for r in [a,b]:
  33         print(' | '.join(r[k] for k in ['name','artist','release-date','release-country','duration']),f"tracks({len(r['_tracks'])})",repr(r['_tracks_raw'][:3]))
<<<END FILE work/review_pairs.py>>>
<<<FILE work/snapshot_partial_labels.py (47 lines)>>>
   1 #!/usr/bin/env python3
   2 """Freeze valid streamed judgments from our own requests, preserving native ids."""
   3 import csv
   4 import json
   5 from pathlib import Path
   6 ROOT=Path(__file__).resolve().parent.parent
   7 ADL=ROOT/'work/adl'
   8 OUT=ROOT/'work/partial_labels'
   9 OUT.mkdir(exist_ok=True)
  10 
  11 
  12 def rows(path):
  13     with path.open() as f:return list(csv.DictReader(f))
  14 
  15 
  16 index={}
  17 for request_path in sorted((ADL/'requests').glob('*.json')):
  18     req=json.loads(request_path.read_text())
  19     rid=req['id']
  20     matches=list((ADL/'runs').glob('*-'+rid))
  21     if len(matches)!=1:continue
  22     folder=matches[0]
  23     path=folder/'seed_labels_internal.csv'
  24     if not path.exists():continue
  25     left=rows(folder/'prefiltered_left.csv')
  26     right=rows(ROOT/req['right_csv'])
  27     lid=req['left_schema_map']['id']
  28     ridcol=req['right_schema_map']['id']
  29     labels=[]
  30     for label in rows(path):
  31         if label['label'].upper() not in ['TRUE','FALSE']:continue
  32         i=int(label['id1'].split(':')[-1])
  33         j=int(label['id2'].split(':')[-1])
  34         assert 0<=i<len(left) and 0<=j<len(right)
  35         labels.append(dict(id1=left[i][lid],id2=right[j][ridcol],label=label['label'].upper()))
  36     target=OUT/(rid+'.csv')
  37     tmp=target.with_name(target.name+'.tmp')
  38     with tmp.open('w',newline='') as f:
  39         writer=csv.DictWriter(f,fieldnames=['id1','id2','label'])
  40         writer.writeheader()
  41         writer.writerows(labels)
  42     tmp.replace(target)
  43     index[rid]={'labels':len(labels),'positives':sum(r['label']=='TRUE' for r in labels),'source':'Own request streamed seed judgments; frozen snapshot, not a completed labeling run.','native_conversion':'L:index resolves through that run prefiltered_left.csv; R:index through its requested complete right CSV.','run_state':json.loads((folder/'run_state.json').read_text())}
  44     print(req['run_name'],len(labels),index[rid]['positives'])
  45 tmp=OUT/'index.json.tmp'
  46 tmp.write_text(json.dumps(index,indent=2))
  47 tmp.replace(OUT/'index.json')
<<<END FILE work/snapshot_partial_labels.py>>>
<<<FILE work/test_pipeline.py (36 lines)>>>
   1 #!/usr/bin/env python3
   2 """Behavioral checks on declared normalization and fusion rules, not gold tests."""
   3 import sys
   4 from pathlib import Path
   5 sys.path.insert(0,str(Path(__file__).resolve().parent))
   6 import pipeline as p
   7 import numpy as np
   8 records=p.prepare(p.load_records())
   9 byid={r['id']:r for rows in records.values() for r in rows}
  10 assert byid['lastFM_1']['name']=='Fermats Theorem / Sight Beyond'
  11 assert byid['discogs_3']['duration']==''
  12 assert byid['discogs_3']['release-country']==byid['mbrainz_1']['release-country']
  13 assert p.date_value('1999')=='1999-01-01'
  14 assert p.date_value('1999-06')=='1999-06-01'
  15 assert p.date_value('1999-02-30')==''
  16 assert p.key('Déjà Vu')==p.key('deja-vu')
  17 assert p.abbreviated_name('r trent','ron trent')==(1.,1.)
  18 assert p.abbreviated_name('federico g','federico romanzi')[0]<1
  19 assert p.market_members('UK')&p.market_members('Europe')
  20 assert not p.market_members('US')&p.market_members('UK')
  21 assert p.market_members('USA & Canada')&p.market_members('Canada')
  22 assert p.market_members('France & Benelux')&p.market_members('Belgium')
  23 assert p.market_members('Asia')&p.market_members('Japan')
  24 tracks,owners=p.resolve('tracks',[byid['discogs_5'],byid['mbrainz_3']])
  25 assert len(p.json.loads(tracks))==6,tracks
  26 assert all('File Brazillia' not in t for t in p.json.loads(tracks))
  27 assert set(owners)<={'discogs_5','mbrainz_3'}
  28 date,owners=p.resolve('release-date',[byid['discogs_4'],byid['mbrainz_2']])
  29 assert date=='1998-12-14'
  30 duration,owners=p.resolve('duration',[byid['discogs_6'],byid['mbrainz_4'],byid['lastFM_4']])
  31 assert duration=='1626'
  32 x=np.zeros((4,len(p.FEATURE_NAMES)),dtype=np.float32)
  33 x[:,p.FEATURE_NAMES.index('country_market_overlap')]=[1,0,-1,1]
  34 x[:,p.FEATURE_NAMES.index('year_difference')]=[0,0,-1,10]
  35 assert np.allclose(p.apply_issue_constraints(np.array([.9,.9,.9,.9]),x),[.9,.001,.9,.001])
  36 print('All normalization, market, issue-gate, and source-supported fusion behavior checks passed.')
<<<END FILE work/test_pipeline.py>>>
<<<FILE work/train_matcher.py (106 lines)>>>
   1 #!/usr/bin/env python3
   2 """Train on our teacher requests and explicit manual judgments; save offline models."""
   3 import sys
   4 from pathlib import Path
   5 sys.path.insert(0,str(Path(__file__).resolve().parent))
   6 import pipeline as p
   7 import numpy as np
   8 from catboost import CatBoostClassifier
   9 from sklearn.metrics import precision_recall_fscore_support, average_precision_score, roc_auc_score
  10 
  11 
  12 def main():
  13     records=p.prepare(p.load_records())
  14     byid={r['id']:r for rows in records.values() for r in rows}
  15     positions={r['id']:i for rows in records.values() for i,r in enumerate(rows)}
  16     embs={s:np.load(p.WORK/'emb'/(s+'.npy')) for s in p.SOURCES}
  17     import faiss
  18     for v in embs.values():faiss.normalize_L2(v)
  19     observations=p.collections.defaultdict(list)
  20     label_paths=[]
  21     completed=set()
  22     for path in sorted((p.WORK/'adl/responses').glob('*.json')):
  23         response=p.json.loads(path.read_text())
  24         if not response.get('ok') or not response.get('labels_csv'):continue
  25         completed.add(response['id'])
  26         lp=Path(response['labels_csv'])
  27         if not lp.is_absolute():lp=p.ROOT/lp
  28         label_paths.append(str(lp.relative_to(p.ROOT)))
  29         for row in p.read_csv(lp):
  30             a,b=row['id1'],row['id2']
  31             if a not in byid or b not in byid:continue
  32             if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
  33             label=int(str(row['label']).strip().lower() in ['true','1','1.0','yes'])
  34             observations[(a,b)].append(label)
  35     for lp in sorted((p.WORK/'partial_labels').glob('*.csv')):
  36         if lp.stem in completed:continue
  37         label_paths.append(str(lp.relative_to(p.ROOT)))
  38         for row in p.read_csv(lp):
  39             a,b=row['id1'],row['id2']
  40             if a not in byid or b not in byid:continue
  41             if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
  42             observations[(a,b)].append(int(row['label'].upper()=='TRUE'))
  43     manual_path=p.WORK/'manual_judgments.csv'
  44     if manual_path.exists():
  45         label_paths.append(str(manual_path.relative_to(p.ROOT)))
  46         for row in p.read_csv(manual_path):
  47             a,b=row['id1'],row['id2']
  48             assert a in byid and b in byid
  49             if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
  50             observations[(a,b)].append(int(row['label'].upper()=='TRUE'))
  51     labels={pair:int(2*sum(votes)>len(votes)) for pair,votes in observations.items()}
  52     p.write_csv(p.WORK/'label_disagreements.csv',['id1','id2','votes','resolved_label'],(dict(id1=a,id2=b,votes='|'.join(map(str,votes)),resolved_label=labels[(a,b)]) for (a,b),votes in sorted(observations.items()) if len(set(votes))>1))
  53     if not labels:raise RuntimeError('No completed labeling responses')
  54     pairs=sorted(labels)
  55     y=np.array([labels[pair] for pair in pairs],dtype=np.int32)
  56     x=[]
  57     for a,b in pairs:
  58         ra,rb=byid[a],byid[b]
  59         cosine=float(embs[ra['_source']][positions[a]]@embs[rb['_source']][positions[b]])
  60         x.append(p.features(ra,rb,cosine))
  61     x=np.asarray(x,dtype=np.float32)
  62     indices=np.arange(len(y))
  63     is_val=np.array([int(p.hashlib.sha256(f'2026|{a}|{b}'.encode()).hexdigest()[:12],16)%4==0 for a,b in pairs])
  64     train,val=indices[~is_val],indices[is_val]
  65     p.write_csv(p.WORK/'labels_train.csv',['id1','id2','label'],(dict(id1=pairs[i][0],id2=pairs[i][1],label='TRUE' if y[i] else 'FALSE') for i in train))
  66     p.write_csv(p.WORK/'labels_val.csv',['id1','id2','label'],(dict(id1=pairs[i][0],id2=pairs[i][1],label='TRUE' if y[i] else 'FALSE') for i in val))
  67     models=[]
  68     importances=[]
  69     val_predictions=[]
  70     for seed,depth in [(17,5),(29,6),(43,7)]:
  71         model=CatBoostClassifier(iterations=1800,depth=depth,learning_rate=.035,l2_leaf_reg=6,loss_function='Logloss',eval_metric='Logloss',random_seed=seed,thread_count=6,verbose=False,allow_writing_files=False)
  72         model.fit(x[train],y[train],eval_set=(x[val],y[val]),early_stopping_rounds=120,verbose=False)
  73         name=f'matcher_{seed}.cbm'
  74         model.save_model(str(p.WORK/name))
  75         models.append(name)
  76         importances.append(model.feature_importances_)
  77         val_predictions.append(model.predict_proba(x[val])[:,1])
  78         print('saved',name,'iterations',model.tree_count_,flush=True)
  79     p.write_csv(p.WORK/'feature_importance.csv',['feature','importance'],[dict(feature=name,importance=float(value)) for name,value in sorted(zip(p.FEATURE_NAMES,np.mean(importances,axis=0)),key=lambda item:-item[1])])
  80     raw_scores=np.mean(val_predictions,axis=0)
  81     scores=p.apply_issue_constraints(raw_scores,x[val])
  82     sweep=[]
  83     for threshold in np.arange(.05,.951,.01):
  84         precision,recall,f1,_=precision_recall_fscore_support(y[val],scores>=threshold,average='binary',zero_division=0)
  85         sweep.append(dict(threshold=round(float(threshold),2),precision=float(precision),recall=float(recall),f1=float(f1)))
  86     best=max(sweep,key=lambda r:(r['f1'],r['precision'],-abs(r['threshold']-.5)))
  87     config=dict(models=models,threshold=best['threshold'],features=p.FEATURE_NAMES,label_sources=label_paths,training_pairs=len(train),validation_pairs=len(val),split='stable SHA-256 pair partition, about 75/25 train/validation; salt 2026; labels never affect partition; no train-pair overlap; adding labels never moves existing pairs',model='three CatBoost classifiers, depths 5/6/7, seeds 17/29/43, learning rate .035, logloss early stopping 120; mean probability')
  88     config['label_collection']='Completed own requests when available; otherwise explicitly frozen valid streamed seed judgments from those same own requests. Internal row indices are converted through the run-specific CSVs to native ids. Additional manual judgments with per-pair rationales inspect ambiguous scores, incomplete tracklists, and distinct numbered or remix issues; they use the same stable pair partition. Both are own labels, not independent truth. The manually reviewed sample is development-selected and not an unbiased test. No live labeling dependency at rebuild.'
  89     config['duplicate_teacher_labels']='Repeated pair judgments use majority label, with unresolved ties negative; correlated judgments are not independent truth.'
  90     config['issue_constraints']={'country':'Known disjoint release markets reject; Europe and explicit market combinations expand for overlap.','year':'Known release years more than one year apart reject.','conflict_probability_cap':.001}
  91     p.write_json(p.WORK/'model_config.json',config)
  92     metrics={'all_labels':len(labels),'positives':int(y.sum()),'train':len(train),'validation':len(val),'validation_positives':int(y[val].sum()),'selected':best,'average_precision':float(average_precision_score(y[val],scores)),'roc_auc':float(roc_auc_score(y[val],scores)),'interpretation':'Own teacher and explicit manual judgments on development-selected candidates, not independent truth; blocking recall is optimistic.'}
  93     metrics['issue_gate_conflicts_with_teacher_positives']=int(((raw_scores>scores)&(y[val]==1)).sum())
  94     metrics['raw_classifier_at_selected_threshold']=dict(zip(['precision','recall','f1'],map(float,precision_recall_fscore_support(y[val],raw_scores>=best['threshold'],average='binary',zero_division=0)[:3])))
  95     metrics['source_pairs']={}
  96     for s,t in p.itertools.combinations(p.SOURCES,2):
  97         mask=np.array([byid[pairs[i][0]]['_source']==s and byid[pairs[i][1]]['_source']==t for i in val])
  98         prec,rec,f1,_=precision_recall_fscore_support(y[val][mask],scores[mask]>=best['threshold'],average='binary',zero_division=0)
  99         metrics['source_pairs'][s+':'+t]={'n':int(mask.sum()),'positives':int(y[val][mask].sum()),'precision':float(prec),'recall':float(rec),'f1':float(f1)}
 100     p.write_json(p.WORK/'validation_metrics.json',metrics)
 101     p.write_csv(p.WORK/'threshold_sweep.csv',['threshold','precision','recall','f1'],sweep)
 102     p.write_csv(p.WORK/'validation_scores.csv',['id1','id2','label','score','decision'],(dict(id1=pairs[i][0],id2=pairs[i][1],label=int(y[i]),score=f'{score:.8f}',decision=int(score>=best['threshold'])) for i,score in zip(val,scores)))
 103     print(p.json.dumps(metrics,indent=2))
 104 
 105 
 106 if __name__=='__main__':main()
<<<END FILE work/train_matcher.py>>>
<<<FILE submission/report.md (387 lines)>>>
   1 # Music release integration
   2 
   3 ## Scope and reproducibility
   4 One entity is a specific release issue, not an album work. All 37,255 source rows retain native identifiers and are represented exactly once, including unmatched singletons. `work/rebuild.sh` regenerates every submitted data file from source tables, saved complete candidate/feature intermediates, saved embeddings, and (when available) saved classifiers; it performs no network access or training, including no TF-IDF refit. A SHA-256 manifest binds the intermediates to the exact pipeline, source tables, schema, taxonomy, and embeddings. `work/pipeline.py --stage all` is the development entrypoint that freshly recomputes those intermediates. Outputs are written to temporary files and atomically renamed. Source tables are never modified.
   5 
   6 ## Schema matching
   7 Metadata descriptions, actual column types, examples, and missingness establish all correspondences. `rec_uid`, `item_code`, and `Attribute_1` map to `id`; release titles, performers, country, release date, duration, imprint, category, and tracklists map by meaning. Last.fm has no date, country, label, or genre; MusicBrainz has no label or genre. These remain missing rather than being imputed during normalization. All source columns contribute. Detailed source profiles (non-null counts, null rates, physical types, semantic targets, and examples) are in `work/source_profile.json`; `work/mapping_inventory.csv` records every transformation and its rationale.
   8 
   9 ## Normalization
  10 Unicode/encoding repair, whitespace canonicalization, and source-native ids are applied symmetrically. Comparison keys additionally ignore case, punctuation and diacritics, without destroying displayed edition qualifiers. Synthetic Last.fm title decorations (`Album:`, `*popular*`, `[explicit]`, `- new -`), redundant exact artist prefixes, and MusicBrainz suffixes `(album)`, `(release)`, `(orig.)` are removed. MusicBrainz inverted sort names are restored to display order when structurally recognizable. Real remix, live, deluxe, and other issue qualifiers remain.
  11 
  12 Durations are already seconds in all three metadata files; zero and out-of-domain durations are missing. Tracklists are parsed with `ast.literal_eval` (never `eval`) and serialized as JSON arrays. Partial release dates are expanded with month/day 01; this is a documented precision convention, not evidence of an observed January release. Countries are harmonized to long-form aliases while regional release markets remain valid. Genres use only the exhaustive `Genre Name` column of the supplied taxonomy: aliases map Electronic to Electronic / Dance, Hip Hop to Hip Hop / Rap, Funk / Soul to R&B / Soul, Reggae to Reggae / Dub, etc. For multi-genre source values, the first recognized source-ordered genre is primary; unsupported categories remain empty. This loses the original broad Folk/World/Country distinction. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` document choices and coverage. Materialized normalized tables are reloaded by subsequent stages.
  13 
  14 ## Blocking
  15 The complete union includes normalized exact artist/title/tracklist blocks, independent title and artist character-TFIDF neighbors, and bidirectional 256-dimensional embedding neighbors. Empty keys never block together; generic tracklists and extremely large exact blocks are excluded from that blocking view, not from other views. No candidate is dropped merely to fit an output size. Embeddings were obtained through the provided embeddings endpoint and saved locally. Counts and degree distributions are label-free diagnostics, not measured pair completeness.
  16 
  17 ```json
  18 {
  19   "discogs:lastfm": {
  20     "candidates": 918563,
  21     "full_cross_product": 223215355,
  22     "reduction_ratio": 0.9958848574731788,
  23     "contributions": {
  24       "embedding": 478967,
  25       "_title": 339231,
  26       "_artist": 96633,
  27       "exact_artist": 225,
  28       "exact_title": 3226,
  29       "exact_tracktext": 281
  30     },
  31     "left_zero": 0,
  32     "right_zero": 0,
  33     "left_degree_quantiles": [
  34       12.0,
  35       37.0,
  36       54.0,
  37       97.0,
  38       324.0
  39     ],
  40     "right_degree_quantiles": [
  41       30.0,
  42       65.0,
  43       161.0,
  44       453.0,
  45       2030.0
  46     ]
  47   },
  48   "discogs:musicbrainz": {
  49     "candidates": 743302,
  50     "full_cross_product": 107772401,
  51     "reduction_ratio": 0.9931030394321455,
  52     "contributions": {
  53       "embedding": 348885,
  54       "_title": 339635,
  55       "_artist": 54275,
  56       "exact_artist": 0,
  57       "exact_title": 0,
  58       "exact_tracktext": 507
  59     },
  60     "left_zero": 0,
  61     "right_zero": 0,
  62     "left_degree_quantiles": [
  63       12.0,
  64       31.0,
  65       39.0,
  66       71.0,
  67       281.0
  68     ],
  69     "right_degree_quantiles": [
  70       31.0,
  71       115.0,
  72       274.0,
  73       799.3200000000015,
  74       2038.0
  75     ]
  76   },
  77   "lastfm:musicbrainz": {
  78     "candidates": 383572,
  79     "full_cross_product": 46986995,
  80     "reduction_ratio": 0.9918366347965006,
  81     "contributions": {
  82       "embedding": 222150,
  83       "_title": 138417,
  84       "_artist": 22967,
  85       "exact_artist": 0,
  86       "exact_title": 0,
  87       "exact_tracktext": 38
  88     },
  89     "left_zero": 0,
  90     "right_zero": 0,
  91     "left_degree_quantiles": [
  92       12.0,
  93       32.0,
  94       54.0,
  95       175.0,
  96       742.0
  97     ],
  98     "right_degree_quantiles": [
  99       30.0,
 100       68.0,
 101       130.0,
 102       267.0,
 103       412.0
 104     ]
 105   }
 106 }
 107 ```
 108 
 109 ## Entity matching
 110 Pair features include title/artist edit and token similarities; ordered token alignment allowing full-name/initial matches; artist comparison copies without database numeric suffixes; exact, fuzzy, informative, and order-sensitive tracklist agreement and track counts; duration agreement and difference; calendar-year/date agreement; country agreement; missingness; and embedding similarity. Artist abbreviations are not blindly expanded in displayed normalization: even an apparently unique full-name expansion can corrupt genuine stage names. Missing values are unknown, not agreements. Release-specific evidence is separate from generic album title agreement. Explicit disjoint release markets or known release years more than one year apart cap the match score at 0.001, rather than collapsing a reissue into the original album; broad/composite market labels are expanded only for compatibility comparisons, not fused output. This conservative gate can miss true links when a source country or year is wrong. The teacher labeling service is used only to create our own judgments; its labels are not independent ground truth. Matching configuration:
 111 
 112 ```json
 113 {
 114   "models": [
 115     "matcher_17.cbm",
 116     "matcher_29.cbm",
 117     "matcher_43.cbm"
 118   ],
 119   "threshold": 0.77,
 120   "features": [
 121     "title_ratio",
 122     "title_sort",
 123     "title_set",
 124     "title_exact",
 125     "title_jaccard",
 126     "title_length_ratio",
 127     "artist_ratio",
 128     "artist_sort",
 129     "artist_set",
 130     "artist_exact",
 131     "artist_jaccard",
 132     "artist_length_ratio",
 133     "tracks_left",
 134     "tracks_right",
 135     "track_jaccard",
 136     "track_fuzzy",
 137     "track_sequence",
 138     "track_count_ratio",
 139     "track_count_difference",
 140     "track_first",
 141     "track_last",
 142     "duration_both",
 143     "duration_ratio",
 144     "duration_difference",
 145     "duration_exact5",
 146     "year_both",
 147     "year_difference",
 148     "date_exact",
 149     "country_exact",
 150     "left_jan1",
 151     "right_jan1",
 152     "embedding",
 153     "various_artist",
 154     "title_words_left",
 155     "title_words_right",
 156     "tracks_min",
 157     "tracks_max",
 158     "source_left",
 159     "source_right",
 160     "artist_initial_alignment",
 161     "artist_initial_containment",
 162     "artist_core_ratio",
 163     "title_stopword_ratio",
 164     "informative_shared_tracks",
 165     "informative_track_jaccard",
 166     "track_order_exact",
 167     "track_order_fuzzy",
 168     "country_market_overlap",
 169     "date_precision_left",
 170     "date_precision_right"
 171   ],
 172   "label_sources": [
 173     "work/partial_labels/556a70baa1f1.csv",
 174     "work/partial_labels/8622262b6432.csv",
 175     "work/partial_labels/87c8ee4e6ea5.csv",
 176     "work/manual_judgments.csv"
 177   ],
 178   "training_pairs": 277,
 179   "validation_pairs": 85,
 180   "split": "stable SHA-256 pair partition, about 75/25 train/validation; salt 2026; labels never affect partition; no train-pair overlap; adding labels never moves existing pairs",
 181   "model": "three CatBoost classifiers, depths 5/6/7, seeds 17/29/43, learning rate .035, logloss early stopping 120; mean probability",
 182   "label_collection": "Completed own requests when available; otherwise explicitly frozen valid streamed seed judgments from those same own requests. Internal row indices are converted through the run-specific CSVs to native ids. Additional manual judgments with per-pair rationales inspect ambiguous scores, incomplete tracklists, and distinct numbered or remix issues; they use the same stable pair partition. Both are own labels, not independent truth. The manually reviewed sample is development-selected and not an unbiased test. No live labeling dependency at rebuild.",
 183   "duplicate_teacher_labels": "Repeated pair judgments use majority label, with unresolved ties negative; correlated judgments are not independent truth.",
 184   "issue_constraints": {
 185     "country": "Known disjoint release markets reject; Europe and explicit market combinations expand for overlap.",
 186     "year": "Known release years more than one year apart reject.",
 187     "conflict_probability_cap": 0.001
 188   }
 189 }
 190 ```
 191 
 192 Self-labeled held-out measurements (not benchmark correctness):
 193 
 194 ```json
 195 {
 196   "all_labels": 362,
 197   "positives": 80,
 198   "train": 277,
 199   "validation": 85,
 200   "validation_positives": 17,
 201   "selected": {
 202     "threshold": 0.77,
 203     "precision": 1.0,
 204     "recall": 0.9411764705882353,
 205     "f1": 0.9696969696969697
 206   },
 207   "average_precision": 0.9529411764705884,
 208   "roc_auc": 0.9472318339100345,
 209   "interpretation": "Own teacher and explicit manual judgments on development-selected candidates, not independent truth; blocking recall is optimistic.",
 210   "issue_gate_conflicts_with_teacher_positives": 1,
 211   "raw_classifier_at_selected_threshold": {
 212     "precision": 1.0,
 213     "recall": 1.0,
 214     "f1": 1.0
 215   },
 216   "source_pairs": {
 217     "discogs:lastfm": {
 218       "n": 29,
 219       "positives": 3,
 220       "precision": 1.0,
 221       "recall": 1.0,
 222       "f1": 1.0
 223     },
 224     "discogs:musicbrainz": {
 225       "n": 28,
 226       "positives": 9,
 227       "precision": 1.0,
 228       "recall": 0.8888888888888888,
 229       "f1": 0.9411764705882353
 230     },
 231     "lastfm:musicbrainz": {
 232       "n": 28,
 233       "positives": 5,
 234       "precision": 1.0,
 235       "recall": 1.0,
 236       "f1": 1.0
 237     }
 238   }
 239 }
 240 ```
 241 
 242 The submitted scored-pairs file contains every candidate and its pre-clustering decision, including rejected pairs. End-to-end checks on the same held-out own teacher/manual judgments distinguish candidate retention, pair decisions, accepted edges, and final cluster closure:
 243 
 244 ```json
 245 {
 246   "validation_pairs": 85,
 247   "validation_positives": 17,
 248   "candidate_retention_all": 0.9411764705882353,
 249   "candidate_retention_positive": 1.0,
 250   "preclustering_decisions": {
 251     "tp": 16,
 252     "fp": 0,
 253     "fn": 1,
 254     "precision": 1.0,
 255     "recall": 0.9411764705882353,
 256     "f1": 0.9696969696969697
 257   },
 258   "accepted_edges": {
 259     "tp": 15,
 260     "fp": 0,
 261     "fn": 2,
 262     "precision": 1.0,
 263     "recall": 0.8823529411764706,
 264     "f1": 0.9375
 265   },
 266   "same_final_cluster": {
 267     "tp": 15,
 268     "fp": 0,
 269     "fn": 2,
 270     "precision": 1.0,
 271     "recall": 0.8823529411764706,
 272     "f1": 0.9375
 273   },
 274   "interpretation": "Own teacher/manual-label split only, selected during development; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct."
 275 }
 276 ```
 277 
 278 These teacher judgments and the focused request selection are correlated with the features; additional manual judgments in `work/manual_judgments.csv` were selected by inspecting ambiguous model scores and have explicit per-pair rationales. Both kinds are our own labels. The manual review exposed different compilations, numbered volumes, remix issues, and a five-track English single versus a ten-track English/Finnish double-disc issue despite identical recorded durations. Validation is development-selected, not independent benchmark correctness; pair partitioning remains stable, but record-level overlap and using earlier model scores for sample selection can make the measurements optimistic.
 279 
 280 ## Refinement and clustering
 281 Positive edges are considered in descending score with deterministic id tie-breaks. Discogs and MusicBrainz remain source-exclusive to prevent a sparse Last.fm title from bridging multiple issues. An observed exception permits rich Last.fm duplicates only when normalized title, artist core, complete ordered nonempty tracklist, and nonzero duration are identical. Sparse Last.fm duplicates remain separate. Before joining larger clusters, any scored cross-link below 0.15 vetoes the merge; unknown cross-links are not treated as negative. Same-component accepted edges are retained; source-conflicting merges are rejected. These are conservative issue-level assumptions, not proven universal uniqueness constraints; some genuine within-source duplicates can therefore remain separate. All rejected alternatives remain available in scored candidates, and rejected positive edges are logged in `work/cluster_rejected.csv`. Cluster identifiers are stable hashes of sorted native member ids. Correspondences contain accepted edges, not all closure-implied pairs.
 282 
 283 ## Fusion
 284 Fusion reads final membership and normalized member values only. Text and country values use normalized majority vote with a deterministic source-order tie-break, not learned claims of source accuracy. Dates prefer supported non-placeholder month/day values in the majority year. Duration is an observed value with most support within 5 seconds; unsupported numerical averages are avoided. Labels are source-supported set unions. Tracklists choose a template by modal member track-count, breaking ties toward completeness, then align other lists by maximum-weight track-title assignment. Near-equivalent spellings vote within each slot (case-insensitive), with deterministic source-order tie-breaks. This avoids a naive union introducing both a misspelling and its corrected version. No unsupported tracks are invented, but unresolved edits and source omissions remain possible. Genre is a controlled canonical member value. Every nonempty fused cell has member-id provenance in `fusion/provenance.csv`.
 285 
 286 ## Diagnostics and limitations
 287 ```json
 288 {
 289   "records": 37255,
 290   "clusters": 30077,
 291   "accepted_edges": 8707,
 292   "positive_pair_decisions": 10328,
 293   "rejected_edges": 1621,
 294   "cluster_sizes": {
 295     "3": 1583,
 296     "2": 3997,
 297     "1": 24492,
 298     "4": 5
 299   },
 300   "source_combinations": {
 301     "discogs+lastfm+musicbrainz": 1570,
 302     "discogs+musicbrainz": 1360,
 303     "discogs": 18563,
 304     "discogs+lastfm": 1116,
 305     "discogs+lastfm+lastfm": 13,
 306     "discogs+lastfm+lastfm+musicbrainz": 2,
 307     "discogs+lastfm+lastfm+lastfm": 3,
 308     "lastfm": 5619,
 309     "lastfm+musicbrainz": 1521,
 310     "musicbrainz": 310
 311   },
 312   "attribute_disagreements": {
 313     "tracks": 4174,
 314     "name": 2280,
 315     "release-date": 803,
 316     "artist": 1964,
 317     "duration": 3156,
 318     "release-country": 93
 319   },
 320   "fused_nonempty": {
 321     "id": 30077,
 322     "name": 30077,
 323     "artist": 30077,
 324     "release-date": 22003,
 325     "release-country": 23409,
 326     "label": 22627,
 327     "genre": 22466,
 328     "tracks": 25659,
 329     "duration": 16859
 330   }
 331 }
 332 ```
 333 Materialized-output audit:
 334 
 335 ```json
 336 {
 337   "normalization_nonempty": {
 338     "discogs": {
 339       "id": 22627,
 340       "name": 22627,
 341       "artist": 22627,
 342       "release-date": 20393,
 343       "release-country": 22027,
 344       "label": 22627,
 345       "genre": 22466,
 346       "tracks": 22627,
 347       "duration": 12892
 348     },
 349     "lastfm": {
 350       "id": 9865,
 351       "name": 9865,
 352       "artist": 9865,
 353       "release-date": 0,
 354       "release-country": 0,
 355       "label": 0,
 356       "genre": 0,
 357       "tracks": 4602,
 358       "duration": 4552
 359     },
 360     "musicbrainz": {
 361       "id": 4763,
 362       "name": 4763,
 363       "artist": 4763,
 364       "release-date": 4450,
 365       "release-country": 4015,
 366       "label": 0,
 367       "genre": 0,
 368       "tracks": 4763,
 369       "duration": 4276
 370     }
 371   },
 372   "invalid_normalized_cells": [],
 373   "native_ids_unique": true,
 374   "all_records_represented": true,
 375   "each_record_exactly_once": true,
 376   "cluster_ids_exactly_aligned": true,
 377   "provenance_resolves_to_actual_members": true,
 378   "all_nonempty_cells_have_provenance": true,
 379   "unsupported_fused_values": [],
 380   "issue_conflict_panel": {}
 381 }
 382 ```
 383 
 384 These are coverage, density, graph, provenance-support, and disagreement measurements, not fusion accuracy. The supplied checker validates contracts and joins, not identity correctness. No reference mappings, judged fusion values, external answers, or evaluation artifacts were used. Ambiguous short/common titles, sparse Last.fm rows, copied metadata, same-title release issues, fuzzy track differences, and day-01 date conventions remain limitations. GPU availability was checked and was true; embedding search and tabular matching do not require it.
 385 
 386 ## Offline rebuild verification
 387 A test temporarily removed `submission/`, unset both embedding API environment variables, and executed the complete declared rebuild. Every regenerated CSV was byte-identical by SHA-256, including complete candidates and scores. The proof in `work/reproducibility.json` matches the current pipeline, classifiers, and submitted CSVs.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1
   3 discogs,title_str,music_release,name,1
   4 discogs,performer,music_release,artist,1
   5 discogs,pub_dt,music_release,release-date,1
   6 discogs,origin_loc,music_release,release-country,1
   7 discogs,duration,music_release,duration,1
   8 discogs,imprint,music_release,label,1
   9 discogs,category,music_release,genre,1
  10 discogs,tracks_track-name,music_release,tracks,1
  11 lastfm,item_code,music_release,id,1
  12 lastfm,album_title,music_release,name,1
  13 lastfm,band,music_release,artist,1
  14 lastfm,album_length,music_release,duration,1
  15 lastfm,tracks_track-name,music_release,tracks,1
  16 musicbrainz,Attribute_1,music_release,id,1
  17 musicbrainz,Attribute_2,music_release,name,1
  18 musicbrainz,Attribute_3,music_release,artist,1
  19 musicbrainz,Attribute_4,music_release,release-date,1
  20 musicbrainz,Attribute_5,music_release,release-country,1
  21 musicbrainz,Attribute_6,music_release,duration,1
  22 musicbrainz,Attribute_9,music_release,tracks,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 0,
   3  "invocations_left": 12,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.3379,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.6621
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/556a70baa1f1.json (34 lines)>>>
   1 {
   2  "id": "556a70baa1f1",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "date": "pub_dt",
  22   "country": "origin_loc",
  23   "duration": "duration",
  24   "record_label": "imprint",
  25   "genre": "category",
  26   "tracks": "tracks_track-name"
  27  },
  28  "target_size": 2200,
  29  "target_positives": 500,
  30  "seed_size": 100,
  31  "seed_positives": 30,
  32  "faiss_k": 40,
  33  "run_name": "musicbrainz_discogs"
  34 }
<<<END FILE work/adl/requests/556a70baa1f1.json>>>
<<<FILE work/adl/requests/7c63579aaff7.json (32 lines)>>>
   1 {
   2  "id": "7c63579aaff7",
   3  "left_csv": "work/label_inputs/discogs_lastfm_supported.csv",
   4  "right_csv": "work/label_inputs/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs_lastfm_supported.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "record_id",
  17   "title": "name",
  18   "artist": "artist",
  19   "date": "release-date",
  20   "country": "release-country",
  21   "duration": "duration",
  22   "record_label": "label",
  23   "genre": "genre",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 500,
  27  "target_positives": 100,
  28  "seed_size": 30,
  29  "seed_positives": 10,
  30  "faiss_k": 12,
  31  "run_name": "focused_lastfm_discogs"
  32 }
<<<END FILE work/adl/requests/7c63579aaff7.json>>>
<<<FILE work/adl/requests/7ed0857e1cca.json (34 lines)>>>
   1 {
   2  "id": "7ed0857e1cca",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "date": "pub_dt",
  22   "country": "origin_loc",
  23   "duration": "duration",
  24   "label": "imprint",
  25   "genre": "category",
  26   "tracks": "tracks_track-name"
  27  },
  28  "target_size": 2200,
  29  "target_positives": 500,
  30  "seed_size": 100,
  31  "seed_positives": 30,
  32  "faiss_k": 40,
  33  "run_name": "musicbrainz_discogs"
  34 }
<<<END FILE work/adl/requests/7ed0857e1cca.json>>>
<<<FILE work/adl/requests/8622262b6432.json (32 lines)>>>
   1 {
   2  "id": "8622262b6432",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "date": "pub_dt",
  20   "country": "origin_loc",
  21   "duration": "duration",
  22   "record_label": "imprint",
  23   "genre": "category",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 2200,
  27  "target_positives": 500,
  28  "seed_size": 100,
  29  "seed_positives": 30,
  30  "faiss_k": 40,
  31  "run_name": "lastfm_discogs"
  32 }
<<<END FILE work/adl/requests/8622262b6432.json>>>
<<<FILE work/adl/requests/87c8ee4e6ea5.json (30 lines)>>>
   1 {
   2  "id": "87c8ee4e6ea5",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "item_code",
  19   "title": "album_title",
  20   "artist": "band",
  21   "duration": "album_length",
  22   "tracks": "tracks_track-name"
  23  },
  24  "target_size": 1800,
  25  "target_positives": 400,
  26  "seed_size": 100,
  27  "seed_positives": 30,
  28  "faiss_k": 30,
  29  "run_name": "musicbrainz_lastfm"
  30 }
<<<END FILE work/adl/requests/87c8ee4e6ea5.json>>>
<<<FILE work/adl/requests/d889523c7e13.json (34 lines)>>>
   1 {
   2  "id": "d889523c7e13",
   3  "left_csv": "work/label_inputs/discogs_musicbrainz_supported.csv",
   4  "right_csv": "work/label_inputs/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs_musicbrainz_supported.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "artist": "artist",
  12   "date": "release-date",
  13   "country": "release-country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "record_id",
  19   "title": "name",
  20   "artist": "artist",
  21   "date": "release-date",
  22   "country": "release-country",
  23   "duration": "duration",
  24   "record_label": "label",
  25   "genre": "genre",
  26   "tracks": "tracks"
  27  },
  28  "target_size": 500,
  29  "target_positives": 100,
  30  "seed_size": 30,
  31  "seed_positives": 10,
  32  "faiss_k": 12,
  33  "run_name": "focused_musicbrainz_discogs"
  34 }
<<<END FILE work/adl/requests/d889523c7e13.json>>>
<<<FILE work/adl/requests/ed1a450f104d.json (32 lines)>>>
   1 {
   2  "id": "ed1a450f104d",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "date": "pub_dt",
  20   "country": "origin_loc",
  21   "duration": "duration",
  22   "label": "imprint",
  23   "genre": "category",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 2200,
  27  "target_positives": 500,
  28  "seed_size": 100,
  29  "seed_positives": 30,
  30  "faiss_k": 40,
  31  "run_name": "lastfm_discogs"
  32 }
<<<END FILE work/adl/requests/ed1a450f104d.json>>>
<<<FILE work/adl/requests/ee45f7aef780.json (30 lines)>>>
   1 {
   2  "id": "ee45f7aef780",
   3  "left_csv": "work/label_inputs/lastfm_musicbrainz_supported.csv",
   4  "right_csv": "work/label_inputs/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm_musicbrainz_supported.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "artist": "artist",
  12   "date": "release-date",
  13   "country": "release-country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "record_id",
  19   "title": "name",
  20   "artist": "artist",
  21   "duration": "duration",
  22   "tracks": "tracks"
  23  },
  24  "target_size": 500,
  25  "target_positives": 100,
  26  "seed_size": 30,
  27  "seed_positives": 10,
  28  "faiss_k": 12,
  29  "run_name": "focused_musicbrainz_lastfm"
  30 }
<<<END FILE work/adl/requests/ee45f7aef780.json>>>
<<<FILE work/adl/responses/556a70baa1f1.json (35 lines)>>>
   1 {
   2  "id": "556a70baa1f1",
   3  "ok": false,
   4  "error": "ADL exit -9:            \n\nAL features train:   0%|          | 0/2515 [00:00<?, ?row/s]\n                                                            \n\nAL features pool:   0%|          | 0/20000 [00:00<?, ?row/s]\nAL features pool:  30%|\u2588\u2588\u2589       | 5976/20000 [00:00<00:00, 59757.07row/s]\nAL features pool:  60%|\u2588\u2588\u2588\u2588\u2588\u2589    | 11952/20000 [00:00<00:00, 58474.04row/s]\nAL features pool:  91%|\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u258f| 18251/20000 [00:00<00:00, 60509.71row/s]\n                                                                           \n",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_discogs-556a70baa1f1/left_full.npy",
  12    "n_rows": 4763,
  13    "id_column": "Attribute_1"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_discogs-556a70baa1f1/right_full.npy",
  18    "n_rows": 22627,
  19    "id_column": "rec_uid"
  20   }
  21  },
  22  "cost_usd": 0.051666,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 0,
  27   "invocations_left": 12,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.3379,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.6621
  34  }
  35 }
<<<END FILE work/adl/responses/556a70baa1f1.json>>>
<<<FILE work/adl/responses/7c63579aaff7.json (20 lines)>>>
   1 {
   2  "id": "7c63579aaff7",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.1412,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.8588
  19  }
  20 }
<<<END FILE work/adl/responses/7c63579aaff7.json>>>
<<<FILE work/adl/responses/7ed0857e1cca.json (21 lines)>>>
   1 {
   2  "id": "7ed0857e1cca",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 1,
  13   "invocations_left": 11,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/7ed0857e1cca.json>>>
<<<FILE work/adl/responses/8622262b6432.json (35 lines)>>>
   1 {
   2  "id": "8622262b6432",
   3  "ok": false,
   4  "error": "ADL exit -9: 0, neg=160, neg_target=70, pos=27, pos_target=30]\nSeed labeling:  53%|\u2588\u2588\u2588\u2588\u2588\u258e    | 2101/4000 [1:37:39<54:47,  1.73s/call, accepted=187, calls=2069/4000, neg=160, neg_target=70, pos=27, pos_target=30]\nSeed labeling:  53%|\u2588\u2588\u2588\u2588\u2588\u258e    | 2102/4000 [1:37:42<1:02:16,  1.97s/call, accepted=187, calls=2069/4000, neg=160, neg_target=70, pos=27, pos_target=30]\nSeed labeling:  53%|\u2588\u2588\u2588\u2588\u2588\u258e    | 2103/4000 [1:37:44<1:00:02,  1.90s/call, accepted=187, calls=2069/4000, neg=160, neg_target=70, pos=27, pos_target=30]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm_discogs-8622262b6432/left_full.npy",
  12    "n_rows": 9865,
  13    "id_column": "item_code"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm_discogs-8622262b6432/right_full.npy",
  18    "n_rows": 22627,
  19    "id_column": "rec_uid"
  20   }
  21  },
  22  "cost_usd": 0.141225,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.1412,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.8588
  34  }
  35 }
<<<END FILE work/adl/responses/8622262b6432.json>>>
<<<FILE work/adl/responses/87c8ee4e6ea5.json (35 lines)>>>
   1 {
   2  "id": "87c8ee4e6ea5",
   3  "ok": false,
   4  "error": "ADL exit -9: 09.80row/s]\n                                                                           \n\nAL features train:   0%|          | 0/1100 [00:00<?, ?row/s]\n                                                            \n\nAL features pool:   0%|          | 0/20000 [00:00<?, ?row/s]\nAL features pool:  33%|\u2588\u2588\u2588\u258e      | 6644/20000 [00:00<00:00, 66425.97row/s]\nAL features pool:  69%|\u2588\u2588\u2588\u2588\u2588\u2588\u258a   | 13711/20000 [00:00<00:00, 68918.22row/s]\n                                                                           \n",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/left_full.npy",
  12    "n_rows": 4763,
  13    "id_column": "Attribute_1"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/right_full.npy",
  18    "n_rows": 9865,
  19    "id_column": "item_code"
  20   }
  21  },
  22  "cost_usd": 0.144981,
  23  "quota_refunded": true,
  24  "invocation": 1,
  25  "quota": {
  26   "invocations_used": 1,
  27   "invocations_left": 11,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 2,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.2862,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.7138
  34  }
  35 }
<<<END FILE work/adl/responses/87c8ee4e6ea5.json>>>
<<<FILE work/adl/responses/d889523c7e13.json (20 lines)>>>
   1 {
   2  "id": "d889523c7e13",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.1412,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.8588
  19  }
  20 }
<<<END FILE work/adl/responses/d889523c7e13.json>>>
<<<FILE work/adl/responses/ed1a450f104d.json (21 lines)>>>
   1 {
   2  "id": "ed1a450f104d",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 1,
  13   "invocations_left": 11,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/ed1a450f104d.json>>>
<<<FILE work/adl/responses/ee45f7aef780.json (20 lines)>>>
   1 {
   2  "id": "ee45f7aef780",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.1412,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.8588
  19  }
  20 }
<<<END FILE work/adl/responses/ee45f7aef780.json>>>
<<<FILE work/adl/runs/lastfm_discogs-8622262b6432/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lastfm_discogs-8622262b6432/entity_definition.txt>>>
<<<FILE work/adl/runs/lastfm_discogs-8622262b6432/left_schema_map.json (1 line)>>>
   1 {"id": "item_code", "title": "album_title", "artist": "band", "duration": "album_length", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/lastfm_discogs-8622262b6432/left_schema_map.json>>>
<<<FILE work/adl/runs/lastfm_discogs-8622262b6432/right_schema_map.json (1 line)>>>
   1 {"id": "rec_uid", "title": "title_str", "artist": "performer", "date": "pub_dt", "country": "origin_loc", "duration": "duration", "record_label": "imprint", "genre": "category", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/lastfm_discogs-8622262b6432/right_schema_map.json>>>
<<<FILE work/adl/runs/lastfm_discogs-8622262b6432/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 1780,
   4   "seed_pos": 20,
   5   "seed_neg": 132,
   6   "seed_total": 152,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 61,
  10   "queries_with_matches": 20,
  11   "token_usage": {
  12     "prompt_tokens": 507558,
  13     "completion_tokens": 250596,
  14     "total_tokens": 758154,
  15     "seed_prompt_tokens": 507558,
  16     "seed_completion_tokens": 250596,
  17     "seed_total_tokens": 758154,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/lastfm_discogs-8622262b6432/run_state.json>>>
<<<FILE work/adl/runs/musicbrainz_discogs-556a70baa1f1/left_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "artist": "Attribute_3", "date": "Attribute_4", "country": "Attribute_5", "duration": "Attribute_6", "tracks": "Attribute_9"}
<<<END FILE work/adl/runs/musicbrainz_discogs-556a70baa1f1/left_schema_map.json>>>
<<<FILE work/adl/runs/musicbrainz_discogs-556a70baa1f1/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 596,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 38,
  10   "queries_with_matches": 29,
  11   "token_usage": {
  12     "prompt_tokens": 188268,
  13     "completion_tokens": 90389,
  14     "total_tokens": 278657,
  15     "seed_prompt_tokens": 188268,
  16     "seed_completion_tokens": 90389,
  17     "seed_total_tokens": 278657,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/musicbrainz_discogs-556a70baa1f1/run_state.json>>>
<<<FILE work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 1830,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 84,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 508958,
  13     "completion_tokens": 263311,
  14     "total_tokens": 772269,
  15     "seed_prompt_tokens": 508958,
  16     "seed_completion_tokens": 263311,
  17     "seed_total_tokens": 772269,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/run_state.json>>>
<<<FILE work/audit.json (46 lines)>>>
   1 {
   2   "normalization_nonempty": {
   3     "discogs": {
   4       "id": 22627,
   5       "name": 22627,
   6       "artist": 22627,
   7       "release-date": 20393,
   8       "release-country": 22027,
   9       "label": 22627,
  10       "genre": 22466,
  11       "tracks": 22627,
  12       "duration": 12892
  13     },
  14     "lastfm": {
  15       "id": 9865,
  16       "name": 9865,
  17       "artist": 9865,
  18       "release-date": 0,
  19       "release-country": 0,
  20       "label": 0,
  21       "genre": 0,
  22       "tracks": 4602,
  23       "duration": 4552
  24     },
  25     "musicbrainz": {
  26       "id": 4763,
  27       "name": 4763,
  28       "artist": 4763,
  29       "release-date": 4450,
  30       "release-country": 4015,
  31       "label": 0,
  32       "genre": 0,
  33       "tracks": 4763,
  34       "duration": 4276
  35     }
  36   },
  37   "invalid_normalized_cells": [],
  38   "native_ids_unique": true,
  39   "all_records_represented": true,
  40   "each_record_exactly_once": true,
  41   "cluster_ids_exactly_aligned": true,
  42   "provenance_resolves_to_actual_members": true,
  43   "all_nonempty_cells_have_provenance": true,
  44   "unsupported_fused_values": [],
  45   "issue_conflict_panel": {}
  46 }
<<<END FILE work/audit.json>>>
<<<FILE work/blocking_diagnostics.json (89 lines)>>>
   1 {
   2   "discogs:lastfm": {
   3     "candidates": 918563,
   4     "full_cross_product": 223215355,
   5     "reduction_ratio": 0.9958848574731788,
   6     "contributions": {
   7       "embedding": 478967,
   8       "_title": 339231,
   9       "_artist": 96633,
  10       "exact_artist": 225,
  11       "exact_title": 3226,
  12       "exact_tracktext": 281
  13     },
  14     "left_zero": 0,
  15     "right_zero": 0,
  16     "left_degree_quantiles": [
  17       12.0,
  18       37.0,
  19       54.0,
  20       97.0,
  21       324.0
  22     ],
  23     "right_degree_quantiles": [
  24       30.0,
  25       65.0,
  26       161.0,
  27       453.0,
  28       2030.0
  29     ]
  30   },
  31   "discogs:musicbrainz": {
  32     "candidates": 743302,
  33     "full_cross_product": 107772401,
  34     "reduction_ratio": 0.9931030394321455,
  35     "contributions": {
  36       "embedding": 348885,
  37       "_title": 339635,
  38       "_artist": 54275,
  39       "exact_artist": 0,
  40       "exact_title": 0,
  41       "exact_tracktext": 507
  42     },
  43     "left_zero": 0,
  44     "right_zero": 0,
  45     "left_degree_quantiles": [
  46       12.0,
  47       31.0,
  48       39.0,
  49       71.0,
  50       281.0
  51     ],
  52     "right_degree_quantiles": [
  53       31.0,
  54       115.0,
  55       274.0,
  56       799.3200000000015,
  57       2038.0
  58     ]
  59   },
  60   "lastfm:musicbrainz": {
  61     "candidates": 383572,
  62     "full_cross_product": 46986995,
  63     "reduction_ratio": 0.9918366347965006,
  64     "contributions": {
  65       "embedding": 222150,
  66       "_title": 138417,
  67       "_artist": 22967,
  68       "exact_artist": 0,
  69       "exact_title": 0,
  70       "exact_tracktext": 38
  71     },
  72     "left_zero": 0,
  73     "right_zero": 0,
  74     "left_degree_quantiles": [
  75       12.0,
  76       32.0,
  77       54.0,
  78       175.0,
  79       742.0
  80     ],
  81     "right_degree_quantiles": [
  82       30.0,
  83       68.0,
  84       130.0,
  85       267.0,
  86       412.0
  87     ]
  88   }
  89 }
<<<END FILE work/blocking_diagnostics.json>>>
<<<FILE work/cache_manifest.json (17 lines)>>>
   1 {
   2   "work/pipeline.py": "3fc6620bde109482adbf0ef249904db4ccdd241c5afa9354a91f917d501e54b4",
   3   "task/input/schemamatching/target_schema.json": "ac167d52a0623b2c8b78282f5cf97f7e6c5b6f3f17119c3d7c18a5cf7cbb12ec",
   4   "task/input/schemamatching/Music_Genres_Taxonomy.csv": "be785bdc1941ab83bae13ecef63637bca3079ad573d9bc52711f758a9a624a26",
   5   "task/input/data/discogs.csv": "0fab4d11a01d8ef2db38a2b7ae98279f351583bba2459e21e0c62c778f3e3a9e",
   6   "task/input/data/lastfm.csv": "5c12950dc9ecda3c097f98de64302f32f2f9ae0c25f72ac483ee2446a007984c",
   7   "task/input/data/musicbrainz.csv": "746c14c4ef6d0f7a4882272501591ad91c3ac2ff4552dff57656fdb2dc53445a",
   8   "work/emb/discogs.npy": "66daeffc17eff91cb2bebb7c6764df1b20dec4b3c99aad9f77e0f28b7f03ca3a",
   9   "work/emb/lastfm.npy": "6edf304b5743eda05c713e99b5528f684915386e5c95fea335047ce87710d8e4",
  10   "work/emb/musicbrainz.npy": "f8883690e6cf7f1c4ed9d3bed7d100ad8acd032b5c907d6d30dcf415058f2581",
  11   "work/candidates_discogs_lastfm.npz": "6833247ec1bf4eceec8ca23592ec7808ee9b1720462d43efabe55999306225a2",
  12   "work/features_discogs_lastfm.npy": "db12e8937308578aeaa17ad8ebe4014a731bbae1c107a1cd95391ce246d7aebc",
  13   "work/candidates_discogs_musicbrainz.npz": "863c3d3a561de0742eab6e77d5be842d6c53c813cfabeb6130ffa62310881749",
  14   "work/features_discogs_musicbrainz.npy": "51ce9a0235ddc97fd942ca2828e5524f9e4e10d28e089f329835efe21a4e3a70",
  15   "work/candidates_lastfm_musicbrainz.npz": "6dbe56ca0b4a24187064e27f79a8e75a4a11e40a1bf756a8584521486a43c6a5",
  16   "work/features_lastfm_musicbrainz.npy": "5ebb1285a81802e5da5d00154495e1433499a2509199e935bd1e2679f2199ed0"
  17 }
<<<END FILE work/cache_manifest.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795726600.8382852, "out": "musicbrainz.npy", "n": 4763, "tokens": 410538, "cost_usd": 0.008211}
   2 {"ts": 1795726605.7395067, "out": "lastfm.npy", "n": 9865, "tokens": 397044, "cost_usd": 0.007941}
   3 {"ts": 1795726618.5582812, "out": "discogs.npy", "n": 22627, "tokens": 1893971, "cost_usd": 0.037879}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/feature_importance.csv (51 lines)>>>
   1 feature,importance
   2 title_jaccard,12.48715934258488
   3 embedding,10.071348646115656
   4 artist_initial_containment,5.397876898616295
   5 artist_jaccard,4.8217611873795585
   6 title_set,4.641562891426197
   7 track_sequence,4.602327081462707
   8 artist_initial_alignment,3.6935416224752875
   9 country_market_overlap,3.032399952967451
  10 title_stopword_ratio,3.028111821977754
  11 artist_sort,2.8503355976448703
  12 artist_ratio,2.8121444503672177
  13 title_sort,2.800347307410947
  14 artist_core_ratio,2.611293160165433
  15 artist_set,2.5645424966817063
  16 country_exact,2.215784510996434
  17 track_order_fuzzy,2.0405825522611
  18 track_jaccard,1.9774101226756209
  19 title_ratio,1.8366104723392491
  20 title_exact,1.7126509223436193
  21 track_last,1.692863211248648
  22 informative_track_jaccard,1.6227079303501177
  23 date_exact,1.518302599588161
  24 track_fuzzy,1.3487119019696887
  25 year_difference,1.3430317759438755
  26 artist_length_ratio,1.2958365860496042
  27 track_count_difference,1.2547760477377314
  28 title_words_right,1.1954961311787744
  29 track_first,1.135260943365628
  30 tracks_min,1.0614760953262299
  31 tracks_max,1.041026720451178
  32 track_count_ratio,1.0051457441525595
  33 duration_ratio,0.8991696495373631
  34 duration_difference,0.8757302544106601
  35 date_precision_left,0.8099300747876944
  36 track_order_exact,0.7489905385939659
  37 date_precision_right,0.7474407722920643
  38 year_both,0.7303141455917946
  39 title_words_left,0.7085591965346097
  40 right_jan1,0.6421700024831628
  41 title_length_ratio,0.5954383697415874
  42 left_jan1,0.559995125503212
  43 informative_shared_tracks,0.5026999145913791
  44 duration_exact5,0.4543466583161644
  45 source_left,0.2682714479315686
  46 tracks_left,0.24279613542198586
  47 various_artist,0.21499620478576106
  48 tracks_right,0.10487159424211363
  49 source_right,0.09874148827409547
  50 duration_both,0.042638533857188216
  51 artist_exact,0.040473167849454046
<<<END FILE work/feature_importance.csv>>>
<<<FILE work/feature_names.json (52 lines)>>>
   1 [
   2   "title_ratio",
   3   "title_sort",
   4   "title_set",
   5   "title_exact",
   6   "title_jaccard",
   7   "title_length_ratio",
   8   "artist_ratio",
   9   "artist_sort",
  10   "artist_set",
  11   "artist_exact",
  12   "artist_jaccard",
  13   "artist_length_ratio",
  14   "tracks_left",
  15   "tracks_right",
  16   "track_jaccard",
  17   "track_fuzzy",
  18   "track_sequence",
  19   "track_count_ratio",
  20   "track_count_difference",
  21   "track_first",
  22   "track_last",
  23   "duration_both",
  24   "duration_ratio",
  25   "duration_difference",
  26   "duration_exact5",
  27   "year_both",
  28   "year_difference",
  29   "date_exact",
  30   "country_exact",
  31   "left_jan1",
  32   "right_jan1",
  33   "embedding",
  34   "various_artist",
  35   "title_words_left",
  36   "title_words_right",
  37   "tracks_min",
  38   "tracks_max",
  39   "source_left",
  40   "source_right",
  41   "artist_initial_alignment",
  42   "artist_initial_containment",
  43   "artist_core_ratio",
  44   "title_stopword_ratio",
  45   "informative_shared_tracks",
  46   "informative_track_jaccard",
  47   "track_order_exact",
  48   "track_order_fuzzy",
  49   "country_market_overlap",
  50   "date_precision_left",
  51   "date_precision_right"
  52 ]
<<<END FILE work/feature_names.json>>>
<<<FILE work/final_validation_metrics.json (31 lines)>>>
   1 {
   2   "validation_pairs": 85,
   3   "validation_positives": 17,
   4   "candidate_retention_all": 0.9411764705882353,
   5   "candidate_retention_positive": 1.0,
   6   "preclustering_decisions": {
   7     "tp": 16,
   8     "fp": 0,
   9     "fn": 1,
  10     "precision": 1.0,
  11     "recall": 0.9411764705882353,
  12     "f1": 0.9696969696969697
  13   },
  14   "accepted_edges": {
  15     "tp": 15,
  16     "fp": 0,
  17     "fn": 2,
  18     "precision": 1.0,
  19     "recall": 0.8823529411764706,
  20     "f1": 0.9375
  21   },
  22   "same_final_cluster": {
  23     "tp": 15,
  24     "fp": 0,
  25     "fn": 2,
  26     "precision": 1.0,
  27     "recall": 0.8823529411764706,
  28     "f1": 0.9375
  29   },
  30   "interpretation": "Own teacher/manual-label split only, selected during development; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct."
  31 }
<<<END FILE work/final_validation_metrics.json>>>
<<<FILE work/integration_diagnostics.json (44 lines)>>>
   1 {
   2   "records": 37255,
   3   "clusters": 30077,
   4   "accepted_edges": 8707,
   5   "positive_pair_decisions": 10328,
   6   "rejected_edges": 1621,
   7   "cluster_sizes": {
   8     "3": 1583,
   9     "2": 3997,
  10     "1": 24492,
  11     "4": 5
  12   },
  13   "source_combinations": {
  14     "discogs+lastfm+musicbrainz": 1570,
  15     "discogs+musicbrainz": 1360,
  16     "discogs": 18563,
  17     "discogs+lastfm": 1116,
  18     "discogs+lastfm+lastfm": 13,
  19     "discogs+lastfm+lastfm+musicbrainz": 2,
  20     "discogs+lastfm+lastfm+lastfm": 3,
  21     "lastfm": 5619,
  22     "lastfm+musicbrainz": 1521,
  23     "musicbrainz": 310
  24   },
  25   "attribute_disagreements": {
  26     "tracks": 4174,
  27     "name": 2280,
  28     "release-date": 803,
  29     "artist": 1964,
  30     "duration": 3156,
  31     "release-country": 93
  32   },
  33   "fused_nonempty": {
  34     "id": 30077,
  35     "name": 30077,
  36     "artist": 30077,
  37     "release-date": 22003,
  38     "release-country": 23409,
  39     "label": 22627,
  40     "genre": 22466,
  41     "tracks": 25659,
  42     "duration": 16859
  43   }
  44 }
<<<END FILE work/integration_diagnostics.json>>>
<<<FILE work/label_disagreements.csv (1 line)>>>
   1 id1,id2,votes,resolved_label
<<<END FILE work/label_disagreements.csv>>>
<<<FILE work/reproducibility.json (24 lines)>>>
   1 {
   2   "missing_submission_rebuilt": true,
   3   "api_environment_unset": true,
   4   "all_csv_sha256_identical": true,
   5   "csv_files": 10,
   6   "data_sha256": {
   7     "blocking/candidates.csv": "f222565dd9e05018e070dd177711c9f8190c4333485b318eee642aadfd411de2",
   8     "correspondences.csv": "5658453e7b4fa5188d833a6b7d6fdc1b9c25f0592196676b16bfe02233e0475b",
   9     "fused.csv": "ba5e1be55a659cd7ce28fdb36d4117292cce2dfa9d2c9c4d5fd7a60793ad3b32",
  10     "fusion/provenance.csv": "1c808477e89c20427ff2b5e93731a28e79da63b3133eb060f63af18cb9d468bc",
  11     "matching/scored_pairs.csv": "261e44f270831c89a53ca008e720ecc27f90c7ac05c0722a5d65d8935c33aafc",
  12     "membership.csv": "b46e76184d4ee37004bf1ebfa7b8fb8a8cca436001c97b008c17e770ee9d06e0",
  13     "normalization/discogs.csv": "8feabc7942f294d70b776a36ff4c33b674ede7ddca6b7f9100631c28e7c9bfa3",
  14     "normalization/lastfm.csv": "f83cc87e5e2b1b3c7a650dffda4f594c5ddfc734e87ed690441d37374829bca8",
  15     "normalization/musicbrainz.csv": "fc8479cb2346ea111dd7d2eaffe44ed859f31af18a64a692334317a34a8cfc3b",
  16     "sm_mapping.csv": "10574b3603bd7ec4f74ce3605401589af533d1488a25096f39b2105095a080e5"
  17   },
  18   "pipeline_sha256": "3fc6620bde109482adbf0ef249904db4ccdd241c5afa9354a91f917d501e54b4",
  19   "model_hashes": {
  20     "matcher_17.cbm": "85c5f3e248cbfbcd5b847340c5887ccabf59ec69a54adcc761935769396172db",
  21     "matcher_29.cbm": "627087ee8602fac2ccb651d49b9dba12d246ccac6380ef64a71c2fdfb25a4a1b",
  22     "matcher_43.cbm": "d21bf51179be24c63f2c71c464a371c8fb631828965285b2ea85f113dd033398"
  23   }
  24 }
<<<END FILE work/reproducibility.json>>>
<<<FILE work/revisions/teacher_seed_only/final_validation_metrics.json (31 lines)>>>
   1 {
   2   "validation_pairs": 74,
   3   "validation_positives": 13,
   4   "candidate_retention_all": 0.9324324324324325,
   5   "candidate_retention_positive": 1.0,
   6   "preclustering_decisions": {
   7     "tp": 12,
   8     "fp": 0,
   9     "fn": 1,
  10     "precision": 1.0,
  11     "recall": 0.9230769230769231,
  12     "f1": 0.96
  13   },
  14   "accepted_edges": {
  15     "tp": 11,
  16     "fp": 0,
  17     "fn": 2,
  18     "precision": 1.0,
  19     "recall": 0.8461538461538461,
  20     "f1": 0.9166666666666666
  21   },
  22   "same_final_cluster": {
  23     "tp": 11,
  24     "fp": 0,
  25     "fn": 2,
  26     "precision": 1.0,
  27     "recall": 0.8461538461538461,
  28     "f1": 0.9166666666666666
  29   },
  30   "interpretation": "Own teacher-label split only; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct."
  31 }
<<<END FILE work/revisions/teacher_seed_only/final_validation_metrics.json>>>
<<<FILE work/revisions/teacher_seed_only/integration_diagnostics.json (44 lines)>>>
   1 {
   2   "records": 37255,
   3   "clusters": 30145,
   4   "accepted_edges": 8538,
   5   "positive_pair_decisions": 11415,
   6   "rejected_edges": 2877,
   7   "cluster_sizes": {
   8     "3": 1518,
   9     "2": 4059,
  10     "1": 24563,
  11     "4": 5
  12   },
  13   "source_combinations": {
  14     "discogs+lastfm+musicbrainz": 1506,
  15     "discogs+musicbrainz": 1410,
  16     "discogs": 18465,
  17     "discogs+lastfm": 1229,
  18     "discogs+lastfm+lastfm+musicbrainz": 2,
  19     "discogs+lastfm+lastfm+lastfm": 3,
  20     "discogs+lastfm+lastfm": 12,
  21     "lastfm": 5673,
  22     "lastfm+musicbrainz": 1420,
  23     "musicbrainz": 425
  24   },
  25   "attribute_disagreements": {
  26     "tracks": 4120,
  27     "name": 2444,
  28     "release-date": 807,
  29     "artist": 1987,
  30     "duration": 3051,
  31     "release-country": 87
  32   },
  33   "fused_nonempty": {
  34     "id": 30145,
  35     "name": 30145,
  36     "artist": 30145,
  37     "release-date": 22023,
  38     "release-country": 23434,
  39     "label": 22627,
  40     "genre": 22466,
  41     "tracks": 25765,
  42     "duration": 16994
  43   }
  44 }
<<<END FILE work/revisions/teacher_seed_only/integration_diagnostics.json>>>
<<<FILE work/revisions/teacher_seed_only/validation_metrics.json (45 lines)>>>
   1 {
   2   "all_labels": 308,
   3   "positives": 50,
   4   "train": 234,
   5   "validation": 74,
   6   "validation_positives": 13,
   7   "selected": {
   8     "threshold": 0.5,
   9     "precision": 1.0,
  10     "recall": 0.9230769230769231,
  11     "f1": 0.96
  12   },
  13   "average_precision": 0.9819004524886878,
  14   "roc_auc": 0.9955863808322825,
  15   "interpretation": "Own teacher judgments on active-learning candidates, not independent truth; blocking recall is optimistic.",
  16   "issue_gate_conflicts_with_teacher_positives": 1,
  17   "raw_classifier_at_selected_threshold": {
  18     "precision": 1.0,
  19     "recall": 1.0,
  20     "f1": 1.0
  21   },
  22   "source_pairs": {
  23     "discogs:lastfm": {
  24       "n": 26,
  25       "positives": 3,
  26       "precision": 1.0,
  27       "recall": 1.0,
  28       "f1": 1.0
  29     },
  30     "discogs:musicbrainz": {
  31       "n": 25,
  32       "positives": 8,
  33       "precision": 1.0,
  34       "recall": 0.875,
  35       "f1": 0.9333333333333333
  36     },
  37     "lastfm:musicbrainz": {
  38       "n": 23,
  39       "positives": 2,
  40       "precision": 1.0,
  41       "recall": 1.0,
  42       "f1": 1.0
  43     }
  44   }
  45 }
<<<END FILE work/revisions/teacher_seed_only/validation_metrics.json>>>
<<<FILE work/taxonomy_coverage.csv (7 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 discogs,genre,22627,22466,161,0.9928846068855792
   3 discogs,release-country,22027,22027,0,1.0
   4 lastfm,genre,0,0,0,
   5 lastfm,release-country,0,0,0,
   6 musicbrainz,genre,0,0,0,
   7 musicbrainz,release-country,4015,4015,0,1.0
<<<END FILE work/taxonomy_coverage.csv>>>
<<<FILE work/taxonomy_plan.json (34 lines)>>>
   1 {
   2   "path": "task/input/schemamatching/Music_Genres_Taxonomy.csv",
   3   "canonical_column": "Genre Name",
   4   "exhaustive": true,
   5   "aliases": {
   6     "Electronic": "Electronic / Dance",
   7     "Hip Hop": "Hip Hop / Rap",
   8     "Funk / Soul": "R&B / Soul",
   9     "Reggae": "Reggae / Dub",
  10     "Stage & Screen": "Soundtrack / Score",
  11     "Folk, World, & Country": "Folk",
  12     "Latin": "World Music"
  13   },
  14   "multi_genre_policy": "first recognized source-ordered primary genre",
  15   "unmapped_policy": "leave empty, do not invent a class",
  16   "tracks_serialization": "JSON list",
  17   "country_aliases": {
  18     "UK": "United Kingdom of Great Britain and Northern Ireland",
  19     "United Kingdom": "United Kingdom of Great Britain and Northern Ireland",
  20     "US": "United States of America",
  21     "USA": "United States of America",
  22     "Russia": "Russian Federation",
  23     "South Korea": "Korea, Republic of",
  24     "North Korea": "Korea, Democratic People's Republic of",
  25     "Bosnia & Herzegovina": "Bosnia and Herzegovina",
  26     "Trinidad & Tobago": "Trinidad and Tobago",
  27     "Taiwan": "Taiwan, Province of China",
  28     "Venezuela": "Venezuela, Bolivarian Republic of",
  29     "Bolivia": "Bolivia, Plurinational State of",
  30     "Reunion": "Réunion",
  31     "Macedonia": "Macedonia, the former Yugoslav Republic of"
  32   },
  33   "partial_dates": "year and year-month completed with January/day 1; a precision convention, not an observed exact date"
  34 }
<<<END FILE work/taxonomy_plan.json>>>
<<<FILE work/validation_metrics.json (45 lines)>>>
   1 {
   2   "all_labels": 362,
   3   "positives": 80,
   4   "train": 277,
   5   "validation": 85,
   6   "validation_positives": 17,
   7   "selected": {
   8     "threshold": 0.77,
   9     "precision": 1.0,
  10     "recall": 0.9411764705882353,
  11     "f1": 0.9696969696969697
  12   },
  13   "average_precision": 0.9529411764705884,
  14   "roc_auc": 0.9472318339100345,
  15   "interpretation": "Own teacher and explicit manual judgments on development-selected candidates, not independent truth; blocking recall is optimistic.",
  16   "issue_gate_conflicts_with_teacher_positives": 1,
  17   "raw_classifier_at_selected_threshold": {
  18     "precision": 1.0,
  19     "recall": 1.0,
  20     "f1": 1.0
  21   },
  22   "source_pairs": {
  23     "discogs:lastfm": {
  24       "n": 29,
  25       "positives": 3,
  26       "precision": 1.0,
  27       "recall": 1.0,
  28       "f1": 1.0
  29     },
  30     "discogs:musicbrainz": {
  31       "n": 28,
  32       "positives": 9,
  33       "precision": 1.0,
  34       "recall": 0.8888888888888888,
  35       "f1": 0.9411764705882353
  36     },
  37     "lastfm:musicbrainz": {
  38       "n": 28,
  39       "positives": 5,
  40       "precision": 1.0,
  41       "recall": 1.0,
  42       "f1": 1.0
  43     }
  44   }
  45 }
<<<END FILE work/validation_metrics.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 57,672,227 bytes; CSV, 2,045,437 data rows; header: id1,id2
submission/correspondences.csv: 336,261 bytes; CSV, 8,707 data rows; header: id1,id2,score
submission/fused.csv: 9,682,994 bytes; CSV, 30,077 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 10,945,544 bytes; CSV, 223,254 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 84,262,923 bytes; CSV, 2,045,437 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,791,040 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 8,165,319 bytes; the same bytes as work/label_inputs/discogs.csv (shown once)
submission/normalization/lastfm.csv: 1,686,261 bytes; the same bytes as work/label_inputs/lastfm.csv (shown once)
submission/normalization/musicbrainz.csv: 1,608,127 bytes; the same bytes as work/label_inputs/musicbrainz.csv (shown once)
work/adl/runs/lastfm_discogs-8622262b6432/faiss_candidates.csv: 8,211,625 bytes; CSV, 136,360 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lastfm_discogs-8622262b6432/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-8622262b6432/prefiltered_left.csv: 726,931 bytes; CSV, 3,409 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/adl/runs/lastfm_discogs-8622262b6432/prefiltered_left.npy: 3,490,944 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-8622262b6432/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-8622262b6432/seed_labels_internal.csv: 7,050 bytes; CSV, 152 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/musicbrainz_discogs-556a70baa1f1/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lastfm_discogs-8622262b6432/entity_definition.txt (shown once)
work/adl/runs/musicbrainz_discogs-556a70baa1f1/faiss_candidates.csv: 8,482,822 bytes; CSV, 140,040 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/musicbrainz_discogs-556a70baa1f1/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-556a70baa1f1/prefiltered_left.csv: 1,088,931 bytes; CSV, 3,501 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/musicbrainz_discogs-556a70baa1f1/prefiltered_left.npy: 3,585,152 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-556a70baa1f1/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-556a70baa1f1/right_schema_map.json: 208 bytes; the same bytes as work/adl/runs/lastfm_discogs-8622262b6432/right_schema_map.json (shown once)
work/adl/runs/musicbrainz_discogs-556a70baa1f1/seed_labels.csv: 7,255 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/musicbrainz_discogs-556a70baa1f1/seed_labels_internal.csv: 4,542 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lastfm_discogs-8622262b6432/entity_definition.txt (shown once)
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/faiss_candidates.csv: 5,745,195 bytes; CSV, 97,800 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/left_schema_map.json: 171 bytes; the same bytes as work/adl/runs/musicbrainz_discogs-556a70baa1f1/left_schema_map.json (shown once)
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/prefiltered_left.csv: 1,017,527 bytes; CSV, 3,260 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/prefiltered_left.npy: 3,338,368 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/right_schema_map.json: 120 bytes; the same bytes as work/adl/runs/lastfm_discogs-8622262b6432/left_schema_map.json (shown once)
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/seed_labels.csv: 7,191 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/musicbrainz_lastfm-87c8ee4e6ea5/seed_labels_internal.csv: 4,566 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/candidates_discogs_lastfm.npz: 2,267,220 bytes; binary (.npz), not opened
work/candidates_discogs_musicbrainz.npz: 1,719,614 bytes; binary (.npz), not opened
work/candidates_lastfm_musicbrainz.npz: 854,205 bytes; binary (.npz), not opened
work/cluster_rejected.csv: 103,429 bytes; CSV, 1,621 data rows; header: id1,id2,score,reason
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/discogs_lastfm_supported.npy: 1,024,128 bytes; binary (.npy), not opened
work/emb/discogs_musicbrainz_supported.npy: 1,024,128 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/lastfm_musicbrainz_supported.npy: 1,024,128 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/features_discogs_lastfm.npy: 183,712,728 bytes; binary (.npy), not opened
work/features_discogs_musicbrainz.npy: 148,660,528 bytes; binary (.npy), not opened
work/features_lastfm_musicbrainz.npy: 76,714,528 bytes; binary (.npy), not opened
work/label_inputs/discogs.csv: 8,165,319 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_inputs/discogs_lastfm_supported.csv: 205,680 bytes; CSV, 1,000 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_inputs/discogs_musicbrainz_supported.csv: 327,356 bytes; CSV, 1,000 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_inputs/lastfm.csv: 1,686,261 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_inputs/lastfm_musicbrainz_supported.csv: 339,516 bytes; CSV, 1,000 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_inputs/musicbrainz.csv: 1,608,127 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/labels_train.csv: 9,327 bytes; CSV, 277 data rows; header: id1,id2,label
work/labels_val.csv: 2,860 bytes; CSV, 85 data rows; header: id1,id2,label
work/manual_judgments.csv: 4,887 bytes; CSV, 54 data rows; header: id1,id2,label,rationale
work/mapping_inventory.csv: 3,895 bytes; CSV, 21 data rows; header: source,source_column,target_column,transformation,reason
work/matcher_17.cbm: 107,192 bytes; not UTF-8 text, not shown
work/matcher_29.cbm: 168,736 bytes; not UTF-8 text, not shown
work/matcher_43.cbm: 325,656 bytes; not UTF-8 text, not shown
work/matcher_review.txt: 21,221 bytes; text, 191 lines
work/model_config.json: 2,801 bytes; JSON object of 11 keys, the first key "models", values list / number / object / string
work/partial_labels/556a70baa1f1.csv: 3,388 bytes; CSV, 100 data rows; header: id1,id2,label
work/partial_labels/8622262b6432.csv: 3,492 bytes; CSV, 102 data rows; header: id1,id2,label
work/partial_labels/87c8ee4e6ea5.csv: 3,525 bytes; CSV, 106 data rows; header: id1,id2,label
work/partial_labels/index.json: 2,786 bytes; JSON object of 3 keys, the first key "556a70baa1f1", values object
work/revisions/teacher_seed_only/matcher_17.cbm: 1,132,400 bytes; not UTF-8 text, not shown
work/revisions/teacher_seed_only/matcher_29.cbm: 2,062,864 bytes; not UTF-8 text, not shown
work/revisions/teacher_seed_only/matcher_43.cbm: 3,714,360 bytes; not UTF-8 text, not shown
work/revisions/teacher_seed_only/model_config.json: 2,462 bytes; JSON object of 11 keys, the first key "models", values list / number / object / string
work/revisions/teacher_seed_only/validation_scores.csv: 3,190 bytes; CSV, 74 data rows; header: id1,id2,label,score,decision
work/source_profile.json: 6,626 bytes; JSON object of 3 keys, the first key "discogs", values object
work/threshold_sweep.csv: 5,380 bytes; CSV, 91 data rows; header: threshold,precision,recall,f1
work/validation_scores.csv: 3,657 bytes; CSV, 85 data rows; header: id1,id2,label,score,decision