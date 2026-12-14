import pandas as pd
C=['id','brand','title','description','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','memory_type','color','form_factor']
for i in range(1,5):
    d=pd.read_pickle(f'work/src/dataset_{i}.pkl')[C].copy()
    d['description']=d.description.fillna('').astype(str).str.slice(0,400)
    d.to_csv(f'work/lab/d{i}.csv',index=False)
