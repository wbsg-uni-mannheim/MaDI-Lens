import subprocess,concurrent.futures,json,pathlib,time
P='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
root=pathlib.Path(__file__).resolve().parents[1]
cols=list(json.load(open(root/'task/input/schemamatching/target_schema.json'))['properties'])
sm=json.dumps({x:x for x in cols})
def run(pair):
 a,b=pair
 while not (root/f'work/emb/dataset_{b}.npy').exists():time.sleep(3)
 cmd=[P,'-I','scripts/adl_label.py','--left-csv',f'work/dataset_{a}_raw.csv','--right-csv',f'work/dataset_{b}_raw.csv','--embeddings-dir','work/emb','--left-emb',f'dataset_{a}.npy','--right-emb',f'dataset_{b}.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1500','--target-positives','300','--faiss-k','50','--seed-size','150','--seed-positives','30','--run-name',f'products_{a}_{b}']
 with open(root/f'work/labels_{a}_{b}.log','w') as f: return subprocess.run(cmd,cwd=root,stdout=f,stderr=subprocess.STDOUT).returncode
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:print(list(ex.map(run,[(2,1),(3,1),(4,1),(3,2),(4,2),(4,3)])))
