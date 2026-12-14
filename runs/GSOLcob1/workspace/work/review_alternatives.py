#!/usr/bin/env python3
"""Save the final inspection of competing edges and exposed subsidiary matches."""
import csv
from pathlib import Path
import sys
W=Path(__file__).resolve().parent
ROOT=W.parent
sys.path.insert(0,str(W))
import pipeline as p
lookup={r['record_id']:r for path in (ROOT/'submission/normalization').glob('*.csv') for r in csv.DictReader(path.open())}
rows=list(csv.DictReader((W/'pair_overrides.csv').open()))
by_pair={tuple(sorted((r['id1'],r['id2']))):r for r in rows}
added=[]
def judge(a,b,label,reason):
    pair=tuple(sorted((a,b)))
    if pair in by_pair:
        assert by_pair[pair]['label']==str(label),pair
        return
    row={'id1':a,'id2':b,'label':str(label),'name1':lookup[a]['name'],'name2':lookup[b]['name'],'reason':reason}
    rows.append(row); added.append(row); by_pair[pair]=row

skip={
    ('http://www.forbes.com/companies/merck-co/','fullcontact_504'),
    ("http://dbpedia.org/resource/Macy's",'http://www.forbes.com/companies/macys/'),
    ('http://dbpedia.org/resource/Royal_District_Nursing_Service_(South_Australia)','fullcontact_1690'),
    ('http://www.forbes.com/companies/holcim/','fullcontact_470'),
    ('http://dbpedia.org/resource/Katha_Books','fullcontact_1473'),
    ('http://www.forbes.com/companies/actavis/','fullcontact_74'),
    ('http://www.forbes.com/companies/actavis/','fullcontact_75'),
    ('http://dbpedia.org/resource/Philadelphia_Media_Network','fullcontact_1154'),
}
for r in csv.DictReader((W/'clustering_rejected.csv').open()):
    a,b=r['id1'],r['id2']
    if (a,b) not in skip:
        judge(a,b,0,'Inspected competing edge: distinct identifying company names, separately reported group member, or regional/business part rather than the parent company.')

extra=[
('http://dbpedia.org/resource/ABC_Studios','fullcontact_1372','ABC Studios is one production studio, not the whole Disney ABC Television Group.'),
('http://dbpedia.org/resource/BAE_Systems_Electronics_Intelligence_&_Support','http://www.forbes.com/companies/bae-systems/','Named BAE business division is not the UK listed parent.'),
('http://dbpedia.org/resource/Carrefour_Express','http://www.forbes.com/companies/carrefour/','Carrefour Express is a retail format/brand, not the whole Carrefour company.'),
('http://dbpedia.org/resource/Ericsson_Mobile_Communications','http://www.forbes.com/companies/ericsson/','Ericsson Mobile Communications is a named business part, not the whole company.'),
('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','http://www.forbes.com/companies/viacom/','Viacom international Americas media networks is a regional business, not the parent company.'),
('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','fullcontact_794','Viacom international Americas media networks is a regional business, not the parent company.'),
('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','fullcontact_1295','Viacom international Americas media networks is a regional business, not the parent company.'),
('http://dbpedia.org/resource/Walt_Disney_Studios_Motion_Pictures','fullcontact_846','Walt Disney Studios Motion Pictures distribution business is not the parent Walt Disney company.'),
('http://www.forbes.com/companies/merck/','fullcontact_504','German Merck Forbes identity is not US Merck and Company, Kenilworth, founded 1891; US parent has its own merck-co listing.'),
('fullcontact_504','fullcontact_923','US Merck and Company, Kenilworth, is distinct from German Merck Group, Darmstadt; cannot-link for duplicate-profile clustering.'),
('http://dbpedia.org/resource/Philadelphia_Media_Holdings','fullcontact_1154','Philadelphia Media Holdings (2006) and the explicitly named Philadelphia Media Network successor (2010) are distinct reported companies.'),
]
for a,b,reason in extra:judge(a,b,0,reason)
judge('http://www.forbes.com/companies/merck-co/','fullcontact_504',1,'Explicit US Merck and Company name, Kenilworth location and 1891 founding identify the US merck-co listing, not German Merck.')
judge('http://dbpedia.org/resource/Philadelphia_Media_Network','fullcontact_1154',1,'Exact Philadelphia Media Network identifying name with appended publication brands; same Philadelphia location.')
p.write_csv(W/'alternative_judgments.csv',['id1','id2','label','name1','name2','reason'],added)
p.write_csv(W/'pair_overrides.csv',['id1','id2','label','name1','name2','reason'],rows)
print('Added alternative judgments',len(added),'total',len(rows))
