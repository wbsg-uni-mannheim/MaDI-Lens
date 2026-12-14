#!/usr/bin/env python3
"""Apply source-only identity review of the saved refined-model candidates."""
import csv
import sys
from pathlib import Path
W=Path(__file__).resolve().parent
sys.path.insert(0,str(W))
import pipeline as p
review={int(r['index']):r for r in csv.DictReader((W/'final_identity_review.csv').open())}
rejected={
0:'Discovery Digital Networks is a network division, not all Discovery Communications.',
2:'Spencer retail chain and Spencer Gifts are different retailers; common first name is insufficient.',
5:'Suntory Beverage and Food is a separately reported operating member, not the whole Suntory group.',
10:'Individual email consultancy Jonathan Brambles is not the Brambles logistics company.',
16:'Named Santander Consumer Finance regional business is not the parent Santander group.',
17:'Citibank operating bank is not its Citigroup parent.',
28:'Hyundai Development and Hyundai Engineering are different group companies.',
32:'Disney Parks and Resorts is a business division, not the Walt Disney parent.',
37:'Etisalat Egypt is the Egyptian subsidiary, not the UAE parent.',
39:'Telstra 24x7 names a support service, not the company as a whole.',
43:'Telstra 24x7 names a support service, not the company as a whole.',
48:'Intesa Sanpaolo Help names the support operation rather than the whole bank.',
53:'King Fook and Chow Tai Fook Jewellery have different identifying names; distinct jewelers.',
57:'Lotte Department Store is one retail business, not all of Lotte Shopping.',
61:'QNB and Doha Bank are distinct banks sharing a headquarters city.',
70:'Teradata International is a qualified international entity; not interchangeable with the listed company.',
75:'China Minmetals parent and Minmetals Development listed subsidiary are distinct entities.',
77:'Sumitomo Mitsui Banking is not the Sumitomo trading corporation identified by the Forbes URI.',
80:'Petronas Dagangan is a separately reported operating subsidiary, not the Petronas parent.',
85:'Fuji Electric France explicitly identifies a regional company rather than the Japanese parent.',
87:'Nidec-Shimpo America explicitly identifies a different regional operating company.',
88:'Balfour Beatty Construction is the US construction business, not the UK parent.',
93:'Aareal Estate is not the same individually reported business as Aareal Bank.',
97:'Motorola Mobility founded 2011 is a spin-off business, not the Motorola profile founded 1928.',
104:'Symphony Infospace India and Symphony Teleca have different identifying corporate names.',
107:'The Eden Prairie store is a part of the wider Jerrys Foods company.',
112:'Mizuho Trust and Banking is not the Mizuho Financial parent.',
116:'Canada Bread Foodservice is a named division rather than the whole Canada Bread company.',
117:'Wirsol Solar UK explicitly identifies a regional operation rather than the German parent.',
119:'Linde Services Group is a named services business, not all of the Linde Group.',
121:'Canadian Safeway operation is not the US parent company.',
123:'Disney ABC Domestic Television is not the whole Disney ABC Television Group.',
126:'Wheelock Properties Singapore is not its Hong Kong parent Wheelock and Co.',
128:'South African General Motors profile is regional, not the US listed global parent.',
129:'South African General Motors profile is regional, not the US listed global parent.',
132:'GlaxoSmithKline Pharmaceuticals India is a separate company from the UK parent.',
142:'Jordans cereal business is not the entire combined Jordans and Ryvita business.',
143:'Gas Natural Fenosa Telecomunicaciones is a telecom subsidiary, not the energy company.',
154:'Kirin Brewery operating company is distinct from Kirin Holdings.',
163:'Southern California Edison utility is not the Edison International parent.',
170:'Ericsson Mobile Platforms is a named division, not the whole Ericsson company.',
171:'Kyocera Fineceramics is a qualified operating business, not the whole Kyocera parent.',
172:'Siemens Mobile is a business division, not the whole Siemens company.',
182:'Carlisle Building is a named building business, not all Carlisle Companies.',
185:'DONG Energy UK explicitly identifies a regional operation rather than the Danish parent.',
188:'UK Vertex profile is located in Abingdon, distinct from the listed US company; regional profile.',
190:'New Gold and Goldcorp are different identifying corporate names, not aliases.',
194:'Emirates Telecommunications and Emirates Integrated Telecom are distinct UAE operators.',
197:'Walt Disney Studios Motion Pictures is a distribution operation within Walt Disney Studios.',
199:'Historical Fenosa power company is not the entire later Gas Natural Fenosa combination.',
209:'Sears retailer is not the Sears Holdings parent holding company.',
210:'Named local LKQ Rt 16 used-parts operation is not the entire LKQ company.',
212:'Essar Communications Holdings is one group member, not the whole Essar Group.',
213:'Guangzhou Automobile Industry Group parent is distinct from Guangzhou Automobile Group listed company.',
218:'Ansaldo STS Malaysia explicitly identifies a regional operation rather than the Italian company.',
227:'Verizon New Jersey regional company founded 1904 is distinct from Verizon founded 1991.',
234:'SoftBank Capital is an investment subsidiary rather than the whole Softbank parent.',
247:'The explicitly original Viacom company is not the later listed Viacom company.',
249:'Binani Zinc founded 1967 is a group member, not Binani Industries founded 1872.',
254:'Fresenius Helios is one operating group member rather than all Fresenius.',
270:'Carrefour Market is a retail format/brand, not the whole Carrefour company.',
279:'Sany Heavy Industry listed operating company is not the entire Sany group.',
281:'China National Materials Group parent is distinct from its listed China National Materials company.',
300:'Duke Power is an operating utility rather than the whole Duke Energy company.',
303:'BAE Electronics Intelligence and Support is a named division, not the BAE Systems profile.',
312:'Gas Natural Fenosa Telecomunicaciones is a telecom subsidiary, not the energy parent.',
317:'Duke Power is an operating utility rather than the whole Duke Energy company.',
318:'The explicitly original Viacom company is not the later Viacom profile.',
319:'The explicitly original Viacom company is not the later Viacom profile.',
332:'Entel PCS mobile operating business is distinct from the Entel parent; founding dates differ.',
448:'Umbro USA explicitly identifies a regional operation rather than the UK company.',
}
rows=list(csv.DictReader((W/'analyst_judgments.csv').open()))
existing={tuple(sorted((r['id1'],r['id2']))):r for r in rows}
for index,reason in rejected.items():
    r=review[index]
    pair=tuple(sorted((r['id1'],r['id2'])))
    if pair in existing:
        assert existing[pair]['label']=='0', (index,r)
        continue
    out={'id1':r['id1'],'id2':r['id2'],'label':'0','name1':r['name1'],'name2':r['name2'],'reason':reason}
    rows.append(out)
    existing[pair]=out
p.write_csv(W/'pair_overrides.csv',['id1','id2','label','name1','name2','reason'],rows)
print('Final analyst judgments',len(rows),'review additions',len(rows)-334)
