import re

def compact(s):return re.sub(r'[^a-z0-9]','',s.lower())
def pnkey(s):
 s=s.lower().strip().lstrip('~')
 s=re.sub(r'/(ww|am|eu)$','',s)
 if s.startswith('mz-'):s=re.sub(r'bw$','b',s)
 s=re.sub(r'-wesn$|-eesn$','',s)
 s=s.replace('ph-gtx1660s-06g','ph-gtx1660s-o6g')
 s=re.sub(r'\s+1\.0$','',s)
 return compact(s)

def family(r):
 t=r['product_type'];b=r['brand'];s=(r['title']+' '+r['model']).lower().replace('™','').replace('®','')
 c=compact(s)
 if t=='GPU':return ''
 if t=='SSD':
  patterns={
   'Samsung':[r'(850|860|870|960|970)\s*(evo\s*(?:plus|\+)?|pro|qvo)',r'(evo|pro|qvo)\s*(850|860|870|960|970)',r'(pm\s*883)',r'(t[57])\s*(touch)?'],
   'Kingston':[r'(kc\s*\d{3,4}|a\s*[24]000?|uv\s*500|dc\s*450r|dc\s*500[rm]?)',r'(savage\s*exo)'],
   'HyperX':[r'(savage\s*exo)'],
   'Crucial':[r'(mx\s*\d{3}|p[125]|x8)',r'(7300\s*pro)'],
   'Micron':[r'(1300|5200\s*eco|5300\s*pro|7300\s*pro|p1)'],
   'Intel':[r'(p4800x|905p|s45[01]0|s4610|p4510|660p|665p)'],
   'ADATA':[r'(sx\s*8200\s*pro|sx\s*6000(?:np)?\s*(?:pro|lite)|s40g|su800|sc680|sd700)',r'(s11\s*pro|s50|s5)'],
   'Corsair':[r'(mp\s*510b?|mp\s*600)'],
   'Seagate':[r'(ironwolf|firecuda|barracuda)\s*(110|120|510|520|q1|fast|gaming)?',r'(nytro)\s*(xf1230|1351|1551|1000)?',r'(one\s*touch)'],
   'Patriot':[r'(vpn100|vp4100|burst)'],
   'Western Digital':[r'(sn\s*500|sn\s*550|sn\s*750)',r'(my\s*passport|mypassp\.?)\s*(go)?',r'(blue|green|red|black)'],
   'Gigabyte':[r'(aorus)\s*(rgb)?'],
   'Silicon Power':[r'(a55|a80|p34a80)'],
   'SanDisk':[r'(extreme)\s*(pro)?'],
   'Team Group':[r'(l3\s*evo|mp34)'],
   'Transcend':[r'(230s?|220s?)'],
   'LaCie':[r'(rugged)\s*(ssd)?\s*(pro)?',r'(portable)'],
   'Intenso':[r'(high)'], 'PNY':[r'(cs900)']}
  for p in patterns.get(b,[]):
   m=re.search(p,s)
   if m:
    f=compact(m[0]);f=f.replace('p34a80','a80').replace('extremepro','extremepro').replace('mypassp','mypassport') if 'mypassport' not in f else f
    f=f.replace('sx6000np','sx6000')
    if b=='Samsung':
     rev=re.fullmatch(r'(evo|pro|qvo)(\d+)',f)
     if rev:f=rev[2]+rev[1]
    if b=='Transcend':f=f.rstrip('s')
    if b=='Western Digital':
     if f=='black':f='sn750'
     if f=='blue' and 'nvme' in c:f='sn550' if '550' in c else 'sn500'
    if b=='Gigabyte' and f=='aorus':f+='gen4' if '4.0' in s or 'gen4' in c else ''
    return f
  if b=='Gigabyte':return 'nvme' if 'nvme' in s else 'sata'
 if t=='HDD':
  if b=='ADATA':
   m=re.search(r'(hv620s|hd830)',s)
   if m:return m[1]
  if b=='Maxtor' or 'm3 portable' in s:return 'm3portable'
  for p in [r'(ironwolf)\s*(pro)?',r'(skyhawk)\s*(ai)?',r'(exos)\s*(x\s*\d+|[57]e\d+)?',r'(barracuda)\s*(pro)?',r'(firecuda)',r'(constellation)\s*(es\.?\s*[23]?)?',r'(enterprise\s*capacity)',r'(red)\s*(pro|plus)?',r'(purple)',r'(gold)',r'(blue)',r'(black)',r'(green)',r'(my\s*passport)\s*(ultra|go)?',r'(elements)',r'(expansion)\s*(desktop|portable)?',r'(backup\s*plus)\s*(hub|slim|portable)?',r'(one\s*touch)',r'(p300|x300|n300|l200)',r'(rugged)\s*(mini|raid\s*pro)?',r'(canvio)\s*(basics|advance|ready)?',r'(storejet)\s*(\d+)?']:
   m=re.search(p,s)
   if m:return compact(m[0])
 if t=='USB_STICK':
  for p in [r'(uv\s*\d+|s102\s*pro|c008)',r'(dt\s*(?:100\s*g3|se9\s*g2|se9|ig4|50|70|80|106|20|mc3|eg2|duo3c|duo3|lpg3|vp30))',r'(data\s*travell?er)\s*(100\s*g3|se9\s*g2|se9|g4|50|70|80|106|20|micro\s*duo\s*3c|duo\s*3c|micro\s*duo|duo\s*3|locker\+?\s*g3|elite\s*g2|vault|privacy\s*vault|micro\s*3\.1|micro)',r'(ultra\s*dual\s*drive\s*go|ultra\s*fit|ultra\s*flair|extreme\s*go|cruzer\s*blade|cruzer\s*glide|cruzer\s*force|ixpand)\s*(?:flash\s*drive\s*)?(go)?',r'(cz\s*(?:430|800|73|48|50|60|71))',r'(bar\s*plus)',r'(u202)',r'(jumpdrive\s*s57)',r'(flash\s*voyager)\s*(slider\s*x1|v2)?',r'(xporter)']:
   m=re.search(p,s)
   if m:
    f=compact(m[0]);f=f.replace('datatraveller','datatraveler').replace('datatraveler','dt')
    aliases={'dtg4':'dtig4','dt100':'dt100g3','dtmicroduo3c':'dtduo3c','dtduo3c':'dtduo3c','dtmicroduo':'dtduo3','dtduo3':'dtduo3','dtlockerg3':'dtlpg3','dteliteg2':'dteg2','dtvault':'dtvp30','dtprivacyvault':'dtvp30','dtmicro31':'dtmc3','dtmicro':'dtmc3','cz430':'ultrafit','cz800':'extremego','cz73':'ultraflair','cz48':'ultra','cz50':'cruzerblade','cz60':'cruzerglide','cz71':'cruzerforce','ixpandflashdrive':'ixpand','ixpandflashdrivego':'ixpandgo'}
    return aliases.get(f,f)
  if 'ultra' in s:return 'ultra'
 return ''

