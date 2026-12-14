import sys, pandas as pd
val = pd.read_csv("work/labels/all_val_relabeled.csv", dtype=str); val["y"] = val.label.str.upper() == "TRUE"
c = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "submission/correspondences.csv", dtype=str)
S = set(zip(c.id1, c.id2)) | set(zip(c.id2, c.id1))
val["p"] = [(a, b) in S for a, b in zip(val.id1, val.id2)]
val["pt"] = val.id1.str[:2] + "-" + val.id2.str[:2]
for k, g in list(val.groupby("pt")) + [("all", val)]:
    tp = (g.p & g.y).sum(); P = tp / max(1, g.p.sum()); R = tp / g.y.sum()
    print(f"{k:8s} P={P:.3f} R={R:.3f} F1={2*P*R/max(1e-9,P+R):.3f}")
