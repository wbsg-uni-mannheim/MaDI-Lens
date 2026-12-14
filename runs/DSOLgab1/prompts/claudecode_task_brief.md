# Task brief: games

Integrate the source tables under `task/input/data/` into one consolidated
table conforming to `task/input/schemamatching/target_schema.json`.

## What counts as one entity

One entity is one video game on one specific platform. The same game released on another platform is a different entity.

## Workspace inventory

- task/input/data/dbpedia.csv (4,708,497 bytes)
- task/input/data/dbpedia_metadata.json (2,532 bytes)
- task/input/data/metacritic.csv (2,507,396 bytes)
- task/input/data/metacritic_metadata.json (2,811 bytes)
- task/input/data/sales.csv (789,396 bytes)
- task/input/data/sales_metadata.json (3,107 bytes)
- task/input/schemamatching/ESRB_Rating_Taxonomy.csv (1,330 bytes)
- task/input/schemamatching/Gaming_Platforms_Taxonomy.csv (6,725 bytes)
- task/input/schemamatching/Video_Game_Genres_Taxonomy.csv (9,023 bytes)
- task/input/schemamatching/target_schema.json (4,304 bytes)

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