def gpu_features(r):
 s=(r['title']+' '+r['model']+' '+r['model_number']).lower().replace('™','').replace('®','');c=compact(s);b=r['brand']
 # Product names and explicit part numbers distinguish board, cooler and clock variants.
 tokens=[]
 groups={
 'ASUS': [('strix',['strix']),('dual',['dual']),('phoenix',['phoenix','phgt']),('tuf3',['tuf3']),('tuf',['tuf']),('turbo',['turbo'])],
 'Gigabyte':[('aoruswater',['aorusxtremewater','aoruswater','aoruswb']),('aorus',['aorus']),('gaming',['gaming']),('windforce',['windforce','wf2','wf3']),('eagle',['eagle']),('turbo',['turbo']),('itx',['itx','miniitx','ixoc']),('lowprofile',['lowprofile','4gl','2gl']),('silent',['silent','sl2gl'])],
 'MSI':[('gamingxtrio',['gamingxtrio']),('gamingx',['gamingx']),('gaming',['gaming']),('mech',['mech']),('evoke',['evoke']),('ventusxs',['ventusxs']),('ventus',['ventus']),('armor',['armor']),('aeroitx',['aeroitx']),('aero',['aero']),('4gt',['4gt']),('lp',['lowprofile','lpoc','lp'])],
 'Zotac':[('amp',['amp']),('twinfan',['twinfan']),('min i',['mini']),('triplefan',['triplefan'])],
 'EVGA':[('ftw3ultra',['ftw3ultra']),('ftw3',['ftw3']),('xcultra',['xcultra']),('xcblack',['xcblack']),('xc',['xc']),('scultra',['scultra']),('sc',['1030sc','scgaming']),('black',['black'])],
 'Sapphire':[('nitro',['nitro']),('pulse',['pulse'])],
 'Palit':[('gamerock',['gamerock']),('gamingpro',['gamingpro']),('dual',['dual']),('stormx',['stormx']),('jetstream',['jetstream'])],
 'PowerColor':[('reddragon',['reddragon']),('reddevil',['reddevil'])],
 'XFX':[('fatboy',['fatboy']),('gtsxxx',['gtsxxx','gtsxx']),('rsxxx',['rsxxx'])],
 'PNY':[('xlr8',['xlr8']),('dvi',['dvi'])],
 }
 line=''
 for name,terms in groups.get(b,[]):
  if any(x in c for x in terms):line=name;break
 edition=''
 if b=='ASUS':
  if 'advanced' in s or re.search(r'[- ]a\d+g',s):edition='advanced'
  elif re.search(r'\boc\b|overclock|[- ]o\d+g|boost',s):edition='oc'
  else:edition='base'
 elif b in ['Gigabyte','MSI','Zotac','Palit','EVGA']:
  edition='oc' if re.search(r'\boc\b|overclock|gamingoc|wf[23]oc|ixoc|\doc',s) else 'base'
 if b=='ASUS' and line=='phoenix':line='ph'
 flags=[]
 if b=='ASUS':
  for name in ['evo','v2','csm']:
   if name in c:flags.append(name)
  if re.search(r'\b4h\b|4\s*(?:x\s*)?hdmi',s):flags.append('4h')
 if b=='Sapphire' and re.search(r'\bse\b|special edition',s):flags.append('se')
 if b=='Gigabyte' and 'water' in s:
  line='aoruswater';flags.append('wb' if re.search(r'\bwb\b|waterblock',s) else 'water')
 if b=='Gigabyte' and 'mini' in s and not line:line='itx'
 if b=='Zotac' and 'extreme' in s:flags.append('extreme')
 return line,edition,','.join(flags)
