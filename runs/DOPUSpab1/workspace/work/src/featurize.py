import os, sys, time
import pandas as pd
from common import *
from features import build_records, pair_features
t = time.time()
R = build_records()
P = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
F = pair_features(R, P)
F.insert(0, 'id1', P.id1.values); F.insert(1, 'id2', P.id2.values)
F.to_parquet(os.path.join(CACHE, 'features.parquet'))
print(F.shape, time.time() - t)
