import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
records=p.prepare(p.load_records())
index=p.collections.defaultdict(dict)
for s,rows in records.items():
    for r in rows:
        for artist in r['artist'].split('|'):
            core=p.clean(p.re.sub(r'\s*\(\d+\)', '',artist))
            tokens=p.key(core).split()
            if len(tokens)<2 or any(len(w)==1 for w in tokens):continue
            signature=tuple(w[0] for w in tokens)
            index[signature][p.key(core)]=core
suggestions={}
ambiguous=0
for rows in records.values():
    for r in rows:
        artist=r['artist']
        if not p.re.search(r'\b[A-Za-z]\.',artist) or '|' in artist:continue
        tokens=p.key(artist).split()
        if len(tokens)<2:continue
        candidates=[v for k,v in index[tuple(w[0] for w in tokens)].items() if all(a==b or (len(a)==1 and a==b[0]) for a,b in zip(tokens,k.split()))]
        if len(candidates)==1 and artist!=candidates[0]:suggestions[artist]=candidates[0]
        elif len(candidates)>1:ambiguous+=1
print('unique aliases',len(suggestions),'records',sum(r['artist'] in suggestions for rows in records.values() for r in rows),'ambiguous',ambiguous)
print(*list(suggestions.items())[:150],sep='\n')
