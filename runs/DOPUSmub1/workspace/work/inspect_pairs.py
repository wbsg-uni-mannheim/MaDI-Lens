import sys, pandas as pd
R = pd.concat([pd.read_pickle(f'cache/norm_{s}.pkl').set_index('record_id') for s in ['discogs','lastfm','musicbrainz']])
F = pd.read_pickle('cache/scored.pkl')
lo, hi, n, seed = float(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
x = F[(F.score >= lo) & (F.score < hi)]
if len(sys.argv) > 5: x = x[x.id1.str[:3] + '-' + x.id2.str[:3] == sys.argv[5]]
for _, r in x.sample(min(n, len(x)), random_state=seed).iterrows():
    a, b = R.loc[r.id1], R.loc[r.id2]
    print(f"{r.score:.2f} {a['name'][:38]} / {a.artist[:18]} || {b['name'][:38]} / {b.artist[:18]} | tr {r.tr_sim:.2f} {r.tr_cont:.2f} n{r.tr_n1}/{r.tr_n2} d{r.dur_rel:.2f} {a['release-date']} {b['release-date']}")
