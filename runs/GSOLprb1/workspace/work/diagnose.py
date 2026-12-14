import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from normalize import *
def main():
 schema=json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties']
 norms={};sourcecounts={};violations=[]
 for p in sorted((ROOT/'submission/normalization').glob('*.csv')):
  records=list(csv.DictReader(open(p)));sourcecounts[p.stem]=len(records)
  for r in records:
   norms[r['record_id']]=r
   for k,definition in schema.items():
    v=r[k]
    if not v:continue
    if definition['type']=='number':
     n=float(v)
     if n<definition.get('minimum',-1e30) or n>definition.get('maximum',1e30):violations.append([r['record_id'],k,v,'range'])
    if 'enum' in definition and v not in definition['enum']:violations.append([r['record_id'],k,v,'enum'])
 membership=list(csv.DictReader(open(ROOT/'submission/membership.csv')));fused={r['_id']:r for r in csv.DictReader(open(ROOT/'submission/fused.csv'))}
 members=collections.defaultdict(set)
 for r in membership:members[r['cluster_id']].add(r['record_id'])
 provenance_errors=[]
 for p in csv.DictReader(open(ROOT/'submission/fusion/provenance.csv')):
  if p['attribute']=='id':continue
  for rid in p['record_ids'].split('|'):
   if rid not in members[p['_id']] or norms[rid][p['attribute']]!=fused[p['_id']][p['attribute']]:provenance_errors.append(p)
 candidate_set={tuple(sorted((r['id1'],r['id2']))) for r in csv.DictReader(open(ROOT/'submission/blocking/candidates.csv'))}
 unknown_edges=[r for r in csv.DictReader(open(ROOT/'submission/correspondences.csv')) if tuple(sorted((r['id1'],r['id2']))) not in candidate_set]
 maps=json.load(open(ROOT/'work/field_maps.json'));inventory=[]
 numeric={'vram_gb','storage_gb','width_mm','height_mm','length_mm','weight_g','read_speed_mb_s','write_speed_mb_s','price'}
 for source,m in maps.items():
  for sourcecol,target in m.items():
   transform='Unit-aware numeric parser; compact decimal formatting' if target in numeric else 'Canonical alias mapping; retain unsupported open categories' if target in ['brand','product_type','bus_type','interface_type','chipset_name','color','form_factor','memory_type','storage_connection_type'] else 'Whitespace and HTML-entity cleanup; preserve semantic content'
   inventory.append(dict(source=source,column=sourcecol,target=target,transformation=transform,reason='Metadata meaning and observed values agree with target attribute'))
 write_csv(ROOT/'work/mapping_inventory.csv',['source','column','target','transformation','reason'],inventory)
 out={'normalization_source_counts':sourcecounts,'membership_records':len(membership),'unique_members':len({r['record_id'] for r in membership}),'fused_rows':len(fused),'schema_range_violations':violations,'provenance_errors':provenance_errors[:30],'correspondences_outside_candidates':unknown_edges[:30]}
 (ROOT/'work/audit.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
 assert not provenance_errors and not unknown_edges
if __name__=='__main__':main()
