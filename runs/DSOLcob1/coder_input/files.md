The files of workspace/work/ and workspace/submission/ as the run left them (53 files; pylibs/, bin/ and __pycache__/ left out). 13 files follow in full, each line with its number; then one line of facts per other file (40).
<<<FILE work/rebuild.sh (7 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(cd "$(dirname "$0")/.." && pwd)"
   4 cd "$ROOT"
   5 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
   6 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py"
   7 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/verify.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/make_industry_overrides.py (74 lines)>>>
   1 import json,csv
   2 from pathlib import Path
   3 P=Path(__file__).resolve().parent
   4 # Human semantic judgments made from the supplied source labels and GICS vocabulary.
   5 groups={
   6 'Automobiles':'''Automotive industry|Bus manufacturing|Electric vehicle|Coachbuilder|Custom motorcycle|Motor vehicle|Motorcycle|Scooter (motorcycle)|Motorcycle helmet''',
   7 'Automobile Components':'''Aftermarket (automotive)|Automotive engineering|Automotive restoration|Friction''',
   8 'Diversified Telecommunication Services':'''Telecommunication|Telecommunications services|Telecommunications service|Communications in Pakistan|Telecommunications network|Telephony|Internet service provider|Internet access|Communication|Fixed–mobile convergence''',
   9 'IT Services':'''Information technology|Information and communications technology|Internet|Cloud computing|System integration|Business process management|Information technology management|Data center|Dedicated hosting service|Computer repair technician|Help desk|System administrator|Web design|Web development|Web 2.0|World Wide Web|Web service|Internet filtering|Directory service|Data recovery|Disaster recovery|Computer services''',
  10 'Insurance':'''Diversified Insurance|Health insurance|Life insurance|Insurance Brokers|Bond credit rating insurance''',
  11 'Aerospace & Defense':'''Firearm|Gun|Small arms|Ammunition|Weapon|Arms industry|Military|Aircraft|Airplane|Private spaceflight|Space tourism|Ultralight aviation|Espionage|Satellite|Moored balloon|Hot air balloon''',
  12 'Construction & Engineering':'''Construction|Construction management|Building|General contractor|Architectural firm|Architecture|Engineer|Civil engineering|Engineering, procurement and construction|Infrastructure|Landscape architecture''',
  13 'Financial Services':'''Finance|Financial institution|Financial management|BFSI|Holding company|Joint-stock company|Informal value transfer system|Postal savings system''',
  14 'Capital Markets':'''Investment Services|Investment|Investment banking|Investment company|Investment management|Wealth management|Private equity|Private equity firm|Venture capital|Asset management|Institutional investor|Hedge fund|Brokerage firm|Credit rating|Bond credit rating|Pension fund|Capital market|Stock market|Foreign exchange market|Derivatives market|Investing online|Impact investing''',
  15 'Electronic Equipment Instruments & Components':'''Technology|Electronics|High tech|Clean technology|Audio electronics|Nanotechnology|Amplifier|Optics|Loudspeaker|Professional audio|Scientific instrument|Digital signal processing|Display device|Clock|Radio-frequency identification|Instrumentation|Optoelectronics|Embedded system|Customer-premises equipment|Optical engineering|Optical imaging|Thin film''',
  16 'Machinery':'''Heavy Equipment|Other Industrial Equipment|Heavy equipment|Shipbuilding|Shipyard|List of boat builders|List of ship companies|Locomotive|Railcar|Railroad car|Rolling stock|Steam locomotive|Railway engineering|Concrete mixer|Fire apparatus|Lifting equipment|Elevator|Assembly line|Espresso machine|Power tool|Power transmission|Steam engine|Sewing machine|Machine tool|Machine (mechanical)|List of industrial processes|Rapid prototyping''',
  17 'Textiles Apparel & Luxury Goods':'''Watch|Watchmaker|Jewellery|Clockmaker|List of watch manufacturers|Medal|Outerwear|Headgear|Sportswear (activewear)|Uniform|Bespoke|Barefoot running|Hosiery|Jute|Carpet''',
  18 'Food Products':'''Confectionery|Chocolate|Chocolatier|Sugar|Xanthan gum|Ice cream|Tea|Bakery|Baking|Meat|Meat packing industry|Fish farming|Fishing|Fishing industry|Seafood|Aquaculture|Agriculture|Agribusiness|Organic farming|Ranch|Horticulture|Hydroponics|Floral industry|Food industry|Food processing|Food Processing|Food|Food and Beverage|Food and Drink|Canning|Caviar|Cooking oil|Energy bar|Maple syrup|Molasses|Local food|Nutrition|Health food|Hot sauce|Potato chip|Snack|Snack food|Dairy|Dairy product|Pet food|Cat food|Cereal|Cheese|Cheesemaking|Egg (food)|Baby food|Kashrut''',
  19 'Leisure Products':'''Bicycle|Bicycle industry|Cycling|Musical instrument|Keyboard instrument|Pipe organ|Collectable|Collectible miniatures game|Board game|Miniature wargaming|Role-playing game|Doll|Action figure|Educational toy|Toy|Golf equipment|Exercise equipment|Diving equipment|Playground|Rail transport modelling|Redemption game|Recreational vehicle|Travel trailer|Luxury yacht|Boat|Fishing lure|Hiking|Camping|Outdoor recreation|Winter sport|Skiing|Powersports|Extreme sport''',
  20 'Entertainment':'''Mixed martial arts|Video game industry|Video game|PC game|Mobile game|Video game development|Video game developer|Video game publisher|Massively multiplayer online role-playing game|Browser game|Online game|Vehicle simulation game|Arcade game|Computer animation|Computer-generated imagery|Flash animation|Film distributor|Film distribution|Film|Filmmaking|Film industry|Filmography|Production company|Music industry|Music|Popular music|Sound recording and reproduction|Recording|Remote recording|Music licensing|Sound|Theatre|Theatrical production|Professional wrestling|Sport management|Sports entertainment|Auto racing|Motorsport|Formula One|Kart racing|Sports agent|Talent agent|Talent manager|Special effect|Animation|Anime|Stop motion|Motion capture|Studio|Role-playing|Freestyle rap|Storytelling''',
  21 'Hotels Restaurants & Leisure':'''Sport|Sport industry|Physical fitness|Bowling|Health club|Amusement park|Recreation|Roller coaster|Nightclub|Horse racing|Bookmaker|Funeral hospitality|Travel|Travel agency|Travel website|Adventure travel|Gap year|Coffeehouse|Coffeehouse (disambiguation)|Motel|Hotel manager|Dormitory|Restaurant|Restaurants|Chinese cuisine|Italian cuisine|Fast food|Fast food restaurant|Fast casual restaurant|Types of restaurant|Take-out|Quick Service|Catering|Foodservice|Horeca|Delicatessen''',
  22 'Household Durables':'''Pottery|Furniture|Furniture & Fixtures|Kitchenware|Tableware|Cookware and bakeware|Home appliance|Household Appliances|Major appliance|Small appliance|Final good|Durable good|Cooler|Interior|Interior design''',
  23 'Air Freight & Logistics':'''Mail|Courier|Air Courier|Air charter|Cargo|Logistics|Freight transport|Supply chain|Supply chain management|Supply chain optimization|Fleet management''',
  24 'Broadline Retail':'''Retail|Department store|Department Stores|Discount Stores|Discount store|General line of merchandise|Online shopping|E-commerce|Internet & Catalog Retail|Online auction|Online marketplace|Comparison shopping website|Deal of the day|Commerce''',
  25 'Specialty Retail':'''Bookselling|Car dealership|Automobile repair shop|Hardware store|Home improvement|Home Improvement Retail|Floristry|Chain store|Recommerce|Computer & Electronics Retail|Apparel/Footwear Retail|Specialty Stores''',
  26 'Consumer Staples Distribution & Retail':'''Convenience store|Supermarket|Grocery store|Drug Retail|Food Retail|Food bank|Foodservice distributor|Health food store|Pharmacy|Merchandising''',
  27 'Media':'''Printing & Publishing|Publishing|Academic publishing|Electronic publishing|Stock photography|Stock footage|Book|Comics|Digital comic|Photo-book|Magazine|Newspaper|Almanac|Study guide|Historical document|Calendar|Guide book|Television|Television program|IPTV|Video|Video production|Video codec|Streaming media|Hybrid fibre-coaxial|Pay television|Broadcasting|Broadcast automation|Broadcasting of sports events|Broadcast syndication|Radio|Radio broadcasting|Public relations|Public affairs|Lobbying|Marketing|Marketing communications|Marketing board|Brand management|Branding agency|Advertising agency|Digital marketing|Direct marketing|Email marketing|Online advertising|Mobile advertising|Television advertisement|Interactive marketing|Digital signage|Public opinion|Opinion poll|Podcast|Web syndication|New media''',
  28 'Interactive Media & Services':'''Social media|Social network|Social networking service|Mobile social network|Microblogging|Web search engine|Video hosting service|Mobile search|Content creation|Interaction design|Dot-com company''',
  29 'Professional Services':'''Law|Arbitration|Accounting|Translation|Language interpretation|Legal outsourcing|Management consulting|Consultant|Market research|Marketing research|Research|Research and development|Applied research|Design|Human resources|Employment|Recruitment|Executive search|Training and development|Worker cooperative|Workforce management|Competitive intelligence|Market intelligence|Professional association|Professional services networks|Standards organization|Trade association|Academic conference|Genealogy|Information technology consulting''',
  30 'Commercial Services & Supplies':'''Waste management|Environmental & Waste|Recycling|Housekeeping|Maid service|Facility management|Environmental consulting|Environmental organization|Environmental planning|Environmental technology|Stationery|Office supplies|Business Products & Supplies|Business & Personal Services|Business service provider|Customer service|Contact centre (business)|Event planning|Trade fair|Exhibition|Franchising|Public toilet|Graphic arts|Photography|Printing|Digital printing|Screen printing|Printing press|Premedia|Movable type|Typewriter|Writing implement|E-card|Postage stamp|Nonprofit organization|Non-governmental organization|Government|Government procurement|Government procurement in the United States|Law enforcement|Law enforcement agency|Security|Security Systems|Security alarm|Security management|Closed-circuit television|Safe|Virtual office''',
  31 'Diversified Consumer Services':'''Education|For-profit education|E-learning|Executive education|Special education|Technology education|Vocational education|University|Academia|Funeral|Funeral director|Death care industry|Students' union|Service (economics)|Consumer service|Tertiary sector of the economy|Immigration|Faith|Christian ministry|Church planting|Children's rights|Citizen diplomacy|Sociology|Beauty salon|Art museum''',
  32 'Building Products':'''Bathroom|Door|Builders hardware|Architectural acoustics|Plumbing|Plumbing fixture|Pipe (fluid conveyance)|HVAC|Hydronics|Stained glass''',
  33 'Chemicals':'''Paint|Coating|Plastic|Natural rubber|Fine chemical|Aroma compound|Fertilizer|Agrochemical|Petrochemical|Chemical industry|Chemical substance|Nylon 6-6''',
  34 'Construction Materials':'''Glass construction|Concrete|Cement|Building material|Mosaic|Ceramic|Landscaping''',
  35 'Electrical Equipment':'''Battery (electricity)|Fuel cell|Flywheel energy storage|Lighting|Stage lighting|Electrochemistry|Electromechanics|Electrical equipment|Electrical engineering|Wind turbine''',
  36 'Oil Gas & Consumable Fuels':'''Energy|Energy industry|Energy development|Oil|Petroleum|Petroleum industry|Oil & Gas Operations|Natural resource|Fossil fuel|Liquid fuel|Liquefied petroleum gas|Liquefied natural gas|Propane|Heavy crude oil|Coal|Coal mining|Coal gas|Uranium mining|Nuclear fuel|Hydrocarbon|Hydrocarbon exploration|Oil refinery|Oil field|Pipeline transport|Biofuel''',
  37 'Energy Equipment & Services':'''Oil Services & Equipment|Drilling|List of oilfield service companies''',
  38 'Independent Power and Renewable Electricity Producers':'''Solar energy|Solar power|Renewable energy|Alternative energy|Wind power|Wind power industry|Photovoltaics|Low-carbon economy''',
  39 'Electric Utilities':'''Electricity|Electric power|Electric power industry|Electric utility|Electricity generation|Electric power distribution|Electric power transmission|Power station|Nuclear power|Hydroelectricity|Smart grid|Transmission system operator|Energy management|Energy management system|Efficient energy use|Utility''',
  40 'Multi-Utilities':'''Public utility|Diversified Utilities''',
  41 'Gas Utilities':'''Natural gas|Natural Gas Utilities|Gas''',
  42 'Transportation Infrastructure':'''Aircraft ground handling|Air traffic control|Airport|Port|Port authority|Port operator|Container terminal|Controlled-access highway|Toll road|Road|Bridge|Parking lot''',
  43 'Ground Transportation':'''Car rental|Carsharing|Bus|Coach (carriage)|Public transport bus service|Public transport|Rail transport|Rail freight transport|Rail transport operations|Private railway|Rail transport in New Zealand|Railroads|Trucking|Less than truckload shipping|Road transport|Rapid transit|Taxicab|Other Transportation|Transport''',
  44 'Marine Transportation':'''Ship transport|Ferry|Marine (ocean)|Ocean|Ship chandler|Containerization''',
  45 'Real Estate Management & Development':'''Real Estate|Real estate|Property|Property management|Property management services|Real estate broker|Estate agent|Land development|Commercial property|Public housing|Serviced apartment|Rental & Leasing''',
  46 'Diversified REITs':'''Real estate investment trust''',
  47 'Software':'''Computer security|Internet security|Information security|Application security|Network security|Mobile security|Computer industry|Computing|Computer-aided design|Computer-aided audit tools|Computer-aided audit|Electronic design automation|Data management|Digital asset management|Expense management|Content management|Data analysis|Data visualization|Analytics|Sales intelligence|Customer relationship management|Customer experience|Business intelligence|Business performance management|Business software|Small business software|Business operations|Business plan|COBIT|Network management|Information privacy|Enterprise software|Mobile application software|Mobile application development|Mobile application management|Mobile Web|Product lifecycle management|Task management|Quality assurance|Machine translation|Storage virtualization|Speaker recognition|Speech analytics|Utility software|Web analytics|Travel technology|Telecommunications billing|Operations support system|Service delivery platform|Emulator''',
  48 'Technology Hardware Storage & Peripherals':'''Computer|Computer Hardware|Computer hardware|Computer data storage|Computer Storage Devices|Data storage device|Supercomputer|Photocopier|Printer (computing)|Computer memory|Backup''',
  49 'Communications Equipment':'''Computer network|Networking hardware|Mobile phone|Mobile device|Mobile technology|Global Positioning System|Real Time Kinematic|Vehicle tracking system|Traffic enforcement camera|Telematics|Telecommunications equipment|Telephone exchange|Next-generation network|Time-division multiplexing|Transmission tower|Web conferencing|Software-defined radio|Machine to machine|Search for extraterrestrial intelligence''',
  50 'Semiconductors & Semiconductor Equipment':'''Semiconductor|Semiconductors|Fabless manufacturing|Integrated circuit packaging|Semiconductor intellectual property core|Semiconductor industry|Semiconductor device|Semiconductor device fabrication|Microelectronics|Silicon carbide|Video card''',
  51 'Health Care Equipment & Supplies':'''Glasses|Hearing aid|Medical device|Medical equipment|Medical imaging|Dental instruments|Dental implant|Assistive technology|Mobility aid|Mobility scooter|Prosthesis|Personal protective equipment|Optical health''',
  52 'Health Care Providers & Services':'''Health|Health care|Health care industry|Health sciences|Wellness|Mental health|Patient education|Supervised injection site|Ambulance|Nursing|Nursing home|Hospital|Hospital network|Pharmacy benefit management|Occupational hygiene|Veterans' benefits|Air medical services''',
  53 'Health Care Technology':'''Medical software|Health informatics|Health technology''',
  54 'Biotechnology':'''Biotechnology|Bioinformatics|Genomics|Histology|Biology|Biomedicine|Biomedical engineering|Amniotic stem cell bank|Cryopreservation''',
  55 'Life Sciences Tools & Services':'''Laboratory|Life sciences|Medical research''',
  56 'Pharmaceuticals':'''Drug|Pharmaceutical drug|Pharmaceutical industry|Pharmaceutics|Pharmaceuticals|Medicine|Veterinary medicine|Homeopathy|Bodybuilding supplement''',
  57 'Household Products':'''Hygiene|Housekeeping products''',
  58 'Personal Care Products':'''Cosmetics|Cosmetology|Personal care|Perfume|Shampoo|Beauty|Aesthetics|Household/Personal Care''',
  59 'Trading Companies & Distributors':'''International trade|Trade|Trading company|Trading Companies|Wholesale|Export|Barter|Free trade zone|Commodity|Supply distribution''',
  60 'Distributors':'''Distribution (business)|Sales|Drop shipping|Multi-level marketing''',
  61 'Paper & Forest Products':'''Paper|Paper & Paper Products|Papermaking|Pulp and paper industry|Lumber|Logging|Forestry|Tissue paper''',
  62 'Containers & Packaging':'''Packaging and labeling|Containers & Packaging|Glass''',
  63 'Metals & Mining':'''Mining|Metallurgy|Metalworking|Metal fabrication|Metal|Iron|Steel|Steelmaking|Steel mill|Iron & Steel|Gold|Gold mining|Copper|Nickel|Molybdenum|Zinc|Precious metal|Pearl|Diamond|Non-ferrous metal|Smelting|Scrap|Foundry|Die casting|Investment casting|High-speed steel|Titanium alloy|Aluminum|Diversified Metals & Mining''',
  64 'Industrial Conglomerates':'''Conglomerate (company)|Conglomerates|Corporation|Manufacturing|Industry'''
  65 }
  66 valid={r['Industry Name'] for r in csv.DictReader((P.parent/'task/input/schemamatching/GICS_Industry_Taxonomy.csv').open())}
  67 raw={r['raw'] for r in csv.DictReader((P/'industry_map.csv').open())}
  68 out={}
  69 for industry,labels in groups.items():
  70  assert industry in valid,industry
  71  for label in labels.split('|'):
  72   if label in raw:out[label]=industry
  73 (P/'industry_overrides.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
  74 print('Manual industry mappings:',len(out))
<<<END FILE work/make_industry_overrides.py>>>
<<<FILE work/pipeline.py (334 lines)>>>
   1 import ast,csv,json,re,unicodedata,math,hashlib,os
   2 from pathlib import Path
   3 from collections import Counter,defaultdict
   4 from decimal import Decimal,InvalidOperation
   5 from urllib.parse import unquote
   6 import numpy as np
   7 from rapidfuzz import fuzz,process
   8 from sklearn.feature_extraction.text import TfidfVectorizer
   9 from sklearn.neighbors import NearestNeighbors
  10 
  11 ROOT=Path(__file__).resolve().parent.parent
  12 OUT=ROOT/'submission';WORK=ROOT/'work'
  13 SCHEMA=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
  14 ATTR=list(SCHEMA)
  15 SOURCES=['dbpedia','forbes','fullcontact']
  16 MAPPINGS={
  17  'dbpedia':{'entity_uri':'id','org_name':'name','established':'founded','nation':'country','headquarters':'city','sector':'industry','keypeople_name':'keypeople','total_assets_val':'assets','annual_income':'revenue'},
  18  'forbes':{'forbes_url':'id','company':'name','region':'country','business_segment':'industry','asset_value':'assets','sales_figure':'revenue'},
  19  'fullcontact':{'Attribute_1':'id','Attribute_2':'name','Attribute_3':'country','Attribute_4':'city','Attribute_5':'keypeople','Attribute_6':'founded'}}
  20 
  21 def write_csv(path,fields,rows):
  22  path.parent.mkdir(parents=True,exist_ok=True)
  23  tmp=path.with_suffix(path.suffix+'.tmp')
  24  with tmp.open('w',newline='') as f:
  25   w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
  26  os.replace(tmp,path)
  27 
  28 def ascii_text(x):
  29  return ''.join(c for c in unicodedata.normalize('NFKD',x) if not unicodedata.combining(c)).casefold().replace('ı','i').replace('ł','l').replace('ø','o').replace('đ','d').replace('ß','ss')
  30 def key(x):return ' '.join(re.findall(r'[a-z0-9]+',ascii_text(x).replace('&',' and ')))
  31 def clean(x):
  32  x=unicodedata.normalize('NFC',x.strip())
  33  return '' if x.casefold() in {'','null','none','n/a','nan','unknown','-'} else x
  34 LEGAL=r'(?:incorporated|corporation|limited|company|corp|inc|ltd|llc|llp|plc|gmbh|sarl|s\.?a\.?s\.?|s\.?a\.?|s\.?e\.?|a\.?g\.?|b\.?v\.?|n\.?v\.?|co\.?|pte|pty|bhd|berhad|sdn|s\.?r\.?l\.?|s\.?p\.?a\.?|oyj|oy|ab|asa|as|kgaa|kg|aps|kk|lp)'
  35 def name_clean(s):
  36  s=clean(s)
  37  s=re.sub(r'\s*\((?:company|corporation|business|conglomerate|holding company|agency|automobile|clothing|brand|restaurant|retailer|supermarket|studio|department store|manufacturer|software|bicycles|sportswear|watchmaker|store|software company|watch|website|clothing retailer|bank|toy company|ISP|news agency|electronics company|hypermarket|car|law firm|art products|watches|brewery|construction firm|publishers|comics|shipping company|travel agency|footwear|paint|firearms|tailor|fashion|bakery|publisher|retail chain|film company|jewelry company|watchmakers|enterprise|supermarket chain|constructor|rail company|restaurant chain|car manufacturer|non-profit|lottery|beer|bookstore|internet company|record label|cutlery|carsharing|electronics retailer|marque|construction company|computer|production company|bicycle company|confectioner|tractor|harvesters|retail|chocolate maker|railway company|game developer|video game company|video game developer|media group|power company|drug store|mobile phone company|motorcycle manufacturer|travel guide|shoe company|utility|pen company|golf|portal|telecommunications company|fashion house|soft drink|game portal|comic shop|advertising agency|advertising company|telecom company|mining company|jeweler|motorcycle|weather service|publishing company)\)\s*$','',s,flags=re.I)
  38  old=None
  39  while old!=s:
  40   old=s;s=re.sub(r'(?:[,\s]+|^)(?:'+LEGAL+r')[.,\s]*$','',s,flags=re.I).rstrip(' ,.')
  41  return s.rstrip(' &,') or clean(old or '')
  42 def nkey(s):
  43  s=name_clean(s)
  44  s=re.sub(r'^the\s+','',s,flags=re.I)
  45  s=re.sub(r"['’]s\b",'s',s,flags=re.I)
  46  return key(s)
  47 def compact(s):return nkey(s).replace(' ','')
  48 def people(s):
  49  s=clean(s)
  50  if not s:return ''
  51  if s.startswith('['):
  52   try:p=ast.literal_eval(s)
  53   except (ValueError,SyntaxError):p=[s]
  54  else:p=[s]
  55  if not isinstance(p,list):p=[str(p)]
  56  vals=[]
  57  for v in p:
  58   v=clean(str(v));v=re.sub(r'^(?:Dr\.?|Mr\.?|Mrs\.?|Sir)\s+','',v)
  59   v=re.sub(r'\s*\([^)]*\)\s*$','',v).strip()
  60   if v and key(v) not in {key(x) for x in vals}:vals.append(v)
  61  return json.dumps(vals,ensure_ascii=False) if vals else ''
  62 
  63 def number(s):
  64  s=clean(s)
  65  if not s:return ''
  66  try:
  67   n=Decimal(s.replace(',',''))
  68   return str(int(n)) if n.is_finite() and n>=0 else ''
  69  except InvalidOperation:return ''
  70 
  71 def country_map():
  72  d={}
  73  for row in csv.DictReader((ROOT/'task/input/schemamatching/CLDR_Country_Taxonomy.csv').open()):
  74   for v in row.values():
  75    if v:d[key(v)]=row['Country Name']
  76  aliases={'United States of America':'United States','USA':'United States','U.S.A.':'United States','United Kingdom of Great Britain and Northern Ireland':'United Kingdom','UK':'United Kingdom','England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom','Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Russian Federation':'Russia','Viet Nam':'Vietnam','Iran (Islamic Republic of)':'Iran','Taiwan, Province of China':'Taiwan','Republic of China':'Taiwan','Hong Kong':'Hong Kong SAR China','Macedonia':'North Macedonia','Republic of Macedonia':'North Macedonia','Congo, the Democratic Republic of the':'Congo - Kinshasa','Democratic Republic of the Congo':'Congo - Kinshasa','Congo':'Congo - Brazzaville','Republic of the Congo':'Congo - Brazzaville','Venezuela (Bolivarian Republic of)':'Venezuela','Bolivia (Plurinational State of)':'Bolivia','Moldova, Republic of':'Moldova','Syrian Arab Republic':'Syria','Lao People’s Democratic Republic':'Laos','Tanzania, United Republic of':'Tanzania','Palestine, State of':'Palestinian Territories','Czech Republic':'Czechia','Swaziland':'Eswatini','Burma':'Myanmar (Burma)','Macau':'Macao SAR China','Republic of Ireland':'Ireland'}
  77  aliases.update({'Taiwan, Province of China[a]':'Taiwan','Georgia (country)':'Georgia','The Bahamas':'Bahamas','Korea, North':'North Korea','British Raj':'India','Kingdom of Portugal':'Portugal','Republic of China (1912–49)':'China','Portuguese Empire':'Portugal','Northern Cyprus':'Cyprus','Upper Canada':'Canada','Banking in the United States':'United States','Peerage of the United Kingdom':'United Kingdom','Dutch Republic':'Netherlands','Württemberg':'Germany','Kingdom of England':'United Kingdom','West Germany':'Germany','Empire of Japan':'Japan','Grand Duchy of Finland':'Finland','German Empire':'Germany','Republika Srpska':'Bosnia & Herzegovina','Spanish protectorate in Morocco':'Morocco','Svalbard':'Svalbard & Jan Mayen','Guanxi, Hsinchu':'Taiwan','Mailiao, Yunlin':'Taiwan','Canton Road':'Hong Kong SAR China'})
  78  for a,b in aliases.items():d[key(a)]=b
  79  return d
  80 COUNTRIES=country_map()
  81 CITY_ALIASES={'new york city':'New York','nyc':'New York','city of london':'London','hong kong':'Hong Kong','saint petersburg':'St. Petersburg','bangalore':'Bengaluru','bombay':'Mumbai','peking':'Beijing'}
  82 REGIONS={key(s) for s in '''Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|Ontario|Quebec|Alberta|British Columbia|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland|Prince Edward Island|Guangdong|Hubei|Hunan|Hebei|Henan|Fujian|Jiangsu|Jiangxi|Sichuan|Shaanxi|Shandong|Shanxi|Anhui|Hainan|Guangxi|Liaoning|Yunnan|Zhejiang|Gyeonggi Province|Sarawak|Selangor|Karnataka|Tamil Nadu|Kerala|Maharashtra|West Bengal|Gujarat|Piedmont|Minas Gerais|New South Wales|Victoria|Victoria (Australia)|Western Australia|Queensland|Tasmania|South Australia|North Rhine-Westphalia|North Holland|Shizuoka Prefecture|Chiba Prefecture|Stockholm County|Westphalia|Schleswig-Holstein|North Denmark Region|Thurgau|Württemberg|Province of Milan|Greater Manchester|Somerset|Hertfordshire|Wiltshire|Cheshire|Berkshire|Oxfordshire|Dorset|County Donegal|Gauteng|Islamabad Capital Territory'''.split('|')}
  83 # City strings can concatenate several Wikipedia links. Learn city vocabulary from clean source locations.
  84 def clean_city(s,source):
  85  s=clean(s)
  86  if not s:return ''
  87  s=unquote(s).replace('_',' ')
  88  s=re.sub(r'\s*\([^)]*\)','',s).strip()
  89  s=s.split(';')[0].split('|')[0].strip()
  90  if source=='dbpedia':
  91   # Separate common adjacent Wiki-link titles before selecting the city portion.
  92   s=re.sub(r'(?<=[a-zà-öø-ÿ])(?=[A-ZÀ-ÖØ-Þ])',' | ',s) if not s.startswith(('Mc','Mac','Rosh Ha','Migdal Ha')) else s
  93   s=re.sub(r'(?<=[a-zà-öø-ÿ])(?=\d)',' | ',s)
  94   rawparts=[x.strip() for x in s.split('|') if x.strip()]
  95   city_context={key(x.split(',')[0]) for x in rawparts if ',' in x}
  96   parts=[x.split(',')[0].strip() for x in rawparts]
  97   if len(parts)>1:
  98    usable=[x for x in parts if (key(x) not in REGIONS or key(x) in city_context) and not re.search(r'\b(?:province|county|prefecture|district|campus|towers?|plaza|building|street|avenue|road|region|center|centre)\b',x,re.I)]
  99    valid=[x for x in usable if key(x) in CITY_VOCAB]
 100    s=(valid[0] if valid else usable[0] if usable else parts[0])
 101    if len(parts)>1 and key(parts[0])=='new york' and key(parts[1]) not in {'new york','new york city'} and key(parts[1]) in CITY_VOCAB:s=parts[1]
 102  if source=='dbpedia' and key(s) in REGIONS and key(s) not in city_context:return ''
 103  s=s.split(',')[0].strip()
 104  if re.search(r'\barrondissement\b',s,re.I) and 'Paris' in s:s='Paris'
 105  if key(s) in {'exchange square','emirates towers','uk','usa','united states','united kingdom'}:return ''
 106  if re.match(r'^\d+\s+.*\b(?:ave|avenue|st|street|rd|road)\b',s,re.I):return ''
 107  if re.sub(r'(?: ku)$','',key(s)) in {'minato','chiyoda','shinjuku','shinagawa','taito','chuo','shibuya','bunkyo','yurakucho'}:s='Tokyo'
 108  return CITY_ALIASES.get(key(s),s)
 109 CITY_VOCAB=set()
 110 for source,col in [('fullcontact','Attribute_4'),('dbpedia','headquarters')]:
 111  for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):
 112   v=clean(r[col])
 113   if v and (source=='fullcontact' or not re.search('[a-z][A-Z]',v)):CITY_VOCAB.add(key(v.split(',')[0]))
 114 
 115 def load_normalized():
 116  inds={r['raw']:r['industry'] for r in csv.DictReader((WORK/'industry_map.csv').open())}
 117  if (WORK/'industry_overrides.json').exists():inds.update(json.loads((WORK/'industry_overrides.json').read_text()))
 118  rows=[];mapping=[]
 119  for source in SOURCES:
 120   for col,target in MAPPINGS[source].items():mapping.append(dict(source_dataset=source,source_column=col,target_dataset='companies',target_column=target,score='1.0'))
 121   norm=[]
 122   for raw in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):
 123    rec={a:'' for a in ATTR}
 124    for col,a in MAPPINGS[source].items():rec[a]=clean(raw[col])
 125    rid=rec['id'];uri_name=unquote(rid.rsplit('/',1)[-1]).replace('_',' ') if source=='dbpedia' else ''
 126    if source=='dbpedia' and ('�' in rec['name'] or '�' in rec['name']):rec['name']=uri_name
 127    rec['name']=name_clean(rec['name'])
 128    rec['country']=COUNTRIES.get(key(rec['country']),'')
 129    rec['city']=clean_city(rec['city'],source)
 130    rec['industry']=inds.get(rec['industry'],'')
 131    for a in ['assets','revenue']:
 132     rec[a]=number(rec[a])
 133     if rec[a] and int(rec[a])>SCHEMA[a]['maximum']:rec[a]=''
 134    rec['keypeople']=people(rec['keypeople'])
 135    if rec['keypeople']:
 136     founders=[v for v in json.loads(rec['keypeople']) if nkey(v)!=nkey(rec['name'])]
 137     rec['keypeople']=json.dumps(founders,ensure_ascii=False) if founders else ''
 138    date=rec['founded'];m=re.search(r'(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)',date)
 139    rec['founded']=(m[0]+'-01-01') if m and int(m[0])<=2016 else ''
 140    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) and m and int(m[0])<=2016:rec['founded']=date
 141    if source=='fullcontact' and rec['founded'].startswith('1000-'):rec['founded']=''
 142    norm.append(dict(record_id=rid,**rec))
 143    aliases={nkey(rec['name']),nkey(raw[next(c for c,a in MAPPINGS[source].items() if a=='name')])}
 144    if uri_name:aliases.add(nkey(uri_name))
 145    if source=='forbes':aliases.add(nkey(unquote(rid.rstrip('/').rsplit('/',1)[-1]).replace('-',' ')))
 146    # A website title may append a marketing slogan, not an organizational qualifier.
 147    original=raw[next(c for c,a in MAPPINGS[source].items() if a=='name')]
 148    if ' - ' in original:aliases.add(nkey(original.split(' - ')[0]))
 149    for alias in list(aliases):
 150     if alias.endswith(' com'):aliases.add(alias[:-4])
 151    aliases.discard('')
 152    rec.update(source=source,record_id=rid,raw=raw,aliases=sorted(aliases),nk=nkey(rec['name']),ck=compact(rec['name']))
 153    rows.append(rec)
 154   write_csv(OUT/'normalization'/f'{source}.csv',['record_id']+ATTR,norm)
 155  write_csv(OUT/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 156  return rows
 157 
 158 def acronym(s):
 159  return ''.join(w[0] for w in s.split() if w not in {'the','and','of','for','de','la','a'})
 160 def build_candidates(rows):
 161  candidates=set();by_source={s:[i for i,r in enumerate(rows) if r['source']==s] for s in SOURCES}
 162  def add(i,j):
 163   if i!=j and rows[i]['source']!=rows[j]['source']:candidates.add((min(i,j),max(i,j)))
 164  # Bidirectional nearest neighbors over character n-grams.
 165  texts=[' '.join(r['aliases']) for r in rows]
 166  vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,4),min_df=1,sublinear_tf=True,dtype=np.float32)
 167  x=vec.fit_transform(texts)
 168  for si,s in enumerate(SOURCES):
 169   for t in SOURCES[si+1:]:
 170    aa,bb=by_source[s],by_source[t]
 171    for left,right in [(aa,bb),(bb,aa)]:
 172     knn=NearestNeighbors(n_neighbors=min(12,len(right)),metric='cosine',algorithm='brute',n_jobs=4).fit(x[right])
 173     for start in range(0,len(left),512):
 174      block=left[start:start+512];dist,inds=knn.kneighbors(x[block])
 175      for i,ds,js in zip(block,dist,inds):
 176       for d,j in zip(ds,js):
 177        if d<0.94:add(i,right[j])
 178  # Lexical blocking recovers long aliases and uncommon shared words.
 179  index=defaultdict(set);full=defaultdict(set);acros=defaultdict(set)
 180  stop={'bank','group','international','holdings','holding','china','national','financial','services','industries','industrial','global','systems','energy','american','united','general','first','new','capital','insurance','technology'}
 181  for i,r in enumerate(rows):
 182   for alias in r['aliases']:
 183    full[alias.replace(' ','')].add(i)
 184    for w in alias.split():
 185     if len(w)>2 and w not in stop:index[w].add(i)
 186    ac=acronym(alias)
 187    if len(ac)>=3:acros[ac].add(i)
 188  for ids in list(index.values())+list(full.values()):
 189   if len(ids)>100:continue
 190   ids=sorted(ids)
 191   for n,i in enumerate(ids):
 192    for j in ids[n+1:]:add(i,j)
 193  for k,ids in full.items():
 194   if len(k)<3 or len(k)>8:continue
 195   for i in ids:
 196    for j in acros.get(k,[]):add(i,j)
 197  print('Candidates',len(candidates),flush=True)
 198  return sorted(candidates)
 199 
 200 SOFT={'group','holdings','holding','international','limited','companies','company'}
 201 PART={'usa','uk','us','japan','china','canada','india','europe','asia','america','americas','north','south','east','west','australia','germany','france','mexico','manufacturing','telecommunications','commercial','securities','insurance','bank','financial','electronics','electric','power','capital','investment','investments','energy','pharmaceuticals','resources','motors','motor','chemicals','petroleum','steel','mining','retail','properties'}
 202 
 203 def score_pair(a,b):
 204  best=0;rr=0;ts=0;cont=False;extra=set();exact=False;acro=False
 205  for x in a['aliases']:
 206   for y in b['aliases']:
 207    xc=x.replace(' ','');yc=y.replace(' ','')
 208    ratio=fuzz.ratio(xc,yc)/100;sort=fuzz.token_sort_ratio(x,y)/100
 209    sim=max(ratio,sort)
 210    sx,sy=set(x.split()),set(y.split())
 211    if sim>best:
 212     best=sim;rr=ratio;ts=sort
 213     cont=bool(sx<sy or sy<sx);extra=(sx^sy) if cont else set()
 214    if xc==yc and xc:exact=True
 215    if len(xc)>=3 and len(xc)<=8 and ' ' not in x and xc==acronym(y):acro=True
 216    if len(yc)>=3 and len(yc)<=8 and ' ' not in y and yc==acronym(x):acro=True
 217  country=bool(a['country'] and a['country']==b['country'])
 218  cconf=bool(a['country'] and b['country'] and a['country']!=b['country'])
 219  city=bool(a['city'] and b['city'] and key(a['city'])==key(b['city']))
 220  date=bool(a['founded'] and a['founded']==b['founded'])
 221  dconf=bool(a['founded'] and b['founded'] and a['founded'][:4]!=b['founded'][:4])
 222  ind=bool(a['industry'] and a['industry']==b['industry'])
 223  fin=any(a[v] and b[v] and max(float(a[v]),float(b[v]))>0 and abs(float(a[v])-float(b[v]))/max(float(a[v]),float(b[v]))<.03 for v in ['assets','revenue'])
 224  support=.025*country+.045*city+.045*date+.015*ind+.045*fin
 225  if exact:score=.985 + .003*country+.003*date
 226  elif acro:score=.82+support-.14*cconf-.025*dconf
 227  elif cont and extra<=SOFT:score=.91+support-.11*cconf-.03*dconf
 228  else:
 229   score=best*.9+support-.08*cconf-.025*dconf
 230   if cont and not extra<=SOFT:score-=.12
 231   if min(len(a['ck']),len(b['ck']))<=4 and best<.99:score-=.12
 232   if best<.64:score=min(score,.6)
 233  score=max(.001,min(.999,score))
 234  decision=int(score>=.895)
 235  if exact and cconf and dconf:decision=0;score=min(score,.84)
 236  return score,decision,dict(sim=best,exact=exact,acro=acro,contain=cont,extra=' '.join(sorted(extra)),country=country,country_conflict=cconf,city=city,date=date,date_conflict=dconf,industry=ind,finance=fin)
 237 
 238 def match(rows,candidates):
 239  overrides={}
 240  path=WORK/'pair_judgments.csv'
 241  if path.exists():
 242   for r in csv.DictReader(path.open()):overrides[tuple(sorted((r['id1'],r['id2'])))]=int(r['decision'])
 243  scored=[];debug=[]
 244  for i,j in candidates:
 245   a,b=rows[i],rows[j];score,dec,features=score_pair(a,b)
 246   override=overrides.get(tuple(sorted((a['record_id'],b['record_id']))))
 247   if override is not None:dec=override;score=.998 if dec else .002
 248   scored.append([i,j,score,dec])
 249   if score>.57 or override is not None:
 250    debug.append(dict(i=i,j=j,id1=a['record_id'],id2=b['record_id'],source1=a['source'],source2=b['source'],name1=a['name'],name2=b['name'],country1=a['country'],country2=b['country'],city1=a['city'],city2=b['city'],date1=a['founded'],date2=b['founded'],score=round(score,5),decision=dec,**features))
 251  write_csv(WORK/'pair_debug.csv',list(debug[0]),debug)
 252  write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=f'{s:.6f}',decision=d) for i,j,s,d in scored])
 253  return scored
 254 
 255 def refine(rows,scored):
 256  parent=list(range(len(rows)));members={i:{i} for i in range(len(rows))}
 257  forbidden=defaultdict(set);lookup={r['record_id']:i for i,r in enumerate(rows)}
 258  if (WORK/'pair_judgments.csv').exists():
 259   for r in csv.DictReader((WORK/'pair_judgments.csv').open()):
 260    if r['decision']=='0':
 261     i,j=lookup[r['id1']],lookup[r['id2']]
 262     forbidden[i].add(j);forbidden[j].add(i)
 263  def find(i):
 264   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 265   return i
 266  accepted=[];rejected=[]
 267  for i,j,s,d in sorted(scored,key=lambda v:(-v[2],v[0],v[1])):
 268   if not d:continue
 269   p,q=find(i),find(j)
 270   if p==q:accepted.append((i,j,s));continue
 271   # The primary listings are unique within each source. Profile duplicates are allowed.
 272   srcp={rows[k]['source'] for k in members[p]};srcq={rows[k]['source'] for k in members[q]}
 273   if (srcp&srcq)-{'fullcontact'}:
 274    rejected.append((i,j,s));continue
 275   if len(members[p])+len(members[q])>9 or any(forbidden[k]&members[q] for k in members[p]):
 276    rejected.append((i,j,s));continue
 277   parent[q]=p;members[p]|=members.pop(q);accepted.append((i,j,s))
 278  clusters=defaultdict(list)
 279  for i in range(len(rows)):clusters[find(i)].append(i)
 280  groups=sorted(clusters.values(),key=lambda ids:min(rows[i]['record_id'] for i in ids))
 281  print('Accepted edges',len(accepted),'refinement rejected',len(rejected),'entities',len(groups),'cluster sizes',dict(Counter(map(len,groups))),flush=True)
 282  write_csv(WORK/'refinement_rejected.csv',['id1','id2','score'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=s) for i,j,s in rejected])
 283  write_csv(OUT/'correspondences.csv',['id1','id2','score'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=f'{s:.6f}') for i,j,s in accepted])
 284  return groups
 285 
 286 def fuse(rows,groups):
 287  fused=[];membership=[];provenance=[]
 288  rules=json.loads((WORK/'fusion_rules.json').read_text()) if (WORK/'fusion_rules.json').exists() else {}
 289  preferred={a:set(ids) for a,ids in rules.get('preferred_records',{}).items()}
 290  union_founders=set(rules.get('union_founders_for',[]))
 291  priorities={
 292   'name':['forbes','dbpedia','fullcontact'],
 293   'country':['forbes','dbpedia','fullcontact'],
 294   'city':['dbpedia','fullcontact','forbes'],
 295   'founded':['dbpedia','fullcontact','forbes'],
 296   'industry':['forbes','dbpedia','fullcontact'],
 297   'assets':['forbes','dbpedia','fullcontact'],
 298   'revenue':['forbes','dbpedia','fullcontact'],
 299   'keypeople':['dbpedia','fullcontact','forbes'],
 300   'id':['forbes','dbpedia','fullcontact']}
 301  for ids in groups:
 302   cid='company-'+hashlib.sha256('\n'.join(sorted(rows[i]['record_id'] for i in ids)).encode()).hexdigest()[:16]
 303   f={'_id':cid}
 304   for i in ids:membership.append(dict(record_id=rows[i]['record_id'],source=rows[i]['source'],cluster_id=cid))
 305   for attr in ATTR:
 306    vals=[rows[i] for i in ids if rows[i][attr]]
 307    vals.sort(key=lambda r:(r['record_id'] not in preferred.get(attr,set()),priorities[attr].index(r['source']),r['record_id']))
 308    f[attr]=vals[0][attr] if vals else ''
 309    contributors=[r['record_id'] for r in vals if r[attr]==f[attr]]
 310    if attr=='keypeople' and any(rows[i]['record_id'] in union_founders for i in ids):
 311     names={}
 312     for r in vals:
 313      for name in json.loads(r[attr]):names.setdefault(key(name),name)
 314     if names:
 315      f[attr]=json.dumps(list(names.values()),ensure_ascii=False)
 316      contributors=[r['record_id'] for r in vals]
 317    if vals:provenance.append(dict(_id=cid,attribute=attr,record_ids='|'.join(contributors)))
 318   fused.append(f)
 319  write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
 320  write_csv(OUT/'fused.csv',['_id']+ATTR,fused)
 321  write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 322  return fused
 323 
 324 def main():
 325  rows=load_normalized();print('Normalized',len(rows),'records',flush=True)
 326  candidates=build_candidates(rows)
 327  write_csv(OUT/'blocking/candidates.csv',['id1','id2'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id']) for i,j in candidates])
 328  scored=match(rows,candidates);groups=refine(rows,scored);fused=fuse(rows,groups)
 329  stats={'source_records':dict(Counter(r['source'] for r in rows)),'candidates':len(candidates),'pre_refinement_matches':sum(s[3] for s in scored),'accepted_edges':sum(1 for r in csv.DictReader((OUT/'correspondences.csv').open())),'review_judgments':dict(Counter(r['decision'] for r in csv.DictReader((WORK/'pair_judgments.csv').open()))),'entities':len(fused),'cluster_sizes':dict(Counter(map(len,groups))),'fused_nonempty':{a:sum(bool(r[a]) for r in fused) for a in ATTR}}
 330  (WORK/'pipeline_stats.json').write_text(json.dumps(stats,indent=2))
 331  report=WORK/'report_template.md'
 332  if report.exists():
 333   p=OUT/'report.md';tmp=p.with_suffix('.md.tmp');tmp.write_text(report.read_text()+'\n## Final run statistics\n\n```json\n'+json.dumps(stats,indent=2)+'\n```\n');os.replace(tmp,p)
 334 if __name__=='__main__':main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/prepare_industries.py (36 lines)>>>
   1 import csv,json,os
   2 from pathlib import Path
   3 from collections import Counter,defaultdict
   4 import numpy as np
   5 from openai import OpenAI
   6 ROOT=Path(__file__).resolve().parent.parent
   7 raw=Counter()
   8 for source,col in [('dbpedia','sector'),('forbes','business_segment')]:
   9     raw.update(r[col] for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()) if r[col])
  10 tax=list(csv.DictReader((ROOT/'task/input/schemamatching/GICS_Industry_Taxonomy.csv').open()))
  11 texts=['Company industry: '+s for s in sorted(raw)]
  12 labels=[]
  13 for r in tax:
  14     labels.append('Company industry: '+r['Sub-Industry Name']+'. Industry: '+r['Industry Name']+'. Sector: '+r['Sector Name'])
  15 cache=ROOT/'work/industry_embeddings.npz'
  16 if not cache.exists():
  17     c=OpenAI();alltext=texts+labels;emb=[]
  18     for start in range(0,len(alltext),100):
  19         res=c.embeddings.create(model='text-embedding-3-small',input=alltext[start:start+100])
  20         emb.extend(d.embedding for d in sorted(res.data,key=lambda d:d.index))
  21     np.savez_compressed(cache,emb=np.array(emb,dtype=np.float32))
  22 a=np.load(cache)['emb'];a/=np.linalg.norm(a,axis=1,keepdims=True)
  23 sim=a[:len(texts)]@a[len(texts):].T
  24 out=[]
  25 for s,ss in zip(sorted(raw),sim):
  26     best={}
  27     for j in np.argsort(-ss):
  28         ind=tax[j]['Industry Name']
  29         if ind not in best:best[ind]=float(ss[j])
  30     ranks=list(best.items())
  31     out.append({'raw':s,'count':raw[s],'industry':ranks[0][0],'similarity':round(ranks[0][1],4),'alternatives':json.dumps(ranks[:5])})
  32 out.sort(key=lambda r:(-r['count'],r['raw']))
  33 p=ROOT/'work/industry_map.csv'
  34 with p.open('w') as f:
  35     w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
  36 print('Mapped',len(out),'source industry labels')
<<<END FILE work/prepare_industries.py>>>
<<<FILE work/review_apply.py (24 lines)>>>
   1 import csv,sys
   2 from pathlib import Path
   3 P=Path(__file__).resolve().parent
   4 batch=P/'reviews'/f'{sys.argv[1]}.csv'
   5 rows=list(csv.DictReader(batch.open()))
   6 # Arguments: batch-name default-decision comma-separated-exceptions.
   7 default=int(sys.argv[2]);exceptions=set()
   8 for part in sys.argv[3:]:
   9  for v in part.split(','):
  10   if not v:continue
  11   if '-' in v:
  12    a,b=map(int,v.split('-'));exceptions.update(range(a,b+1))
  13   else:exceptions.add(int(v))
  14 old={}
  15 p=P/'pair_judgments.csv'
  16 if p.exists():
  17  for r in csv.DictReader(p.open()):old[tuple(sorted((r['id1'],r['id2'])))]=r
  18 for i,r in enumerate(rows):
  19  d=1-default if i in exceptions else default
  20  a,b=sorted((r['id1'],r['id2']))
  21  old[a,b]={'id1':a,'id2':b,'decision':d,'reason':f'Agent review of supplied records: {sys.argv[1]} row {i}; {r["name1"]} / {r["name2"]}'}
  22 with p.open('w',newline='') as f:
  23  w=csv.DictWriter(f,fieldnames=['id1','id2','decision','reason']);w.writeheader();w.writerows(old[k] for k in sorted(old))
  24 print('Saved',len(rows),'judgments; total',len(old))
<<<END FILE work/review_apply.py>>>
<<<FILE work/verify.py (52 lines)>>>
   1 """Source-only invariants, not a correctness evaluator."""
   2 import csv,json,datetime,collections,hashlib
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parent.parent
   5 OUT=ROOT/'submission'
   6 def read(path):
   7  with path.open() as f:return list(csv.DictReader(f))
   8 country={r['Country Name'] for r in read(ROOT/'task/input/schemamatching/CLDR_Country_Taxonomy.csv')}
   9 industry={r['Industry Name'] for r in read(ROOT/'task/input/schemamatching/GICS_Industry_Taxonomy.csv')}
  10 schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
  11 allids=set();normalized={}
  12 for source,col in [('dbpedia','entity_uri'),('forbes','forbes_url'),('fullcontact','Attribute_1')]:
  13  native={r[col] for r in read(ROOT/f'task/input/data/{source}.csv')}
  14  rows=read(OUT/f'normalization/{source}.csv')
  15  assert len(rows)==len(native)
  16  assert {r['record_id'] for r in rows}==native
  17  allids|=native
  18  normalized.update({r['record_id']:r for r in rows})
  19  for r in rows:
  20   assert r['id']==r['record_id']
  21   assert not r['country'] or r['country'] in country
  22   assert not r['industry'] or r['industry'] in industry
  23   if r['founded']:assert datetime.date.fromisoformat(r['founded'])<=datetime.date(2016,12,31)
  24   for a in ['assets','revenue']:
  25    if r[a]:assert r[a].isdigit() and int(r[a])<=schema[a]['maximum']
  26   if r['keypeople']:assert isinstance(json.loads(r['keypeople']),list)
  27 membership=read(OUT/'membership.csv');member={r['record_id']:r['cluster_id'] for r in membership}
  28 assert len(membership)==len(allids) and set(member)==allids
  29 fused=read(OUT/'fused.csv');fused_by_id={r['_id']:r for r in fused}
  30 assert len(fused)==len(fused_by_id) and set(member.values())==set(fused_by_id)
  31 for r in fused:
  32  assert member[r['id']]==r['_id']
  33  assert not r['country'] or r['country'] in country
  34  assert not r['industry'] or r['industry'] in industry
  35 candidates={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'blocking/candidates.csv')}
  36 accepted={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'correspondences.csv')}
  37 positive={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'matching/scored_pairs.csv') if r['decision']=='1'}
  38 assert accepted<=positive<=candidates
  39 for a,b in accepted:assert member[a]==member[b]
  40 reviewed=read(ROOT/'work/pair_judgments.csv')
  41 missing_positive=[]
  42 for r in reviewed:
  43  a,b=r['id1'],r['id2'];pair=tuple(sorted((a,b)))
  44  if r['decision']=='0':assert member[a]!=member[b],('Cannot-link violated',a,b)
  45  else:
  46   assert pair in candidates
  47   if pair not in accepted:missing_positive.append(pair)
  48 for r in read(OUT/'fusion/provenance.csv'):
  49  assert r['attribute'] in fused_by_id[r['_id']]
  50  assert all(member[x]==r['_id'] for x in r['record_ids'].split('|'))
  51 assert not list(OUT.rglob('*.tmp'))
  52 print(json.dumps({'source_records':len(allids),'entities':len(fused),'candidates':len(candidates),'accepted_edges':len(accepted),'reviewed_positive_edges_rejected':missing_positive,'invariants':'passed'},indent=2))
