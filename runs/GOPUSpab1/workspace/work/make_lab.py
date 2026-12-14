import pandas as pd, json
for src in ['crossref','dblp','open_alex']:
    n=pd.read_csv(f'work/norm/{src}.csv',dtype=str).fillna('')
    out=pd.DataFrame({'id':n.record_id,'title':n.title,
      'authors':n.authors.map(lambda a:'; '.join(json.loads(a)) if a else ''),
      'year':n.publication_year,'venue':n.journal,'volume':n.volume,'issue':n.issue,
      'pages':[f'{a}-{b}' if a else '' for a,b in zip(n.first_page,n.last_page)],'type':n.type})
    out.to_csv(f'work/lab/{src}.csv',index=False)
