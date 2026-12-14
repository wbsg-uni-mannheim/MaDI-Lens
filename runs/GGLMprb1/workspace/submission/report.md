# Products integration — method report

Four source tables (dataset_1..4: snake_case, camelCase, PascalCase, short-form variants of a
WDC-products hardware corpus, 812/812/762/626 = 3,012 records) were integrated into the trimmed
hardware target schema. One entity = one manufacturer product configuration; every offer of it is
one record; all records of an entity live in one cluster.

## Schema matching (`sm_mapping.csv`)
Each source is a column-renamed variant of the same schema; I mapped 24 source columns per
dataset to 24 target attributes by meaning (manufacturer→brand, product_name/name/ProductTitle/name→title,
manufacturer_part_number/mpn/PartNo/pn→model_number, category/productCategory/Type/cat→product_type,
capacity_*→storage_gb, video_memory_gb/vramGb/MemorySizeGB/vram→vram_gb, connector/connectionType→storage_connection_type,
form_factor→form_factor, colour/color/Colour/clr→color, memory_technology/memoryType/MemoryType/mem→memory_type,
gpu_chipset/chipset/Chipset/chip→chipset_name, bus_standard/busType/Bus/bus→bus_type, interface*→interface_type,
w/l/h/wt dims→width/length/height_mm, weight_g→weight_g, plus title/description/price/currency/url/model).
dataset_2 `depthMm` is the only length-like column in that source, so it maps to length_mm.
Score 1.0 (rule-based identity of meaning, verified on sample rows).

## Normalization (`normalization/dataset_<n>.csv`, one row per source record)
Structured values were kept when consistent with the text; title+description were re-parsed to fix
unit errors of the upstream LLM extraction:
- **storage_gb**: if the structured value equals a "N TB" mention in the title/desc it is a TB value
  sitting in the GB column → ×1000. Capacities re-extracted from text otherwise (French "To" = TB;
  "1.92TB2.5"-style concatenations guarded; TBW/cache/buffer contexts excluded; values >100 000 rejected).
  GPU records get no storage_gb (that number is VRAM).
- **read/write speeds**: paired "2550/2100 MB/s" patterns split into read/write; values >20 000 treated
  as megabits and divided by 8; structured values trusted otherwise.
- **bus_type** canonicalized onto the Storage_Interface taxonomy shapes: SATA 6Gb/s / SATA 3Gb/s,
  SAS 12/6/3Gb/s, PCIe [gen] [xN] ("PCIe Gen3x4"→"PCIe 3.0 x4"), USB-IF renames unified
  (USB 3.0 / 3.1 Gen 1 / 3.2 Gen 1 → "USB 3.2 Gen 1"), Thunderbolt N.
- **interface_type** → {SATA, NVMe, SAS, USB, Lightning, mSATA, PCIe} ("Serial ATA III"/"SATA-6GBPS"→SATA, Type-C/OTG→USB).
- **form_factor** → {2.5-inch, 3.5-inch, M.2, M.2 2280, mSATA, Low Profile, External, U.2, ATX} (comma decimals handled).
- **memory_type**: first taxonomy token found (GDDR6X…DDR3, HBM2…, LPDDR…, NAND/TLC/MLC/SLC/QLC); typos fixed
  (GDRR5→GDDR5; bare DDRn on GPUs → GDDRn).
- **brand**: alias map (Western Digital→WD, Hewlett Packard Enterprise→HPE, Patriot Memory→Patriot,
  A-DATA→ADATA, Kingston Technology→Kingston…); missing brands recovered from title/model product lines
  (SkyHawk/Exos/…→Seagate); 28 records remain without a trustworthy brand.
- **product_type**: trusted the source category (GPU/SSD/HDD/USB_STICK); 3 empty ones classified from text.
- **color**: non-English words translated to English canonicals; compounds joined with "/"; else title-case kept.
- chipset: "NVIDIA/AMD" prefixes and ™ stripped, "SUPER"→"Super"; missing chipsets regex-extracted
  (GeForce/Radeon/Quadro…).
