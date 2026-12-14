import pandas as pd, sys
V = pd.read_csv(sys.argv[1]); C = pd.read_csv('submission/correspondences.csv')
S = set(zip(C.id1, C.id2))
V['pred'] = [(a, b) in S for a, b in zip(V.id1, V.id2)]
V['pair'] = V.id1.str[:3] + '-' + V.id2.str[:3]
for p, g in V.groupby('pair'):
    tp = (g.pred & (g.label == 1)).sum(); P = tp / max(g.pred.sum(), 1); R = tp / max((g.label == 1).sum(), 1)
    print(f'{p} P {P:.3f} R {R:.3f} F {2*P*R/max(P+R,1e-9):.3f}')
