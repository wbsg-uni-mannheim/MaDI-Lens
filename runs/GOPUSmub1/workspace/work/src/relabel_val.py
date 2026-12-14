"""Writes work/labels/all_val_relabeled.csv: teacher val labels, Last.fm pairs OR'ed with the content rule."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from match import lab, content_rule, LAB
from features import load_records, featurize
va = lab("val"); X = featurize(zip(va.id1, va.id2), load_records())
fix = (va.pair != "mb_dc").values & content_rule(X)
va.loc[fix, "y"] = 1
va["label"] = va.y.map({1: "TRUE", 0: "FALSE"})
va[["id1", "id2", "label"]].to_csv(f"{LAB}/all_val_relabeled.csv", index=False)
print("relabeled positives", int(va.y.sum()), "of", len(va))
