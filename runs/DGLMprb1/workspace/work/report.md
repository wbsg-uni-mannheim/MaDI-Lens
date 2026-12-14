# Products integration report

## Overview

Four source tables (`dataset_1..4`) are schema variants of the same WDC-Products-style
hardware listings (812 / 812 / 762 / 626 records, 3012 total, ids disjoint across
sources). The task was to normalize them to the trimmed hardware schema, resolve
entities (one entity = one specific product configuration sold under any number of
offers), and fuse one row per entity.

The whole pipeline lives in `work/pipeline.py` (single file, deterministic, no
network, no training) and is regenerated end-to-end by `work/rebuild.sh`.

## Schema matching (`sm_mapping.csv`)

The four sources carry the same 24 payload attributes under four naming styles
(snake_case, camelCase, PascalCase, short-form). Each source column was mapped to the
target attribute by a hand-built but verifiable correspondence table
(`COLMAP` in `work/pipeline.py`), score 1.0 everywhere: e.g. `manufacturer/brandName/Brand/mfr -> brand`,
`manufacturer_part_number/mpn/PartNo/pn -> model_number`, `connector/connectionType/Connector/conn -> storage_connection_type`,
`video_memory_gb/vramGb/MemorySizeGB/vram -> vram_gb`, `depthMm/LengthMM/l_mm -> length_mm`, etc.

## Normalization (`normalization/dataset_*.csv`)

One row per source record with the source's own `id`. Key points:

- **Units were repaired per record, guided by title/description text.**
  - `storage_gb`: values <= 40 GB for HDD/SSD that appear in the text as "N TB" (or are
    typical TB sizes) are multiplied by 1000 (2.0 -> 2000, 1.92 -> 1920); USB sticks stay in GB.
  - `vram_gb`: MB-denominated raw values (8192, 6144, 4096, 1024) are divided by 1024
    (8192 -> 8); fractional GB values whose MB equivalent is a multiple of 1024 are
    renormalized (1.024 -> 1).
  - `width/length/height_mm`: sub-2 values are inches -> x25.4 (0.69 in = 17.5 mm SanDisk
    Cruzer, 0.9 in = 22.86 mm M.2) unless the text marks them differently.
  - `weight_g`: values < 5 are kg (x1000) or oz (x28.35) depending on the text / product type.
- **Categorical canonicalization**: `bus_type` -> SATA 6Gb/s / SATA 3Gb/s / SAS 12Gb/s /
  PCIe 3.0 x4 / USB 3.0 / USB 3.1 Gen 2 / Thunderbolt 3 ... (USB-IF renames folded:
  USB 3.0 = USB 3.1 Gen 1 = USB 3.2 Gen 1); `interface_type` -> SATA/NVMe/SAS/USB/USB-C/mSATA...;
  `memory_type` -> GDDR6X/GDDR6/.../HBM2/DDR4/TLC/MLC...; `form_factor` -> 2.5-inch / 3.5-inch /
  M.2 2280 / M.2 / Low Profile...; `storage_connection_type` reduced to ordered spec tokens
  (e.g. `3.5-inch SATA`, `2.5-inch SAS`, `M.2`); brand aliases (Western Digital->WD,
  ASUS/华硕, ADATA/XPG, Patriot Memory->Patriot, Sapphire Technology->Sapphire...).
- Prices are parsed to floats (including "2.06655E4" style), currency uppercased.

## Blocking (`blocking/candidates.csv`)

Cross-source pairs only (same-source offers can never form a submitted pair). Keys:
exact normalized `storage_gb`, exact `vram_gb`, (product_type, brand), MPN tokens
(>=4 chars), and rare model/title tokens (document frequency <= 80 for model tokens,
<= 40 for title tokens). 284,521 candidate pairs, same product_type enforced.

## Matching (`matching/scored_pairs.csv`)

Weighted feature score per candidate pair:

- title similarity: Jaccard over all title tokens (w 0.18) + Jaccard over *rare,
  non-spec tokens* (df <= 30, capacity/unit/rpm tokens excluded - w 0.26);
- model/MPN token Jaccard (w 0.15);
- exact MPN equality (w 0.20);
- brand equality (w 0.05);
- numeric agreement of capacity/vram/read/write (2% full credit, 10% half, w 0.12);
- categorical agreement of chipset/memory/bus/interface/connection/form_factor/color (w 0.16).

Hard constraints that force a non-match:
- GPU chip-variant conflict (GTX 1660 vs 1660 SUPER, RTX 2070 vs 2070 SUPER ...);
- GPU line-token conflict (Strix vs Dual vs Turbo vs TUF ...);
- HDD/SSD series-phrase conflict (longest-match phrases: WD Red vs Red Pro vs Purple,
  BarraCuda vs SkyHawk vs IronWolf vs Exos, Samsung 860 EVO vs 860 QVO vs 970 EVO Plus...);
- near-identical but different MPN chunks (ST8000NM000A vs ST8000NM0055, O8G vs A8G ...);
- rotation-speed conflict (5400 vs 7200);
- different brand (manufacturer) when both known - a configuration is defined by its
  manufacturer, so cross-brand offers never match;
- capacity/VRAM conflict (both present, >10% apart) blocks the decision;
- >= 2 conflicting categorical specs.

Positive decision = score >= 0.52 with supporting evidence (rare-token overlap >= 0.4,
or model overlap >= 0.6, or exact MPN, or full title overlap >= 0.7), or exact MPN with
any title signal. 2,730 pairs decided 1 of 284,521.

## Clustering & correspondences (`correspondences.csv`)

Accepted edges are sorted by score and merged with union-find under cluster-level
compatibility checks (same constraints evaluated over the whole merged member set:
brand compatibility, capacity/VRAM closure, chipset/series/MPN/GPU-line compatibility,
rare-token intersection). This prevents transitive over-merging through generic offers
(e.g. a no-brand "GeForce GTX 1050 Ti 4GB" bridging ASUS, MSI and Gigabyte cards).
`correspondences.csv` contains exactly the accepted pair edges (2,730), not cluster closure.

Result: 1,522 entities; 835 singletons, largest cluster 10 records.

## Fusion (`fused.csv`, `fusion/provenance.csv`)

Per attribute, the fused value is the most frequent non-null normalized value among
member records (ties broken toward the shorter value); numbers are written without
trailing `.0`. Provenance lists the member record ids that supplied each fused value.
`membership.csv` maps every record to its entity `_id` (`E#####`), including singletons.

## Self-evaluation and known weaknesses

- No labels exist in the workspace, so thresholds were tuned by manually reviewing
  borderline pairs and cluster composition (all four datasets were inspected at score
  cut-offs, and the largest clusters were audited for over-merging).
- Known weaknesses: (a) offers with generic titles, missing brand and missing MPN can
  only be resolved by capacity + rare-token overlap, so some true merges (especially
  cross-language listings) are missed; (b) "line" phrases cover the common Seagate/WD/
  Samsung/Kingston/GPU families but not every vendor naming, so a few sub-variant
  confusions remain (e.g. Waterforce WB vs plain Aorus RTX 2080 SUPER); (c) the TB->GB
  x1000 convention and the MB->GB /1024 convention for VRAM are assumptions about the
  gold normalization.
