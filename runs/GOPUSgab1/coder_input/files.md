The files of workspace/work/ and workspace/submission/ as the run left them (171 files; pylibs/, bin/ and __pycache__/ left out). 46 files follow in full, each line with its number; then one line of facts per other file (125).
<<<FILE work/rebuild.sh (11 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from task inputs + saved models (work/models/*.pkl).
   3 set -euo pipefail
   4 cd "$(dirname "$0")/src"
   5 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 export PYTHONPATH="$(cd ../pylibs 2>/dev/null && pwd):${PYTHONPATH:-}"
   7 $PY normalize.py
   8 $PY block.py
   9 $PY features.py
  10 $PY match.py
  11 $PY cluster_fuse.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/block.py (86 lines)>>>
   1 """Stage: blocking. Same normalized platform is required (entity = game x platform).
   2 Within a platform: exact title-key match + char-3gram TF-IDF top-k + token TF-IDF top-k.
   3 Every record is its own group (dbpedia duplicates stay separate records)."""
   4 import numpy as np, pandas as pd
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 from common import *
   7 
   8 TOPK = 20
   9 MINSIM = 0.35
  10 
  11 
  12 def load_groups():
  13     G = {}
  14     for s in SOURCES:
  15         d = pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False)
  16         # one group per record: the contract allows one record per source per entity
  17         d['gkey'] = d['record_id']
  18         g = d.groupby('gkey', sort=False).agg(rid=('record_id', 'first'), members=('record_id', list),
  19                                               key=('key', 'first'), platform=('platform', 'first'),
  20                                               name=('name', 'first')).reset_index()
  21         g['source'] = s
  22         G[s] = g
  23     return G
  24 
  25 
  26 def pair_block(L, R):
  27     out = set()
  28     for plat, lg in L.groupby('platform'):
  29         if not plat:
  30             continue
  31         rg = R[R.platform == plat]
  32         if len(rg) == 0:
  33             continue
  34         lk, rk = lg.key.tolist(), rg.key.tolist()
  35         lr, rr = lg.rid.tolist(), rg.rid.tolist()
  36         # exact
  37         idx = {}
  38         for j, k in enumerate(rk):
  39             idx.setdefault(k, []).append(j)
  40         for i, k in enumerate(lk):
  41             for j in idx.get(k, []):
  42                 out.add((lr[i], rr[j]))
  43         for an, kw in [('char_wb', dict(ngram_range=(3, 3))), ('word', dict(ngram_range=(1, 1)))]:
  44             v = TfidfVectorizer(analyzer=an, sublinear_tf=True, **kw)
  45             try:
  46                 v.fit(lk + rk)
  47             except ValueError:
  48                 continue
  49             A, B = v.transform(lk), v.transform(rk)
  50             S = (A @ B.T).tocsr()
  51             for M, a, b, flip in [(S, lr, rr, False), (S.T.tocsr(), rr, lr, True)]:
  52                 for i in range(M.shape[0]):
  53                     row = M.getrow(i)
  54                     if row.nnz == 0:
  55                         continue
  56                     o = np.argsort(-row.data)[:TOPK]
  57                     for jj in o:
  58                         if row.data[jj] >= MINSIM:
  59                             p = (b[row.indices[jj]], a[i]) if flip else (a[i], b[row.indices[jj]])
  60                             out.add(p)
  61     return out
  62 
  63 
  64 PAIRS = [('sales', 'metacritic'), ('sales', 'dbpedia'), ('metacritic', 'dbpedia')]
  65 
  66 
  67 def main():
  68     G = load_groups()
  69     rows = []
  70     for a, b in PAIRS:
  71         ps = pair_block(G[a], G[b])
  72         print(a, b, len(ps))
  73         rows += [(x, y, a, b) for x, y in ps]
  74     gp = pd.DataFrame(rows, columns=['g1', 'g2', 's1', 's2'])
  75     gp.to_csv(f'{STATE}/group_pairs.csv', index=False)
  76     mem = pd.concat([G[s][['rid', 'members']] for s in SOURCES]).set_index('rid')['members'].to_dict()
  77     import pickle
  78     pickle.dump({s: G[s] for s in SOURCES}, open(f'{STATE}/groups.pkl', 'wb'))
  79     exp = [(m1, m2) for g1, g2 in zip(gp.g1, gp.g2) for m1 in mem[g1] for m2 in mem[g2]]
  80     c = pd.DataFrame(exp, columns=['id1', 'id2']).drop_duplicates()
  81     print('expanded candidates', len(c))
  82     write_csv(c, f'{SUB}/blocking/candidates.csv')
  83 
  84 
  85 if __name__ == '__main__':
  86     main()
<<<END FILE work/src/block.py>>>
<<<FILE work/src/cluster_fuse.py (149 lines)>>>
   1 """Stage: 1:1 assignment per source pair, union clustering with same-source conflict check, fusion."""
   2 import json, pickle
   3 from collections import Counter, defaultdict
   4 import pandas as pd
   5 from common import *
   6 
   7 PRIO = {'metacritic': 0, 'sales': 1, 'dbpedia': 2}
   8 ATTR_PRIO = {
   9     'name': ['metacritic', 'sales', 'dbpedia'],
  10     'releaseYear': ['sales', 'metacritic', 'dbpedia'],
  11     'developer': ['sales', 'metacritic', 'dbpedia'],  # sales: single clean studio; mc lists co-devs
  12     'criticScore': ['metacritic', 'sales'], 'userScore': ['metacritic', 'sales'],
  13     'ESRB': ['metacritic', 'sales'], 'publisher': ['sales'], 'platform': ['metacritic', 'sales', 'dbpedia'],
  14     'series': ['dbpedia'],
  15 }
  16 
  17 
  18 def one_to_one(sp):
  19     acc = sp[sp.decision == 1].sort_values('score', ascending=False)
  20     used1, used2, keep = set(), set(), []
  21     for r in acc.itertuples():
  22         if r.g1 in used1 or r.g2 in used2:
  23             continue
  24         used1.add(r.g1); used2.add(r.g2); keep.append(r)
  25     return pd.DataFrame(keep)
  26 
  27 
  28 def cluster(G, edges):
  29     parent = {}
  30     src = {}
  31     for s in SOURCES:
  32         for rid in G[s].rid:
  33             parent[rid] = rid; src[rid] = s
  34     def find(x):
  35         while parent[x] != x:
  36             parent[x] = parent[parent[x]]; x = parent[x]
  37         return x
  38     comp_src = {r: {src[r]} for r in parent}
  39     kept = []
  40     for r in edges.sort_values('score', ascending=False).itertuples():
  41         a, b = find(r.g1), find(r.g2)
  42         if a == b:
  43             kept.append(r); continue
  44         if comp_src[a] & comp_src[b]:
  45             continue  # would put two groups of the same source in one entity
  46         parent[b] = a; comp_src[a] |= comp_src[b]; kept.append(r)
  47     comps = defaultdict(list)
  48     for r in parent:
  49         comps[find(r)].append(r)
  50     return comps, pd.DataFrame(kept)
  51 
  52 
  53 def pick(vals, prio_order=True):
  54     """vals: list of (source, value). Majority over non-empty values, tie -> source priority."""
  55     vals = [(s, v) for s, v in vals if v != '']
  56     if not vals:
  57         return '', []
  58     c = Counter(v for _, v in vals)
  59     best = min(c, key=lambda v: (-c[v], min(PRIO[s] for s, x in vals if x == v)))
  60     return best, best
  61 
  62 
  63 def main():
  64     G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
  65     sp = pd.read_csv(f'{STATE}/group_scored.csv', dtype={'g1': str, 'g2': str})
  66     gsrc = {rid: s for s in SOURCES for rid in G[s].rid}
  67     # step 1: sales<->metacritic one-to-one
  68     sm = one_to_one(sp[(sp.s1 == 'sales') & (sp.s2 == 'metacritic')])
  69     cl = {r: r for r in gsrc if gsrc[r] != 'dbpedia'}
  70     for r in sm.itertuples():
  71         cl[r.g1] = r.g2  # cluster key = metacritic id
  72     # step 2: attach each dbpedia record to at most one (sales/metacritic) cluster, greedy 1:1 on the
  73     # best member score; a cluster-dbpedia link needs at least one accepted member pair
  74     dp = sp[sp.s2 == 'dbpedia'].copy()
  75     dp['c'] = dp.g1.map(cl)
  76     # tie-break between near-identical dbpedia duplicates: the row's own year / developer agreement
  77     dp['adj'] = dp.score + 0.02 * (dp.ydiff_rec == 0) + 0.01 * dp.dev_rec.clip(lower=0)
  78     agg = dp.groupby(['c', 'g2']).agg(score=('adj', 'max'), dec=('decision', 'max')).reset_index()
  79     agg = agg[agg.dec == 1].sort_values('score', ascending=False)
  80     usedc, usedd, link = set(), set(), {}
  81     for r in agg.itertuples():
  82         if r.c in usedc or r.g2 in usedd:
  83             continue
  84         usedc.add(r.c); usedd.add(r.g2); link[r.g2] = r.c
  85     comps = defaultdict(list)
  86     for r, c in cl.items():
  87         comps[c].append(r)
  88     for d in G['dbpedia'].rid:
  89         comps[link.get(d, d)].append(d)
  90     mem = {rid: m for s in SOURCES for rid, m in zip(G[s].rid, G[s].members)}
  91     # correspondences: accepted edges (sm 1:1 edges + accepted member->dbpedia pairs of linked clusters)
  92     corr = [(r.g1, r.g2, r.score) for r in sm.itertuples()]
  93     acc = dp[(dp.decision == 1) & (dp.g2.map(link) == dp.c)]
  94     corr += [(a, b, sc) for a, b, sc in zip(acc.g1, acc.g2, acc.score)]
  95     corr = pd.DataFrame(corr, columns=['id1', 'id2', 'score'])
  96     corr['score'] = corr.score.round(6)
  97     write_csv(corr, f'{SUB}/correspondences.csv')
  98 
  99     N = {s: pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False).set_index('record_id')
 100          for s in SOURCES}
 101     fused, members, prov = [], [], []
 102     for root, gids in comps.items():
 103         recs = [(gsrc[g], r) for g in gids for r in mem[g]]
 104         cid = sorted(gids, key=lambda g: (PRIO[gsrc[g]], g))[0]
 105         rows = [(s, N[s].loc[r]) for s, r in recs]
 106         out = {'_id': cid}
 107         for a in ATTRS:
 108             if a == 'genres':
 109                 gs = []
 110                 for s, row in sorted(rows, key=lambda x: PRIO[x[0]]):
 111                     if row['genres']:
 112                         for g in json.loads(row['genres']):
 113                             if g not in gs:
 114                                 gs.append(g)
 115                 out[a] = json.dumps(gs) if gs else ''
 116                 used = [r for (s, r), (_, row) in zip(recs, rows) if row['genres']]
 117             elif a == 'releaseYear':
 118                 # majority vote over member years; ties -> sales > metacritic > dbpedia
 119                 # (sales agrees with dbpedia more often than metacritic does)
 120                 ys = [(s, row[a]) for s, row in rows if row[a]]
 121                 v = ''
 122                 if ys:
 123                     c = Counter(y[:4] for _, y in ys)
 124                     yr = min(c, key=lambda y: (-c[y], min(ATTR_PRIO[a].index(s) for s, x in ys if x[:4] == y)))
 125                     v = sorted([(ATTR_PRIO[a].index(s), x) for s, x in ys if x[:4] == yr])[0][1]
 126                 out[a] = v
 127                 used = [r for (s, r), (_, row) in zip(recs, rows) if v and row[a][:4] == v[:4]]
 128             else:
 129                 # first source in the attribute's priority order that has a value
 130                 v = ''
 131                 for s in ATTR_PRIO.get(a, ['metacritic', 'sales', 'dbpedia']):
 132                     v, _ = pick([(s2, row[a]) for s2, row in rows if s2 == s])
 133                     if v:
 134                         break
 135                 out[a] = v
 136                 used = [r for (s, r), (_, row) in zip(recs, rows) if v and row[a] == v]
 137             if out[a]:
 138                 prov.append((cid, a, '|'.join(used)))
 139         fused.append(out)
 140         members += [(r, s, cid) for s, r in recs]
 141     write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), f'{SUB}/fused.csv')
 142     write_csv(pd.DataFrame(members, columns=['record_id', 'source', 'cluster_id']), f'{SUB}/membership.csv')
 143     write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), f'{SUB}/fusion/provenance.csv')
 144     sizes = Counter(tuple(sorted(set(gsrc[g] for g in gids))) for gids in comps.values())
 145     print('entities', len(fused), sizes.most_common())
 146 
 147 
 148 if __name__ == '__main__':
 149     main()
<<<END FILE work/src/cluster_fuse.py>>>
<<<FILE work/src/common.py (235 lines)>>>
   1 import re, os, csv, json
   2 import pandas as pd
   3 
   4 WS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
   5 DATA = os.path.join(WS, 'task/input/data')
   6 SUB = os.path.join(WS, 'submission')
   7 STATE = os.path.join(WS, 'work/state')
   8 os.makedirs(STATE, exist_ok=True)
   9 
  10 SOURCES = ['dbpedia', 'metacritic', 'sales']
  11 ATTRS = ['name', 'releaseYear', 'developer', 'genres', 'publisher', 'platform',
  12          'criticScore', 'userScore', 'ESRB', 'series']
  13 
  14 
  15 def write_csv(df, path):
  16     os.makedirs(os.path.dirname(path), exist_ok=True)
  17     tmp = path + '.tmp'
  18     df.to_csv(tmp, index=False)
  19     os.replace(tmp, path)
  20 
  21 
  22 # ---- platform: source value (lower-cased) -> taxonomy Platform Name
  23 _PLAT = {
  24     'Windows PC': ['pc', 'microsoft windows', 'windows', 'windows 95', 'windows 98', 'windows xp',
  25                    'microsoft windows 2000', 'windows 2000', 'personal computer', 'ibm pc compatible',
  26                    'pc (microsoft windows)', 'windows 10', 'windows 7', 'windows vista', 'win'],
  27     'PlayStation': ['playstation', 'ps1', 'ps', 'psx', 'playstation (console)', 'sony playstation'],
  28     'PlayStation 2': ['ps2', 'playstation 2'],
  29     'PlayStation 3': ['ps3', 'playstation 3'],
  30     'PlayStation 4': ['ps4', 'playstation 4'],
  31     'PlayStation 5': ['ps5', 'playstation 5'],
  32     'Xbox': ['xbox', 'xbox (console)'],
  33     'Xbox 360': ['xbox 360', 'x360'],
  34     'Xbox One': ['xbox one', 'xone'],
  35     'Xbox Series X': ['xbox series x', 'xbox series x/s', 'xbox series x and series s', 'xbox series x|s',
  36                       'xbox series'],
  37     'Nintendo Entertainment System (NES)': ['nintendo entertainment system', 'nes', 'famicom',
  38                                             'family computer', 'famicom/nintendo entertainment system',
  39                                             'snintendo entertainment system'],
  40     'Super Nintendo (SNES)': ['super nintendo', 'snes', 'super nintendo entertainment system',
  41                               'super famicom', 'super nes'],
  42     'Nintendo 64': ['nintendo 64', 'n64'],
  43     'Nintendo GameCube': ['gamecube', 'nintendo gamecube', 'gc'],
  44     'Wii': ['wii'],
  45     'Wii U': ['wii u', 'wiiu'],
  46     'Nintendo Switch': ['switch', 'nintendo switch'],
  47     'Sega Master System': ['master system', 'sega master system'],
  48     'Sega Genesis / Mega Drive': ['sega genesis', 'mega drive', 'genesis', 'sega mega drive',
  49                                   'mega drive/genesis', 'sega genesis/mega drive', 'genesis/mega drive'],
  50     'Sega Saturn': ['sega saturn', 'saturn'],
  51     'Sega Dreamcast': ['dreamcast', 'sega dreamcast', 'dc'],
  52     'Atari 2600': ['atari 2600'],
  53     'Atari 5200': ['atari 5200'],
  54     'Atari 7800': ['atari 7800'],
  55     'Atari Jaguar': ['atari jaguar', 'jaguar'],
  56     'PlayStation Portable (PSP)': ['playstation portable', 'psp'],
  57     'PlayStation Vita': ['playstation vita', 'ps vita', 'psv'],
  58     'Game Boy': ['game boy', 'gb'],
  59     'Game Boy Color': ['game boy color', 'gbc'],
  60     'Game Boy Advance': ['game boy advance', 'gba'],
  61     'Nintendo DS': ['ds', 'nintendo ds'],
  62     'Nintendo DSi': ['dsi', 'nintendo dsi'],
  63     'Nintendo 3DS': ['3ds', 'nintendo 3ds'],
  64     'New Nintendo 3DS': ['new nintendo 3ds'],
  65     'Sega Game Gear': ['game gear', 'sega game gear'],
  66     'macOS': ['macos', 'os x', 'mac os x', 'mac os', 'macintosh', 'classic mac os', 'apple macintosh',
  67               'mac', 'macos classic'],
  68     'Linux / SteamOS': ['linux', 'steamos'],
  69     'iOS (iPhone)': ['ios', 'ios (apple)', 'iphone', 'iphone os'],
  70     'iPadOS (iPad)': ['ipados', 'ipad', 'ipad 2'],
  71     'Android': ['android (operating system)', 'android'],
  72     'Google Stadia': ['google stadia', 'stadia'],
  73     'Amazon Luna': ['amazon luna'],
  74     'Oculus Quest': ['oculus quest'],
  75     'Oculus Quest 2': ['oculus quest 2'],
  76     'Oculus Rift': ['oculus rift'],
  77     'PlayStation VR': ['playstation vr'],
  78     'HTC Vive': ['htc vive'],
  79     'Arcade Cabinet': ['arcade game', 'arcade video game', 'arcade'],
  80 }
  81 PLATFORM_MAP = {a: k for k, v in _PLAT.items() for a in v}
  82 
  83 
  84 def norm_platform(v):
  85     if v is None or (isinstance(v, float)) or str(v).strip() == '':
  86         return ''
  87     s = str(v).strip()
  88     return PLATFORM_MAP.get(s.lower(), s)
  89 
  90 
  91 # ---- genres -> taxonomy Genre Name (top level)
  92 G_ACT, G_AA, G_ADV, G_CB, G_EDU, G_HOR, G_PARTY, G_PUZ, G_RACE, G_RHY, G_RPG, G_SIM, G_SPO, G_STR = (
  93     'Action', 'Action-Adventure', 'Adventure', 'Card & Board', 'Educational', 'Horror', 'Party / Social',
  94     'Puzzle', 'Racing', 'Rhythm / Music', 'Role-Playing Game (RPG)', 'Simulation', 'Sports', 'Strategy')
  95 
  96 # exact token mapping (metacritic tokens, sales genres)
  97 GENRE_TOKEN = {
  98     'action': [G_ACT], 'shooter': [G_ACT], 'platformer': [G_ACT], 'platform': [G_ACT], 'fighting': [G_ACT],
  99     "beat-'em-up": [G_ACT], "shoot-'em-up": [G_ACT], 'action adventure': [G_AA], 'open-world': [G_AA],
 100     'adventure': [G_ADV], 'point-and-click': [G_ADV], 'visual novel': [G_ADV], 'text': [G_ADV],
 101     'interactive movie': [G_ADV], 'hidden object': [G_ADV],
 102     'role-playing': [G_RPG], 'action rpg': [G_RPG], 'japanese-style': [G_RPG], 'western-style': [G_RPG],
 103     'console-style rpg': [G_RPG], 'pc-style rpg': [G_RPG], 'roguelike': [G_RPG],
 104     'massively multiplayer online': [G_RPG],
 105     'strategy': [G_STR], 'real-time': [G_STR], 'turn-based': [G_STR], '4x': [G_STR], 'wargame': [G_STR],
 106     'tactics': [G_STR], 'moba': [G_STR], 'defense': [G_STR],
 107     'sports': [G_SPO], 'racing': [G_RACE], 'driving': [G_RACE], 'kart': [G_RACE],
 108     'simulation': [G_SIM], 'virtual life': [G_SIM], 'management': [G_SIM], 'business / tycoon': [G_SIM],
 109     'tycoon': [G_SIM], 'flight': [G_SIM], 'city building': [G_SIM], 'government': [G_SIM],
 110     'puzzle': [G_PUZ], 'matching': [G_PUZ], 'stacking': [G_PUZ], 'logic': [G_PUZ],
 111     'trivia / game show': [G_PUZ],
 112     'horror': [G_HOR], 'rhythm': [G_RHY], 'music': [G_RHY], 'dancing': [G_RHY], 'music maker': [G_RHY],
 113     'party': [G_PARTY], 'party / minigame': [G_PARTY],
 114     'board / card game': [G_CB], 'card battle': [G_CB], 'board games': [G_CB], 'gambling': [G_CB],
 115     'parlor': [G_CB], 'edutainment': [G_EDU],
 116 }
 117 
 118 # substring rules for free-text (dbpedia) genre labels; order matters little: all hits are kept
 119 GENRE_SUBSTR = [
 120     ('action-adventure', G_AA), ('action adventure', G_AA), ('open world', G_AA), ('open-world', G_AA),
 121     ('role-playing', G_RPG), ('role playing', G_RPG), ('roleplaying', G_RPG), ('rpg', G_RPG),
 122     ('roguelike', G_RPG), ('roguelite', G_RPG), ('dungeon crawl', G_RPG),
 123     ('shooter', G_ACT), ("shoot 'em up", G_ACT), ("shoot'em up", G_ACT), ('shoot-em-up', G_ACT),
 124     ('platform', G_ACT), ('fighting', G_ACT), ("beat 'em up", G_ACT), ('hack and slash', G_ACT),
 125     ('run and gun', G_ACT), ('run-and-gun', G_ACT), ('stealth', G_ACT), ('action game', G_ACT),
 126     ('action video game', G_ACT), ('metroidvania', G_ACT), ('battle royale', G_ACT),
 127     ('professional wrestling', G_SPO), ('wrestling', G_SPO),
 128     ('survival horror', G_HOR), ('horror', G_HOR),
 129     ('adventure', G_ADV), ('visual novel', G_ADV), ('interactive fiction', G_ADV),
 130     ('interactive movie', G_ADV), ('point-and-click', G_ADV), ('text adventure', G_ADV),
 131     ('real-time strategy', G_STR), ('turn-based strategy', G_STR), ('strategy', G_STR),
 132     ('tactics', G_STR), ('tower defense', G_STR), ('4x', G_STR), ('wargame', G_STR),
 133     ('multiplayer online battle arena', G_STR), ('artillery', G_STR), ('god game', G_SIM),
 134     ('racing', G_RACE), ('kart', G_RACE), ('driving', G_RACE),
 135     ('sports', G_SPO), ('sport game', G_SPO), ('football', G_SPO), ('basketball', G_SPO),
 136     ('golf', G_SPO), ('baseball', G_SPO), ('soccer', G_SPO), ('hockey', G_SPO), ('tennis', G_SPO),
 137     ('bowling', G_SPO), ('boxing', G_SPO), ('skateboarding', G_SPO), ('snowboarding', G_SPO),
 138     ('fishing', G_SPO), ('exergaming', G_SPO),
 139     ('simulation', G_SIM), ('simulator', G_SIM), ('city-building', G_SIM), ('sandbox', G_SIM),
 140     ('dating sim', G_SIM), ('digital pet', G_SIM), ('pet-raising', G_SIM), ('vehicular combat', G_ACT),
 141     ('sim racing', G_RACE), ('flight', G_SIM), ('time management', G_SIM), ('survival game', G_ACT),
 142     ('puzzle', G_PUZ), ('maze', G_PUZ), ('breakout', G_PUZ), ('trivia', G_PUZ), ('tile-matching', G_PUZ),
 143     ('music', G_RHY), ('rhythm', G_RHY), ('dance', G_RHY),
 144     ('party', G_PARTY), ('social deduction', G_PARTY),
 145     ('card game', G_CB), ('board game', G_CB), ('collectible card', G_CB), ('pinball', G_CB),
 146     ('casino', G_CB), ('mahjong', G_CB), ('chess', G_CB), ('poker', G_CB),
 147     ('educational', G_EDU), ('edutainment', G_EDU),
 148 ]
 149 
 150 
 151 def genres_from_tokens(tokens):
 152     out = []
 153     for t in tokens:
 154         t = t.strip().lower()
 155         if not t:
 156             continue
 157         hits = GENRE_TOKEN.get(t)
 158         if hits is None:
 159             hits = [g for k, g in GENRE_SUBSTR if k in t]
 160         for g in hits:
 161             if g not in out:
 162                 out.append(g)
 163     return out
 164 
 165 
 166 _paren = re.compile(r'\s*\(([^)]*)\)\s*$')
 167 
 168 
 169 def strip_wiki_paren(s):
 170     """Remove a trailing Wikipedia disambiguator like '(1988 video game)'/'(company)'."""
 171     if not isinstance(s, str):
 172         return ''
 173     s = s.strip()
 174     m = _paren.search(s)
 175     if m:
 176         s = s[:m.start()].strip()
 177     return s
 178 
 179 
 180 def clean(s):
 181     if s is None or (isinstance(s, float)) or str(s).strip() in ('', 'nan', 'tbd', 'TBD'):
 182         return ''
 183     return str(s).strip()
 184 
 185 
 186 def fmt_int(v):
 187     v = clean(v)
 188     if not v:
 189         return ''
 190     try:
 191         f = float(v)
 192     except ValueError:
 193         return ''
 194     return str(int(round(f)))
 195 
 196 
 197 def fmt_float(v):
 198     v = clean(v)
 199     if not v:
 200         return ''
 201     try:
 202         f = float(v)
 203     except ValueError:
 204         return ''
 205     return ('%.1f' % f)
 206 
 207 
 208 def fmt_date(v):
 209     v = clean(v)
 210     if not re.match(r'^\d{4}-\d{2}-\d{2}$', v):
 211         return ''
 212     y = int(v[:4])
 213     if y < 1960 or y > 2024:
 214         return ''
 215     return v
 216 
 217 
 218 ESRB_OK = {'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}
 219 
 220 
 221 def norm_esrb(v):
 222     v = clean(v).upper()
 223     if v == 'K-A':
 224         return 'E'
 225     return v if v in ESRB_OK else ''
 226 
 227 
 228 def norm_key(s):
 229     """comparison-only title key"""
 230     s = clean(s).lower()
 231     s = re.sub(r'\s*\((19|20)\d\d\)\s*$', '', s)  # '(2001)' disambiguator
 232     s = s.replace('&', ' and ')
 233     s = re.sub(r"[’'`]", '', s)
 234     s = re.sub(r'[^a-z0-9]+', ' ', s)
 235     return ' '.join(s.split())
<<<END FILE work/src/common.py>>>
<<<FILE work/src/eval_clusters.py (18 lines)>>>
   1 """Own diagnostic: pair-level P/R of final clusters on held-out val labels (teacher labels)."""
   2 import pandas as pd, sys
   3 from common import *
   4 mb = pd.read_csv(f'{SUB}/membership.csv', dtype=str).set_index('record_id').cluster_id
   5 raw = pd.read_csv(f'{DATA}/dbpedia.csv', dtype=str, keep_default_na=False)
   6 nd = pd.read_csv(f'{STATE}/norm_dbpedia.csv', dtype=str, keep_default_na=False)
   7 dk = raw.title + '||' + nd.platform
   8 dups = dict(zip(raw.wiki_ref, dk)); grp = raw.wiki_ref.groupby(dk).apply(list).to_dict()
   9 for pn in ['sm', 'sd', 'md', 'sd3', 'md3']:
  10     V = pd.read_csv(f'{WS}/work/lab/{pn}_val.csv', dtype=str)
  11     y = V.label.str.upper() == 'TRUE'
  12     if pn == 'sm':
  13         pred = [mb[a] == mb[b] for a, b in zip(V.id1, V.id2)]
  14     else:  # labels were on a dbpedia representative: any duplicate row of it counts
  15         pred = [any(mb[a] == mb[d] for d in grp[dups[b]]) for a, b in zip(V.id1, V.id2)]
  16     pred = pd.Series(pred)
  17     tp = (pred & y.values).sum(); P = tp / max(1, pred.sum()); R = tp / max(1, y.sum())
  18     print(pn, f'P={P:.3f} R={R:.3f} F1={2*P*R/(P+R):.3f}')
<<<END FILE work/src/eval_clusters.py>>>
<<<FILE work/src/features.py (131 lines)>>>
   1 """Pairwise similarity features over blocked group pairs."""
   2 import re, json, pickle
   3 import numpy as np, pandas as pd
   4 from rapidfuzz import fuzz
   5 from common import *
   6 
   7 ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'x': '10'}
   8 
   9 
  10 VARIANT = set('''remastered remaster hd ultimate edition special collection deluxe complete extended definitive
  11 portable gold ultra ace extend remix redux plus goty directors cut empires anniversary reloaded enhanced
  12 trilogy pack bundle dlc expansion episode chapter returns revolution evolution legends unleashed online
  13 vr 3d deluxe world tour party advance ds dx neo international royal golden premium edition rivals'''.split())
  14 
  15 
  16 def toks(k):
  17     return [ROMAN.get(t, t) for t in k.split()]
  18 
  19 
  20 def nums(k):
  21     return set(t for t in toks(k) if t.isdigit())
  22 
  23 
  24 def dev_key(s):
  25     s = norm_key(s)
  26     s = re.sub(r'\b(inc|ltd|co|corp|corporation|entertainment|studios?|games|software|interactive|llc|the)\b', ' ', s)
  27     return ' '.join(s.split())
  28 
  29 
  30 def group_attrs():
  31     """Per record attributes. For dbpedia, years/devs are aggregated over all rows with the same raw
  32     title + platform (the SPARQL cross-product duplicates), as the labeling teacher saw them; the
  33     record's own year/dev are kept as ryears/rdevs for tie-breaking between duplicates."""
  34     G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
  35     info = {}
  36     for s in SOURCES:
  37         d = pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False)
  38         if s == 'dbpedia':
  39             raw = pd.read_csv(f'{DATA}/dbpedia.csv', dtype=str, keep_default_na=False)
  40             d['dk'] = raw['title'].values + '||' + d['platform'].values
  41         else:
  42             d['dk'] = d['record_id']
  43         dkm = d.groupby('dk').record_id.apply(list).to_dict()
  44         rec_dk = dict(zip(d.record_id, d.dk))
  45         emb = np.load(f'{WS}/work/emb/{s}.npy')
  46         emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
  47         pos = {r: i for i, r in enumerate(d.record_id)}
  48         d = d.set_index('record_id')
  49         for rid, members in zip(G[s].rid, G[s].members):
  50             sub = d.loc[dkm[rec_dk[rid]]]
  51             own = d.loc[[rid]]
  52             years = sorted(set(int(y[:4]) for y in sub.releaseYear if y))
  53             devs = sorted(set(dev_key(x) for x in sub.developer if x) | set(dev_key(x) for x in sub.publisher if x))
  54             gen = set(g for x in sub.genres if x for g in json.loads(x))
  55             r = sub.iloc[0]
  56             r = own.iloc[0]
  57             ry = sorted(set(int(y[:4]) for y in own.releaseYear if y))
  58             rd = sorted(set(dev_key(x) for x in own.developer if x))
  59             info[rid] = dict(key=r.key, years=years, devs=devs, genres=gen, ryears=ry, rdevs=rd,
  60                              emb=emb[pos[rid]],
  61                              cs=float(r.criticScore) if r.criticScore else None,
  62                              us=float(r.userScore) if r.userScore else None, src=s)
  63     return info
  64 
  65 
  66 def feats(a, b):
  67     ka, kb = a['key'], b['key']
  68     ta, tb = toks(ka), toks(kb)
  69     sa, sb = set(ta), set(tb)
  70     f = {}
  71     f['exact'] = float(' '.join(ta) == ' '.join(tb))
  72     f['jac'] = len(sa & sb) / max(1, len(sa | sb))
  73     f['contain'] = len(sa & sb) / max(1, min(len(sa), len(sb)))
  74     f['ratio'] = fuzz.ratio(ka, kb) / 100
  75     f['tsort'] = fuzz.token_sort_ratio(ka, kb) / 100
  76     f['partial'] = fuzz.partial_ratio(ka, kb) / 100
  77     f['lendiff'] = abs(len(ta) - len(tb))
  78     na, nb = nums(ka), nums(kb)
  79     f['num_mismatch'] = float(na != nb)
  80     f['num_conflict'] = float(bool(na) and bool(nb) and na != nb)
  81     ya, yb = a['years'], b['years']
  82     if ya and yb:
  83         dy = min(abs(x - y) for x in ya for y in yb)
  84         f['ydiff'] = min(dy, 10)
  85     else:
  86         f['ydiff'] = -1
  87     da, db = a['devs'], b['devs']
  88     if da and db:
  89         f['dev'] = max(fuzz.token_set_ratio(x, y) / 100 for x in da for y in db)
  90     else:
  91         f['dev'] = -1
  92     if a['genres'] and b['genres']:
  93         f['genre'] = len(a['genres'] & b['genres']) / len(a['genres'] | b['genres'])
  94     else:
  95         f['genre'] = -1
  96     if a['ryears'] and b['ryears']:
  97         f['ydiff_rec'] = min(min(abs(x - y) for x in a['ryears'] for y in b['ryears']), 10)
  98     else:
  99         f['ydiff_rec'] = -1
 100     if a['rdevs'] and b['rdevs']:
 101         f['dev_rec'] = max(fuzz.token_set_ratio(x, y) / 100 for x in a['rdevs'] for y in b['rdevs'])
 102     else:
 103         f['dev_rec'] = -1
 104     f['emb'] = float(a['emb'] @ b['emb'])
 105     ja, jb = ' '.join(ta), ' '.join(tb)
 106     f['prefix'] = float(ja.startswith(jb) or jb.startswith(ja))
 107     f['extra_a'] = len(sa - sb)
 108     f['extra_b'] = len(sb - sa)
 109     xa, xb = sa - sb, sb - sa
 110     f['variant_extra'] = float(bool((xa | xb) & VARIANT))
 111     f['num_extra'] = float(bool(na ^ nb))
 112     f['csdiff'] = abs(a['cs'] - b['cs']) if a['cs'] is not None and b['cs'] is not None else -1
 113     f['usdiff'] = abs(a['us'] - b['us']) if a['us'] is not None and b['us'] is not None else -1
 114     return f
 115 
 116 
 117 def main():
 118     info = group_attrs()
 119     gp = pd.read_csv(f'{STATE}/group_pairs.csv', dtype=str)
 120     F = pd.DataFrame([feats(info[x], info[y]) for x, y in zip(gp.g1, gp.g2)])
 121     F = pd.concat([gp, F], axis=1)
 122     # rank features: how this candidate's title sim ranks among alternatives of each side
 123     for side in ['g1', 'g2']:
 124         F[f'rank_{side}'] = F.groupby(side)['tsort'].rank(ascending=False, method='min')
 125         F[f'gap_{side}'] = F.groupby(side)['tsort'].transform('max') - F['tsort']
 126     F.to_csv(f'{STATE}/features.csv', index=False)
 127     print(F.shape)
 128 
 129 
 130 if __name__ == '__main__':
 131     main()
<<<END FILE work/src/features.py>>>
<<<FILE work/src/match.py (28 lines)>>>
   1 """Stage: score blocked group pairs with the saved per-pair GBM (no training here)."""
   2 import pickle, os
   3 import numpy as np, pandas as pd
   4 from common import *
   5 from train import PAIRNAME
   6 
   7 F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
   8 F['score'] = np.nan; F['decision'] = 0
   9 for (a, b), pn in PAIRNAME.items():
  10     sel = (F.s1 == a) & (F.s2 == b)
  11     mp = f'{WS}/work/models/{"sm" if pn == "sm" else "db"}.pkl'
  12     if os.path.exists(mp):
  13         M = pickle.load(open(mp, 'rb'))
  14         p = M['model'].predict_proba(F.loc[sel, M['feats']])[:, 1]
  15         thr = float(os.environ.get("DB_THR", M["thr"])) if pn != "sm" else M["thr"]
  16         F.loc[sel, "score"] = p; F.loc[sel, "decision"] = (p >= thr).astype(int)
  17         print(pn, 'model thr', M['thr'], int((p >= M['thr']).sum()))
  18     else:  # heuristic fallback until labels exist
  19         s = (0.6 * F.tsort + 0.4 * F.jac - 0.3 * F.num_conflict - 0.05 * F.ydiff.clip(lower=0)).clip(0, 1)
  20         F.loc[sel, 'score'] = s[sel]; F.loc[sel, 'decision'] = (s[sel] >= 0.8).astype(int)
  21         print(pn, 'heuristic', int((s[sel] >= 0.8).sum()))
  22 F[['g1', 'g2', 's1', 's2', 'score', 'decision', 'ydiff_rec', 'dev_rec']].to_csv(f'{STATE}/group_scored.csv', index=False)
  23 G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
  24 mem = {rid: m for s in SOURCES for rid, m in zip(G[s].rid, G[s].members)}
  25 rows = [(m1, m2, round(sc, 6), d) for g1, g2, sc, d in zip(F.g1, F.g2, F.score, F.decision)
  26         for m1 in mem[g1] for m2 in mem[g2]]
  27 write_csv(pd.DataFrame(rows, columns=['id1', 'id2', 'score', 'decision']).drop_duplicates(['id1', 'id2']),
  28           f'{SUB}/matching/scored_pairs.csv')
<<<END FILE work/src/match.py>>>
<<<FILE work/src/match_heur.py (6 lines)>>>
   1 import pandas as pd
   2 from common import *
   3 F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
   4 s = 0.6 * F.tsort + 0.4 * F.jac - 0.3 * F.num_conflict - 0.05 * F.ydiff.clip(lower=0)
   5 F['score'] = s.clip(0, 1); F['decision'] = (F.score >= 0.8).astype(int)
   6 F[['g1', 'g2', 's1', 's2', 'score', 'decision']].to_csv(f'{STATE}/group_scored.csv', index=False)
<<<END FILE work/src/match_heur.py>>>
<<<FILE work/src/normalize.py (91 lines)>>>
   1 """Stage: schema mapping + normalization. Writes submission/sm_mapping.csv and
   2 submission/normalization/<source>.csv, plus work/state/norm_<source>.csv (incl. helper keys)."""
   3 import re, json
   4 import pandas as pd
   5 from common import *
   6 
   7 SM = {
   8     'dbpedia': {'title': 'name', 'launch_yr': 'releaseYear', 'studio': 'developer', 'system': 'platform',
   9                 'genre': 'genres', 'franchise': 'series'},
  10     'metacritic': {'game_title': 'name', 'year_published': 'releaseYear', 'made_by': 'developer',
  11                    'console': 'platform', 'genres': 'genres', 'press_rating': 'criticScore',
  12                    'player_rating': 'userScore', 'age_rating': 'ESRB'},
  13     'sales': {'prod_title': 'name', 'launch_dt': 'releaseYear', 'studio': 'developer', 'dist': 'publisher',
  14               'hw': 'platform', 'genre': 'genres', 'press_score': 'criticScore', 'comm_rating': 'userScore',
  15               'age_classification': 'ESRB'},
  16 }
  17 IDCOL = {'dbpedia': 'wiki_ref', 'metacritic': 'mc_id', 'sales': 'rec_id'}
  18 
  19 
  20 def title_clean(t):
  21     t = clean(t)
  22     m = re.search(r'\s*\(([^)]*)\)\s*$', t)
  23     if m:
  24         inner = m.group(1).lower()
  25         if re.search(r'game|series|video|\bmod\b', inner) or PLATFORM_MAP.get(inner) or inner in (
  26                 'neo geo', 'game boy', 'wii'):
  27             t = t[:m.start()].strip()
  28     return t
  29 
  30 
  31 def series_clean(s):
  32     s = strip_wiki_paren(clean(s))
  33     m = re.match(r'^List of (.+?) (video )?games$', s)
  34     if m:
  35         s = m.group(1)
  36     return s
  37 
  38 
  39 def main():
  40     rows = []
  41     for src, mp in SM.items():
  42         for c, t in mp.items():
  43             rows.append((src, c, 'target', t, 1.0))
  44         rows.append((src, IDCOL[src], 'target', 'id', 1.0))
  45     write_csv(pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset',
  46                                           'target_column', 'score']), f'{SUB}/sm_mapping.csv')
  47     cov = []
  48     for src, mp in SM.items():
  49         d = pd.read_csv(f'{DATA}/{src}.csv', dtype=str, keep_default_na=False)
  50         o = pd.DataFrame({'record_id': d[IDCOL[src]]})
  51         inv = {v: k for k, v in mp.items()}
  52         def col(a):
  53             return d[inv[a]] if a in inv else pd.Series([''] * len(d))
  54         o['name'] = col('name').map(title_clean if src == 'dbpedia' else clean)
  55         o['releaseYear'] = col('releaseYear').map(fmt_date)
  56         dev = col('developer').map(clean)
  57         o['developer'] = dev.map(strip_wiki_paren) if src == 'dbpedia' else dev
  58         if src == 'metacritic':
  59             g = col('genres').map(lambda x: genres_from_tokens(clean(x).split(',')))
  60         else:
  61             g = col('genres').map(lambda x: genres_from_tokens([clean(x)]))
  62         o['genres'] = g.map(lambda l: json.dumps(l) if l else '')
  63         o['publisher'] = col('publisher').map(clean)
  64         o['platform'] = col('platform').map(norm_platform)
  65         o['criticScore'] = col('criticScore').map(fmt_int)
  66         o['userScore'] = col('userScore').map(fmt_float)
  67         o['ESRB'] = col('ESRB').map(norm_esrb)
  68         o['series'] = col('series').map(series_clean)
  69         o = o[['record_id'] + ATTRS]
  70         write_csv(o, f'{SUB}/normalization/{src}.csv')
  71         # coverage for taxonomy attrs
  72         tax_plat = set(pd.read_csv(f'{WS}/task/input/schemamatching/Gaming_Platforms_Taxonomy.csv')['Platform Name'])
  73         for a in ['platform', 'genres', 'ESRB']:
  74             raw = col(a).map(clean) if a in inv else pd.Series([''] * len(d))
  75             nn = (raw != '').sum()
  76             if a == 'platform':
  77                 can = o[a].isin(tax_plat).sum()
  78             else:
  79                 can = (o[a] != '').sum()
  80             cov.append((src, a, nn, can, nn - can, round(can / nn, 4) if nn else ''))
  81         st = o.copy()
  82         st['source'] = src
  83         st['raw_platform'] = col('platform').map(clean)
  84         st['key'] = o['name'].map(norm_key)
  85         write_csv(st, f'{STATE}/norm_{src}.csv')
  86     write_csv(pd.DataFrame(cov, columns=['source', 'attribute', 'non_null', 'canonical', 'unmapped',
  87                                          'canonical_rate']), f'{WS}/work/taxonomy_coverage.csv')
  88 
  89 
  90 if __name__ == '__main__':
  91     main()
<<<END FILE work/src/normalize.py>>>
<<<FILE work/src/train.py (72 lines)>>>
   1 """Train per-source-pair matchers on own LLM-teacher labels (train split only); saves models.
   2 Run once (training is not part of rebuild)."""
   3 import pickle, sys, os
   4 import numpy as np, pandas as pd
   5 from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
   6 from sklearn.metrics import precision_recall_fscore_support
   7 from common import *
   8 
   9 FEATS = ['exact', 'jac', 'contain', 'ratio', 'tsort', 'partial', 'lendiff', 'num_mismatch', 'num_conflict',
  10          'ydiff', 'dev', 'genre', 'csdiff', 'usdiff', 'emb', 'prefix', 'extra_a', 'extra_b', 'variant_extra', 'num_extra', 'rank_g1', 'gap_g1', 'rank_g2', 'gap_g2']
  11 PAIRNAME = {('sales', 'metacritic'): 'sm', ('sales', 'dbpedia'): 'sd', ('metacritic', 'dbpedia'): 'md'}
  12 
  13 
  14 def rec2group():
  15     G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
  16     return {m: rid for s in SOURCES for rid, ms in zip(G[s].rid, G[s].members) for m in ms}
  17 
  18 
  19 def labeled(F, split, r2g):
  20     L = pd.read_csv(split, dtype=str)
  21     L['y'] = (L.label.str.upper() == 'TRUE').astype(int)
  22     L['g1'] = L.id1.map(r2g); L['g2'] = L.id2.map(r2g)
  23     L = L.groupby(['g1', 'g2'], as_index=False).y.max()
  24     J = L.merge(F, on=['g1', 'g2'], how='left')
  25     return J
  26 
  27 
  28 LABELSETS = {'sm': ['sm'], 'db': ['sd', 'md', 'sd3', 'md3']}  # db model serves sales-dbpedia and metacritic-dbpedia
  29 DBFEATS = [f for f in FEATS if f not in ('csdiff', 'usdiff')]
  30 
  31 
  32 def load_split(F, names, part, r2g):
  33     fs = [f'{WS}/work/lab/{n}_{part}.csv' for n in names]
  34     fs = [f for f in fs if os.path.exists(f)]
  35     return pd.concat([labeled(F, f, r2g) for f in fs], ignore_index=True)
  36 
  37 
  38 def main():
  39     F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
  40     r2g = rec2group()
  41     os.makedirs(f'{WS}/work/models', exist_ok=True)
  42     for pn, names in LABELSETS.items():
  43         Ftr = load_split(F, names, 'train', r2g); Fva = load_split(F, names, 'val', r2g)
  44         print(pn, 'train', len(Ftr), Ftr.y.sum(), 'unblocked', Ftr.exact.isna().sum(),
  45               'val', len(Fva), Fva.y.sum(), 'unblocked', Fva.exact.isna().sum())
  46         Ftr = Ftr.dropna(subset=['exact'])
  47         if pn == 'sm':
  48             feats = FEATS
  49             m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
  50                                                l2_regularization=1.0, random_state=0)
  51         else:
  52             feats = DBFEATS
  53             m = RandomForestClassifier(500, min_samples_leaf=2, random_state=0, n_jobs=-1)
  54         m.fit(Ftr[feats], Ftr.y)
  55         vv = Fva.dropna(subset=['exact'])
  56         p = m.predict_proba(vv[feats])[:, 1]
  57         miss = Fva[Fva.exact.isna()].y.sum()
  58         best = None
  59         for t in np.arange(0.1, 0.95, 0.05):
  60             pr, rc, f1, _ = precision_recall_fscore_support(vv.y, p >= t, average='binary', zero_division=0)
  61             rc2 = rc * vv.y.sum() / (vv.y.sum() + miss)  # unblocked val positives count as misses
  62             f1b = 2 * pr * rc2 / (pr + rc2) if pr + rc2 else 0
  63             print(f'  t={t:.2f} P={pr:.3f} R={rc2:.3f} F1={f1b:.3f}')
  64             if best is None or f1b > best[1] + 1e-9:
  65                 best = (t, f1b)
  66         print(pn, 'best', best)
  67         pickle.dump({'model': m, 'thr': float(best[0]), 'feats': feats},
  68                     open(f'{WS}/work/models/{pn}.pkl', 'wb'))
  69 
  70 
  71 if __name__ == '__main__':
  72     main()
<<<END FILE work/src/train.py>>>
<<<FILE submission/report.md (66 lines)>>>
   1 # Games integration — method report
   2 
   3 Pipeline: `work/rebuild.sh` → `work/src/{normalize,block,features,match,cluster_fuse}.py`.
   4 Training (`work/src/train.py`) is run once, offline; models are saved in `work/models/*.pkl` and only applied by `rebuild.sh`.
   5 
   6 ## Schema matching
   7 Rule-based from the source metadata files and value inspection (all score 1.0), see `sm_mapping.csv`.
   8 dbpedia: title→name, launch_yr→releaseYear, studio→developer, system→platform, genre→genres, franchise→series.
   9 metacritic: game_title, year_published, made_by, console, genres, press_rating→criticScore, player_rating→userScore, age_rating→ESRB.
  10 sales: prod_title, launch_dt, studio→developer, dist→publisher, hw, genre, press_score, comm_rating, age_classification. `units_sold_mm` has no target attribute.
  11 
  12 ## Normalization
  13 - **platform** (defines the entity): explicit alias table to the taxonomy `Platform Name` (e.g. PS2→PlayStation 2, PC / Microsoft Windows→Windows PC, DS→Nintendo DS, Playstation Portable→PlayStation Portable (PSP), XOne→Xbox One, OS X/Mac OS→macOS, Arcade game→Arcade Cabinet, Xbox Series X/S→Xbox Series X). Coverage: metacritic and sales 100%, dbpedia 83%. The rest are platforms missing from the non-exhaustive taxonomy (Amiga, MS-DOS, ZX Spectrum…), which keep their source spelling. Coverage is in `work/taxonomy_coverage.csv`.
  14 - **genres**: tokens (metacritic list, sales/dbpedia single label) map to top-level taxonomy `Genre Name` via an exact token table plus substring rules for dbpedia's free-text Wikipedia genres. Coverage is 94–98%. Uninformative tokens (General, Miscellaneous, 2D…) are dropped. Stored as a JSON list.
  15 - **ESRB**: closed taxonomy; K-A→E (schema alias).
  16 - **dates**: already ISO; years outside 1960–2024 (e.g. `0001-01-01`) become empty.
  17 - **scores**: criticScore as an int, userScore as a 1-decimal float.
  18 - **name**: dbpedia Wikipedia disambiguators like "(1988 video game)" or "(arcade game)" are stripped. The comparison key also drops a trailing "(2001)".
  19 - **developer/series**: dbpedia trailing "(company)" etc. stripped; "List of X video games"→X for series.
  20 
  21 ## Blocking
  22 Candidates must have the same normalized platform. Within each platform: exact title-key match, plus char-3-gram TF-IDF and word TF-IDF cosine top-20 in both directions (sim ≥ 0.35). That gives 205,771 cross-source pairs. All 375 sales–metacritic positives and 99.6–100% of the dbpedia positives from the teacher labels are inside the candidate set.
  23 
  24 ## Matching
  25 dbpedia is a SPARQL cross-product: the same title+platform appears up to 20 times with different dates, studios and genres. The labeling service timed out on the raw table, so labels for the dbpedia pairs were requested on a deduplicated view: one real representative id per (title, platform), with aggregated years and developers.
  26 
  27 Labels: sales–metacritic 1,500 pairs (375 positive); sales–dbpedia 2,007 + 1,953 pairs; metacritic–dbpedia 2,315 + 1,500 pairs. Each set was split with `eval_self.py split` (hash-disjoint train/val), and training used train only.
  28 
  29 Features: title token Jaccard/containment, rapidfuzz ratios, number mismatch/conflict, edition/variant-word extras, prefix, extra-token counts, rank/gap among alternatives, year difference, developer similarity, genre overlap, score differences (sales–metacritic only) and embedding cosine. dbpedia year/developer are aggregated over its duplicate group, matching what the teacher saw.
  30 
  31 Models:
  32 - sales–metacritic: HistGradientBoosting, threshold 0.30, val F1 0.993.
  33 - Both dbpedia pairs: one pooled RandomForest, threshold 0.40, val F1 0.877.
  34 
  35 Thresholds were chosen on val, counting val positives outside blocking as misses.
  36 
  37 ## Clustering
  38 1. sales↔metacritic: greedy 1:1 over accepted pairs.
  39 2. Each dbpedia record attaches to at most one sales/metacritic cluster: greedy 1:1 on the best member score. Ties between duplicate dbpedia rows are broken by the row's own year and developer agreement. Unlinked dbpedia rows stay singletons, so every entity holds at most one record per source.
  40 
  41 Cluster-level P/R on held-out teacher labels:
  42 
  43 | pair | P | R | F1 |
  44 |---|---|---|---|
  45 | sales–metacritic | 1.00 | 0.99 | 0.997 |
  46 | sales–dbpedia, set 1 | 0.78 | 0.90 | 0.83 |
  47 | sales–dbpedia, set 2 | 0.94 | 0.97 | 0.95 |
  48 | metacritic–dbpedia, set 1 | 0.82 | 0.88 | 0.85 |
  49 | metacritic–dbpedia, set 2 | 0.89 | 0.93 | 0.91 |
  50 
  51 The val negatives are hard near-misses, so these precision numbers are lower bounds.
  52 
  53 ## Fusion
  54 Per attribute, take the first source in a fixed priority order that has a value:
  55 - name: metacritic > sales > dbpedia
  56 - developer: sales > metacritic > dbpedia (metacritic often lists co-developers comma-joined; sales holds one studio)
  57 - criticScore / userScore / ESRB: metacritic > sales
  58 - publisher: sales only
  59 - series: dbpedia only
  60 
  61 releaseYear is a majority vote of the members' years, ties going to sales > metacritic > dbpedia; sales agrees with dbpedia more often (92%) than metacritic does (85%). genres is the union of the members' taxonomy genres, and platform is the shared normalized platform. Per-value provenance is in `fusion/provenance.csv`. `_id` is the metacritic id if present, else sales, else dbpedia.
  62 
  63 ## Known weaknesses
  64 - Teacher labels are LLM judgments. Editions, remasters, DLC and "Portable"/"HD" variants are ambiguous, and they are where most dbpedia disagreements sit.
  65 - dbpedia duplicate rows not chosen as the representative stay as singleton entities. This follows the one-record-per-source contract but inflates the entity count.
  66 - dbpedia platforms outside the taxonomy are kept in source spelling. The genre mapping is heuristic.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (27 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,title,target,name,1.0
   3 dbpedia,launch_yr,target,releaseYear,1.0
   4 dbpedia,studio,target,developer,1.0
   5 dbpedia,system,target,platform,1.0
   6 dbpedia,genre,target,genres,1.0
   7 dbpedia,franchise,target,series,1.0
   8 dbpedia,wiki_ref,target,id,1.0
   9 metacritic,game_title,target,name,1.0
  10 metacritic,year_published,target,releaseYear,1.0
  11 metacritic,made_by,target,developer,1.0
  12 metacritic,console,target,platform,1.0
  13 metacritic,genres,target,genres,1.0
  14 metacritic,press_rating,target,criticScore,1.0
  15 metacritic,player_rating,target,userScore,1.0
  16 metacritic,age_rating,target,ESRB,1.0
  17 metacritic,mc_id,target,id,1.0
  18 sales,prod_title,target,name,1.0
  19 sales,launch_dt,target,releaseYear,1.0
  20 sales,studio,target,developer,1.0
  21 sales,dist,target,publisher,1.0
  22 sales,hw,target,platform,1.0
  23 sales,genre,target,genres,1.0
  24 sales,press_score,target,criticScore,1.0
  25 sales,comm_rating,target,userScore,1.0
  26 sales,age_classification,target,ESRB,1.0
  27 sales,rec_id,target,id,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 5,
   3  "invocations_left": 7,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 2,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 1.0173,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 13.9827
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/3fa4b982eebf.json (28 lines)>>>
   1 {
   2  "id": "3fa4b982eebf",
   3  "left_csv": "work/lab/metacritic.csv",
   4  "right_csv": "work/lab/dbpedia_dedup.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "metacritic.npy",
   7  "right_emb": "dbpedia_dedup.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "name": "name",
  19   "platform": "platform",
  20   "releaseYear": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1000,
  25  "target_positives": 250,
  26  "faiss_k": 10,
  27  "run_name": "md2"
  28 }
<<<END FILE work/adl/requests/3fa4b982eebf.json>>>
<<<FILE work/adl/requests/7342322e59bd.json (30 lines)>>>
   1 {
   2  "id": "7342322e59bd",
   3  "left_csv": "work/lab/sales.csv",
   4  "right_csv": "work/lab/metacritic.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "metacritic.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "criticScore": "criticScore"
  16  },
  17  "right_schema_map": {
  18   "id": "record_id",
  19   "name": "name",
  20   "platform": "platform",
  21   "releaseYear": "releaseYear",
  22   "developer": "developer",
  23   "genres": "genres",
  24   "criticScore": "criticScore"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 400,
  28  "faiss_k": 20,
  29  "run_name": "sm"
  30 }
<<<END FILE work/adl/requests/7342322e59bd.json>>>
<<<FILE work/adl/requests/b2e96ad70b95.json (28 lines)>>>
   1 {
   2  "id": "b2e96ad70b95",
   3  "left_csv": "work/lab/sales.csv",
   4  "right_csv": "work/lab/dbpedia_dedup.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "dbpedia_dedup.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "name": "name",
  19   "platform": "platform",
  20   "releaseYear": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1000,
  25  "target_positives": 250,
  26  "faiss_k": 10,
  27  "run_name": "sd2"
  28 }
<<<END FILE work/adl/requests/b2e96ad70b95.json>>>
<<<FILE work/adl/requests/bbb3f0e6fd73.json (29 lines)>>>
   1 {
   2  "id": "bbb3f0e6fd73",
   3  "left_csv": "work/lab/sales.csv",
   4  "right_csv": "work/lab/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "criticScore": "criticScore"
  16  },
  17  "right_schema_map": {
  18   "id": "record_id",
  19   "name": "name",
  20   "platform": "platform",
  21   "releaseYear": "releaseYear",
  22   "developer": "developer",
  23   "genres": "genres"
  24  },
  25  "target_size": 1500,
  26  "target_positives": 400,
  27  "faiss_k": 20,
  28  "run_name": "sd"
  29 }
<<<END FILE work/adl/requests/bbb3f0e6fd73.json>>>
<<<FILE work/adl/requests/bd46c06aa3e3.json (29 lines)>>>
   1 {
   2  "id": "bd46c06aa3e3",
   3  "left_csv": "work/lab/metacritic.csv",
   4  "right_csv": "work/lab/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "metacritic.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "criticScore": "criticScore"
  16  },
  17  "right_schema_map": {
  18   "id": "record_id",
  19   "name": "name",
  20   "platform": "platform",
  21   "releaseYear": "releaseYear",
  22   "developer": "developer",
  23   "genres": "genres"
  24  },
  25  "target_size": 1500,
  26  "target_positives": 400,
  27  "faiss_k": 20,
  28  "run_name": "md"
  29 }
<<<END FILE work/adl/requests/bd46c06aa3e3.json>>>
<<<FILE work/adl/requests/be7050dee21b.json (29 lines)>>>
   1 {
   2  "id": "be7050dee21b",
   3  "left_csv": "work/lab/sales.csv",
   4  "right_csv": "work/lab/dbpedia_dedup.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "dbpedia_dedup.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "name": "name",
  19   "platform": "platform",
  20   "releaseYear": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "seed_size": 60,
  27  "faiss_k": 10,
  28  "run_name": "sd3"
  29 }
<<<END FILE work/adl/requests/be7050dee21b.json>>>
<<<FILE work/adl/requests/f1861bfedeef.json (29 lines)>>>
   1 {
   2  "id": "f1861bfedeef",
   3  "left_csv": "work/lab/metacritic.csv",
   4  "right_csv": "work/lab/dbpedia_dedup.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "metacritic.npy",
   7  "right_emb": "dbpedia_dedup.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "name": "name",
  19   "platform": "platform",
  20   "releaseYear": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "seed_size": 60,
  27  "faiss_k": 10,
  28  "run_name": "md3"
  29 }
<<<END FILE work/adl/requests/f1861bfedeef.json>>>
<<<FILE work/adl/responses/3fa4b982eebf.json (52 lines)>>>
   1 {
   2  "id": "3fa4b982eebf",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md2-3fa4b982eebf/labels_final.csv",
   6  "n_labeled": 2315,
   7  "n_positive": 245,
   8  "cost_usd": 0.21535752000000002,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/metacritic.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md2-3fa4b982eebf/left_full.npy",
  13    "n_rows": 20494,
  14    "id_column": "record_id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia_dedup.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md2-3fa4b982eebf/right_full.npy",
  19    "n_rows": 14967,
  20    "id_column": "record_id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 20494,
  26   "n_left_kept": 16608,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.81
  29  },
  30  "label_composition": {
  31   "n_positives": 245,
  32   "agreement": {
  33    "name": 0.17142857142857143,
  34    "developer": 0.551440329218107,
  35    "releaseYear": 0.6008230452674898,
  36    "genres": 0.6610878661087866,
  37    "platform": 1.0
  38   }
  39  },
  40  "note": "label composition (n=245 positives scored): attribute agreement name 17%, developer 55%, releaseYear 60%, genres 66%, platform 100%",
  41  "invocation": 2,
  42  "quota": {
  43   "invocations_used": 3,
  44   "invocations_left": 9,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 2,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.6393,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.3607
  51  }
  52 }
<<<END FILE work/adl/responses/3fa4b982eebf.json>>>
<<<FILE work/adl/responses/7342322e59bd.json (56 lines)>>>
   1 {
   2  "id": "7342322e59bd",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sm-7342322e59bd/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.14334082,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/sales.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sm-7342322e59bd/left_full.npy",
  13    "n_rows": 7877,
  14    "id_column": "record_id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/metacritic.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sm-7342322e59bd/right_full.npy",
  19    "n_rows": 20494,
  20    "id_column": "record_id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 7877,
  26   "n_left_kept": 7794,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.989
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement genres 59%, developer 60%, name 69%, releaseYear 80%, criticScore 90%, platform 100%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "genres": 0.5882352941176471,
  38    "developer": 0.6,
  39    "name": 0.688,
  40    "releaseYear": 0.7973333333333333,
  41    "criticScore": 0.904,
  42    "platform": 1.0
  43   }
  44  },
  45  "invocation": 1,
  46  "quota": {
  47   "invocations_used": 3,
  48   "invocations_left": 9,
  49   "max_invocations": 12,
  50   "quota_refunds_used": 0,
  51   "max_quota_refunds": 3,
  52   "teacher_spend_usd": 0.1433,
  53   "max_teacher_usd": 15.0,
  54   "teacher_usd_left": 14.8567
  55  }
  56 }
<<<END FILE work/adl/responses/7342322e59bd.json>>>
<<<FILE work/adl/responses/b2e96ad70b95.json (52 lines)>>>
   1 {
   2  "id": "b2e96ad70b95",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd2-b2e96ad70b95/labels_final.csv",
   6  "n_labeled": 2007,
   7  "n_positive": 240,
   8  "cost_usd": 0.18103736,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/sales.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd2-b2e96ad70b95/left_full.npy",
  13    "n_rows": 7877,
  14    "id_column": "record_id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia_dedup.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd2-b2e96ad70b95/right_full.npy",
  19    "n_rows": 14967,
  20    "id_column": "record_id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 7877,
  26   "n_left_kept": 7426,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.943
  29  },
  30  "label_composition": {
  31   "n_positives": 240,
  32   "agreement": {
  33    "developer": 0.38197424892703863,
  34    "name": 0.43333333333333335,
  35    "releaseYear": 0.5932203389830508,
  36    "genres": 0.7347826086956522,
  37    "platform": 1.0
  38   }
  39  },
  40  "note": "label composition (n=240 positives scored): attribute agreement developer 38%, name 43%, releaseYear 59%, genres 73%, platform 100%",
  41  "invocation": 3,
  42  "quota": {
  43   "invocations_used": 3,
  44   "invocations_left": 9,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 2,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.4239,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.5761
  51  }
  52 }
<<<END FILE work/adl/responses/b2e96ad70b95.json>>>
<<<FILE work/adl/responses/bbb3f0e6fd73.json (39 lines)>>>
   1 {
   2  "id": "bbb3f0e6fd73",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/sales.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd-bbb3f0e6fd73/left_full.npy",
  12    "n_rows": 7877,
  13    "id_column": "record_id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd-bbb3f0e6fd73/right_full.npy",
  18    "n_rows": 46580,
  19    "id_column": "record_id"
  20   }
  21  },
  22  "cost_usd": 0.048951,
  23  "clamped": {
  24   "target_positives": 375
  25  },
  26  "note": "target_positives clamped 400->375",
  27  "quota_refunded": true,
  28  "invocation": 3,
  29  "quota": {
  30   "invocations_used": 2,
  31   "invocations_left": 10,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 1,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.1923,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 14.8077
  38  }
  39 }
<<<END FILE work/adl/responses/bbb3f0e6fd73.json>>>
<<<FILE work/adl/responses/bd46c06aa3e3.json (39 lines)>>>
   1 {
   2  "id": "bd46c06aa3e3",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/metacritic.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md-bd46c06aa3e3/left_full.npy",
  12    "n_rows": 20494,
  13    "id_column": "record_id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md-bd46c06aa3e3/right_full.npy",
  18    "n_rows": 46580,
  19    "id_column": "record_id"
  20   }
  21  },
  22  "cost_usd": 0.050611,
  23  "clamped": {
  24   "target_positives": 375
  25  },
  26  "note": "target_positives clamped 400->375",
  27  "quota_refunded": true,
  28  "invocation": 2,
  29  "quota": {
  30   "invocations_used": 1,
  31   "invocations_left": 11,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 2,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.2429,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 14.7571
  38  }
  39 }
<<<END FILE work/adl/responses/bd46c06aa3e3.json>>>
<<<FILE work/adl/responses/be7050dee21b.json (52 lines)>>>
   1 {
   2  "id": "be7050dee21b",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd3-be7050dee21b/labels_final.csv",
   6  "n_labeled": 1953,
   7  "n_positive": 290,
   8  "cost_usd": 0.16875068000000001,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/sales.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd3-be7050dee21b/left_full.npy",
  13    "n_rows": 7877,
  14    "id_column": "record_id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia_dedup.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sd3-be7050dee21b/right_full.npy",
  19    "n_rows": 14967,
  20    "id_column": "record_id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 7877,
  26   "n_left_kept": 7426,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.943
  29  },
  30  "label_composition": {
  31   "n_positives": 290,
  32   "agreement": {
  33    "developer": 0.21014492753623187,
  34    "genres": 0.36363636363636365,
  35    "name": 0.6620689655172414,
  36    "releaseYear": 0.7439446366782007,
  37    "platform": 1.0
  38   }
  39  },
  40  "note": "label composition (n=290 positives scored): attribute agreement developer 21%, genres 36%, name 66%, releaseYear 74%, platform 100%",
  41  "invocation": 4,
  42  "quota": {
  43   "invocations_used": 5,
  44   "invocations_left": 7,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 2,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.808,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.192
  51  }
  52 }
<<<END FILE work/adl/responses/be7050dee21b.json>>>
<<<FILE work/adl/responses/f1861bfedeef.json (52 lines)>>>
   1 {
   2  "id": "f1861bfedeef",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md3-f1861bfedeef/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.20930098000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/metacritic.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md3-f1861bfedeef/left_full.npy",
  13    "n_rows": 20494,
  14    "id_column": "record_id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/lab/dbpedia_dedup.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/md3-f1861bfedeef/right_full.npy",
  19    "n_rows": 14967,
  20    "id_column": "record_id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 20494,
  26   "n_left_kept": 16608,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.81
  29  },
  30  "label_composition": {
  31   "n_positives": 300,
  32   "agreement": {
  33    "name": 0.2833333333333333,
  34    "developer": 0.5033783783783784,
  35    "releaseYear": 0.5400696864111498,
  36    "genres": 0.5902777777777778,
  37    "platform": 1.0
  38   }
  39  },
  40  "note": "label composition (n=300 positives scored): attribute agreement name 28%, developer 50%, releaseYear 54%, genres 59%, platform 100%",
  41  "invocation": 5,
  42  "quota": {
  43   "invocations_used": 5,
  44   "invocations_left": 7,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 2,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 1.0173,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 13.9827
  51  }
  52 }
<<<END FILE work/adl/responses/f1861bfedeef.json>>>
<<<FILE work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same video game on the same platform.
<<<END FILE work/adl/runs/md-bd46c06aa3e3/entity_definition.txt>>>
<<<FILE work/adl/runs/md-bd46c06aa3e3/left_schema_map.json (1 line)>>>
   1 {"id": "record_id", "name": "name", "platform": "platform", "releaseYear": "releaseYear", "developer": "developer", "genres": "genres", "criticScore": "criticScore"}
<<<END FILE work/adl/runs/md-bd46c06aa3e3/left_schema_map.json>>>
<<<FILE work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (1 line)>>>
   1 {"id": "record_id", "name": "name", "platform": "platform", "releaseYear": "releaseYear", "developer": "developer", "genres": "genres"}
<<<END FILE work/adl/runs/md-bd46c06aa3e3/right_schema_map.json>>>
<<<FILE work/adl/runs/md-bd46c06aa3e3/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 718,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 45,
  10   "queries_with_matches": 21,
  11   "token_usage": {
  12     "prompt_tokens": 172473,
  13     "completion_tokens": 94517,
  14     "total_tokens": 266990,
  15     "seed_prompt_tokens": 172473,
  16     "seed_completion_tokens": 94517,
  17     "seed_total_tokens": 266990,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/md-bd46c06aa3e3/run_state.json>>>
<<<FILE work/adl/runs/md2-3fa4b982eebf/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2315,
   4   "final_pos": 245,
   5   "final_neg": 2070,
   6   "token_usage": {
   7     "prompt_tokens": 576416,
   8     "completion_tokens": 480926,
   9     "total_tokens": 1057342,
  10     "seed_prompt_tokens": 104742,
  11     "seed_completion_tokens": 67526,
  12     "seed_total_tokens": 172268,
  13     "active_prompt_tokens": 471674,
  14     "active_completion_tokens": 413400,
  15     "active_total_tokens": 885074
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 576416,
  21     "completion_tokens": 480926,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/md2-3fa4b982eebf/run_state.json>>>
<<<FILE work/adl/runs/md2-3fa4b982eebf/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2315,
   6   "final_pos": 245,
   7   "final_neg": 2070,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 16608,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 10,
  16     "faiss_top_k": 8,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 166080,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 166080,
  22     "unique_pairs_after_cap": 166080,
  23     "source_pair_dedup_before": 166080,
  24     "source_pair_dedup_after": 166080,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 576416,
  31     "completion_tokens": 480926,
  32     "total_tokens": 1057342,
  33     "seed_prompt_tokens": 104742,
  34     "seed_completion_tokens": 67526,
  35     "seed_total_tokens": 172268,
  36     "active_prompt_tokens": 471674,
  37     "active_completion_tokens": 413400,
  38     "active_total_tokens": 885074
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 576416,
  44     "completion_tokens": 480926,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/md2-3fa4b982eebf/summary.json>>>
<<<FILE work/adl/runs/md3-f1861bfedeef/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 543811,
   8     "completion_tokens": 475598,
   9     "total_tokens": 1019409,
  10     "seed_prompt_tokens": 104049,
  11     "seed_completion_tokens": 71762,
  12     "seed_total_tokens": 175811,
  13     "active_prompt_tokens": 439762,
  14     "active_completion_tokens": 403836,
  15     "active_total_tokens": 843598
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 543811,
  21     "completion_tokens": 475598,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/md3-f1861bfedeef/run_state.json>>>
<<<FILE work/adl/runs/md3-f1861bfedeef/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 60,
   3   "seed_pos": 30,
   4   "seed_neg": 30,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 16608,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 10,
  16     "faiss_top_k": 8,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 166080,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 166080,
  22     "unique_pairs_after_cap": 166080,
  23     "source_pair_dedup_before": 166080,
  24     "source_pair_dedup_after": 166080,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 543811,
  31     "completion_tokens": 475598,
  32     "total_tokens": 1019409,
  33     "seed_prompt_tokens": 104049,
  34     "seed_completion_tokens": 71762,
  35     "seed_total_tokens": 175811,
  36     "active_prompt_tokens": 439762,
  37     "active_completion_tokens": 403836,
  38     "active_total_tokens": 843598
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 543811,
  44     "completion_tokens": 475598,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/md3-f1861bfedeef/summary.json>>>
<<<FILE work/adl/runs/sd-bbb3f0e6fd73/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 660,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 46,
  10   "queries_with_matches": 25,
  11   "token_usage": {
  12     "prompt_tokens": 156658,
  13     "completion_tokens": 96496,
  14     "total_tokens": 253154,
  15     "seed_prompt_tokens": 156658,
  16     "seed_completion_tokens": 96496,
  17     "seed_total_tokens": 253154,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/sd-bbb3f0e6fd73/run_state.json>>>
<<<FILE work/adl/runs/sd2-b2e96ad70b95/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2007,
   4   "final_pos": 240,
   5   "final_neg": 1767,
   6   "token_usage": {
   7     "prompt_tokens": 476146,
   8     "completion_tokens": 408489,
   9     "total_tokens": 884635,
  10     "seed_prompt_tokens": 73794,
  11     "seed_completion_tokens": 46462,
  12     "seed_total_tokens": 120256,
  13     "active_prompt_tokens": 402352,
  14     "active_completion_tokens": 362027,
  15     "active_total_tokens": 764379
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 476146,
  21     "completion_tokens": 408489,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/sd2-b2e96ad70b95/run_state.json>>>
<<<FILE work/adl/runs/sd2-b2e96ad70b95/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2007,
   6   "final_pos": 240,
   7   "final_neg": 1767,
   8   "target_total": 1000,
   9   "target_pos": 250,
  10   "target_neg": 750,
  11   "faiss": {
  12     "faiss_queries": 7426,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 10,
  16     "faiss_top_k": 8,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 74260,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 74260,
  22     "unique_pairs_after_cap": 74260,
  23     "source_pair_dedup_before": 74260,
  24     "source_pair_dedup_after": 74260,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 476146,
  31     "completion_tokens": 408489,
  32     "total_tokens": 884635,
  33     "seed_prompt_tokens": 73794,
  34     "seed_completion_tokens": 46462,
  35     "seed_total_tokens": 120256,
  36     "active_prompt_tokens": 402352,
  37     "active_completion_tokens": 362027,
  38     "active_total_tokens": 764379
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 476146,
  44     "completion_tokens": 408489,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/sd2-b2e96ad70b95/summary.json>>>
<<<FILE work/adl/runs/sd3-be7050dee21b/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1953,
   4   "final_pos": 290,
   5   "final_neg": 1663,
   6   "token_usage": {
   7     "prompt_tokens": 473374,
   8     "completion_tokens": 365994,
   9     "total_tokens": 839368,
  10     "seed_prompt_tokens": 72864,
  11     "seed_completion_tokens": 50038,
  12     "seed_total_tokens": 122902,
  13     "active_prompt_tokens": 400510,
  14     "active_completion_tokens": 315956,
  15     "active_total_tokens": 716466
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 473374,
  21     "completion_tokens": 365994,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/sd3-be7050dee21b/run_state.json>>>
<<<FILE work/adl/runs/sd3-be7050dee21b/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 60,
   3   "seed_pos": 30,
   4   "seed_neg": 30,
   5   "final_total": 1953,
   6   "final_pos": 290,
   7   "final_neg": 1663,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 7426,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 10,
  16     "faiss_top_k": 8,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 74260,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 74260,
  22     "unique_pairs_after_cap": 74260,
  23     "source_pair_dedup_before": 74260,
  24     "source_pair_dedup_after": 74260,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 473374,
  31     "completion_tokens": 365994,
  32     "total_tokens": 839368,
  33     "seed_prompt_tokens": 72864,
  34     "seed_completion_tokens": 50038,
  35     "seed_total_tokens": 122902,
  36     "active_prompt_tokens": 400510,
  37     "active_completion_tokens": 315956,
  38     "active_total_tokens": 716466
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 473374,
  44     "completion_tokens": 365994,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/sd3-be7050dee21b/summary.json>>>
<<<FILE work/adl/runs/sm-7342322e59bd/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 412747,
   8     "completion_tokens": 305558,
   9     "total_tokens": 718305,
  10     "seed_prompt_tokens": 72000,
  11     "seed_completion_tokens": 40631,
  12     "seed_total_tokens": 112631,
  13     "active_prompt_tokens": 340747,
  14     "active_completion_tokens": 264927,
  15     "active_total_tokens": 605674
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 412747,
  21     "completion_tokens": 305558,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/sm-7342322e59bd/run_state.json>>>
<<<FILE work/adl/runs/sm-7342322e59bd/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 375,
   7   "final_neg": 1125,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 7794,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 155880,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 155880,
  22     "unique_pairs_after_cap": 155880,
  23     "source_pair_dedup_before": 155880,
  24     "source_pair_dedup_after": 155880,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 412747,
  31     "completion_tokens": 305558,
  32     "total_tokens": 718305,
  33     "seed_prompt_tokens": 72000,
  34     "seed_completion_tokens": 40631,
  35     "seed_total_tokens": 112631,
  36     "active_prompt_tokens": 340747,
  37     "active_completion_tokens": 264927,
  38     "active_total_tokens": 605674
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 412747,
  44     "completion_tokens": 305558,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/sm-7342322e59bd/summary.json>>>
<<<FILE work/embed_cost.jsonl (4 lines)>>>
   1 {"ts": 1795711690.384673, "out": "dbpedia.npy", "n": 46580, "tokens": 623014, "cost_usd": 0.01246}
   2 {"ts": 1795711713.408411, "out": "metacritic.npy", "n": 20494, "tokens": 296244, "cost_usd": 0.005925}
   3 {"ts": 1795711723.8817952, "out": "sales.npy", "n": 7877, "tokens": 111718, "cost_usd": 0.002234}
   4 {"ts": 1795727618.8305674, "out": "dbpedia_dedup.npy", "n": 14967, "tokens": 236715, "cost_usd": 0.004734}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/lab/req_md.log (2 lines)>>>
   1 labeling request bd46c06aa3e3 submitted; waiting for the harness…
   2 request bd46c06aa3e3 is still running harness-side. Wait again with `python scripts/adl_label.py --wait bd46c06aa3e3`; the response will appear at work/adl/responses/bd46c06aa3e3.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/lab/req_md.log>>>
<<<FILE work/lab/req_sd.log (2 lines)>>>
   1 labeling request bbb3f0e6fd73 submitted; waiting for the harness…
   2 request bbb3f0e6fd73 is still running harness-side. Wait again with `python scripts/adl_label.py --wait bbb3f0e6fd73`; the response will appear at work/adl/responses/bbb3f0e6fd73.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/lab/req_sd.log>>>
<<<FILE work/taxonomy_coverage.csv (10 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 dbpedia,platform,46170,38292,7878,0.8294
   3 dbpedia,genres,46364,44792,1572,0.9661
   4 dbpedia,ESRB,0,0,0,
   5 metacritic,platform,20494,20494,0,1.0
   6 metacritic,genres,20494,20086,408,0.9801
   7 metacritic,ESRB,18218,18218,0,1.0
   8 sales,platform,7877,7877,0,1.0
   9 sales,genres,7877,7373,504,0.936
  10 sales,ESRB,7877,7877,0,1.0
<<<END FILE work/taxonomy_coverage.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 5,803,543 bytes; CSV, 205,771 data rows; header: id1,id2
submission/correspondences.csv: 697,769 bytes; CSV, 18,952 data rows; header: id1,id2,score
submission/fused.csv: 6,433,962 bytes; CSV, 59,875 data rows; header: _id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/fusion/provenance.csv: 15,779,532 bytes; CSV, 386,692 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 7,954,215 bytes; CSV, 205,771 data rows; header: id1,id2,score,decision
submission/membership.csv: 2,833,501 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 4,703,098 bytes; CSV, 46,580 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/metacritic.csv: 2,268,232 bytes; CSV, 20,494 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/sales.csv: 879,610 bytes; CSV, 7,877 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/adl/runs/md-bd46c06aa3e3/faiss_candidates.csv: 22,231,883 bytes; CSV, 345,920 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/md-bd46c06aa3e3/left_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/md-bd46c06aa3e3/prefiltered_left.csv: 1,690,457 bytes; CSV, 17,296 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/adl/runs/md-bd46c06aa3e3/prefiltered_left.npy: 17,711,232 bytes; binary (.npy), not opened
work/adl/runs/md-bd46c06aa3e3/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/md-bd46c06aa3e3/seed_labels.csv: 7,799 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/md-bd46c06aa3e3/seed_labels_internal.csv: 4,742 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/md2-3fa4b982eebf/active_labels_latest.csv: 258,886 bytes; CSV, 2,315 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/md2-3fa4b982eebf/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/md2-3fa4b982eebf/faiss_candidates.csv: 10,585,162 bytes; CSV, 166,080 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/md2-3fa4b982eebf/labels_final.csv: 258,886 bytes; the same bytes as work/adl/runs/md2-3fa4b982eebf/active_labels_latest.csv (shown once)
work/adl/runs/md2-3fa4b982eebf/left_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/md2-3fa4b982eebf/left_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/md2-3fa4b982eebf/prefiltered_left.csv: 1,623,832 bytes; CSV, 16,608 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/adl/runs/md2-3fa4b982eebf/prefiltered_left.npy: 17,006,720 bytes; binary (.npy), not opened
work/adl/runs/md2-3fa4b982eebf/right_full.npy: 15,326,336 bytes; binary (.npy), not opened
work/adl/runs/md2-3fa4b982eebf/right_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/md2-3fa4b982eebf/seed_labels.csv: 7,691 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/md2-3fa4b982eebf/seed_labels_internal.csv: 4,672 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/md3-f1861bfedeef/active_labels_latest.csv: 237,495 bytes; CSV, 2,114 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/md3-f1861bfedeef/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/md3-f1861bfedeef/faiss_candidates.csv: 10,585,162 bytes; the same bytes as work/adl/runs/md2-3fa4b982eebf/faiss_candidates.csv (shown once)
work/adl/runs/md3-f1861bfedeef/labels_final.csv: 168,254 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/md3-f1861bfedeef/left_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/md3-f1861bfedeef/left_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/md3-f1861bfedeef/prefiltered_left.csv: 1,623,832 bytes; the same bytes as work/adl/runs/md2-3fa4b982eebf/prefiltered_left.csv (shown once)
work/adl/runs/md3-f1861bfedeef/prefiltered_left.npy: 17,006,720 bytes; binary (.npy), not opened
work/adl/runs/md3-f1861bfedeef/right_full.npy: 15,326,336 bytes; binary (.npy), not opened
work/adl/runs/md3-f1861bfedeef/right_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/md3-f1861bfedeef/seed_labels.csv: 4,615 bytes; CSV, 60 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/md3-f1861bfedeef/seed_labels_internal.csv: 2,806 bytes; CSV, 60 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sd-bbb3f0e6fd73/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/sd-bbb3f0e6fd73/faiss_candidates.csv: 8,789,895 bytes; CSV, 151,100 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sd-bbb3f0e6fd73/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sd-bbb3f0e6fd73/left_schema_map.json: 165 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/left_schema_map.json (shown once)
work/adl/runs/sd-bbb3f0e6fd73/prefiltered_left.csv: 745,423 bytes; CSV, 7,555 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/adl/runs/sd-bbb3f0e6fd73/prefiltered_left.npy: 7,736,448 bytes; binary (.npy), not opened
work/adl/runs/sd-bbb3f0e6fd73/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/sd-bbb3f0e6fd73/right_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/sd-bbb3f0e6fd73/seed_labels.csv: 7,148 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sd-bbb3f0e6fd73/seed_labels_internal.csv: 4,676 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sd2-b2e96ad70b95/active_labels_latest.csv: 211,986 bytes; CSV, 2,007 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sd2-b2e96ad70b95/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/sd2-b2e96ad70b95/faiss_candidates.csv: 4,281,957 bytes; CSV, 74,260 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sd2-b2e96ad70b95/labels_final.csv: 211,986 bytes; the same bytes as work/adl/runs/sd2-b2e96ad70b95/active_labels_latest.csv (shown once)
work/adl/runs/sd2-b2e96ad70b95/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sd2-b2e96ad70b95/left_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/sd2-b2e96ad70b95/prefiltered_left.csv: 732,854 bytes; CSV, 7,426 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/adl/runs/sd2-b2e96ad70b95/prefiltered_left.npy: 7,604,352 bytes; binary (.npy), not opened
work/adl/runs/sd2-b2e96ad70b95/right_full.npy: 15,326,336 bytes; binary (.npy), not opened
work/adl/runs/sd2-b2e96ad70b95/right_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/sd2-b2e96ad70b95/seed_labels.csv: 7,095 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sd2-b2e96ad70b95/seed_labels_internal.csv: 4,626 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sd3-be7050dee21b/active_labels_latest.csv: 207,655 bytes; CSV, 1,953 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sd3-be7050dee21b/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/sd3-be7050dee21b/faiss_candidates.csv: 4,281,957 bytes; the same bytes as work/adl/runs/sd2-b2e96ad70b95/faiss_candidates.csv (shown once)
work/adl/runs/sd3-be7050dee21b/labels_final.csv: 207,655 bytes; the same bytes as work/adl/runs/sd3-be7050dee21b/active_labels_latest.csv (shown once)
work/adl/runs/sd3-be7050dee21b/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sd3-be7050dee21b/left_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/sd3-be7050dee21b/prefiltered_left.csv: 732,854 bytes; the same bytes as work/adl/runs/sd2-b2e96ad70b95/prefiltered_left.csv (shown once)
work/adl/runs/sd3-be7050dee21b/prefiltered_left.npy: 7,604,352 bytes; binary (.npy), not opened
work/adl/runs/sd3-be7050dee21b/right_full.npy: 15,326,336 bytes; binary (.npy), not opened
work/adl/runs/sd3-be7050dee21b/right_schema_map.json: 135 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/right_schema_map.json (shown once)
work/adl/runs/sd3-be7050dee21b/seed_labels.csv: 4,262 bytes; CSV, 60 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sd3-be7050dee21b/seed_labels_internal.csv: 2,779 bytes; CSV, 60 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sm-7342322e59bd/active_labels_latest.csv: 164,460 bytes; CSV, 1,528 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sm-7342322e59bd/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/entity_definition.txt (shown once)
work/adl/runs/sm-7342322e59bd/faiss_candidates.csv: 9,427,496 bytes; CSV, 155,880 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sm-7342322e59bd/labels_final.csv: 161,461 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sm-7342322e59bd/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sm-7342322e59bd/left_schema_map.json: 165 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/left_schema_map.json (shown once)
work/adl/runs/sm-7342322e59bd/prefiltered_left.csv: 768,952 bytes; CSV, 7,794 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/adl/runs/sm-7342322e59bd/prefiltered_left.npy: 7,981,184 bytes; binary (.npy), not opened
work/adl/runs/sm-7342322e59bd/right_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/sm-7342322e59bd/right_schema_map.json: 165 bytes; the same bytes as work/adl/runs/md-bd46c06aa3e3/left_schema_map.json (shown once)
work/adl/runs/sm-7342322e59bd/seed_labels.csv: 7,338 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sm-7342322e59bd/seed_labels_internal.csv: 4,603 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/emb/dbpedia.npy: 47,698,048 bytes; binary (.npy), not opened
work/emb/dbpedia_dedup.npy: 15,326,336 bytes; binary (.npy), not opened
work/emb/metacritic.npy: 20,985,984 bytes; binary (.npy), not opened
work/emb/sales.npy: 8,066,176 bytes; binary (.npy), not opened
work/lab/all_val.csv: 402,963 bytes; CSV, 3,711 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/dbpedia.csv: 4,004,065 bytes; CSV, 46,580 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/lab/dbpedia_dedup.csv: 1,362,858 bytes; CSV, 14,967 data rows; header: record_id,name,platform,releaseYear,developer,genres
work/lab/labels_md.csv: 258,886 bytes; the same bytes as work/adl/runs/md2-3fa4b982eebf/active_labels_latest.csv (shown once)
work/lab/labels_md3.csv: 168,254 bytes; the same bytes as work/adl/runs/md3-f1861bfedeef/labels_final.csv (shown once)
work/lab/labels_sd.csv: 211,986 bytes; the same bytes as work/adl/runs/sd2-b2e96ad70b95/active_labels_latest.csv (shown once)
work/lab/labels_sd3.csv: 207,655 bytes; the same bytes as work/adl/runs/sd3-be7050dee21b/active_labels_latest.csv (shown once)
work/lab/labels_sm.csv: 161,461 bytes; the same bytes as work/adl/runs/sm-7342322e59bd/labels_final.csv (shown once)
work/lab/md3_train.csv: 101,048 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/md3_val.csv: 67,289 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/md_train.csv: 155,383 bytes; CSV, 1,389 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/md_val.csv: 103,586 bytes; CSV, 926 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/metacritic.csv: 1,999,885 bytes; CSV, 20,494 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/lab/req_md2.log: 2,741 bytes; text, 57 lines
work/lab/req_md3.log: 2,741 bytes; text, 57 lines
work/lab/req_sd2.log: 2,721 bytes; text, 57 lines
work/lab/req_sd3.log: 2,728 bytes; text, 57 lines
work/lab/req_sm.log: 2,800 bytes; text, 61 lines
work/lab/sales.csv: 777,053 bytes; CSV, 7,877 data rows; header: record_id,name,platform,releaseYear,developer,publisher,genres,criticScore
work/lab/sd3_train.csv: 124,626 bytes; CSV, 1,171 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/sd3_val.csv: 83,112 bytes; CSV, 782 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/sd_train.csv: 127,279 bytes; CSV, 1,204 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/sd_val.csv: 84,790 bytes; CSV, 803 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/sm_train.csv: 97,026 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lab/sm_val.csv: 64,518 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/metrics_log.jsonl: 3,435 bytes; text, 2 lines
work/models/db.pkl: 12,310,323 bytes; binary (.pkl), not opened
work/models/sm.pkl: 304,141 bytes; binary (.pkl), not opened
work/state/features.csv: 49,169,672 bytes; CSV, 205,771 data rows; header: g1,g2,s1,s2,exact,jac,contain,ratio,tsort,partial,lendiff,num_mismatch,num_conflict,ydiff,dev,genre,ydiff_rec,dev_rec,emb,prefix,extra_a,extra_b,variant_extra,num_extra,csdiff,usdiff,rank_g1,gap_g1,rank_g2,gap_g2
work/state/group_pairs.csv: 9,381,343 bytes; CSV, 205,771 data rows; header: g1,g2,s1,s2
work/state/group_scored.csv: 16,478,687 bytes; CSV, 205,771 data rows; header: g1,g2,s1,s2,score,decision,ydiff_rec,dev_rec
work/state/groups.pkl: 4,619,766 bytes; binary (.pkl), not opened
work/state/norm_dbpedia.csv: 6,505,313 bytes; CSV, 46,580 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,source,raw_platform,key
work/state/norm_metacritic.csv: 3,064,689 bytes; CSV, 20,494 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,source,raw_platform,key
work/state/norm_sales.csv: 1,151,221 bytes; CSV, 7,877 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,source,raw_platform,key