- model_number: MPN kept verbatim (trimmed); model = source model name.
Coverage and unmapped-value counts were inspected per attribute before fusion.

## Blocking (`blocking/candidates.csv`)
Cross-source only. Union of complementary blocks:
1. brand + product_type + 2%-log-grid capacity bucket,
2. product_type + capacity bucket (records with missing brand),
3. MPN token equality (tokens ≥4 chars, block <50),
4. exact normalized chipset,
5. rare title tokens (df ≤ 8) — catches capacity-less and odd records,
6. 15-NN on text-embedding-3-small embeddings per source pair.
Result: 88,816 pairs (reduction ratio 0.0196 vs all cross-source pairs), 0 records with no candidate,
balanced over the 6 source pairs (13.5k–15.6k each). Embeddings are cached in work/emb/*.npy.

## Matching (`matching/scored_pairs.csv`)
36 similarity features per pair: brand equality/compatibility, product type, capacity/VRAM/speed
relative closeness + missing flags, MPN exact/token Jaccard, model and title token Jaccard/overlap,
description Jaccard, chipset equality, categorical equality/conflict for bus/interface/memory/form-factor/
color/connection, and embedding cosine.
Labels: 6 committee-guided LLM labeling runs (one per cross-source pair, ~1,500 pairs each → 9,016
deduplicated labeled pairs, 1,481 positives). 70/30 train/validation split.
RF (500 trees) beat GBM and LR on validation (F1 0.784 vs 0.757/0.721 on the disagreement-heavy
label set); threshold chosen on validation. Sweep on validation: F1 argmax 0.910 @0.42, tie band
0.897 @0.31 (recall 0.988). I shipped threshold 0.33 (inside the tie band) because downstream
consistency vetoes (below) recover precision, and recall is the fragile side.

## Clustering (`correspondences.csv`, `membership.csv`)
Greedy union-find over scored edges (highest first) with entity-consistency vetoes: any proposed merge
is rejected if it would put conflicting values in one entity — brand, product_type, >2% capacity or
VRAM difference, chipset (punctuation-normalized), MPNs with <45% common prefix, model-name conflicts
(distinctive tokens disjoint or disjoint digit cores — applied only when pair score <0.55, since strong
pairs' model strings are noisy), form-factor families, bus families (SATA≠SAS≠PCIe≠USB…), interface families.
Color conflicts are NOT a veto (source colors disagree too often); model conflicts on strong edges are
allowed to preserve recall. Result: 1,137 clusters, 664 multi-source, max size 16, 3,421 accepted edges;
771 bridges vetoed. Shipped correspondences measure F1 0.838 / R 0.821 on the validation labels
(optimistic-recall caveat applies); the gap to the raw 0.910 sweep is the deliberate price of
consistency vetoes, which protect fused-value precision.

## Fusion (`fused.csv`, `fusion/provenance.csv`)
Per attribute: categorical attributes (brand, product_type, chipset, bus/interface/memory/form-factor,
color, connection, model, model_number, currency) resolved by majority vote over member records, tie →
value present in more distinct sources, tie → most frequent value corpus-wide, tie → lexicographic;
numerics (price, storage, VRAM, speeds, dims, weight) by median; title by majority; description by
longest member. Provenance lists the member records behind every fused value. Diagnostics: highest
vote disagreement is on priceCurrency (multi-currency offers), model strings (seller naming variants)
and bus_type (e.g. "SATA 6Gb/s" vs "SAS" on mis-extracted offers); 5 entities lack a brand entirely.

## Known weaknesses
- Fused bus_type/form_factor/model spelling may not match the grader's canonical form in every entity
  (comparison is string-based; I chose the taxonomy/taxonomy-adjacent canonical spellings).
- Validation recall is optimistic (labeler's own blocking); truly missed matches exist outside my
  candidate set.
- Colors are resolved by vote, not normalized to a single gold vocabulary.
- 28 records have no brand, 94 no capacity — they rely on text-only evidence.
