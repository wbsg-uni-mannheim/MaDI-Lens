import os, sys, time
import pandas as pd
from multiprocessing import Pool
from common import *
from blocking import load_norm
import features
norm = load_norm()
def job(chunk):
    return features.compute(chunk, norm)
if __name__ == '__main__':
    cand = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
    chunks = [cand.iloc[i:i+20000] for i in range(0, len(cand), 20000)]
    with Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 16) as p:
        F = pd.concat(p.map(job, chunks), ignore_index=True)
    os.makedirs(CACHE, exist_ok=True)
    F.to_pickle(os.path.join(CACHE, 'features.pkl'))
    print(F.shape)
