import numpy as np
import pandas as pd


def score(F):
    lfm = F.id1.str.startswith("lastFM") | F.id2.str.startswith("lastFM")
    t = np.maximum(F.t_ratio, F.t_core)
    a = np.where(F.a_ratio > 0.9, np.maximum(F.a_sim, F.a_ratio), F.a_sim)
    has = F.tr_sim.notna() & (F.tr_n1 > 0) & (F.tr_n2 > 0)
    # last.fm tracklists are often partial: use containment there
    tr = np.where(lfm, F.tr_cont, F.tr_sim)
    tr = np.nan_to_num(tr)
    s = np.where(has, 0.4 * t + 0.35 * a + 0.25 * tr, 0.5 * t + 0.5 * a)
    # artist disagreement is decisive
    s = s - np.where(a < 0.6, 0.6 * (0.6 - a), 0)
    t2 = np.maximum(t, 0.85 * F.t_tset)
    s = s - np.where(t2 < 0.8, 0.8 * (0.8 - t2), 0)
    # disjoint tracklists
    s = s - np.where(has & (tr < 0.2) & (np.minimum(F.tr_n1, F.tr_n2) >= 2), 0.15, 0)
    s = s - np.where(has & ~lfm & (F.tr_cnt < 0.5), 0.1, 0)
    s = s + np.where(F.date_eq == 1, 0.05, 0) - np.where(F.year_diff > 2, 0.1, 0)
    s = s + np.where(F.cty_eq == 1, 0.03, 0)
    s = s + np.where(F.dur_rel < 0.01, 0.05, 0) - np.where(~lfm & (F.dur_rel > 0.3), 0.05, 0)
    return pd.Series(np.clip(s, 0, 1), index=F.index)
