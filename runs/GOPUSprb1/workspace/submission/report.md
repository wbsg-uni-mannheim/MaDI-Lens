# Products integration — method report

Pipeline: `work/rebuild.sh` → `sm.py` → `normalize.py` → `blocking.py` → `features.py` → `match.py` → `fusion.py`.
Training scripts (`train.py`, `ce.py`) are not part of the rebuild; their outputs are cached in `work/state/`
(`matcher.pkl`, `ce3_scores.pkl`). Embeddings live in `work/emb/`. Running the rebuild in a fresh copy of the workspace reproduced every file byte-for-byte after sorting.

## Schema matching
All four sources have the same 25 attributes in the same order, under different names
(snake_case, camelCase, PascalCase and abbreviations). I checked the mapping by reading names and example values, e.g.
`depthMm`/`LengthMM`/`l_mm` → `length_mm`, `connector`/`conn` → `storage_connection_type`, `amt` → `price`.
All 96 correspondences are written with score 1.0 because they are rule-based.

## Normalization (`work/normalize.py`)
The same functions are applied to every source.
- brand: an alias map that case-folds names, merges subsidiaries/product lines into a manufacturer (e.g. `WD`/`WD_BLACK`/`Western Digital Corporation` → `Western Digital`;
  `Hewlett Packard Enterprise` → `HPE`; `XPG`/`A-DATA` → `ADATA`; `BarraCuda`/`IronWolf` → `Seagate`), and fills a missing brand from
  brand or product-line words in the record's own title (My Passport → Western Digital, SkyHawk/Exos → Seagate, T7/860 EVO → Samsung, …).
- storage_gb: if the raw value times 1000 appears as a TB capacity in the title (e.g. a raw `6.0` with "6TB" in the title), the value is multiplied by 1000.
  If the value is missing, it is taken from the first capacity in the title. 1 TB = 1000 GB.
- vram_gb: values ≥ 256 are treated as MB and divided by 1024; `1.024` becomes 1. If missing, it is parsed from "N GB" in a GPU title.
- speeds: values under 10 are multiplied by 1000 when the text says "GB/s". Dimensions: converted from cm or inch when the record's text shows that unit.
  Weight: converted from kg/lb/oz when the text says so; bare values under 5 are treated as kg.
- Values outside the schema min/max ranges are blanked.
- bus_type is canonicalized to the Storage_Interface taxonomy style: `SATA 6Gb/s`, `SATA 3Gb/s`, `SAS 12Gb/s`, `PCIe 3.0 x4`, `PCIe 4.0`,
  `USB 3.0` (this also covers 3.1/3.2 Gen 1), `USB 3.1 Gen 2` / `USB 3.2 Gen 2`, `USB 3.2 Gen 2x2`, `Thunderbolt 3`. PCIe generation and lane count are kept only when stated.
- interface_type is reduced to a family: SATA, NVMe, SAS, USB, USB-C, Micro USB, Lightning, mSATA, PCIe, M.2, U.2.
- memory_type follows the GPU_Memory taxonomy variants (GDDR6X, HBM2, …). `DDR6` on a GPU becomes GDDR6. NAND types are reduced to TLC/MLC/QLC/NAND.
- form_factor is mapped to the schema families `2.5-inch`, `3.5-inch`, `M.2`, `mSATA`, `Low Profile`, `ATX`, `External`. Other values are kept as given.
- storage_connection_type becomes `<size> <SATA|SAS>`, `M.2`, `USB`, `USB-C`, …. A bare size gets its interface appended when the record's interface or bus field names one.
- chipset_name is canonicalized, e.g. `GeForce RTX 2070 SUPER`, `Radeon RX 5700 XT`; `GF`→GeForce, `1650S`→`1650 SUPER`.
  color: common translations (Zwart/Negru/Sort → Black, Zilver → Silver, …) and case normalization.
  currency: `лв.`→BGN, `LEI`→RON. model_number: characters outside the schema pattern are removed.
- Attributes that the schema restricts to certain product types are blanked for other types (e.g. no storage_gb on GPUs).
- Per-attribute non-null counts before and after normalization are in `work/taxonomy_coverage.csv`.

