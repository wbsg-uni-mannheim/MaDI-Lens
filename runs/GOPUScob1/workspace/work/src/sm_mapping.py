import pandas as pd, os
M = [('dbpedia','entity_uri','id',1.0),('dbpedia','org_name','name',1.0),('dbpedia','established','founded',1.0),('dbpedia','nation','country',0.95),
 ('dbpedia','headquarters','city',0.9),('dbpedia','sector','industry',0.9),('dbpedia','keypeople_name','keypeople',0.9),
 ('dbpedia','total_assets_val','assets',1.0),('dbpedia','annual_income','revenue',0.8),
 ('forbes','forbes_url','id',1.0),('forbes','company','name',1.0),('forbes','region','country',1.0),('forbes','business_segment','industry',0.9),
 ('forbes','asset_value','assets',1.0),('forbes','sales_figure','revenue',1.0),
 ('fullcontact','Attribute_1','id',1.0),('fullcontact','Attribute_2','name',1.0),('fullcontact','Attribute_3','country',1.0),
 ('fullcontact','Attribute_4','city',1.0),('fullcontact','Attribute_5','keypeople',0.9),('fullcontact','Attribute_6','founded',1.0)]
df = pd.DataFrame([(s, c, 'companies', t, sc) for s, c, t, sc in M], columns=['source_dataset','source_column','target_dataset','target_column','score'])
os.makedirs('submission', exist_ok=True); df.to_csv('submission/sm_mapping.csv.tmp', index=False); os.replace('submission/sm_mapping.csv.tmp', 'submission/sm_mapping.csv')
