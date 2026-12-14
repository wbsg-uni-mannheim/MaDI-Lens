"""Stage 4: rule-based additive log-odds matcher over the pair features; scores every candidate pair."""
import os
import numpy as np, pandas as pd
from common import *

THRESH = 2.5

def score_pairs(F):
    g = lambda c: F[c].values
    tr = 0.5 * (g('t_ratio') + np.nan_to_num(g('t_jac')))
    T = np.clip((tr - 0.8) * 20, -8, 3.5)
    pk = g('t_prefix2')
    T = np.where((pk == 1) & (g('t_minlen') >= 20), np.maximum(T, 1.0), T)
    T = np.where(pk == 3, 1.0, T)
    T = np.where(pk == 2, np.where(g('t_minlen') >= 8, 2.5, 1.5), T)
    T = np.where(g('t_exact') == 1, np.where(g('t_minlen') >= 8, 4.0, 2.5), T)
    T = np.where(g('t_minlen') == 0, -1.0, T)
    A = np.where(np.isnan(g('a_tokcont')), 0.0, (np.nan_to_num(g('a_tokcont')) - 0.5) * 6)
    A = A + np.where(g('a_first') == 1, 0.5, 0.0)
    def tri(c, p, n):
        v = g(c)
        return np.where(v == 1, p, np.where(v == 0, -n, 0.0))
    B = tri('vnum_eq', 1.0, 2.0) + tri('first_page_eq', 1.5, 1.5) + tri('last_page_eq', 0.5, 0.5) + tri('inum_eq', 0.5, 1.0)
    yd = g('yr_absdiff')
    Y = np.select([yd == 0, yd == 1, yd == 2], [0.0, -0.5, -1.5], -4.0)
    # crossref and dblp both distinguish article / inproceedings
    Ty = np.where((g('sp') == 0) & (g('type_eq') == 0), -0.5, 0.0)
    # journal version vs proceedings version of the same paper are different entities
    Ty = Ty - 4.5 * g('kind_conflict')
    return T + A + B + Y + Ty

def main():
    F = pd.read_parquet(os.path.join(CACHE, 'features.parquet'))
    s = score_pairs(F)
    prob = 1 / (1 + np.exp(-(s - THRESH)))
    out = pd.DataFrame({'id1': F.id1, 'id2': F.id2, 'score': np.round(prob, 5),
                        'decision': (s >= THRESH).astype(int)})
    write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
    print('decisions', out.decision.sum())

if __name__ == '__main__':
    main()
