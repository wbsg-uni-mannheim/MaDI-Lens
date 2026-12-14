import csv,collections,sys
m=collections.defaultdict(collections.Counter)
for r in csv.DictReader(open('submission/membership.csv')): m[r['cluster_id']][r['source'][-1]]+=1
c=collections.Counter(tuple(v.get(s,0) for s in '1234') for v in m.values())
for k,n in c.most_common(25): print(k,n)
