import pandas as pd
from common import *
F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
s = 0.6 * F.tsort + 0.4 * F.jac - 0.3 * F.num_conflict - 0.05 * F.ydiff.clip(lower=0)
F['score'] = s.clip(0, 1); F['decision'] = (F.score >= 0.8).astype(int)
F[['g1', 'g2', 's1', 's2', 'score', 'decision']].to_csv(f'{STATE}/group_scored.csv', index=False)
