import numpy as np, pandas as pd


def score(f):
    is_l = f.pair.str.contains('lastfm').values
    # lastfm tracklists are often partial: judge them by the share of lastfm tracks found in the other record
    trk = np.where(is_l, f.trk_l, 0.7 * f.trk_min + 0.3 * f.trk_max)
    trk = pd.Series(trk, index=f.index)
    has_t = trk.notna()
    n_min = np.minimum(f.n1, f.n2)
    s = np.where(has_t, 0.40 * f.tsim + 0.35 * f.asim + 0.25 * trk.fillna(0), 0.55 * f.tsim + 0.45 * f.asim)
    s = s - np.where(f.asim < 0.6, 0.25, 0) - np.where((f.tsim < 0.6) & ~(trk >= 0.7), 0.2, 0)
    s = s + np.where((trk >= 0.8) & (n_min >= 2), 0.05, 0) + np.where(has_t & (f.n1 == f.n2), 0.02, 0)
    dur_ok = f.dur_rel.notna() & ~(is_l & (f.n1 != f.n2))   # partial lastfm lists make durations incomparable
    s = s + np.where(dur_ok, np.where(f.dur_rel < 0.03, 0.05, np.where(f.dur_rel > 0.25, -0.05, 0)), 0)
    s = s - np.where(dur_ok & (f.dur_rel > 0.5), 0.06, 0)
    s = s + np.where(f.date_eq == 1, 0.05, 0) - np.where(f.year_diff > 1, 0.08, 0)
    s = s + np.where(f.ctry_eq == 1, 0.03, np.where(f.ctry_eq == 0, -0.05, 0))
    s = s - 0.1 * f.nummis
    s = s - np.where(f.lfm_extra.fillna(0) > 0, 0.06 + 0.06 * f.lfm_extra.fillna(0).clip(upper=3), 0)
    s = s - np.where((n_min >= 3) & (trk < 0.3), 0.12, 0)
    return np.clip(s, 0, 1)
