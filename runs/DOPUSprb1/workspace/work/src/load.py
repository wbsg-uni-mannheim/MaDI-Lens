import json, os
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'task', 'input')
TARGET = ["id","brand","title","description","price","priceCurrency","url","model","model_number","product_type",
 "chipset_name","vram_gb","storage_gb","read_speed_mb_s","write_speed_mb_s","bus_type","interface_type",
 "width_mm","length_mm","height_mm","weight_g","storage_connection_type","memory_type","color","form_factor"]
SOURCES = ["dataset_1","dataset_2","dataset_3","dataset_4"]
def load_raw(src):
    return json.load(open(os.path.join(BASE,'data',src+'.json')))
def columns(src):
    return list(load_raw(src)[0].keys())
def mapping(src):
    return dict(zip(columns(src), TARGET))
def load(src):
    m = mapping(src)
    return [{m[k]: v for k, v in r.items()} for r in load_raw(src)]