## Blocking (`work/blocking.py`)
For every one of the 6 source pairs, restricted to compatible product_type (a missing type is compatible with any):
(a) the top-10 nearest neighbours in each direction over text-embedding-3-small embeddings (brand, title, model, MPN, description);
(b) the top-10 in each direction by char 3–5-gram TF-IDF cosine on brand/title/model/MPN;
(c) shared code tokens (alphanumeric tokens of length ≥ 6 containing digits, and normalized MPNs; tokens shared by more than 5 records are skipped).
The union is 89,048 pairs, about 2.3% of the cross product. 99.7% of the teacher's positive labels fall inside the candidate set. That check is optimistic, because the labeler's own blocking surfaced those pairs.

## Matching (`work/features.py`, `train.py`, `ce.py`, `match.py`)
- Labels: 6 labeling runs, one per source pair, with the smaller source on the left. Together they gave 8,105 labeled pairs, 1,485 of them positive.
  `scripts/eval_self.py split` divided them into disjoint sets: train 4,863 (891 positive) and val 3,242 (594 positive).
- Features: 31 interpretable features. These cover embedding, TF-IDF and fuzzy title similarity; numeric-token overlap; variant-keyword differences;
  shared or conflicting code tokens; MPN and model equality; brand and type equality; relative differences in capacity, VRAM, speed, RPM and cache;
  GPU-model token agreement; and equality of categorical attributes. A HistGradientBoosting model on these reaches val F1 0.73.
- Cross-encoder: DeBERTa-v3-large fine-tuned for 4 epochs on the train split only. Pairs were serialized as title plus key attributes plus a short description,
  with symmetric augmentation. At scoring time both pair orders are averaged. Val F1 is 0.93 (DeBERTa-v3-base reached 0.91).
- Final score = 0.8·CE + 0.2·GBM. The weight and the threshold (0.2) were chosen on the val split, where pairwise F1 is 0.937.
  `scored_pairs.csv` holds every candidate pair with this score and its decision (score ≥ 0.2).

## Clustering (`match.py`)
- The one-record-per-source assumption is false here. dataset_1 and dataset_2 have identical product-type counts, but the same product appears
  several times in one source (e.g. Samsung 860 EVO 1TB under MZ-76E1T0B/AM and MZ-76E1T0BW). A one-to-one assignment variant I tried
  lost recall: val closure F1 0.84.
- Final method: greedy average-linkage over the decided edges, in descending score order. Two clusters merge only if the mean score over all their
  cross-source record pairs is ≥ 0.3 (non-candidate pairs count as 0), and only if no explicit colors conflict. The color veto exists because the teacher
  labels color variants such as red/black My Passport and T5 Rose Gold as different entities.
  A veto on model-number conflicts was also tested and rejected, because it cost recall on val.
- Result: 969 clusters. Sizes: 241 singletons, 113 of size 2, 167 of size 3, 364 of size 4, and 84 larger than 4 (largest 13).
- `correspondences.csv` holds the decided edges (score ≥ 0.2) whose endpoints end up in the same cluster: 3,977 pairs.
- Self-measured on the val labels: correspondences P 0.943, R 0.887, F1 0.914. Closure over membership: P 0.886, R 0.906, F1 0.896.
  The val negatives are hard near-misses picked by active learning, so precision there is a lower bound. Recall is optimistic.
  Linkage thresholds from 0.25 to 0.5 all scored about the same; I took the recall-leaning end.

## Fusion (`work/fusion.py`)
Fusion reads the final `membership.csv` and the normalized tables.
- Categorical and text attributes: majority vote on a canonical key (case-folded; model and model_number with punctuation removed).
  Ties go to the more specific (longer) value, then to source order. The most frequent spelling within the winning group is emitted.
- Numeric attributes: the value with the largest support within 2% tolerance; ties go to source order.
- Title and description: the majority value, otherwise the first member in source order. Empty values never vote. Type-inapplicable attributes are blanked.
- `fusion/provenance.csv` lists the member records that support each fused value. `id` is set equal to `_id`.

## Known weaknesses
- Teacher labels are inconsistent about different HP/HPE spare and option part numbers, and about regional MPN suffixes.
  My clusters follow the teacher's majority behaviour, which merges them; the entity definition may intend them as separate.
- Brand canonical spellings (Western Digital vs WD, HPE) and the canonical forms for form_factor and connection type are my own guesses at the expected vocabulary.
- Dimension and weight unit fixes are heuristic, and these attributes are sparse.
- The cached cross-encoder scores are tied to the current candidate set. Changing normalization or blocking requires rerunning `ce.py` and `train.py`.