<<<END FILE work/verify.py>>>
<<<FILE work/report_template.md (24 lines)>>>
   1 # Company integration
   2 
   3 ## Schema matching
   4 Source columns were mapped using metadata and observed values. Opaque FullContact columns were identified by their contents: identifier, company name, country, city, founder/key-person names, and founding date. DBpedia `annual_income` contains sales/revenue, not net profit, as illustrated by the supplied Apple and Microsoft records. Forbes financial cells already contain full dollar amounts despite metadata describing billions; they are not multiplied again. Forbes `url` duplicates `forbes_url` and is not a separate target attribute.
   5 
   6 ## Normalization
   7 All native source identifiers are preserved. Company legal suffixes are stripped, without removing substantive divisions or geographic qualifiers. Broken replacement characters in DBpedia names are recovered from their own resource URI. Dates use ISO format, year-only dates use January 1, missing markers are blank, and financial amounts are nonnegative integer dollar strings. Amounts above the target's explicit maximum are treated as unresolvable currency/scale anomalies and blanked, rather than clipped or assigned an invented conversion. Founder strings and Python-list strings become JSON arrays; trailing Wikipedia disambiguators are removed, and a company is not retained as its own founder. Genuine observed historical founding years are retained, including pre-1700 companies; the obvious FullContact year-1000 placeholder and post-2016 dates are blanked. Countries are canonicalized against the supplied CLDR taxonomy and explicit historical/formal-name aliases. Cities receive conservative punctuation, parenthetical, state-suffix, and concatenated-Wikipedia-link cleanup. Industries are mapped into the supplied GICS Industry Name vocabulary using cached embeddings of source labels and taxonomy descriptions, supplemented by explicit semantic corrections. These are normalization judgments, not externally verified labels.
   8 
   9 ## Blocking
  10 The full candidate union includes bidirectional top-12 character TF-IDF neighbors for each source pair, shared uncommon words, compact exact name/URI aliases, and acronym-to-expanded-name blocks. Country is not a hard block because country values can disagree. All submitted pairs are across different sources. The candidate file is never sampled.
  11 
  12 ## Matching
  13 A deterministic matcher compares cleaned company names, source-derived URI aliases, compact spelling, token order, initials, and name containment. Country, city, founding date, mapped industry, and historical financial agreement provide supporting evidence. Short names require stronger spelling evidence. Extra geographic, operating-company, or divisional tokens are not treated as disposable suffixes. A saved review table contains agent-made judgments on ambiguous candidate pairs based only on supplied records. Review covered exact-name country and date conflicts, high-scoring nonexact names, intermediate scores, and lower-scoring distinctive aliases. Positive reviewed pairs receive score 0.998 and negative ones 0.002; other scores follow the fixed feature rules with decision threshold 0.895. Scores are confidence rankings, not calibrated probabilities. All candidate scores and binary decisions are saved before refinement.
  14 
  15 ## Refinement and entity definition
  16 Edges are processed by descending confidence. Clusters cannot contain more than one DBpedia record or more than one Forbes listing; separately reported companies remain distinct. Genuine repeated FullContact profiles may share a cluster. Reviewed negative judgments are also cannot-link constraints across entire clusters, so an indirect path cannot silently rejoin a rejected parent/subsidiary pair. A maximum cluster size of nine is a final safeguard. Rejected structural conflicts remain visible in the work directory. Correspondences contain accepted edges, not all pairs implied by transitive closure. Every unmatched record is retained as a singleton.
  17 
  18 ## Fusion
  19 Fusion uses attribute-specific source preferences, with nonempty fallback. Forbes is preferred for names, countries, industries and dated financial amounts; DBpedia for founding dates, founder sets, and usable headquarters cities, with FullContact fallback. City-conflict inspection found many FullContact local-office locations; region-only and facility-only DBpedia values are left blank instead of being mistaken for cities. A small saved fusion-rules file selects a supplied alternative for clear founding-date conflicts and the clean Cobra Beer founder spelling. Conflicting founders are not indiscriminately unioned because FullContact sometimes mixes founders and other key people; only the reviewed complementary PPG and Sherwin-Williams founder sets are combined. Financials are restricted to supplied historical records, not current outside profiles. Deterministic cluster identifiers key both membership and fused rows. Per-value member provenance is included.
  20 
  21 ## Reproducibility, measurements and limitations
  22 `work/rebuild.sh` regenerates every submission data file and this report without network calls or training. Industry embeddings and semantic mappings are cached in the workspace; inference does not need a GPU. CUDA availability was checked and was true, but the final pipeline uses CPU sparse retrieval and rules.
  23 
  24 Counts, coverage, cluster sizes, ambiguous candidate decisions and representative normalization outputs were inspected locally. No independent labeled data, external evaluation results, or evaluator were available. Manual review decisions are the agent's own judgments, not independent ground truth; no benchmark accuracy is claimed. The rebuild runs both the supplied format/join checker and `work/verify.py`. The latter checks native-ID coverage, country/industry taxonomy membership, calendar validity, financial bounds, positive-review blocking coverage, provenance membership, and the absence of any reviewed cannot-link pair inside a cluster. These are invariants, not correctness estimates. Reproducibility is additionally checked by regenerating the output directory from absent and comparing file hashes. Known weaknesses include inaccessible aliases, domain-parking or unrelated FullContact profiles, noisy city strings, broad or ambiguous industries, conflicting historical values and missing founders. Source preference cannot recover a 2016 value when no source provides it. Some DBpedia financial cells appear to have lost their scale or currency; no unsupported company-specific multiplier or currency conversion is invented. The one-listing-per-source restriction could split a genuine duplicate listing, but prevents destructive group-level over-merging.
