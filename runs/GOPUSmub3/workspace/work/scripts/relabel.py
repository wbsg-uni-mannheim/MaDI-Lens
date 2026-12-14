"""Own label corrections on top of the teacher: a pair is forced to 1 when the evidence is
overwhelming (same title tokens, compatible artist incl. initials, near-identical tracklist or
duration, and for dated pairs no date/country conflict). Used for training only."""
import pandas as pd, numpy as np
def strong(x):
    name = x.n_tset >= 95
    art = (x.a_abbr > 0) | (x.a_tset >= 95)
    trk = (x.tr_cont >= 0.9) & (np.fmin(x.ntr_a, x.ntr_b) >= 2) & (x.ntr_diff <= 1)
    dur = (x.dur_diff <= 3)
    ok_date = ~((x.d_eq == 0) & x.d_full_a.astype(bool) & x.d_full_b.astype(bool)) & ~(x.d_ydiff > 0)
    ok_cty = ~(x.c_eq == 0)
    return name & art & (trk | dur) & (trk & dur | (x.pair == 1)) & ok_date & ok_cty
