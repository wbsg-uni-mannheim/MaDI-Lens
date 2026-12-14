"""Compute pair features for all blocking candidates (parallel), cache to work/cache/features.pkl"""
import numpy as np, pandas as pd
from multiprocessing import Pool
from features import load, compute, extra, SUB, CACHE

D = None


def work(chunk):
    return compute(chunk, D)


if __name__ == '__main__':
    D = load()
    c = pd.read_csv(f'{SUB}/blocking/candidates.csv')
    chunks = np.array_split(c, 32)
    with Pool(16) as p:
        f = pd.concat(p.map(work, chunks), ignore_index=True)
    f = extra(f, c, D)
    f.insert(0, 'id1', c.id1.values); f.insert(1, 'id2', c.id2.values)
    f.to_pickle(f'{CACHE}/features.pkl')
    print(f.describe().T)