<<<END FILE work/report_template.md>>>
<<<FILE work/reproducibility_snapshot/report.md (62 lines)>>>
   1 # Company integration
   2 
   3 ## Schema matching
   4 Source columns were mapped using metadata and observed values. Opaque FullContact columns were identified by their contents: identifier, company name, country, city, founder/key-person names, and founding date. DBpedia `annual_income` contains sales/revenue, not net profit, as illustrated by the supplied Apple and Microsoft records. Forbes financial cells already contain full dollar amounts despite metadata describing billions; they are not multiplied again. Forbes `url` duplicates `forbes_url` and is not a separate target attribute.
   5 
   6 ## Normalization
   7 All native source identifiers are preserved. Company legal suffixes are stripped, without removing substantive divisions or geographic qualifiers. Broken replacement characters in DBpedia names are recovered from their own resource URI. Dates use ISO format, year-only dates use January 1, missing markers are blank, and financial amounts are nonnegative integer dollar strings. Amounts above the target's explicit maximum are treated as unresolvable currency/scale anomalies and blanked, rather than clipped or assigned an invented conversion. Founder strings and Python-list strings become JSON arrays; trailing Wikipedia disambiguators are removed, and a company is not retained as its own founder. Genuine observed historical founding years are retained, including pre-1700 companies; the obvious FullContact year-1000 placeholder and post-2016 dates are blanked. Countries are canonicalized against the supplied CLDR taxonomy and explicit historical/formal-name aliases. Cities receive conservative punctuation, parenthetical, state-suffix, and concatenated-Wikipedia-link cleanup. Industries are mapped into the supplied GICS Industry Name vocabulary using cached embeddings of source labels and taxonomy descriptions, supplemented by explicit semantic corrections. These are normalization judgments, not externally verified labels.
   8 
   9 ## Blocking
  10 The full candidate union includes bidirectional top-12 character TF-IDF neighbors for each source pair, shared uncommon words, compact exact name/URI aliases, and acronym-to-expanded-name blocks. Country is not a hard block because country values can disagree. All submitted pairs are across different sources. The candidate file is never sampled.
  11 
  12 ## Matching
  13 A deterministic matcher compares cleaned company names, source-derived URI aliases, compact spelling, token order, initials, and name containment. Country, city, founding date, mapped industry, and historical financial agreement provide supporting evidence. Short names require stronger spelling evidence. Extra geographic, operating-company, or divisional tokens are not treated as disposable suffixes. A saved review table contains agent-made judgments on ambiguous candidate pairs based only on supplied records. Review covered exact-name country and date conflicts, high-scoring nonexact names, intermediate scores, and lower-scoring distinctive aliases. Positive reviewed pairs receive score 0.998 and negative ones 0.002; other scores follow the fixed feature rules with decision threshold 0.895. Scores are confidence rankings, not calibrated probabilities. All candidate scores and binary decisions are saved before refinement.
  14 
  15 ## Refinement and entity definition
  16 Edges are processed by descending confidence. Clusters cannot contain more than one DBpedia record or more than one Forbes listing; separately reported companies remain distinct. Genuine repeated FullContact profiles may share a cluster. Reviewed negative judgments are also cannot-link constraints across entire clusters, so an indirect path cannot silently rejoin a rejected parent/subsidiary pair. A maximum cluster size of nine is a final safeguard. Rejected structural conflicts remain visible in the work directory. Correspondences contain accepted edges, not all pairs implied by transitive closure. Every unmatched record is retained as a singleton.
  17 
  18 ## Fusion
  19 Fusion uses attribute-specific source preferences, with nonempty fallback. Forbes is preferred for names, countries, industries and dated financial amounts; DBpedia for founding dates, founder sets, and usable headquarters cities, with FullContact fallback. City-conflict inspection found many FullContact local-office locations; region-only and facility-only DBpedia values are left blank instead of being mistaken for cities. A small saved fusion-rules file selects a supplied alternative for clear founding-date conflicts and the clean Cobra Beer founder spelling. Conflicting founders are not indiscriminately unioned because FullContact sometimes mixes founders and other key people; only the reviewed complementary PPG and Sherwin-Williams founder sets are combined. Financials are restricted to supplied historical records, not current outside profiles. Deterministic cluster identifiers key both membership and fused rows. Per-value member provenance is included.
  20 
  21 ## Reproducibility, measurements and limitations
  22 `work/rebuild.sh` regenerates every submission data file and this report without network calls or training. Industry embeddings and semantic mappings are cached in the workspace; inference does not need a GPU. CUDA availability was checked and was true, but the final pipeline uses CPU sparse retrieval and rules.
  23 
  24 Counts, coverage, cluster sizes, ambiguous candidate decisions and representative normalization outputs were inspected locally. No independent labeled data, external evaluation results, or evaluator were available. Manual review decisions are the agent's own judgments, not independent ground truth; no benchmark accuracy is claimed. The rebuild runs both the supplied format/join checker and `work/verify.py`. The latter checks native-ID coverage, country/industry taxonomy membership, calendar validity, financial bounds, positive-review blocking coverage, provenance membership, and the absence of any reviewed cannot-link pair inside a cluster. These are invariants, not correctness estimates. Reproducibility is additionally checked by regenerating the output directory from absent and comparing file hashes. Known weaknesses include inaccessible aliases, domain-parking or unrelated FullContact profiles, noisy city strings, broad or ambiguous industries, conflicting historical values and missing founders. Source preference cannot recover a 2016 value when no source provides it. Some DBpedia financial cells appear to have lost their scale or currency; no unsupported company-specific multiplier or currency conversion is invented. The one-listing-per-source restriction could split a genuine duplicate listing, but prevents destructive group-level over-merging.
  25 
  26 ## Final run statistics
  27 
  28 ```json
  29 {
  30   "source_records": {
  31     "dbpedia": 10085,
  32     "forbes": 2000,
  33     "fullcontact": 1931
  34   },
  35   "candidates": 289838,
  36   "pre_refinement_matches": 1617,
  37   "accepted_edges": 1617,
  38   "review_judgments": {
  39     "0": 1810,
  40     "1": 333
  41   },
  42   "entities": 12532,
  43   "cluster_sizes": {
  44     "1": 11203,
  45     "2": 1180,
  46     "3": 144,
  47     "5": 1,
  48     "4": 4
  49   },
  50   "fused_nonempty": {
  51     "id": 12532,
  52     "name": 12532,
  53     "founded": 10743,
  54     "country": 12231,
  55     "city": 10230,
  56     "industry": 8511,
  57     "assets": 2516,
  58     "revenue": 3825,
  59     "keypeople": 1083
  60   }
  61 }
  62 ```
