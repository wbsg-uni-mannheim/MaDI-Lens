import json, csv, os, pandas as pd
T=['id','brand','title','description','price','priceCurrency','url','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','width_mm','length_mm','height_mm','weight_g','storage_connection_type','memory_type','color','form_factor']
B=os.path.dirname(os.path.abspath(__file__))+'/..'
rows=[]
for i in range(1,5):
    s=f'dataset_{i}'
    d=json.load(open(f'{B}/task/input/data/{s}.json'))
    cols=list(d[0].keys())
    assert len(cols)==len(T)
    m=dict(zip(cols,T))
    for c,t in m.items():
        if t!='id': rows.append((s,c,'target',t,1.0))
    df=pd.DataFrame(d).rename(columns=m)[T]
    df.to_pickle(f'{B}/work/src/{s}.pkl')
os.makedirs(f'{B}/submission',exist_ok=True)
pd.DataFrame(rows,columns=['source_dataset','source_column','target_dataset','target_column','score']).to_csv(f'{B}/submission/sm_mapping.csv.tmp',index=False)
os.replace(f'{B}/submission/sm_mapping.csv.tmp',f'{B}/submission/sm_mapping.csv')
