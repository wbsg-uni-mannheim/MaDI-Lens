import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from resolve import *
names=json.load(open(ROOT/'work/feature_names.json'));d=np.load(ROOT/'work/candidate_features.npz');X=d['X'];pairs=d['pairs'];rows=json.load(open(ROOT/'work/normalized.json'))
def col(k):return X[:,names.index(k)]
score=np.minimum(.9,np.maximum(col('wordcos'),col('charcos'))*.85)
strong=(col('model_number_eq')==1)|(col('codes_mpn_title')==1)|(col('codes_mpn_url')==1)
score[strong]=.98
exact=(col('title_eq')==1)&(col('storage_gb_eq')!=0)&(col('vram_gb_eq')!=0)
score[exact]=.99
for k in ['product_type','storage_gb','vram_gb','chipset_name']:
 score[col(k+'_eq')==0]*=.1
resolve(rows,pairs,score,.95)
(ROOT/'submission/report.md').write_text('# Product integration — interim revision\n\nSchema: explicit semantic field maps. Normalization: canonical brands, taxonomies, unit conversions. Blocking: union of word, character, embedding neighbors and structured keys. Matching: conservative exact-identifier baseline while six teacher labeling jobs run. Clustering: specification-constrained graph merges; all unmatched records retained. Fusion: deterministic supported-value votes with cell provenance. This report and all artifacts will be replaced by the final trained revision.\n')