<<<END FILE work/reproducibility_snapshot/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,entity_uri,companies,id,1.0
   3 dbpedia,org_name,companies,name,1.0
   4 dbpedia,established,companies,founded,1.0
   5 dbpedia,nation,companies,country,1.0
   6 dbpedia,headquarters,companies,city,1.0
   7 dbpedia,sector,companies,industry,1.0
   8 dbpedia,keypeople_name,companies,keypeople,1.0
   9 dbpedia,total_assets_val,companies,assets,1.0
  10 dbpedia,annual_income,companies,revenue,1.0
  11 forbes,forbes_url,companies,id,1.0
  12 forbes,company,companies,name,1.0
  13 forbes,region,companies,country,1.0
  14 forbes,business_segment,companies,industry,1.0
  15 forbes,asset_value,companies,assets,1.0
  16 forbes,sales_figure,companies,revenue,1.0
  17 fullcontact,Attribute_1,companies,id,1.0
  18 fullcontact,Attribute_2,companies,name,1.0
  19 fullcontact,Attribute_3,companies,country,1.0
  20 fullcontact,Attribute_4,companies,city,1.0
  21 fullcontact,Attribute_5,companies,keypeople,1.0
  22 fullcontact,Attribute_6,companies,founded,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/fusion_rules.json (8 lines)>>>
   1 {
   2   "preferred_records": {
   3     "founded": ["fullcontact_1808", "fullcontact_918", "fullcontact_1750", "fullcontact_966", "fullcontact_1027", "fullcontact_1648", "fullcontact_1462", "fullcontact_1335", "fullcontact_695", "fullcontact_1213", "fullcontact_1805", "fullcontact_832"],
   4     "keypeople": ["fullcontact_1656"]
   5   },
   6   "union_founders_for": ["http://dbpedia.org/resource/PPG_Industries", "http://dbpedia.org/resource/Sherwin-Williams"],
   7   "rationale": "Agent judgments from the supplied conflicting records: select company formation dates rather than obvious predecessor, renaming, or erroneous dates for a small set of clear conflicts. PPG and Sherwin-Williams provide complementary founder names across sources; Cobra Beer provides a clean founder name without an appended peerage title. All selected values occur in member source records. These judgments are not external labels."
   8 }
