"""Stage 1: schema mapping + per-source normalization."""
import os
import pandas as pd
from common import COLMAP, SOURCES, SUB, CACHE, ATTRS, normalize, write_csv

rows = []
for src, cm in COLMAP.items():
    for col, tgt in cm.items():
        rows.append((src, col, "music_release", tgt, 1.0))
write_csv(pd.DataFrame(rows, columns=["source_dataset", "source_column",
                                      "target_dataset", "target_column", "score"]),
          os.path.join(SUB, "sm_mapping.csv"))
os.makedirs(CACHE, exist_ok=True)
for src in SOURCES:
    n = normalize(src)[["record_id"] + ATTRS]
    write_csv(n, os.path.join(SUB, "normalization", src + ".csv"))
    n.to_pickle(os.path.join(CACHE, f"norm_{src}.pkl"))
    print(src, len(n), (n != "").mean().round(3).to_dict())
