#!/usr/bin/env python3
"""Save analyst judgments from the initial source-only candidate review.

These are our own judgments, not external truth and not teacher validation labels.
The review set consists of the strongest unmerged lexical candidate for a Forbes
record in the initial baseline. Entity boundaries follow the task definition.
"""
import csv
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
W=ROOT/'work'
review=list(csv.DictReader((W/'initial_review_forbes_dbpedia.csv').open()))
selected=[r for r in review if r['rank']=='1' and r['clustered']=='0' and float(r['score'])>.65]
assert len(selected)==294, 'The initial review artifact must not be replaced before this script runs.'
# Unambiguous spelling/abbreviation/official-name variants inspected by the analyst.
positive={0,1,5,6,7,8,9,10,11,13,15,17,21,23,24,26,29,30,33,43,50,65,71,72,100,129,144,146,152,167,174,188,249}
judgments=[]
for i,r in enumerate(selected):
    y=int(i in positive)
    reason='Same company: transparent spelling, acronym expansion or official-name variant' if y else 'Different individually reported company, group member, subsidiary, brand or name lookalike'
    judgments.append(dict(id1=r['id1'],id2=r['id2'],label=y,reason=reason,name1=r['name1'],name2=r['name2']))
# Additional clearly contradicted baseline merges, identified from all member fields.
manual_negatives=[
 ('db:GE_Energy','fb:oge-energy','Different company name; energy lookalike'),
 ('db:REWE_Group','fb:rwe-group','Retail group versus electric utility'),
 ('db:S_Group','fc:1301','S Group versus S3 Group'),
 ('db:Alfa_Group','fb:alfa','Russian investment group versus Mexican industrial company'),
 ('db:Crown_International','fb:crown-holdings','Audio equipment versus packaging'),
 ('db:Crown_International','fc:241','Crown International is not Crown Holding'),
 ('db:China_Railway_Corporation','fb:china-railway-group','Railway operator versus separately reported construction group'),
 ('db:China_State_Construction_International_Holdings','fb:china-state-construction','International listed group member versus overall construction company'),
 ('db:Deutsch_Group','fc:1485','US advertising company versus French connector company'),
 ("db:K's_Holdings_Corporation",'fb:k-plus-s','Japanese retailer versus chemical company'),
 ('db:Metro_AG','fb:metro-inc','German retailer versus Canadian retailer'),
 ('db:Metro_Inc.','fb:metro-group','Canadian retailer versus German retailer'),
 ('db:Metro_Inc.','fc:507','Canadian Metro versus German Metro Group'),
 ('db:Orient_Group','fb:orient','Chinese conglomerate versus Japanese consumer finance'),
 ('db:Popular_Holdings','fb:popular','Singapore bookseller versus financial institution'),
 ('db:Sampo_Corporation','fb:sampo','Taiwanese corporation versus Finnish insurance company'),
 ('db:Sampo_Corporation','fc:641','Taiwanese Sampo Corporation is not Sampo plc'),
 ('db:Toho','fb:toho-holdings','Film company versus pharmaceutical company'),
 ('db:Viacom_International','fb:viacom','Group subsidiary is not listed Viacom parent'),
 ('db:Viacom_International','fc:794','Group subsidiary is not Viacom Inc.'),
 ('db:Viacom_International','fc:1295','Group subsidiary is not Viacom Inc.'),
 ('fb:merck-co','fc:923','US Merck versus separately reported German Merck'),
 ('fb:heineken-holding','fc:741','Listed holding company is not the operating company'),
 ('fb:itochu','fc:434','ITOCHU International is a regional group member'),
 ('db:Bayer_Corporation','fb:bayer','US subsidiary with 1954 founding is not global Bayer'),
 ('db:Bayer_Corporation','fc:139','1954 US subsidiary versus 1863 German company'),
 ('db:EDF_Incorporated','fb:edf','US EDF Incorporated versus French electric utility'),
 ('db:EDF_Incorporated','fc:281','US EDF Incorporated versus French electric utility'),
 ('db:Maxis','fb:maxis','US game company versus Malaysian telecom company'),
 ('fb:icbc','fc:408','Chinese bank versus Canadian ICBC'),
 ('db:BBMG','fc:1','Chinese company versus Brooklyn profile with a different founder'),
 ('fb:bbmg','fc:1','Chinese materials company versus Brooklyn profile'),
 ('db:CSR_Corporation_Limited','fc:242','Chinese railway company versus UK CSR'),
 ('fb:csr','fc:242','Chinese railway company versus UK CSR'),
 ('db:Novatek','fc:549','Russian oil and gas company versus US Provo profile'),
 ('fb:novatek','fc:549','Russian oil and gas company versus US Provo profile'),
 ('fb:industrial-bank','fc:415','Chinese bank versus Washington bank'),
 ('fb:pandora','fc:573','Danish consumer goods company versus Oakland profile'),
 ('db:Globus_(company)','fc:966','Swiss retailer versus German retailer'),
 ('fb:bae-systems','fc:127','US BAE Systems Inc. subsidiary versus UK global company')
]
def resolve(x):
    prefix,value=x.split(':',1)
    return {'db':'http://dbpedia.org/resource/','fb':'http://www.forbes.com/companies/','fc':'fullcontact_'}[prefix]+value+('/' if prefix=='fb' else '')
for a,b,reason in manual_negatives:
    judgments.append(dict(id1=resolve(a),id2=resolve(b),label=0,reason=reason,name1='',name2=''))
ids={}
for s,c in [('dbpedia','entity_uri'),('forbes','forbes_url'),('fullcontact','Attribute_1')]:
    for row in csv.DictReader((ROOT/'task/input/data'/f'{s}.csv').open()): ids[row[c]]=row
for r in judgments:
    assert r['id1'] in ids,r['id1']
    assert r['id2'] in ids,r['id2']
# A repeated pair must have one consistent judgment.
unique={}
for r in judgments:
    pair=tuple(sorted((r['id1'],r['id2'])))
    if pair in unique: assert unique[pair]['label']==r['label'],pair
    unique[pair]=r
path=W/'analyst_judgments.csv'
with path.open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=['id1','id2','label','reason','name1','name2'])
    writer.writeheader(); writer.writerows(unique.values())
print('Saved',len(unique),'analyst judgments to',path)