<<<END FILE work/fusion_rules.json>>>
<<<FILE work/pipeline_stats.json (33 lines)>>>
   1 {
   2   "source_records": {
   3     "dbpedia": 10085,
   4     "forbes": 2000,
   5     "fullcontact": 1931
   6   },
   7   "candidates": 289838,
   8   "pre_refinement_matches": 1617,
   9   "accepted_edges": 1617,
  10   "review_judgments": {
  11     "0": 1810,
  12     "1": 333
  13   },
  14   "entities": 12532,
  15   "cluster_sizes": {
  16     "1": 11203,
  17     "2": 1180,
  18     "3": 144,
  19     "5": 1,
  20     "4": 4
  21   },
  22   "fused_nonempty": {
  23     "id": 12532,
  24     "name": 12532,
  25     "founded": 10743,
  26     "country": 12231,
  27     "city": 10230,
  28     "industry": 8511,
  29     "assets": 2516,
  30     "revenue": 3825,
  31     "keypeople": 1083
  32   }
  33 }
<<<END FILE work/pipeline_stats.json>>>
<<<FILE work/refinement_rejected.csv (1 line)>>>
   1 id1,id2,score
<<<END FILE work/refinement_rejected.csv>>>
<<<FILE work/reproducibility_check.json (17 lines)>>>
   1 {
   2   "identical": true,
   3   "files_checked": 11,
   4   "sha256": {
   5     "blocking/candidates.csv": "3f5c997845ad85af83c897413330877611cf3a9f76d897b80667706563074150",
   6     "correspondences.csv": "a3c35b39f3824f9d0f515d24ccbf28645caae6aac107c5f6337343bc8a2b507d",
   7     "fused.csv": "e1420dae0e735743a3829bb7c6cfa58f235167202f6db979c5871c2982090055",
   8     "fusion/provenance.csv": "22e481a67b5deb40b3fedabdb491cee04a427752b4ab05e8df2898344bab1a08",
   9     "matching/scored_pairs.csv": "b2d52e3748ed92aea89a9f41710b5c70b56de11b291dfcdb5117147f48c4d851",
  10     "membership.csv": "66bb1ca8c6aff8c3c2b05534009cd9f176692c04c21140f5bd32205ca9b44514",
  11     "normalization/dbpedia.csv": "d54898fac8cd9a93ff5f45a05d7860d1bff862053e4a8d86950f2ab9511b1d8b",
  12     "normalization/forbes.csv": "618c79bd5fbf58eba6e0a98f01e06571eb65f8d9c8210b7d2dc524ea9032e2b7",
  13     "normalization/fullcontact.csv": "5169f4fdbed27157ad16614f526c9e031a8e833003013c3868bde5229a0b3aaf",
  14     "report.md": "8cd47b3b54a2bfec43096cd0e1c3d42bfc9c74834af96e9c81dfdd664624f582",
  15     "sm_mapping.csv": "a162c3b72035344615ad8bab8b79ce353f09207d5b8ffd69e393d4d4209b83e5"
  16   }
  17 }
