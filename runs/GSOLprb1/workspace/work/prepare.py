import json,csv,pathlib,collections
ROOT=pathlib.Path(__file__).resolve().parents[1]
attrs=list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
for p in sorted((ROOT/'task/input/data').glob('dataset_?.json')):
    data=json.load(open(p)); keys=list(data[0]); out=ROOT/'work'/f'{p.stem}_raw.csv'
    with open(out,'w') as f:
        w=csv.DictWriter(f,fieldnames=attrs);w.writeheader()
        w.writerows({t:r[s] for t,s in zip(attrs,keys)} for r in data)
    print(p.stem,len(data))
    for t,k in zip(attrs,keys):
        counts=collections.Counter(str(r[k]) for r in data if r[k] is not None)
        print(t,'nonnull',sum(counts.values()),'unique',len(counts),'common',counts.most_common(12))
    print()
(ROOT/'work/field_maps.json').write_text(json.dumps({p.stem:dict(zip(list(json.load(open(p))[0]),attrs)) for p in sorted((ROOT/'task/input/data').glob('dataset_?.json'))},indent=2))
