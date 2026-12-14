# Task brief: products

Integrate the source tables under `task/input/data/` into one consolidated
table conforming to `task/input/schemamatching/target_schema.json`.

## What counts as one entity

One entity is one specific product configuration as its manufacturer sells it, not a product family and not a single seller's offer. Every offer of that configuration belongs to one entity; a variant with a different specification is a different entity.

## Workspace inventory

- task/input/data/dataset_1.json (1,039,570 bytes)
- task/input/data/dataset_1_metadata.json (6,917 bytes)
- task/input/data/dataset_2.json (879,125 bytes)
- task/input/data/dataset_2_metadata.json (6,812 bytes)
- task/input/data/dataset_3.json (754,472 bytes)
- task/input/data/dataset_3_metadata.json (6,768 bytes)
- task/input/data/dataset_4.json (542,188 bytes)
- task/input/data/dataset_4_metadata.json (6,694 bytes)
- task/input/schemamatching/GPU_Memory_Taxonomy.csv (364 bytes)
- task/input/schemamatching/Product_Type_Taxonomy.csv (624 bytes)
- task/input/schemamatching/Storage_Interface_Taxonomy.csv (677 bytes)
- task/input/schemamatching/target_schema.json (6,316 bytes)

This is ALL the data for this task. There is no labeled training, validation,
or test data anywhere in the workspace. The files under `task/` are
read-only.

## Deliverables (details in refs/SUBMISSION_SPEC.md)

**Keep `submission/` up to date.** Each file holds the output of the latest
run of its stage, also during your work, not only at the end. At the end, all
files must come from one final revision of your pipeline. Never leave a partly
written file under a final name: write `<name>.csv.tmp` and rename it.

- `sm_mapping.csv`: as specified.
- `normalization/<source>.csv`: one file per source table, named like the
  source, covering every record of that source. Columns: `record_id` (the
  source table's own ids, exactly as in the source) and the target attributes,
  holding your normalized values in the target schema's format as they enter
  fusion. Integers are written without `.0`; values are compared as exact
  strings.
- `blocking/candidates.csv`: `id1,id2`, your full candidate set (required).
- `matching/scored_pairs.csv`: `id1,id2,score,decision`. Every candidate pair
  your matcher scored, with its score and your 0/1 match decision, before any
  one-to-one or clustering step.
- `correspondences.csv`: `id1,id2,score`. The pairs you accept as matches
  after any one-to-one or clustering step: the accepted edges, not the pairs
  implied by cluster closure.
- `membership.csv` and `fused.csv`: as specified.
- `report.md`: your method per stage.
- Optional: `fusion/provenance.csv` with `_id,attribute,record_ids`
  (`record_ids` as `|`-separated ids): the member records each fused value
  was taken from.

`work/rebuild.sh` must regenerate every data file in `submission/` (see the
spec).

## Notes

none