<<<END FILE work/reproducibility_check.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 22,561,831 bytes; the same bytes as work/reproducibility_snapshot/blocking/candidates.csv (shown once)
submission/correspondences.csv: 125,274 bytes; the same bytes as work/reproducibility_snapshot/correspondences.csv (shown once)
submission/fused.csv: 1,724,104 bytes; the same bytes as work/reproducibility_snapshot/fused.csv (shown once)
submission/fusion/provenance.csv: 5,755,792 bytes; the same bytes as work/reproducibility_snapshot/fusion/provenance.csv (shown once)
submission/matching/scored_pairs.csv: 25,750,064 bytes; the same bytes as work/reproducibility_snapshot/matching/scored_pairs.csv (shown once)
submission/membership.csv: 1,067,872 bytes; the same bytes as work/reproducibility_snapshot/membership.csv (shown once)
submission/normalization/dbpedia.csv: 1,610,780 bytes; the same bytes as work/reproducibility_snapshot/normalization/dbpedia.csv (shown once)
submission/normalization/forbes.csv: 331,215 bytes; the same bytes as work/reproducibility_snapshot/normalization/forbes.csv (shown once)
submission/normalization/fullcontact.csv: 151,970 bytes; the same bytes as work/reproducibility_snapshot/normalization/fullcontact.csv (shown once)
submission/report.md: 7,265 bytes; the same bytes as work/reproducibility_snapshot/report.md (shown once)
work/industry_embeddings.npz: 4,929,084 bytes; binary (.npz), not opened
work/industry_map.csv: 348,111 bytes; CSV, 1,202 data rows; header: raw,count,industry,similarity,alternatives
work/industry_overrides.json: 41,766 bytes; JSON object of 925 keys, the first key "Automotive industry", values string
work/pair_debug.csv: 6,073,956 bytes; CSV, 22,538 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/pair_judgments.csv: 350,858 bytes; CSV, 2,143 data rows; header: id1,id2,decision,reason
work/reproducibility_snapshot/blocking/candidates.csv: 22,561,831 bytes; CSV, 289,838 data rows; header: id1,id2
work/reproducibility_snapshot/correspondences.csv: 125,274 bytes; CSV, 1,617 data rows; header: id1,id2,score
work/reproducibility_snapshot/fused.csv: 1,724,104 bytes; CSV, 12,532 data rows; header: _id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/reproducibility_snapshot/fusion/provenance.csv: 5,755,792 bytes; CSV, 74,203 data rows; header: _id,attribute,record_ids
work/reproducibility_snapshot/matching/scored_pairs.csv: 25,750,064 bytes; CSV, 289,838 data rows; header: id1,id2,score,decision
work/reproducibility_snapshot/membership.csv: 1,067,872 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
work/reproducibility_snapshot/normalization/dbpedia.csv: 1,610,780 bytes; CSV, 10,085 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/reproducibility_snapshot/normalization/forbes.csv: 331,215 bytes; CSV, 2,000 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/reproducibility_snapshot/normalization/fullcontact.csv: 151,970 bytes; CSV, 1,931 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/reproducibility_snapshot/sm_mapping.csv: 953 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/reviews/conflicts.csv: 24,857 bytes; CSV, 104 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/dateconflicts.csv: 18,553 bytes; CSV, 73 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/high0.csv: 43,484 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/high1.csv: 24,560 bytes; CSV, 92 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/low0.csv: 38,995 bytes; CSV, 150 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/low1.csv: 42,150 bytes; CSV, 150 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/low2.csv: 39,223 bytes; CSV, 144 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium0.csv: 44,575 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium1.csv: 44,434 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium2.csv: 43,486 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium3.csv: 42,199 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium4.csv: 45,477 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium5.csv: 44,290 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium6.csv: 43,523 bytes; CSV, 160 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance
work/reviews/medium7.csv: 33,457 bytes; CSV, 135 data rows; header: i,j,id1,id2,source1,source2,name1,name2,country1,country2,city1,city2,date1,date2,score,decision,sim,exact,acro,contain,extra,country,country_conflict,city,date,date_conflict,industry,finance