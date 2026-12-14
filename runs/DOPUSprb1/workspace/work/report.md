# Products integration: method report

All code is in `work/src/`. `work/rebuild.sh` runs `run.py`, which rebuilds every data file in
`submission/` from the scripts and the cached artifacts in `work/cache/` (title embeddings and the
trained pair model). The rebuild makes no network calls and does no training. `embed.py` (fetches
embeddings) and `train.py` (trains the pair model) were each run once, and their outputs are cached.

## 1. Schema matching (`sm_mapping.csv`)
The four source tables each have the same 25 columns in the same order, under different names
(snake_case, camelCase, PascalCase, abbreviations). I matched each column by name and description,
using the metadata files, and confirmed the matches against the value distributions
(for example `depthMm`/`LengthMM`/`l_mm` → `length_mm`, and `connector`/`conn` → `storage_connection_type`).
This is a 1:1 mapping for every source, and every score is 1.0.

## 2. Normalization (`normalization/<source>.csv`, `normalize.py`)
- **brand**: an alias table maps variants to one name (WD/Western Digital → `Western Digital`,
  Kingston Technology → `Kingston`, A-DATA/XPG → `ADATA`, Hewlett Packard Enterprise → `HPE`, and so on). If the
  brand is missing, it is taken from known brand words in the title. If that also fails, it is taken from
  title tokens that occur almost only under one brand (≥3 occurrences, ≥90% under that brand).
- **storage_gb**: TB→GB uses ×1000. Values under 30 that are really TB figures are corrected using the
  title and description and the product type. Binary sizes are mapped back (2048 → 2000 when the title
  says 2 TB). When the title contains exactly one capacity and it contradicts the extracted value, the
  title wins.
- **vram_gb**: MB→GB (8192 → 8). **Speeds**: GB/s→MB/s when only GB/s appears in the text.
- **chipset_name**: one canonical form (`GeForce RTX 2070 SUPER`, `Radeon RX 5700 XT`,
  `Quadro P1000`, `Radeon Pro WX 7100`). The chipset parsed from the title takes precedence over the
  extracted field, unless the field is a more specific form of it.
- **bus_type**: taxonomy-style values (`SATA 6Gb/s`, `SAS 12Gb/s`, `PCIe 3.0 x4`, `USB 3.0`,
  `USB 3.2 Gen 2`, `Thunderbolt 3`). **interface_type**: SATA/NVMe/SAS/USB/USB-C/USB-A/Micro USB/Lightning/mSATA.
- **storage_connection_type** / **form_factor**: `2.5-inch`, `3.5-inch` (with SATA/SAS where given),
  `M.2`, `M.2 2280`, `mSATA`, `Low Profile`, `External`, …
- **memory_type**: GDDR/HBM/DDR generations (a GPU listed as `DDR6` becomes `GDDR6`).
  **color**: foreign colour names translated (Zwart → Black, Negru → Black, Zilver → Silver, …).
- Numbers are written without a trailing `.0`. Record ids are exactly the source ids.

## 3. Blocking (`blocking/candidates.csv`)
- Title embeddings (`text-embedding-3-large`, brand + title), computed once and cached.
- For each record and each source: the 8 nearest neighbours of a compatible product type. Also the
  15 nearest neighbours among records with the same capacity and brand family. Also every pair sharing
  a "strong" part-number code: an alphanumeric token from the title or MPN field that appears only with
  one capacity.
- The file lists every cross-source pair the matcher scored. That is these candidates plus the pairs
  examined while records were assigned to clusters: 73,588 pairs.

## 4. Matching (`matching/scored_pairs.csv`, `pairs.py`, `train.py`)
- **Hard rules** (score 0): different product type; different brand family (overridden by a shared
  strong code); capacity differs by >3%; VRAM, chipset or GPU memory type differ.
- **Features**: embedding cosine; IDF-weighted Jaccard and one-sided distinctive-word mass on titles with
  part numbers masked out; conflicts in RPM, link speed, form factor, protocol (USB/NVMe/SAS/SATA) and
  cache; product-line conflicts (WD Red vs Blue, IronWolf vs BarraCuda); model-designator conflicts
  (P1 vs P5, S4510 vs S4610, 860 vs 870, X300 vs P300); modifier mismatches (EVO vs EVO Plus, Pro);
  GPU board-series conflicts (Dual/TUF/Strix/Phoenix/Ventus/…); OC mismatch; colour conflicts;
  conflicts in the brand-specific vocabulary.
