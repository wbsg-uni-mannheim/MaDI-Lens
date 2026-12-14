import pandas as pd
v=pd.read_csv('labels_val.csv',dtype=str); v['y']=v.label.str.upper().isin(['1','TRUE'])
mem=pd.read_csv('../submission/membership.csv',dtype=str); w=dict(zip(mem.record_id,mem.cluster_id))
v['same']=[w[a]==w[b] for a,b in zip(v.id1,v.id2)]
tp=(v.y&v.same).sum(); fp=(~v.y&v.same).sum(); fn=(v.y&~v.same).sum()
p=tp/(tp+fp); r=tp/(tp+fn); print(f'closure-on-val P={p:.3f} R={r:.3f} F1={2*p*r/(p+r):.3f}')
