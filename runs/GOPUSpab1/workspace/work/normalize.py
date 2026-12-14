"""Schema mapping + normalization: source jsonl -> work/norm/<src>.csv and submission/normalization/<src>.csv"""
import pandas as pd, re, json, os, unicodedata, html
IN='task/input/data'
TARGET=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
MAP={
 'crossref':{'id':'id','work_type':'type','title_text':'title','contributor_names':'authors','issued_year':'publication_year',
   'container_title':'journal','volume_id':'volume','issue_id':'issue','page_first':'first_page','page_last':'last_page',
   'reference_total':'referenced_works_count','cited_total':'cited_by_count'},
 'dblp':{'id':'id','entry_type':'type','publication_title':'title','author_list':'authors','pub_year':'publication_year',
   'venue_name':'journal','volume_no':'volume','issue_no':'issue','page_start':'first_page','page_finish':'last_page'},
 'open_alex':{'id':'id','work_kind':'type','display_title':'title','authors_list':'authors','year_published':'publication_year',
   'source_name':'journal','volume_tag':'volume','issue_tag':'issue','start_page':'first_page','end_page':'last_page',
   'refs_count':'referenced_works_count','citations_count':'cited_by_count'},
}
ENUM={"article","inproceedings","incollection","posted-content","review","editorial","letter","preprint","erratum","book-chapter","paratext"}
def nul(v):
    if v is None: return True
    if isinstance(v,float) and v!=v: return True
    return isinstance(v,str) and v.strip() in ('','None','nan','null')
def s(v):
    return '' if nul(v) else re.sub(r'\s+',' ',str(v)).strip()
def intstr(v):
    if nul(v): return ''
    try: return str(int(float(v)))
    except: return ''
def code(v):
    # volume / issue / pages: strip, unify dashes; drop values violating the schema pattern
    v=s(v)
    if v.endswith('.0') and v[:-2].isdigit(): v=v[:-2]
    v=v.replace('–','-').replace('—','-')
    return v
def title(v,src):
    t=s(v)
    if '&' in t: t=html.unescape(t)
    if src=='dblp' and t.endswith('.') : t=t[:-1]
    return t
def authors(v,src):
    if nul(v) if not isinstance(v,list) else False: return ''
    if not isinstance(v,list): return ''
    out=[]
    for a in v:
        a=s(a)
        if src=='dblp': a=re.sub(r' \d{4}$','',a)
        if a: out.append(a)
    return json.dumps(out,ensure_ascii=False) if out else ''
def run():
    os.makedirs('submission/normalization',exist_ok=True)
    rows=[]
    for src,m in MAP.items():
        df=pd.read_json(f'{IN}/{src}.jsonl',lines=True,dtype=False)
        out=pd.DataFrame({'record_id':df['id'].astype(str)})
        inv={v:k for k,v in m.items()}
        for t in TARGET:
            if t not in inv: out[t]=''; continue
            col=df[inv[t]]
            if t=='type': out[t]=[x if x in ENUM else '' for x in col.map(s)]
            elif t=='title': out[t]=col.map(lambda v:title(v,src))
            elif t=='authors': out[t]=col.map(lambda v:authors(v,src))
            elif t in('publication_year','referenced_works_count','cited_by_count'): out[t]=col.map(intstr)
            elif t=='journal': out[t]=col.map(lambda v:html.unescape(s(v)))
            else: out[t]=col.map(code)
        out.to_csv(f'work/norm/{src}.csv',index=False)
        out.to_csv(f'submission/normalization/{src}.csv.tmp',index=False)
        os.replace(f'submission/normalization/{src}.csv.tmp',f'submission/normalization/{src}.csv')
        for sc,t in m.items():
            if sc!='id': rows.append((src,sc,'target',t,1.0))
        print(src,len(out),(out!='').mean().round(3).to_dict())
    pd.DataFrame(rows,columns=['source_dataset','source_column','target_dataset','target_column','score']).to_csv('submission/sm_mapping.csv.tmp',index=False)
    os.replace('submission/sm_mapping.csv.tmp','submission/sm_mapping.csv')
if __name__=='__main__': run()