- **Classifier**: XGBoost trained on my own pseudo-labels, which are not ground truth. Positives are
  pairs that share a strong part-number code. Negatives are pairs whose codes follow the same numbering
  scheme but differ. I dropped negatives with no visible title difference once codes are masked
  (3,100 pairs, 25% positive). The code relation itself is not a feature. The 5-fold CV AUC on these
  pseudo-labels is 0.94 (accuracy 0.89). That measures agreement with my own labels, not correctness.
- **Final score**: the classifier probability, raised to ≥0.97 by a shared strong code and capped at
  ≤0.1 by conflicting codes, then reduced for line, model, series, modifier and colour conflicts.
  Decision = score ≥ 0.42.

## 5. Clustering (`correspondences.csv`, `membership.csv`)
- **Structural finding**: dataset_1 and dataset_2 have exactly the same record count for every product
  type (HDD 253, SSD 246, GPU 231, USB_STICK 82). dataset_3 has 762 records and dataset_4 has 626.
  Taken together, this fits offers being dealt round-robin to the sources: every entity has a dataset_1
  and a dataset_2 offer, entities with ≥3 offers have a dataset_3 offer, and entities with ≥4 have a
  dataset_4 offer. A maximum-weight dataset_1↔dataset_2 assignment gave 591 of 812 pairs a score ≥ 0.6.
  The cluster shape counts that came out of the pipeline also fit this: 53 entities of shape (1,1,0,0)
  and 140 of shape (1,1,1,0), against the 50 and 136 that the record counts imply.
- **Algorithm**:
  1. Hungarian assignment dataset_1↔dataset_2. A pair is accepted if its score is ≥ 0.03 and it has no
     cannot-link.
  2. Hungarian assignment of dataset_3, then dataset_4, onto clusters that contain a dataset_1/2 record.
     The weight is the mean of the top-3 member scores. dataset_4 gets a small bonus for clusters that
     already have a dataset_3 record.
  3. Leftover singletons attach to the best compatible cluster. The threshold is 0.1 if that cluster
     has no record from the singleton's source, and 0.42 otherwise.
  4. Clusters are merged by average linkage ≥ 0.6, for entities with several offers per source.
  - Cannot-link (never joined): hard conflicts, conflicting codes, generic/brandless pairs with
    dissimilar titles, and line, model, series, modifier, colour or form-factor/protocol conflicts.
    A shared strong code overrides these soft cannot-links.
- `correspondences.csv` holds the accepted edges inside the final clusters: assignment edges ≥ 0.03
  plus scored pairs ≥ 0.42. Result: 903 clusters, of which 500 are (1,1,1,1) and 109 are singletons.

## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
- For each attribute, a majority vote over the members' normalized values. Ties go to the longer
  (more specific) value. Numbers are grouped within 2% and the most common value of the largest group
  is used.
- If no member has a value, it is filled from the titles: capacity, VRAM, memory type,
  interface (NVMe/SAS/SATA), form factor (2.5/3.5-inch, M.2), and model number (strong code).
- Attributes that do not apply to the product type are blanked (no storage fields for GPUs, no
  chipset or VRAM for storage). `_id` = `e_<smallest member id>`. Provenance lists the members that
  supplied each value.

## What I measured
I have no labels. The only quantitative checks are the pseudo-label CV above and the agreement of the
cluster shapes with the source-structure prior. Everything else is manual inspection of random samples
by score band, cluster size, and the singletons left over.

## Known weaknesses
- GPU variants (OC vs non-OC, EVO, Advanced) are hard to tell apart from titles alone. The model
  under-scores many true GPU matches, so the clustering relies on the assignment structure for them.
- Offers that are the same apart from the MPN generation (WD20PURZ vs WD20PURX, ST3000VX009 vs VX010)
  may be merged or split differently from the gold standard.
- Generic unbranded USB-stick listings are matched only when their titles are almost identical.
- The canonical brand, form-factor and bus-type spellings are guesses at the target conventions.
