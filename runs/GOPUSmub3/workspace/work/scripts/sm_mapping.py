"""Stage: schema matching (rule-based from metadata descriptions + value inspection)."""
import pandas as pd, os
from normalize import MAP
rows = [(s, col, 'target', t, 1.0) for s, mp in MAP.items() for t, col in mp.items() if t != 'record_id']
rows += [(s, mp['record_id'], 'target', 'id', 1.0) for s, mp in MAP.items()]
os.makedirs('submission', exist_ok=True)
pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']).to_csv('submission/sm_mapping.csv.tmp', index=False)
os.replace('submission/sm_mapping.csv.tmp', 'submission/sm_mapping.csv')
