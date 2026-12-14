"""Fusion: per-attribute vote over normalized comparison keys, deterministic source-priority tie-break; provenance."""
import pandas as pd, json, re, unicodedata, html, os
from collections import defaultdict
SRC=['crossref','dblp','open_alex']
TARGET=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
PRI={'type':['dblp','crossref','open_alex'],'title':['open_alex','crossref','dblp'],'authors':['crossref','dblp','open_alex'],
 'publication_year':['crossref','dblp','open_alex'],'journal':['crossref','open_alex','dblp'],
 'volume':['crossref','open_alex','dblp'],'issue':['crossref','open_alex','dblp'],'first_page':['crossref','open_alex','dblp'],
 'last_page':['crossref','open_alex','dblp'],'referenced_works_count':['open_alex','crossref'],'cited_by_count':['open_alex','crossref']}
# attributes where a lower-priority source is only a fallback (does not vote against preferred sources)
FALLBACK={'journal':{'dblp'},'referenced_works_count':{'crossref'},'cited_by_count':{'crossref'}}
def fold(t):
    t=unicodedata.normalize('NFKD',html.unescape(str(t))).encode('ascii','ignore').decode().lower()
    return ' '.join(re.sub(r'[^a-z0-9]',' ',t).split())
def akey(a):
    return '|'.join(sorted(' '.join(sorted(fold(x).split())) for x in json.loads(a)))
KEY={'title':fold,'journal':fold,'authors':akey}
def main():
    M=pd.read_pickle('work/cache/membership.pkl')
    N=pd.concat([pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('') for s in SRC]).set_index('record_id')
    REC={rid:dict(zip(N.columns,vals)) for rid,vals in zip(N.index,N.values.tolist())}
    G=defaultdict(list)
    for rid,src,cid in zip(M.record_id,M.source,M.cluster_id): G[cid].append((src,rid))
    rows=[];prov=[]
    for cid in sorted(G):
        g=G[cid]; r={'_id':cid}
        for att in TARGET:
            pri=PRI[att]; cand=[(src,rid,REC[rid][att]) for src,rid in g if REC[rid][att]!='' and src in pri]
            fb=FALLBACK.get(att,set())
            main_c=[c for c in cand if c[0] not in fb]
            if main_c: cand=main_c
            if not cand: r[att]=''; continue
            kf=KEY.get(att,lambda v:v.strip())
            votes=defaultdict(list)
            keys=[kf(c[2]) for c in cand]
            if att=='title':
                # a title that is a strict prefix of another member's title (dropped subtitle / truncation) supports the longer one
                keys=[max([k2 for k2 in keys if k2.startswith(k)],key=len) if len(k)>=3 else k for k in keys]
            for k,c in zip(keys,cand): votes[k].append(c)
            best=max(votes.values(),key=lambda cs:(len(cs),-min(pri.index(c[0]) for c in cs)))
            full=[c for c in best if kf(c[2])==kf(best[0][2])] if att!='title' else [c for c in best if fold(c[2])==max((fold(x[2]) for x in best),key=len)]
            rep=min(full or best,key=lambda c:pri.index(c[0]))
            v=rep[2]
            if att=='authors': v='|'.join(json.loads(v))
            r[att]=v; prov.append((cid,att,'|'.join(c[1] for c in best)))
        rows.append(r)
    F=pd.DataFrame(rows,columns=['_id']+TARGET)
    F.to_csv('submission/fused.csv.tmp',index=False); os.replace('submission/fused.csv.tmp','submission/fused.csv')
    P=pd.DataFrame(prov,columns=['_id','attribute','record_ids'])
    P.to_csv('submission/fusion/provenance.csv.tmp',index=False); os.replace('submission/fusion/provenance.csv.tmp','submission/fusion/provenance.csv')
    print(len(F),(F!='').mean().round(3).to_dict())
if __name__=='__main__': main()
