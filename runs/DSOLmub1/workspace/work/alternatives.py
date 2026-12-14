exec(open(__file__.replace('alternatives.py','audit.py')).read().split("print('MATCHED BY SOURCE'")[0])
byrecord=collections.defaultdict(list)
for n,(i,j) in enumerate(pairs):
 if float(sc[n]['score'])>=.75:
  byrecord[i].append(n);byrecord[j].append(n)
random.seed(40)
choices=[i for i,r in enumerate(records) if r['source']=='musicbrainz' and sum(records[int(pairs[n][0])]['source']=='discogs' for n in byrecord[i])>=2]
for i in random.sample(choices,35):
 a=records[i];print('\nMB',a['r']['id'],a['r']['name'],a['r']['artist'],a['date'],a['country'],a['duration'],len(a['trackkeys']))
 for n in sorted(byrecord[i],key=lambda n:-float(sc[n]['score']))[:12]:
  x,y=map(int,pairs[n]);j=y if i==x else x;b=records[j]
  print(sc[n]['score'],'YES' if (x,y) in accepted else '   ',b['r']['id'],b['r']['name'],b['r']['artist'],b['date'],b['country'],b['duration'],len(b['trackkeys']),'track',round(float(ff[n][7]),3))
