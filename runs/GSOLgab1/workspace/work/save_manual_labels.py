import json,csv
from pathlib import Path
root=Path(__file__).resolve().parents[1]
review=json.loads((root/'work/review_pairs.json').read_text())
aliases=json.loads((root/'work/review_aliases.json').read_text())
positive_ids={1214501,796153,792059,187087,187952,650289,1184411,196779,568845,270954,440769}
labels={}
for row in review[:270]:
 labels[(row[1],row[2])]=int(row[0] in positive_ids)
positive_aliases=[1,2,3,4,15,17,18,19,20,23,27,28,33,34,40,41,43,48,51,53,59,60,61,67,71,85,87,89,93,94,95,96,98,100,101,104,105,107,108,113,129,130,134,137,143,144,145,146]
for i in positive_aliases:
 row=aliases[i];labels[(row[1],row[2])]=1
accepted=json.loads((root/'work/accepted_review.json').read_text())
negative_rows=[0,2,4,5,6,11,16,18,19,22,25,31,32,33,42,47,49,50,54,57,58,60,63,64,69,72,73,74,83,84,85,86,87,88,92,99,104,106,110,115,116,118,119,131,139,143,144]
positive_rows=[1,3,7,9,10,12,13,14,15,20,21,23,24,26,27,28,29,30,34,35,36,37,40,41,43,44,45,46,48,51,52,55,56,59,61,62,65,66,68,70,71,75,76,77,78,79,81,82,89,90,91,93,94,95,96,97,98,100,101,102,105,108,109,111,112,113,114,117,121,122,123,125,126,127,128,129,130,132,133,134,135,136,137,138,140,141,142,145,146,148,149]
for judgment,indices in [(0,negative_rows),(1,positive_rows)]:
 for i in indices:
  row=accepted[i];labels[(row[0],row[1])]=judgment
boundary=json.loads((root/'work/boundary_review.json').read_text())
for judgment,indices in [(0,[2,4,5,6,9,13,15,17,20,21,25,26,30,31,33,36,43,44,46,47,50,54,59,62,63,64]),(1,[0,1,3,7,8,10,11,12,14,16,18,19,22,23,27,28,29,32,34,35,37,38,39,40,41,42,45,48,51,52,53,55,56,57,58,60,61])]:
 for i in indices:
  row=boundary[i];labels[(row[0],row[1])]=judgment
p=root/'work/manual_labels.csv'
with p.open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['id1','id2','label']);w.writerows((a,b,y) for (a,b),y in labels.items())
(root/'work/manual_label_notes.md').write_text('These labels are our own manual judgments, not ground truth. We reviewed the first 270 unique high-title-similarity, compatible-platform, close-year/studio candidates shown in review_pairs.json; nearly all are distinct numeric sequels/annual releases. Positive exceptions have spelling differences, optional series numbering, or platform-specific port naming. We additionally selected clear spelling/branding/port aliases from review_aliases.json. Ambiguous expansion and same-platform special-edition pairs were not added from the alias review. A second review inspected the first 150 weakest accepted title pairs in accepted_review.json, adding clear ports/branding/regional aliases as positives and sequels, expansions, compilations, and individual episodes versus complete seasons as negatives; uncertain special editions and combined-version articles were left unlabeled. A further 65-pair boundary review in boundary_review.json added clear regional/port positives and unrelated-title, expansion, and sequel negatives; the two uncertain cases were left unlabeled. The final training script splits teacher and manual labels together into disjoint query-title groups; weak labels enter training only, and reviewed exceptions exclude held-out titles.\n')
print('Saved',len(labels),'own manually reviewed labels, positives',sum(labels.values()))
