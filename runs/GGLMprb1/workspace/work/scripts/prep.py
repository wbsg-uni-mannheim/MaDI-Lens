import json, csv
BASE='task/input/data/'
FIELDS=['brand','title','desc','price','currency','url','model','mpn','cat','chip','vram','cap','rd','wr','bus','iface','w','l','h','wt','conn','mem','color','ff']
SRC = {
 1: {'id':'id','brand':'manufacturer','title':'product_name','desc':'product_description','price':'list_price','currency':'currency_code','url':'product_url','model':'model_name','mpn':'manufacturer_part_number','cat':'category','chip':'gpu_chipset','vram':'video_memory_gb','cap':'capacity_gb','rd':'sequential_read_mb_s','wr':'sequential_write_mb_s','bus':'bus_standard','iface':'interface','w':'width_millimeters','l':'length_millimeters','h':'height_millimeters','wt':'weight_grams','conn':'connector','mem':'memory_technology','color':'colour','ff':'form_factor'},
 2: {'id':'id','brand':'brandName','title':'name','desc':'descriptionText','price':'priceAmount','currency':'currency','url':'productUrl','model':'modelName','mpn':'mpn','cat':'productCategory','chip':'chipset','vram':'vramGb','cap':'capacityGb','rd':'readSpeedMbps','wr':'writeSpeedMbps','bus':'busType','iface':'interfaceType','w':'widthMm','l':'depthMm','h':'heightMm','wt':'weightG','conn':'connectionType','mem':'memoryType','color':'color','ff':'formFactor'},
 3: {'id':'id','brand':'Brand','title':'ProductTitle','desc':'Details','price':'Price','currency':'Currency','url':'Link','model':'Model','mpn':'PartNo','cat':'Type','chip':'Chipset','vram':'MemorySizeGB','cap':'CapacityGB','rd':'ReadMBs','wr':'WriteMBs','bus':'Bus','iface':'Interface','w':'WidthMM','l':'LengthMM','h':'HeightMM','wt':'WeightG','conn':'Connector','mem':'MemoryType','color':'Colour','ff':'FormFactor'},
 4: {'id':'id','brand':'mfr','title':'name','desc':'desc','price':'amt','currency':'cur','url':'link','model':'mdl','mpn':'pn','cat':'cat','chip':'chip','vram':'vram','cap':'cap_gb','rd':'rd_mbs','wr':'wr_mbs','bus':'bus','iface':'iface','w':'w_mm','l':'l_mm','h':'h_mm','wt':'wt_g','conn':'conn','mem':'mem','color':'clr','ff':'ff'},
}
rows=[]
for ds in [1,2,3,4]:
    data=json.load(open(BASE+f'dataset_{ds}.json'))
    m=SRC[ds]
    for r in data:
        o={'source':f'dataset_{ds}','record_id':str(r['id'])}
        for k in FIELDS:
            o[k]=r.get(m[k])
        rows.append(o)
with open('work/unified.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['source','record_id']+FIELDS)
    w.writeheader(); w.writerows(rows)
print(len(rows))
from collections import Counter
cnt=Counter(); tot=Counter()
for r in rows:
    tot[r['source']]+=1
    for k in FIELDS:
        v=r[k]
        if v is not None and str(v).strip()!='': cnt[(r['source'],k)]+=1
for k in sorted(cnt): print(k, cnt[k], round(cnt[k]/tot[k[0]],2))
for s in tot: print('total', s, tot[s])
