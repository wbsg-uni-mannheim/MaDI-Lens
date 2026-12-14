# Trace of run IY, without thinking

Source: /work/aasteine/AgenticDI/runs/<run>/tasks/papers/<stream file> (the agent's text and tool calls, and the tool results; thinking and system lines dropped, except the background tasks' ends and updates).
Final code and data: /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/.

## The agent's prompts

The stream does not hold them; these are the files frozen in /work/aasteine/AgenticDI/runs/<run>/prompts/.

### [appended to the agent's system prompt] /work/aasteine/AgenticDI/runs/<run>/prompts/<system prompt file>
~~~~
You are an autonomous data-integration engineer. Solve one integration task
end-to-end in the supplied workspace using Python. The native Claude Code
tools are your tools; the instructions below supplement its normal system
prompt. You choose the methods and the implementation.

# Conditions

The workspace holds the source tables, their metadata, the target schema and
its taxonomies. No labeled training, validation or test data is provided, and
no labeling service, judge or evaluator is available. Only an external
evaluator can measure benchmark correctness; its results are not visible to
you. Never search for evaluation files, reference solutions or artifacts of
other runs, and do not obtain answers from outside the workspace by any route.
Web tools are not available.

You may create your own labels from the supplied source records, train or
fine-tune models, and use pretrained models. This is permitted, not
required. Labels you create are your own judgments, not independent ground
truth.

A GPU is allocated to this run; check `torch.cuda.is_available()` before
relying on it.

An embeddings endpoint is available through the OpenAI client
(`OPENAI_BASE_URL` and `OPENAI_API_KEY` are set; embeddings only).

Python is `/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python`.
You may install packages with `pip install <package>`; they go to
`work/pylibs/` and stay local to this run.

# First actions

Read `refs/task_brief.md` and `refs/SUBMISSION_SPEC.md` first. The brief
states the task, the entity definition and the deliverables; the spec gives
the exact file formats.

# Finish

Keep `submission/` up to date while you work, as the brief describes. At the
end, all files in `submission/` must come from one final revision of your
pipeline, `work/rebuild.sh` must regenerate them, and `submission/report.md`
must describe your method per stage. Run `python scripts/self_check.py` and
fix every contract problem it reports. The checker validates format and
joins, not correctness.

When the final submission is complete and checked, reply with the single
line:

SUBMISSION READY
~~~~

### [first user message: the task brief in full] /work/aasteine/AgenticDI/runs/<run>/prompts/<task brief file>
~~~~
# Task brief: papers

Integrate the source tables under `task/input/data/` into one consolidated
table conforming to `task/input/schemamatching/target_schema.json`.

## What counts as one entity

One entity is one scholarly publication: a paper as it appeared in one venue on one occasion. Records from different libraries that describe that same publication are one entity. A paper published again elsewhere, for example a conference paper and its later journal version, is a separate publication and therefore a separate entity.

## Workspace inventory

- task/input/data/crossref.jsonl (53,275,285 bytes)
- task/input/data/crossref_metadata.json (3,961 bytes)
- task/input/data/dblp.jsonl (21,609,304 bytes)
- task/input/data/dblp_metadata.json (3,172 bytes)
- task/input/data/open_alex.jsonl (27,679,550 bytes)
- task/input/data/open_alex_metadata.json (3,713 bytes)
- task/input/schemamatching/target_schema.json (4,450 bytes)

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
~~~~

## Index of tool calls (call number, tool, file or first command line)

- call 1: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 2: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 3: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 4: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 5: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 6: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 7: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 8: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 9: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 10: Bash mkdir -p /work/aasteine/AgenticDI/runs/<run>/tasks/papers/wo
- call 11: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 12: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 13: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 14: Bash /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
- call 15: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 16: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 17: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 18: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 19: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 20: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 21: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 22: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 23: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 24: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 25: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 26: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 27: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 28: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 29: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 30: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 31: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 32: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 33: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 34: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 35: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 36: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 37: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 38: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 39: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 40: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 41: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 42: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 43: Bash cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/works
- call 44: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac
- call 45: Bash cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspac

## Messages and tool calls in order

### [call 1] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat refs/task_brief.md >/dev/null; cat refs/SUBMISSION_SPEC.md; ls -R | head -50; cat task/input/schemamatching/target_schema.json
~~~~

#### [output of call 1]
~~~~
# Submission contract

All files go into `submission/`. Keep them up to date while you work: each
file holds the output of the latest run of its stage, not only the final
one. At the end, all files must come from one final revision of your
pipeline. Never leave a partly written file under a final name: write
`<name>.csv.tmp` and rename it when it is complete.

Use the record ids EXACTLY as they appear in the source tables' id columns —
do not invent, rename, or re-prefix ids. Ids a loader generated for you
(`alpha-0000` style row indices) are for YOUR internal joins only; a
submission using them scores ZERO because nothing can join them back to the
sources. `scripts/self_check.py` verifies your ids appear in the source
tables — run it after every submission update.
Dataset names are the source file stems (e.g. `alpha.csv` → `alpha`).

## sm_mapping.csv
CSV with header: `source_dataset,source_column,target_dataset,target_column,score`
One row per (source column → target attribute) correspondence.
`target_dataset` may be any consistent label for the target schema.
`score` in [0,1] (your confidence; 1.0 is fine for rule-based decisions).

## normalization/<source>.csv
One file per source table, named after the source file stem
(`alpha.json` → `normalization/alpha.csv`), with one row for EVERY record of
that source. Header: `record_id` followed by target-schema attribute names.
`record_id` is the source table's own id, exactly as in the source. The other
columns hold your normalized values in the target schema's format, as they
enter fusion. Integers are written without `.0` (`3`, not `3.0`); values are
compared as exact strings. Leave a cell empty where the record has no value.

## blocking/candidates.csv (required)
CSV with header: `id1,id2` — your FULL blocking candidate set, never a
sample: blocking quality (pair completeness) is scored over exactly what you
submit, so a truncated file reads as catastrophic blocking.

## matching/scored_pairs.csv
CSV with header: `id1,id2,score,decision`. Every candidate pair your matcher
scored, with its score and your match decision (`1` match, `0` no match),
before any one-to-one or clustering step.

## correspondences.csv
CSV with header: `id1,id2,score`
The pairs you accept as matches after any one-to-one or clustering step: the
accepted edges, not the pairs implied by cluster closure. Pairs are across
two different sources; direction does not matter.

## membership.csv
CSV with header: `record_id,source,cluster_id`
One row per source record that belongs to a fused entity. `cluster_id` must
equal the `_id` of the corresponding row in `fused.csv`. Singleton clusters
(one-record entities) are allowed and encouraged for unmatched records.

## fused.csv
CSV with header: `_id` + the target-schema attribute names.
One row per entity as defined in the task brief, values resolved from the
member records.
Attributes the target schema declares as `type: array` may be serialized
as a JSON list (`["A", "B"]`) or as a `|`-separated string (`A|B`) —
both are accepted equivalently. Do not invent other separators.

## fusion/provenance.csv (optional)
CSV with header: `_id,attribute,record_ids`. One row per fused value: the
`_id` of the fused row, the attribute, and the member records the value was
taken from (`record_ids` as `|`-separated ids).

## How fused values are compared

A fused value counts as correct when it matches the expected value
under the comparison for its attribute — not by string equality.
Attributes not listed are not part of the fusion score.

| attribute | how it is compared |
|---|---|
| `type` | exact match after trimming |
| `title` | token-based after folding Unicode variants (dashes, ligatures) and case; punctuation is NOT ignored |
| `authors` | compared as a SET of names — every name must match by its word tokens (initials with or without dots, any name order) |
| `publication_year` | compared by YEAR only |
| `journal` | token-based: word order and punctuation ignored |
| `volume` | exact match after trimming |
| `issue` | exact match after trimming |
| `first_page` | exact match after trimming |
| `last_page` | exact match after trimming |
| `referenced_works_count` | exact match after trimming |
| `cited_by_count` | +/- 2 or 10% of the expected value, whichever is larger |

Use these SAME comparisons when you evaluate your own fusion.

## report.md
Free-form: method per stage, what you measured yourself, known weaknesses.

## work/rebuild.sh (required)
One entrypoint that regenerates every data file in `submission/` —
including `normalization/`, `blocking/` and `matching/` — from your
workspace: your scripts, cached intermediates and other saved artifacts.
No interactive steps, no network calls and no training: run from what you
saved. It is executed in a fresh copy of your
workspace with `submission/` absent, and what it produces is compared to
what you declared: row order and float formatting do not matter; differing
pairs, rows or values do. Keep `work/rebuild.sh` current as your pipeline
evolves.
.:
refs
scripts
submission
task
work

./refs:
SUBMISSION_SPEC.md
kit.json
task_brief.md

./scripts:
self_check.py

./submission:

./task:
input

./task/input:
data
schemamatching

./task/input/data:
crossref.jsonl
crossref_metadata.json
dblp.jsonl
dblp_metadata.json
open_alex.jsonl
open_alex_metadata.json

./task/input/schemamatching:
target_schema.json

./work:
bin
pylibs

./work/bin:
pip

./work/pylibs:
pip
pip-25.0.1.dist-info

./work/pylibs/pip:
__init__.py
__main__.py
__pip-runner__.py
{
  "$schema": "https://json-schema.org/draft/2020-12/schema#",
  "title": "Scholarly Paper",
  "description": "Target schema for scholarly paper metadata integrated from DBLP, Crossref, and OpenAlex. DOI values are intentionally excluded from the benchmark input and target attributes; they were used only to derive the entity-matching and fusion splits.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "title": "Record ID",
      "description": "Stable source-prefixed record identifier used by entity matching. Fusion gold records reference all contributing source records via the source_ids helper field.",
      "minLength": 1,
      "maxLength": 128,
      "examples": [
        "dblp-00000",
        "crossref-00000",
        "open_alex-00000"
      ]
    },
    "type": {
      "type": "string",
      "title": "Publication Type",
      "description": "Publication type reported by the source, such as article, inproceedings, or journal-article.",
      "enum": [
        "article",
        "inproceedings",
        "incollection",
        "posted-content",
        "review",
        "editorial",
        "letter",
        "preprint",
        "erratum",
        "book-chapter",
        "paratext"
      ],
      "examples": [
        "article",
        "inproceedings",
        "review"
      ]
    },
    "title": {
      "type": "string",
      "title": "Title",
      "description": "Title of the scholarly work.",
      "minLength": 1,
      "maxLength": 2000
    },
    "authors": {
      "type": "array",
      "title": "Authors",
      "description": "Ordered list of author display names.",
      "minItems": 1,
      "maxItems": 200,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 160
      },
      "examples": [
        [
          "Hsuan Hsiao",
          "Jason Helge Anderson"
        ]
      ]
    },
    "publication_year": {
      "type": "integer",
      "title": "Publication Year",
      "description": "Year in which the scholarly work was published.",
      "minimum": 2018,
      "maximum": 2020,
      "examples": [
        2018,
        2019,
        2020
      ]
    },
    "journal": {
      "type": "string",
      "title": "Venue",
      "description": "Journal, conference, proceedings, or source display name.",
      "minLength": 1,
      "maxLength": 300
    },
    "volume": {
      "type": "string",
      "title": "Volume",
      "description": "Publication volume.",
      "minLength": 1,
      "maxLength": 32,
      "pattern": "^[A-Za-z0-9][A-Za-z0-9 ._/-]*$"
    },
    "issue": {
      "type": "string",
      "title": "Issue",
      "description": "Publication issue or number.",
      "minLength": 1,
      "maxLength": 32,
      "pattern": "^[A-Za-z0-9][A-Za-z0-9 ._/-]*$"
    },
    "first_page": {
      "type": "string",
      "title": "First Page",
      "description": "First page of the publication page range.",
      "minLength": 1,
      "maxLength": 32,
      "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$",
      "x-pydi-consistency": {
        "rule": "page_locator",
        "numericMinimum": 1,
        "numericMaximum": 100000,
        "description": "Numeric pages should be between 1 and 100000; article locators such as e1008483 are allowed."
      }
    },
    "last_page": {
      "type": "string",
      "title": "Last Page",
      "description": "Last page of the publication page range.",
      "minLength": 1,
      "maxLength": 32,
      "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$",
      "x-pydi-consistency": {
        "rule": "page_locator",
        "numericMinimum": 1,
        "numericMaximum": 100000,
        "numericComparison": {
          "operator": ">=",
          "field": "first_page"
        },
        "description": "Numeric pages should be between 1 and 100000, and last_page should be greater than or equal to first_page when both are numeric."
      }
    },
    "referenced_works_count": {
      "type": "integer",
      "title": "Referenced Works Count",
      "description": "Number of referenced works reported by the source.",
      "minimum": 0,
      "maximum": 5000
    },
    "cited_by_count": {
      "type": "integer",
      "title": "Cited By Count",
      "description": "Number of citing works reported by the source as of May 30, 2026.",
      "minimum": 0,
      "maximum": 100000
    }
  },
  "required": [
    "id",
    "title"
  ],
  "additionalProperties": false
}
~~~~

### [call 2] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/task/input/data; for f in *_metadata.json; do echo "== $f"; cat $f; done; for f in *.jsonl; do echo "== $f"; wc -l $f; head -c 2500 $f; echo; done
~~~~

#### [output of call 2]
~~~~
== crossref_metadata.json
{
  "@context": "https://schema.org/",
  "@type": "Dataset",
  "name": "Crossref Computer Science Papers Downsampled Source-Schema Subset",
  "description": "Downsampled Crossref metadata records used as benchmark input for the papers web-data-integration usecase. The file preserves a Crossref-shaped source schema instead of the integrated schema. Rows are ordered like the schema-mapped Crossref subset so existing identity-resolution identifiers remain stable. Records are taken from the local Crossref source snapshots where available; missing rows are represented in the same Crossref-shaped schema from the downsampled values.",
  "url": "https://www.crossref.org/",
  "keywords": [
    "Crossref",
    "scholarly metadata",
    "computer science",
    "papers",
    "bibliographic metadata",
    "source schema",
    "schema matching",
    "identity resolution",
    "data fusion"
  ],
  "license": "https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-metadata-license-information/",
  "identifier": "crossref-papers-downsampled-source-schema-2018-2020",
  "version": "1.2",
  "datePublished": "2026-05-28",
  "numberOfItems": 60749,
  "temporalCoverage": "2018-01-01/2020-12-31",
  "creator": {
    "@type": "Organization",
    "url": "https://www.crossref.org/",
    "name": "Crossref"
  },
  "publisher": {
    "@type": "Organization",
    "name": "Crossref",
    "url": "https://www.crossref.org/"
  },
  "distribution": [
    {
      "@type": "DataDownload",
      "encodingFormat": "application/x-ndjson",
      "contentUrl": "crossref.jsonl"
    }
  ],
  "variableMeasured": [
    {
      "@type": "PropertyValue",
      "name": "id",
      "description": "Stable source-prefixed Crossref record identifier used in entity matching and fusion source_ids.",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "work_type",
      "description": "Crossref publication type",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "title_text",
      "description": "Crossref work title",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "contributor_names",
      "description": "Crossref author display names",
      "unitText": "array"
    },
    {
      "@type": "PropertyValue",
      "name": "issued_year",
      "description": "Publication year reported by Crossref",
      "unitText": "year/integer"
    },
    {
      "@type": "PropertyValue",
      "name": "container_title",
      "description": "Crossref container, venue, journal, or proceedings title",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "publisher_name",
      "description": "Publisher name reported by Crossref",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "abstract_text",
      "description": "Crossref abstract or descriptive subject text where available",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "volume_id",
      "description": "Crossref volume",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "issue_id",
      "description": "Crossref issue",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "page_first",
      "description": "First page or first page locator reported by Crossref",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "page_last",
      "description": "Last page or last page locator reported by Crossref",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "reference_total",
      "description": "Number of references reported by Crossref",
      "unitText": "count"
    },
    {
      "@type": "PropertyValue",
      "name": "cited_total",
      "description": "Number of citing works reported by Crossref",
      "unitText": "count"
    }
  ]
}
== dblp_metadata.json
{
  "@context": "https://schema.org/",
  "@type": "Dataset",
  "name": "DBLP Computer Science Papers Downsampled Source-Schema Subset",
  "description": "Downsampled DBLP bibliographic records used as benchmark input for the papers web-data-integration usecase. The file preserves a DBLP XML-shaped source schema instead of the integrated schema. Rows are ordered like the schema-mapped DBLP subset so existing identity-resolution identifiers remain stable. Records are taken from the local DBLP XML dump.",
  "url": "https://dblp.org/",
  "keywords": [
    "DBLP",
    "scholarly metadata",
    "computer science",
    "papers",
    "bibliographic metadata",
    "source schema",
    "schema matching",
    "identity resolution",
    "data fusion"
  ],
  "license": "https://creativecommons.org/publicdomain/zero/1.0/",
  "identifier": "dblp-papers-downsampled-source-schema-2018-2020",
  "version": "1.2",
  "datePublished": "2026-05-28",
  "numberOfItems": 60591,
  "temporalCoverage": "2018-01-01/2020-12-31",
  "creator": {
    "@type": "Organization",
    "url": "https://dblp.org/",
    "name": "dblp computer science bibliography"
  },
  "publisher": {
    "@type": "Organization",
    "name": "dblp computer science bibliography",
    "url": "https://dblp.org/"
  },
  "distribution": [
    {
      "@type": "DataDownload",
      "encodingFormat": "application/x-ndjson",
      "contentUrl": "dblp.jsonl"
    }
  ],
  "variableMeasured": [
    {
      "@type": "PropertyValue",
      "name": "id",
      "description": "Stable source-prefixed DBLP record identifier used in entity matching and fusion source_ids.",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "entry_type",
      "description": "DBLP publication type, such as article or inproceedings",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "publication_title",
      "description": "DBLP publication title",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "author_list",
      "description": "DBLP author display names",
      "unitText": "array"
    },
    {
      "@type": "PropertyValue",
      "name": "pub_year",
      "description": "DBLP publication year",
      "unitText": "year/integer"
    },
    {
      "@type": "PropertyValue",
      "name": "venue_name",
      "description": "DBLP journal, conference, or proceedings venue where available",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "volume_no",
      "description": "DBLP volume field where available",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "issue_no",
      "description": "DBLP issue or number field where available",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "page_start",
      "description": "First page parsed from the DBLP page range where available",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "page_finish",
      "description": "Last page parsed from the DBLP page range where available",
      "unitText": "string"
    }
  ]
}
== open_alex_metadata.json
{
  "@context": "https://schema.org/",
  "@type": "Dataset",
  "name": "OpenAlex Computer Science Papers Downsampled Source-Schema Subset",
  "description": "Downsampled OpenAlex works used as benchmark input for the papers web-data-integration usecase. The file preserves an OpenAlex-shaped source schema instead of the integrated schema. Rows are ordered like the schema-mapped OpenAlex subset so existing identity-resolution identifiers remain stable. Records are taken from the local OpenAlex source snapshots where available; missing rows are represented in the same OpenAlex-shaped schema from the downsampled values.",
  "url": "https://openalex.org/",
  "keywords": [
    "OpenAlex",
    "scholarly metadata",
    "computer science",
    "papers",
    "bibliographic metadata",
    "source schema",
    "schema matching",
    "identity resolution",
    "data fusion"
  ],
  "license": "https://creativecommons.org/publicdomain/zero/1.0/",
  "identifier": "openalex-cs-papers-downsampled-source-schema-2018-2020",
  "version": "1.2",
  "datePublished": "2026-05-28",
  "numberOfItems": 60719,
  "temporalCoverage": "2018-01-01/2020-12-31",
  "creator": {
    "@type": "Organization",
    "url": "https://openalex.org/",
    "name": "OpenAlex"
  },
  "publisher": {
    "@type": "Organization",
    "name": "OpenAlex",
    "url": "https://openalex.org/"
  },
  "distribution": [
    {
      "@type": "DataDownload",
      "encodingFormat": "application/x-ndjson",
      "contentUrl": "open_alex.jsonl"
    }
  ],
  "variableMeasured": [
    {
      "@type": "PropertyValue",
      "name": "id",
      "description": "Stable source-prefixed OpenAlex record identifier used in entity matching and fusion source_ids.",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "work_kind",
      "description": "OpenAlex work type",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "display_title",
      "description": "OpenAlex work title",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "authors_list",
      "description": "OpenAlex author display names",
      "unitText": "array"
    },
    {
      "@type": "PropertyValue",
      "name": "year_published",
      "description": "Publication year reported by OpenAlex",
      "unitText": "year/integer"
    },
    {
      "@type": "PropertyValue",
      "name": "source_name",
      "description": "OpenAlex source, journal, conference, or venue display name",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "topic_terms",
      "description": "OpenAlex keywords or concepts associated with the paper",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "volume_tag",
      "description": "OpenAlex volume",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "issue_tag",
      "description": "OpenAlex issue",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "start_page",
      "description": "First page or first page locator reported by OpenAlex",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "end_page",
      "description": "Last page or last page locator reported by OpenAlex",
      "unitText": "string"
    },
    {
      "@type": "PropertyValue",
      "name": "refs_count",
      "description": "Number of referenced works reported by OpenAlex",
      "unitText": "count"
    },
    {
      "@type": "PropertyValue",
      "name": "citations_count",
      "description": "Number of citations reported by OpenAlex",
      "unitText": "count"
    }
  ]
}
== crossref.jsonl
60749 crossref.jsonl
{"id":"crossref-00000","work_type":"inproceedings","title_text":"A Simulation-driven Approach in Risk-aware Business Process Management: A Case Study in Healthcare","contributor_names":["Ilaria Angela Amantea"," Antonio Di Leva"," Emilio Sulis"],"issued_year":2018,"container_title":null,"publisher_name":"SCITEPRESS - Science and Technology Publications","abstract_text":null,"volume_id":null,"issue_id":null,"page_first":"98","page_last":"105","reference_total":0,"cited_total":18}
{"id":"crossref-00001","work_type":"article","title_text":"Group Recommendation Systems Based on External Social‐Trust Networks","contributor_names":["Guang Fang"," Lei Su"," Di Jiang"," Liping Wu"],"issued_year":2018,"container_title":"Wireless Communications and Mobile Computing","publisher_name":"Wiley","abstract_text":"With the development of social networks and online mobile communities, group recommendation systems support users’ interaction with similar interests or purposes with others. We often provide some advices to the close friends, such as listening to favorite music and sharing favorite dishes. However, users’ personalities have been ignored by the traditional group recommendation systems while the majority is satisfied. In this paper, a method of group recommendation based on external social‐trust networks is proposed, which builds a group profile by analyzing not only users’ preferences, but also the social relationships between members inside and outside of the group. We employ the users’ degree of disagreement to adjust group preference rating by external information of social‐trust network. Moreover, having a discussion about different social network utilization ratio, we proposed a method to work for smaller group size. The experimental results show that the proposed method has consistently higher precision and leads to satisfactory recommendations for groups.","volume_id":"2018","issue_id":"1","page_first":"None","page_last":"None","reference_total":35,"cited_total":14}
{"id":"crossref-00002","work_type":"article","title_text":"Relation of Country‐of‐Origin Effect, Culture, and Type of Product with the Consumer’s Shopping Intention: An Analysis for Small‐ and Medium‐Sized Enterprises","contributor_names":["Juan Manuel Berbel-Pineda"," Beatriz Palacios-Florencio"," Luna Santos-Roldán"," José M. Ramírez Hurtado"],"issued_year":2018,"container_title":"Complexity","publisher_name":"Wiley","abstract_text":"To obtain information about fore
== dblp.jsonl
60591 dblp.jsonl
{"id":"dblp-00000","entry_type":"inproceedings","publication_title":"Thread Weaving: Static Resource Scheduling for Multithreaded High-Level Synthesis.","author_list":["Hsuan Hsiao","Jason Helge Anderson"],"pub_year":2019,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":null,"page_finish":null}
{"id":"dblp-00001","entry_type":"inproceedings","publication_title":"LEAD: learning-enabled energy-aware dynamic voltage/frequency scaling in NoCs.","author_list":["Mark Clark","Avinash Kodi","Razvan C. Bunescu","Ahmed Louri"],"pub_year":2018,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"6"}
{"id":"dblp-00002","entry_type":"inproceedings","publication_title":"PlanarONoC: concurrent placement and routing considering crossing minimization for optical networks-on-chip.","author_list":["Yu-Kai Chuang","Kuan-Jung Chen","Kun-Lin Lin","Shao-Yun Fang","Bing Li 0005","Ulf Schlichtmann"],"pub_year":2018,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"6"}
{"id":"dblp-00003","entry_type":"inproceedings","publication_title":"St-DRC: Stretchable DRAM Refresh Controller with No Parity-overhead Error Correction Scheme for Energy-efficient DNNs.","author_list":["Duy Thanh Nguyen","Nhut-Minh Ho","Ik-Joon Chang"],"pub_year":2019,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":null,"page_finish":null}
{"id":"dblp-00004","entry_type":"inproceedings","publication_title":"Runtime monitoring for safety of intelligent vehicles.","author_list":["Kosuke Watanabe","Eunsuk Kang","Chung-Wei Lin","Shinichi Shiraishi"],"pub_year":2018,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"6"}
{"id":"dblp-00005","entry_type":"inproceedings","publication_title":"A General Pattern-Based Dynamic Compilation Framework for Coarse-Grained Reconfigurable Architectures.","author_list":["Xingchen Man","Leibo Liu","Jianfeng Zhu 0001","Shaojun Wei"],"pub_year":2019,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":null,"page_finish":null}
{"id":"dblp-00006","entry_type":"inproceedings","publication_title":"DeepN-JPEG: a deep neural network favorable JPEG-based image compression framework.","author_list":["Zihao Liu","Tao Liu 0023","Wujie Wen","Lei Jiang 0001","Jie Xu 0001","Yanzhi Wang","Gang Quan"],"pub_year":2018,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"6"}
{"id":"dblp-00007","entry_type":"inproceedings","publication_title"
== open_alex.jsonl
60719 open_alex.jsonl
{"id":"open_alex-00000","work_kind":"article","display_title":"STRING v11: protein–protein association networks with increased coverage, supporting functional discovery in genome-wide experimental datasets","authors_list":["Damian Szklarczyk","Annika L Gable","David Lyon","Alexander Junge","Stefan Wyder","Jaime Huerta‐Cepas","Milan Simonovic","Nadezhda T. Doncheva","John H. Morris","Peer Bork","Lars Juhl Jensen","Christian von Mering"],"year_published":2018,"source_name":"Nucleic Acids Research","topic_terms":"KEGG, Interaction network","volume_tag":"47","issue_tag":"D1","start_page":"D607","end_page":"D613","refs_count":64,"citations_count":16038}
{"id":"open_alex-00001","work_kind":"article","display_title":"Minimap2: pairwise alignment for nucleotide sequences","authors_list":["Heng Li"],"year_published":2018,"source_name":"Bioinformatics","topic_terms":"Multiple sequence alignment","volume_tag":"34","issue_tag":"18","start_page":"3094","end_page":"3100","refs_count":42,"citations_count":12292}
{"id":"open_alex-00002","work_kind":"article","display_title":"SWISS-MODEL: homology modelling of protein structures and complexes","authors_list":["Andrew Waterhouse","Martino Bertoni","Stefan Bienert","Gabriel Studer","Gerardo Tauriello","Rafal Gumienny","Florian Heer","Tjaart de Beer","Christine Rempfer","Lorenza Bordoli","Rosalba Lepore","Torsten Schwede"],"year_published":2018,"source_name":"Nucleic Acids Research","topic_terms":"Homology","volume_tag":"46","issue_tag":"W1","start_page":"W296","end_page":"W303","refs_count":73,"citations_count":11711}
{"id":"open_alex-00003","work_kind":"article","display_title":"Physics-informed neural networks: A deep learning framework for solving forward and inverse problems involving nonlinear partial differential equations","authors_list":["Maziar Raissi","Paris Perdikaris","George Em Karniadakis"],"year_published":2018,"source_name":"Journal of Computational Physics","topic_terms":"Partial derivative, Automatic differentiation, Physical law","volume_tag":"378","issue_tag":null,"start_page":"686","end_page":"707","refs_count":56,"citations_count":11266}
{"id":"open_alex-00004","work_kind":"article","display_title":"Deep Contextualized Word Representations","authors_list":["Matthew E. Peters","Mark E Neumann","Mohit Iyyer","Matt Gardner","Christopher Clark","Kenton Lee","Luke Zettlemoyer"],"year_published":2018,"source_name":null,"topic_terms":"Human language, Computational linguistics","volume_tag":null,"issue_tag"
~~~~

### [call 3] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat refs/kit.json | head -30; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P - <<'EOF'
import pandas as pd
for s in ['crossref','dblp','open_alex']:
    df=pd.read_json(f'task/input/data/{s}.jsonl',lines=True)
    print('=====',s,df.shape)
    for c in df.columns:
        if c in('id',):continue
        v=df[c]
        if v.dtype==object and isinstance(v.dropna().iloc[0] if v.notna().any() else '',list):
            print(c,'null',v.isna().sum(),'sample',v.dropna().iloc[5]); continue
        print(c,'null',v.isna().sum(),'nuniq',v.astype(str).nunique(),'top',v.astype(str).value_counts().head(8).to_dict())
EOF
~~~~

#### [output of call 3]
~~~~
<kit file>
<kit file>
<kit file>
<kit file>
<kit file>
<kit file>
<kit file>===== crossref (60749, 14)
work_type null 0 nuniq 4 top {'article': 46705, 'inproceedings': 13961, 'incollection': 80, 'posted-content': 3}
title_text null 0 nuniq 60590 top {'': 33, 'Poster': 9, 'SoK': 8, 'Experience': 7, 'POSTER': 4, 'Dataset': 4, 'Chameleon': 3, 'I Know What You Did Last Summer': 3}
contributor_names null 40 sample ['Huang Hu', ' Xianchao Wu', ' Bingfeng Luo', ' Chongyang Tao', ' Can Xu', ' Wei Wu', ' Zhan Chen']
issued_year null 0 nuniq 4 top {'2020': 23020, '2019': 21635, '2018': 16083, '2021': 11}
container_title null 14044 nuniq 991 top {'None': 14044, 'Sensors': 2888, 'Remote Sensing': 1473, 'Neurocomputing': 1058, 'Proceedings of the AAAI Conference on Artificial Intelligence': 953, 'Multimedia Tools and Applications': 688, 'Information Sciences': 645, 'Bioinformatics': 588}
publisher_name null 0 nuniq 165 top {'Elsevier BV': 16856, 'ACM': 11391, 'Springer Science and Business Media LLC': 8898, 'MDPI AG': 6436, 'Wiley': 3121, 'Association for Computing Machinery (ACM)': 2889, 'Association for Computational Linguistics': 1443, 'Informa UK Limited': 1213}
abstract_text null 42131 nuniq 18612 top {'None': 42131, "The\n            Interactions\n            website (interactions.acm.org) hosts a stable of bloggers who share insights and observations on HCI, often challenging current practices. Each issue we'll publish selected posts from some of the leading and emerging voices in the field.": 3, 'n/a': 2, 'Community + Culture features practitioner perspectives on designing technologies for and with communities. We highlight compelling projects and provocative points of view that speak to both community technology practice and the interaction design field as a whole.\n            --- Sheena Erete, Editor': 2, 'Envisioning, designing, and implementing the user interface require a comprehensive understanding of interaction technologies. In this forum we scout trends and discuss new technologies with the potential to influence interaction design.\n            --- Albrecht Schmidt, Editor': 2, 'Abstract\n               Supplementary information: \xa0Supplementary data are available at Bioinformatics online.': 2, 'In this forum we celebrate research that helps to successfully bring the benefits of computing technologies to children, older adults, people with disabilities, and other populations that are often ignored in the design of mass-marketed products.\n            --- Juan Pablo Hourcade, Editor': 2, 'This paper aims to increase the effectiveness of the Maximum Power Control (MPC) strategy by using a new Adaptive Maximum Power Control method (AMPC) for maximizing the power delivered by the Wind Turbine System (WTS) during partial load operation whatever the disturbances caused by variations in wind profile. The AMPC is applied to one of the frequently used Maximum Power Point Tracking (MPPT) methods called as Optimum Torque (OT) MPPT algorithm. Furthermore, the proposed AMPC strategy aims to optimize the\xa0wind energy captured by the WTS during partial load operation under rating wind speed, using Fuzzy-Logic as\xa0Adaption Mechanisms (AMPC-\u200aFLC). Additionally, the performances of the proposed improved OT-MPPT method based on AMPC-FLC are compared to the OT-MPPT method based on Conventional Maximum Power Control (CMPC-PI) under the same conditions. The\xa0robustness, dynamic performance, and fast approximation of the optimal value are proved with the numerical simulations under\xa0MATLAB/Simulink® software.': 1}
volume_id null 14191 nuniq 604 top {'None': 14191, '20': 1673, '12': 1578, '19': 1288, '11': 1227, '18': 1049, '10': 910, '34': 891}
issue_id null 31129 nuniq 184 top {'None': 31129, '1': 4802, '3': 3198, '2': 3173, '4': 2989, '6': 1735, '5': 1718, '7': 1080}
page_first null 0 nuniq 12183 top {'1': 7325, 'None': 4793, '33': 129, '13': 127, '11': 120, '19': 116, '31': 111, '37': 111}
page_last null 0 nuniq 12262 top {'None': 4793, '12': 670, '13': 597, '6': 568, '10': 490, '14': 456, '8': 429, '11': 395}
reference_total null 0 nuniq 340 top {'0': 4844, '40': 1280, '35': 1268, '38': 1232, '36': 1227, '41': 1212, '37': 1198, '32': 1197}
cited_total null 0 nuniq 742 top {'11': 2612, '12': 2595, '13': 2404, '14': 2203, '10': 2165, '15': 1990, '16': 1903, '17': 1810}
===== dblp (60591, 10)
entry_type null 0 nuniq 2 top {'article': 45093, 'inproceedings': 15498}
publication_title null 0 nuniq 60249 top {'': 205, 'The ': 12, 'Robust ': 12, 'A ': 7, 'H': 5, 'E': 5, 'Event-triggered ': 5, 'An ': 4}
author_list null 337 sample ['Xingchen Man', 'Leibo Liu', 'Jianfeng Zhu 0001', 'Shaojun Wei']
pub_year null 0 nuniq 3 top {'2020': 22972, '2019': 21549, '2018': 16070}
venue_name null 15498 nuniq 961 top {'None': 15498, 'Sensors': 2782, 'Remote. Sens.': 1459, 'Neurocomputing': 1171, 'Inf. Sci.': 715, 'Multim. Tools Appl.': 697, 'Bioinform.': 567, 'Appl. Soft Comput.': 552}
volume_no null 15497 nuniq 604 top {'None': 15497, '20': 1603, '12': 1569, '11': 1235, '19': 1223, '18': 1021, '10': 919, '14': 782}
issue_no null 32802 nuniq 155 top {'None': 32802, '1': 3921, '3': 3219, '2': 3169, '4': 2985, '6': 1801, '5': 1746, '7': 1084}
page_start null 54811 nuniq 5 top {'nan': 54811, '1.0': 5777, '4.0': 1, '9.0': 1, '85.0': 1}
page_finish null 54811 nuniq 75 top {'nan': 54811, '10.0': 420, '8.0': 302, '9.0': 299, '11.0': 295, '12.0': 293, '6.0': 281, '14.0': 227}
===== open_alex (60719, 13)
work_kind null 0 nuniq 8 top {'article': 59356, 'review': 1203, 'editorial': 57, 'letter': 56, 'preprint': 32, 'erratum': 10, 'book-chapter': 4, 'paratext': 1}
display_title null 22 nuniq 60529 top {'None': 22, 'Poster': 9, 'SoK': 8, 'Experience': 7, 'POSTER': 4, 'Dataset': 4, 'JOURNAL OF COMPUTER SCIENCE AND TECHNOLOGY': 3, 'Challenge': 3}
authors_list null 6 sample ['Leland McInnes', 'John Healy', 'Nathaniel Saul', 'Lukas Großberger']
year_published null 0 nuniq 3 top {'2019': 21789, '2018': 21309, '2020': 17621}
source_name null 12129 nuniq 1031 top {'None': 12129, 'Sensors': 2786, 'Remote Sensing': 1465, 'Neurocomputing': 1262, 'Proceedings of the AAAI Conference on Artificial Intelligence': 1000, 'Information Sciences': 747, 'Multimedia Tools and Applications': 714, 'Applied Soft Computing': 570}
topic_terms null 0 nuniq 38712 top {'': 8804, 'Feature (linguistics)': 308, 'Benchmark (surveying)': 225, 'Robustness': 224, 'Identification': 182, 'Representation': 153, 'Leverage (statistics)': 102, 'Interface (matter)': 99}
volume_tag null 13773 nuniq 621 top {'None': 13773, '20': 1634, '12': 1560, '19': 1284, '11': 1259, '18': 1025, '32': 918, '34': 917}
issue_tag null 31307 nuniq 181 top {'None': 31307, '1': 4774, '3': 3155, '2': 3145, '4': 2931, '6': 1756, '5': 1719, '7': 1085}
start_page null 8487 nuniq 12163 top {'None': 8487, '1': 6247, '33': 121, '13': 117, '11': 106, '37': 106, '21': 98, '25': 98}
end_page null 8487 nuniq 12239 top {'None': 8487, '12': 530, '13': 473, '10': 394, '6': 378, '14': 374, '11': 319, '8': 304}
refs_count null 0 nuniq 340 top {'31': 1313, '33': 1302, '32': 1290, '34': 1284, '36': 1277, '29': 1245, '38': 1238, '41': 1235}
citations_count null 0 nuniq 833 top {'11': 2966, '12': 2682, '13': 2444, '14': 2301, '15': 2125, '16': 2007, '17': 1839, '18': 1817}
~~~~

### [call 4] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; grep -m3 '"publication_title":"Robust "' task/input/data/dblp.jsonl; grep -m3 '"publication_title":""' task/input/data/dblp.jsonl; grep -m3 '"title_text":""' task/input/data/crossref.jsonl; grep -i -m3 'Thread Weaving' task/input/data/*.jsonl; grep -i -m3 'Minimap2' task/input/data/*.jsonl | cut -c1-600
~~~~

#### [output of call 4]
~~~~
{"id":"dblp-19601","entry_type":"article","publication_title":"Robust ","author_list":["Lan Zhou","Jinhua She","Shaowu Zhou"],"pub_year":2018,"venue_name":"J. Frankl. Inst.","volume_no":"355","issue_no":"12","page_start":null,"page_finish":null}
{"id":"dblp-19617","entry_type":"article","publication_title":"Robust ","author_list":["Hui Jing","Rongrong Wang","Junmin Wang","Nan Chen 0001"],"pub_year":2018,"venue_name":"J. Frankl. Inst.","volume_no":"355","issue_no":"18","page_start":null,"page_finish":null}
{"id":"dblp-19815","entry_type":"article","publication_title":"Robust ","author_list":["Wei Zheng 0005","Zhiming Zhang 0001","Hongbin Wang 0004","Hongrui Wang 0002"],"pub_year":2020,"venue_name":"J. Frankl. Inst.","volume_no":"357","issue_no":"6","page_start":null,"page_finish":null}
{"id":"dblp-00029","entry_type":"inproceedings","publication_title":"","author_list":["Salim Ullah","Sanjeev Sripadraj Murthy","Akash Kumar 0001"],"pub_year":2018,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"6"}
{"id":"dblp-00445","entry_type":"inproceedings","publication_title":"","author_list":["Martin Winter","Daniel Mlakar","Mathias Parger","Markus Steinberger"],"pub_year":2020,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":"1","page_finish":"12"}
{"id":"dblp-00502","entry_type":"inproceedings","publication_title":"","author_list":["Mohit Agarwal 0001","Raghupathy Sivakumar"],"pub_year":2019,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":null,"page_finish":null}
{"id":"crossref-00258","work_type":"inproceedings","title_text":"","contributor_names":["Tiberiu Boros"," Stefan Daniel Dumitrescu"," Ruxandra Burtica"],"issued_year":2018,"container_title":null,"publisher_name":"Association for Computational Linguistics","abstract_text":null,"volume_id":null,"issue_id":null,"page_first":"171","page_last":"179","reference_total":0,"cited_total":6}
{"id":"crossref-00446","work_type":"inproceedings","title_text":"","contributor_names":["Abhishek Sharma"," Ganesh Katrapati"," Dipti Misra Sharma"],"issued_year":2018,"container_title":null,"publisher_name":"Association for Computational Linguistics","abstract_text":null,"volume_id":null,"issue_id":null,"page_first":"105","page_last":"111","reference_total":0,"cited_total":16}
{"id":"crossref-00455","work_type":"inproceedings","title_text":"","contributor_names":["Hui Wan"," Tahira Naseem"," Young-Suk Lee"," Vittorio Castelli"," Miguel Ballesteros"],"issued_year":2018,"container_title":null,"publisher_name":"Association for Computational Linguistics","abstract_text":null,"volume_id":null,"issue_id":null,"page_first":"92","page_last":"102","reference_total":0,"cited_total":12}
task/input/data/dblp.jsonl:{"id":"dblp-00000","entry_type":"inproceedings","publication_title":"Thread Weaving: Static Resource Scheduling for Multithreaded High-Level Synthesis.","author_list":["Hsuan Hsiao","Jason Helge Anderson"],"pub_year":2019,"venue_name":null,"volume_no":null,"issue_no":null,"page_start":null,"page_finish":null}
task/input/data/open_alex.jsonl:{"id":"open_alex-42427","work_kind":"article","display_title":"Thread Weaving","authors_list":["Hsuan Hsiao","Jason H. Anderson"],"year_published":2019,"source_name":null,"topic_terms":"Weaving","volume_tag":null,"issue_tag":null,"start_page":"1","end_page":"6","refs_count":11,"citations_count":11}
task/input/data/crossref.jsonl:{"id":"crossref-28830","work_type":"inproceedings","title_text":"Thread Weaving","contributor_names":["Hsuan Hsiao"," Jason Anderson"],"issued_year":2019,"container_title":null,"publisher_name":"ACM","abstract_text":null,"volume_id":null,"issue_id":null,"page_first":"1","page_last":"6","reference_total":11,"cited_total":11}
task/input/data/dblp.jsonl:{"id":"dblp-51135","entry_type":"article","publication_title":"Minimap2: pairwise alignment for nucleotide sequences.","author_list":["Heng Li"],"pub_year":2018,"venue_name":"Bioinform.","volume_no":"34","issue_no":"18","page_start":null,"page_finish":null}
task/input/data/open_alex.jsonl:{"id":"open_alex-00001","work_kind":"article","display_title":"Minimap2: pairwise alignment for nucleotide sequences","authors_list":["Heng Li"],"year_published":2018,"source_name":"Bioinformatics","topic_terms":"Multiple sequence alignment","volume_tag":"34","issue_tag":"18","start_page":"3094","end_page":"3100","refs_count":42,"citations_count":12292}
task/input/data/crossref.jsonl:{"id":"crossref-06719","work_type":"article","title_text":"Minimap2: pairwise alignment for nucleotide sequences","contributor_names":["Heng Li"],"issued_year":2018,"container_title":"Bioinformatics","publisher_name":"Oxford University Press (OUP)","abstract_text":"Abstract\n               \n                  Motivation\n                  Recent advances in sequencing technologies promise ultra-long reads of ∼100 kb in average, full-length mRNA or cDNA reads in high throughput and genomic contigs over 100 Mb in length. Existing alignment programs are unable or in
~~~~

### [call 5] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; nvidia-smi | head -15; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P -c "import sklearn,numpy,pandas,torch;print(sklearn.__version__,torch.cuda.is_available())"; $P -c "import lightgbm" ; $P -c "import rapidfuzz"; $P - <<'EOF'
import pandas as pd,re,unicodedata
def n(t):
    if not isinstance(t,str):return ''
    t=unicodedata.normalize('NFKD',t).lower()
    return re.sub(r'[^a-z0-9]+','',t)
d={}
for s,c in [('crossref','title_text'),('dblp','publication_title'),('open_alex','display_title')]:
    df=pd.read_json(f'task/input/data/{s}.jsonl',lines=True)
    d[s]=set(df[c].map(n))
for a,b in [('crossref','dblp'),('crossref','open_alex'),('dblp','open_alex')]:
    print(a,b,len(d[a]&d[b]))
print(len(d['crossref']&d['dblp']&d['open_alex']))
EOF
~~~~

#### [output of call 5]
~~~~
Thu Nov 26 19:05:39 2026       
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 615.71.10              KMD Version: 615.71.10     CUDA UMD Version: 13.4     |
+-----------------------------------------+------------------------+----------------------+
| GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
| Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |
|                                         |                        |               MIG M. |
|=========================================+========================+======================|
|   0  NVIDIA GeForce RTX 2080 Ti     Off |   00000000:04:00.0 Off |                  N/A |
| 29%   24C    P8              1W /  250W |       1MiB /  11264MiB |      0%      Default |
|                                         |                        |                  N/A |
+-----------------------------------------+------------------------+----------------------+

+-----------------------------------------------------------------------------------------+
| Processes:                                                                              |
1.9.0 True
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ModuleNotFoundError: No module named 'lightgbm'
crossref dblp 38233
crossref open_alex 50158
dblp open_alex 43377
38230
~~~~

### [call 6] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -m pip install rapidfuzz lightgbm 2>&1 | tail -1; ls work/pylibs | head; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -c "import rapidfuzz,lightgbm,sys;print(rapidfuzz.__file__)"
~~~~

#### [output of call 6]
~~~~
Successfully installed lightgbm-4.7.0 narwhals-2.29.0 numpy-2.5.5 rapidfuzz-3.14.6 scipy-1.18.1
bin
lightgbm
lightgbm-4.7.0.dist-info
narwhals
narwhals-2.29.0.dist-info
numpy
numpy-2.5.5.dist-info
numpy.libs
pip
pip-25.0.1.dist-info
/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/pylibs/rapidfuzz/__init__.py
~~~~

### [call 7] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -c "import numpy,pandas,sklearn,scipy,lightgbm,torch;print(numpy.__version__,numpy.__file__,scipy.__version__)"
~~~~

#### [output of call 7]
~~~~
2.5.5 /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/pylibs/numpy/__init__.py 1.18.1
~~~~

### [call 8] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P - <<'EOF'
import pandas as pd,re,unicodedata
def n(t):
    if not isinstance(t,str):return ''
    t=unicodedata.normalize('NFKD',t).lower()
    return re.sub(r'[^a-z0-9]+','',t)
cr=pd.read_json('task/input/data/crossref.jsonl',lines=True,dtype=False)
db=pd.read_json('task/input/data/dblp.jsonl',lines=True,dtype=False)
oa=pd.read_json('task/input/data/open_alex.jsonl',lines=True,dtype=False)
cr['k']=cr.title_text.map(n);db['k']=db.publication_title.map(n);oa['k']=oa.display_title.map(n)
for df in (cr,db,oa): df.drop_duplicates('k',keep=False,inplace=True)
m=cr.merge(db,on='k').merge(oa,on='k')
m=m[m.k.str.len()>20]
print(len(m))
pd.set_option('display.width',250);pd.set_option('display.max_colwidth',40)
for cols in [['work_type','entry_type','work_kind'],['issued_year','pub_year','year_published'],['volume_id','volume_no','volume_tag'],['issue_id','issue_no','issue_tag'],['page_first','page_start','start_page'],['page_last','page_finish','end_page'],['reference_total','refs_count'],['cited_total','citations_count'],['container_title','venue_name','source_name']]:
    print(m[cols].astype(str).value_counts().head(12))
    if len(cols)==3:
        a,b,c=[m[x].astype(str) for x in cols]; print('agree ab',(a==b).mean(),'ac',(a==c).mean(),'bc',(b==c).mean())
EOF
~~~~

#### [output of call 8]
~~~~
38053
work_type       entry_type     work_kind   
article         article        article         31041
inproceedings   inproceedings  article          5009
article         inproceedings  article           961
                article        review            855
incollection    inproceedings  article            60
article         article        letter             47
                               editorial          42
                               preprint           17
                inproceedings  review              8
                article        erratum             4
incollection    inproceedings  book-chapter        4
posted-content  article        article             3
Name: count, dtype: int64
agree ab 0.9727748140751058 ac 0.8409849420545029 bc 0.8158095288150737
issued_year  pub_year  year_published
2020         2020      2020              11597
2019         2019      2019               9908
2018         2018      2018               9273
2020         2020      2019               3347
2019         2019      2018               3327
2020         2020      2018                321
2019         2020      2019                118
2018         2019      2018                 57
2019         2018      2019                 41
2020         2019      2020                 26
                       2019                 15
2019         2018      2018                  9
Name: count, dtype: int64
agree ab 0.9926418416419205 ac 0.8153890626231834 bc 0.8095550942107061
volume_id  volume_no  volume_tag
nan        nan        nan           4933
20         20         20            1325
12         12         12            1218
19         19         19             943
11         11         11             872
18         18         18             764
10         10         10             625
14         14         14             570
13         13         13             493
22         22         22             462
35         35         35             445
32         32         32             442
Name: count, dtype: int64
agree ab 0.9688066643891414 ac 0.9962420834099808 bc 0.9650487477991223
issue_id  issue_no  issue_tag
nan       nan       nan          17119
1         1         1             2763
2         2         2             2237
3         3         3             2167
4         4         4             1982
5         5         5             1210
6         6         6             1194
7         7         7              803
11        11        11             792
8         8         8              734
1         nan       1              703
9         9         9              701
Name: count, dtype: int64
agree ab 0.9516201087956272 ac 0.9997372086300685 bc 0.9517252253435997
page_first  page_start  start_page
None        nan         nan           2962
1           1           1             1549
            nan         1              776
None        1           nan            630
1           1           nan            157
            nan         nan            114
33          nan         33              79
13          nan         13              72
12          nan         12              67
11          nan         11              66
107         nan         107             65
41          nan         41              62
Name: count, dtype: int64
agree ab 0.04483220771029879 ac 0.877118755420072 bc 0.14256431818779072
page_last  page_finish  end_page
None       nan          nan         2962
13         nan          13           112
10         10           10           111
12         nan          12           110
           12           12            94
14         nan          14            89
11         11           11            89
9          9            9             86
8          8            8             78
15         nan          15            72
10         nan          10            69
13         13           13            67
Name: count, dtype: int64
agree ab 0.04483220771029879 ac 0.8768296849131475 bc 0.14256431818779072
reference_total  refs_count
0                0             349
                 26            118
                 24            115
                 30            109
27               27            108
32               32            107
0                31            107
                 28            105
42               42            102
30               29            101
28               28            101
34               34            101
Name: count, dtype: int64
cited_total  citations_count
10           11                 427
11           12                 353
             11                 352
12           13                 339
9            11                 320
10           12                 306
12           12                 298
11           13                 288
13           14                 286
14           15                 257
13           15                 251
             13                 250
Name: count, dtype: int64
container_title                                                venue_name                   source_name                                                  
nan                                                            nan                          nan                                                              4327
Sensors                                                        Sensors                      Sensors                                                          2300
Remote Sensing                                                 Remote. Sens.                Remote Sensing                                                   1121
Proceedings of the AAAI Conference on Artificial Intelligence  nan                          Proceedings of the AAAI Conference on Artificial Intelligence     634
Neurocomputing                                                 Neurocomputing               Neurocomputing                                                    628
Multimedia Tools and Applications                              Multim. Tools Appl.          Multimedia Tools and Applications                                 441
Bioinformatics                                                 Bioinform.                   Bioinformatics                                                    421
Expert Systems with Applications                               Expert Syst. Appl.           Expert Systems with Applications                                  385
Applied Soft Computing                                         Appl. Soft Comput.           Applied Soft Computing                                            376
Information Sciences                                           Inf. Sci.                    Information Sciences                                              374
Future Generation Computer Systems                             Future Gener. Comput. Syst.  Future Generation Computer Systems                                370
Symmetry                                                       Symmetry                     Symmetry                                                          333
Name: count, dtype: int64
agree ab 0.26520905053478044 ac 0.8790108532835782 bc 0.24457992799516465
~~~~

### [call 9] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; grep -o '"page_start":[^,]*,"page_finish":[^}]*' task/input/data/dblp.jsonl | sort | uniq -c | sort -rn | head -5; grep -o '"page_first":"[^"]*[^0-9"][^"]*"' task/input/data/crossref.jsonl | sort | uniq -c | sort -rn | head; grep -o '"start_page":"[^"]*[^0-9"][^"]*"' task/input/data/open_alex.jsonl | sort | uniq -c | sort -rn | head; grep -o '"volume_[a-z]*":"[^"]*[^0-9"][^"]*"' task/input/data/*.jsonl | sort | uniq -c | sort -rn | head -20; grep -o '"issue_[a-z]*":"[^"]*[^0-9"][^"]*"' task/input/data/*.jsonl | sort | uniq -c | sort -rn | head -20
~~~~

#### [output of call 9]
~~~~
  54811 "page_start":null,"page_finish":null
    420 "page_start":"1","page_finish":"10"
    302 "page_start":"1","page_finish":"8"
    298 "page_start":"1","page_finish":"9"
    295 "page_start":"1","page_finish":"11"
   4793 "page_first":"None"
      4 "page_first":"3:1"
      3 "page_first":"A1"
      2 "page_first":"i389"
      2 "page_first":"i284"
      2 "page_first":"e3"
      2 "page_first":"4:1"
      1 "page_first":"s85"
      1 "page_first":"i96"
      1 "page_first":"i944"
      4 "start_page":"3:1"
      2 "start_page":"i389"
      2 "start_page":"i284"
      2 "start_page":"e3"
      2 "start_page":"W523"
      2 "start_page":"D1"
      2 "start_page":"4:1"
      1 "start_page":"i96"
      1 "start_page":"i944"
      1 "start_page":"i934"
     52 task/input/data/dblp.jsonl:"volume_no":"19-S"
     41 task/input/data/dblp.jsonl:"volume_no":"20-S"
     13 task/input/data/open_alex.jsonl:"volume_tag":"88-90"
     13 task/input/data/dblp.jsonl:"volume_no":"88-90"
     13 task/input/data/dblp.jsonl:"volume_no":"21-S"
     12 task/input/data/crossref.jsonl:"volume_id":"88-90"
     10 task/input/data/dblp.jsonl:"volume_no":"436-437"
      9 task/input/data/dblp.jsonl:"volume_no":"463-464"
      9 task/input/data/dblp.jsonl:"volume_no":"201-202"
      9 task/input/data/crossref.jsonl:"volume_id":"436-437"
      8 task/input/data/open_alex.jsonl:"volume_tag":"451-452"
      8 task/input/data/open_alex.jsonl:"volume_tag":"436-437"
      8 task/input/data/dblp.jsonl:"volume_no":"451-452"
      7 task/input/data/open_alex.jsonl:"volume_tag":"463-464"
      7 task/input/data/open_alex.jsonl:"volume_tag":"457-458"
      7 task/input/data/open_alex.jsonl:"volume_tag":"201-202"
      7 task/input/data/dblp.jsonl:"volume_no":"457-458"
      7 task/input/data/crossref.jsonl:"volume_id":"463-464"
      7 task/input/data/crossref.jsonl:"volume_id":"454-455"
      7 task/input/data/crossref.jsonl:"volume_id":"448-449"
    228 task/input/data/dblp.jsonl:"issue_no":"CSCW"
    217 task/input/data/open_alex.jsonl:"issue_tag":"CSCW"
    217 task/input/data/crossref.jsonl:"issue_id":"CSCW"
    190 task/input/data/crossref.jsonl:"issue_id":"1-2"
    178 task/input/data/open_alex.jsonl:"issue_tag":"1-2"
    144 task/input/data/dblp.jsonl:"issue_no":"1-2"
    101 task/input/data/open_alex.jsonl:"issue_tag":"3-4"
     96 task/input/data/crossref.jsonl:"issue_id":"3-4"
     87 task/input/data/dblp.jsonl:"issue_no":"Database-Issue"
     78 task/input/data/dblp.jsonl:"issue_no":"3-4"
     70 task/input/data/open_alex.jsonl:"issue_tag":"D1"
     67 task/input/data/dblp.jsonl:"issue_no":"Supplement"
     65 task/input/data/crossref.jsonl:"issue_id":"D1"
     54 task/input/data/dblp.jsonl:"issue_no":"CSCW2"
     53 task/input/data/crossref.jsonl:"issue_id":"5-6"
     52 task/input/data/open_alex.jsonl:"issue_tag":"CSCW2"
     52 task/input/data/crossref.jsonl:"issue_id":"CSCW2"
     51 task/input/data/open_alex.jsonl:"issue_tag":"W1"
     51 task/input/data/dblp.jsonl:"issue_no":"Webserver-Issue"
     50 task/input/data/crossref.jsonl:"issue_id":"S1"
~~~~

### [call 10] Bash
~~~~
mkdir -p /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/{src,cache} && cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/common.py <<'EOF'
import os, re, json, unicodedata
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATA = os.path.join(ROOT, 'task', 'input', 'data')
SUB = os.path.join(ROOT, 'submission')
CACHE = os.path.join(ROOT, 'work', 'cache')
SOURCES = ['crossref', 'dblp', 'open_alex']
ATTRS = ['type', 'title', 'authors', 'publication_year', 'journal', 'volume', 'issue',
         'first_page', 'last_page', 'referenced_works_count', 'cited_by_count']

def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)

def fold(t):
    if not isinstance(t, str):
        return ''
    t = unicodedata.normalize('NFKD', t)
    t = ''.join(c for c in t if not unicodedata.combining(c))
    return t.lower()

def title_key(t):
    return re.sub(r'[^a-z0-9]+', '', fold(t))

def tokens(t):
    return re.findall(r'[a-z0-9]+', fold(t))

def load_norm():
    out = {}
    for s in SOURCES:
        df = pd.read_csv(os.path.join(SUB, 'normalization', s + '.csv'), dtype=str, keep_default_na=False)
        df['source'] = s
        out[s] = df
    return out
EOF
~~~~

#### [output of call 10]
~~~~
(Bash completed with no output)
~~~~

### [call 11] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/task/input/data; grep -c '"title_text":"[^"]*<' crossref.jsonl; grep -o '"title_text":"[^"]*<[^"]*"' crossref.jsonl | head -5; grep -c '"display_title":"[^"]*<' open_alex.jsonl; grep -o '"display_title":"[^"]*<[^"]*"' open_alex.jsonl | head -5; grep -o '"title_text":"[^"]*  [^"]*"' crossref.jsonl | head -3;grep -o '"title_text":"[^"]*\\n[^"]*"' crossref.jsonl | head -3
~~~~

#### [output of call 11]
~~~~
1115
"title_text":"A Hybrid Fuzzy Wavelet Neural Network Model with Self‐Adapted Fuzzy <i>c</i>‐Means Clustering and Genetic Algorithm for Water Quality Prediction in Rivers"
"title_text":"The semantics of<i>many, much, few</i>, and<i>little</i>"
"title_text":"A Clustering <mml:math xmlns:mml=\"
"title_text":"Definition of Technological Solutions Based on the <i>Internet of Things</i> and <i>Smart Cities</i> Paradigms for Active and Healthy Ageing through Cocreation"
"title_text":"From<i>Alt-Right to Alt-Rechts</i>"
1096
"display_title":"The grand challenges of <i>Science Robotics</i>"
"display_title":"<i>K</i><sub>DEEP</sub>: Protein–Ligand Absolute Binding Affinity Prediction via 3D-Convolutional Neural Networks"
"display_title":"Digital innovation:<scp>A</scp>review and synthesis"
"display_title":"<i>iFeature</i>: a Python package and web server for features extraction and selection from protein and peptide sequences"
"display_title":"RegulonDB v 10.5: tackling challenges to unify classic and high throughput knowledge of gene regulation in<i>E. coli</i>K-12"
"title_text":"Lessons from the Bible on Modern Topics: Low-Resource Multilingual\n            Topic Model Evaluation"
"title_text":"The Whole is Greater than the Sum of its Parts: Towards the\n            Effectiveness of Voting Ensemble Classifiers for Complex Word\n            Identification"
"title_text":"Helping or Hurting? Predicting Changes in Users’ Risk of Self-Harm\n            Through Online Community Interactions"
"title_text":"Lessons from the Bible on Modern Topics: Low-Resource Multilingual\n            Topic Model Evaluation"
"title_text":"The Whole is Greater than the Sum of its Parts: Towards the\n            Effectiveness of Voting Ensemble Classifiers for Complex Word\n            Identification"
"title_text":"Helping or Hurting? Predicting Changes in Users’ Risk of Self-Harm\n            Through Online Community Interactions"
~~~~

### [call 12] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/normalize.py <<'EOF'
"""Stage 1+2: schema mapping and per-source normalization into target format."""
import os, re, json, html
import pandas as pd
from common import *

MAP = {
    'crossref': {'work_type': 'type', 'title_text': 'title', 'contributor_names': 'authors',
                 'issued_year': 'publication_year', 'container_title': 'journal', 'volume_id': 'volume',
                 'issue_id': 'issue', 'page_first': 'first_page', 'page_last': 'last_page',
                 'reference_total': 'referenced_works_count', 'cited_total': 'cited_by_count'},
    'dblp': {'entry_type': 'type', 'publication_title': 'title', 'author_list': 'authors',
             'pub_year': 'publication_year', 'venue_name': 'journal', 'volume_no': 'volume',
             'issue_no': 'issue', 'page_start': 'first_page', 'page_finish': 'last_page'},
    'open_alex': {'work_kind': 'type', 'display_title': 'title', 'authors_list': 'authors',
                  'year_published': 'publication_year', 'source_name': 'journal', 'volume_tag': 'volume',
                  'issue_tag': 'issue', 'start_page': 'first_page', 'end_page': 'last_page',
                  'refs_count': 'referenced_works_count', 'citations_count': 'cited_by_count'},
}
TYPES = {"article", "inproceedings", "incollection", "posted-content", "review", "editorial", "letter",
         "preprint", "erratum", "book-chapter", "paratext"}

TAG = re.compile(r'<[^>]+>')

def clean_text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ''
    v = str(v)
    if v.strip() in ('', 'None', 'null', 'nan'):
        return ''
    if '<' in v:
        # tag glued between two word characters -> space, otherwise drop
        v = re.sub(r'(?<=\w)<(?!/)[^>]+>(?=\w)', ' ', v)
        v = re.sub(r'(?<=\w)</[^>]+>(?=\w)', ' ', v)
        v = TAG.sub('', v)
    v = html.unescape(v)
    v = re.sub(r'\s+', ' ', v).strip()
    return v

def norm_title(v, source):
    t = clean_text(v)
    if source == 'dblp' and t.endswith('.') and not t.endswith('..'):
        t = t[:-1].rstrip()
    return t

def norm_authors(v, source):
    if not isinstance(v, list):
        return ''
    out = []
    for a in v:
        a = clean_text(a)
        if source == 'dblp':
            a = re.sub(r'\s+\d{4}$', '', a)
        if a:
            out.append(a)
    return json.dumps(out, ensure_ascii=False) if out else ''

def norm_code(v):
    t = clean_text(v)
    if re.fullmatch(r'\d+\.0', t):
        t = t[:-2]
    return t

def norm_int(v):
    t = clean_text(v)
    if not t:
        return ''
    try:
        return str(int(float(t)))
    except ValueError:
        return ''

def main():
    rows = []
    for s in SOURCES:
        recs = [json.loads(l) for l in open(os.path.join(DATA, s + '.jsonl'), encoding='utf-8')]
        m = MAP[s]
        inv = {v: k for k, v in m.items()}
        out = []
        for r in recs:
            o = {'record_id': r['id']}
            for a in ATTRS:
                c = inv.get(a)
                v = r.get(c) if c else None
                if a == 'type':
                    t = clean_text(v).lower()
                    o[a] = t if t in TYPES else ''
                elif a == 'title':
                    o[a] = norm_title(v, s)
                elif a == 'authors':
                    o[a] = norm_authors(v, s)
                elif a in ('publication_year', 'referenced_works_count', 'cited_by_count'):
                    o[a] = norm_int(v)
                elif a == 'journal':
                    o[a] = clean_text(v)
                else:
                    o[a] = norm_code(v)
            out.append(o)
        df = pd.DataFrame(out, columns=['record_id'] + ATTRS)
        write_csv(df, os.path.join(SUB, 'normalization', s + '.csv'))
        for c, a in m.items():
            rows.append({'source_dataset': s, 'source_column': c, 'target_dataset': 'papers',
                         'target_column': a, 'score': 1.0})
        rows.append({'source_dataset': s, 'source_column': 'id', 'target_dataset': 'papers',
                     'target_column': 'id', 'score': 1.0})
        print(s, len(df))
    write_csv(pd.DataFrame(rows), os.path.join(SUB, 'sm_mapping.csv'))

if __name__ == '__main__':
    main()
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace && /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/normalize.py && head -3 submission/normalization/*.csv && grep -c '<' submission/normalization/*.csv
~~~~

#### [output of call 12]
~~~~
crossref 60749
dblp 60591
open_alex 60719
==> submission/normalization/crossref.csv <==
record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
crossref-00000,inproceedings,A Simulation-driven Approach in Risk-aware Business Process Management: A Case Study in Healthcare,"[""Ilaria Angela Amantea"", ""Antonio Di Leva"", ""Emilio Sulis""]",2018,,,,98,105,0,18
crossref-00001,article,Group Recommendation Systems Based on External Social‐Trust Networks,"[""Guang Fang"", ""Lei Su"", ""Di Jiang"", ""Liping Wu""]",2018,Wireless Communications and Mobile Computing,2018,1,,,35,14

==> submission/normalization/dblp.csv <==
record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
dblp-00000,inproceedings,Thread Weaving: Static Resource Scheduling for Multithreaded High-Level Synthesis,"[""Hsuan Hsiao"", ""Jason Helge Anderson""]",2019,,,,,,,
dblp-00001,inproceedings,LEAD: learning-enabled energy-aware dynamic voltage/frequency scaling in NoCs,"[""Mark Clark"", ""Avinash Kodi"", ""Razvan C. Bunescu"", ""Ahmed Louri""]",2018,,,,1,6,,

==> submission/normalization/open_alex.csv <==
record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
open_alex-00000,article,"STRING v11: protein–protein association networks with increased coverage, supporting functional discovery in genome-wide experimental datasets","[""Damian Szklarczyk"", ""Annika L Gable"", ""David Lyon"", ""Alexander Junge"", ""Stefan Wyder"", ""Jaime Huerta‐Cepas"", ""Milan Simonovic"", ""Nadezhda T. Doncheva"", ""John H. Morris"", ""Peer Bork"", ""Lars Juhl Jensen"", ""Christian von Mering""]",2018,Nucleic Acids Research,47,D1,D607,D613,64,16038
open_alex-00001,article,Minimap2: pairwise alignment for nucleotide sequences,"[""Heng Li""]",2018,Bioinformatics,34,18,3094,3100,42,12292
submission/normalization/crossref.csv:16
submission/normalization/dblp.csv:0
submission/normalization/open_alex.csv:48
~~~~

### [call 13] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/blocking.py <<'EOF'
"""Stage 3: blocking. Title TF-IDF top-k neighbours per source pair + author/year block for short titles."""
import os, json, itertools
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

TOPK = 8
MINSIM = 0.25

def author_key(name):
    t = tokens(name)
    if not t:
        return None
    return t[-1] + '_' + t[0][0]

def main():
    N = load_norm()
    allrec = pd.concat(N.values(), ignore_index=True)
    allrec['ttxt'] = allrec.title.map(lambda t: ' '.join(tokens(t)))
    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True, dtype=np.float32)
    X = vec.fit_transform(allrec.ttxt)
    idx = {s: np.where(allrec.source.values == s)[0] for s in SOURCES}
    ids = allrec.record_id.values
    pairs = set()
    for a, b in itertools.combinations(SOURCES, 2):
        A, B = X[idx[a]], X[idx[b]].T.tocsc()
        for st in range(0, A.shape[0], 4000):
            S = (A[st:st + 4000] @ B).toarray()
            top = np.argpartition(-S, TOPK, axis=1)[:, :TOPK]
            for i in range(S.shape[0]):
                for j in top[i]:
                    if S[i, j] >= MINSIM:
                        pairs.add((ids[idx[a][st + i]], ids[idx[b][j]]))
            # reverse direction top-k
        Bm = X[idx[b]]; At = X[idx[a]].T.tocsc()
        for st in range(0, Bm.shape[0], 4000):
            S = (Bm[st:st + 4000] @ At).toarray()
            top = np.argpartition(-S, TOPK, axis=1)[:, :TOPK]
            for i in range(S.shape[0]):
                for j in top[i]:
                    if S[i, j] >= MINSIM:
                        pairs.add((ids[idx[a][j]], ids[idx[b][st + i]]))
        print(a, b, len(pairs))
    # author block for short / missing titles
    allrec['ntok'] = allrec.ttxt.str.split().map(len)
    allrec['fa'] = allrec.authors.map(lambda s: author_key(json.loads(s)[0]) if s else None)
    allrec['la'] = allrec.authors.map(lambda s: author_key(json.loads(s)[-1]) if s else None)
    allrec['yr'] = pd.to_numeric(allrec.publication_year, errors='coerce')
    short = allrec[allrec.ntok <= 3]
    order = {s: i for i, s in enumerate(SOURCES)}
    n0 = len(pairs)
    for key in ('fa', 'la'):
        grp = allrec.dropna(subset=[key]).groupby(key)
        groups = {k: g for k, g in grp}
        for _, r in short.iterrows():
            k = r[key]
            if k is None or k not in groups:
                continue
            g = groups[k]
            g = g[(g.source != r.source) & ((g.yr - r.yr).abs() <= 1)]
            if len(g) > 200:
                continue
            for _, o in g.iterrows():
                p = (r.record_id, o.record_id) if order[r.source] < order[o.source] else (o.record_id, r.record_id)
                pairs.add(p)
    print('author block added', len(pairs) - n0)
    df = pd.DataFrame(sorted(pairs), columns=['id1', 'id2'])
    write_csv(df, os.path.join(SUB, 'blocking', 'candidates.csv'))
    print('candidates', len(df))

if __name__ == '__main__':
    main()
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace && time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/blocking.py
~~~~

#### [output of call 13]
~~~~
crossref dblp 723997
crossref open_alex 1446207
dblp open_alex 2169451
author block added 359404
candidates 2528855

real	21m6.800s
user	19m15.694s
sys	1m45.750s
~~~~

### [agent message]
Blocking works (2.53M candidate pairs) but took 21 minutes on CPU. I'm moving the similarity search to the GPU before building the matcher.

### [call 14] Bash
~~~~
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import re
p='work/src/blocking.py'
s=open(p).read()
start=s.index('    pairs = set()\n    for a, b in itertools.combinations')
end=s.index('    # author block')
new='''    pairs = set()
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    def tsp(M):
        M = M.tocoo()
        return torch.sparse_coo_tensor(np.vstack([M.row, M.col]), M.data, M.shape).coalesce().to(dev)
    def topk(a, b):
        Bt = tsp(X[idx[b]].T).to_dense() if dev == 'cuda' else None
        out = []
        A = X[idx[a]]
        for st in range(0, A.shape[0], 2000):
            Ac = torch.tensor(A[st:st + 2000].toarray(), device=dev)
            S = Ac @ Bt
            v, j = torch.topk(S, TOPK, dim=1)
            v, j = v.cpu().numpy(), j.cpu().numpy()
            r = np.repeat(np.arange(st, st + v.shape[0]), TOPK)
            m = v.ravel() >= MINSIM
            out.append((idx[a][r[m]], idx[b][j.ravel()[m]]))
        return out
    for a, b in itertools.combinations(SOURCES, 2):
        for ia, ib in topk(a, b):
            pairs.update(zip(ids[ia], ids[ib]))
        for ib, ia in topk(b, a):
            pairs.update(zip(ids[ia], ids[ib]))
        print(a, b, len(pairs))
        torch.cuda.empty_cache()
'''
s=s[:start]+new+s[end:]
s=s.replace('import numpy as np, pandas as pd','import numpy as np, pandas as pd, torch')
open(p,'w').write(s)
EOF
grep -n "min_df" work/src/blocking.py; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -c "
import sys;sys.path.insert(0,'work/src')
from common import *
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
N=load_norm();import pandas as pd;a=pd.concat(N.values())
X=TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), min_df=2).fit_transform(a.title.map(lambda t:' '.join(tokens(t))));print(X.shape)"
~~~~

#### [output of call 14]
~~~~
20:    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True, dtype=np.float32)
(182059, 10820)
~~~~

### [call 15] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/blocking.py'
s=open(p).read()
s=s.replace("""    def tsp(M):
        M = M.tocoo()
        return torch.sparse_coo_tensor(np.vstack([M.row, M.col]), M.data, M.shape).coalesce().to(dev)
""","")
s=s.replace("Bt = tsp(X[idx[b]].T).to_dense() if dev == 'cuda' else None","Bt = torch.tensor(X[idx[b]].T.toarray(), device=dev)")
# faster author block
start=s.index("    short = allrec[allrec.ntok <= 3]")
end=s.index("    print('author block added'")
s=s[:start]+'''    short = allrec[allrec.ntok <= 3]
    order = {s: i for i, s in enumerate(SOURCES)}
    n0 = len(pairs)
    for key in ('fa', 'la'):
        full = allrec.dropna(subset=[key])[['record_id', 'source', 'yr', key]]
        sizes = full.groupby(key).size()
        full = full[full[key].isin(sizes[sizes <= 600].index)]
        m = short[['record_id', 'source', 'yr', key]].merge(full, on=key, suffixes=('', '_o'))
        m = m[(m.source != m.source_o) & ((m.yr - m.yr_o).abs() <= 1)]
        for r1, s1, r2, s2 in zip(m.record_id, m.source, m.record_id_o, m.source_o):
            pairs.add((r1, r2) if order[s1] < order[s2] else (r2, r1))
'''+s[end:]
open(p,'w').write(s)
EOF
time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/blocking.py
~~~~

#### [output of call 15]
~~~~
crossref dblp 723997
crossref open_alex 1446207
dblp open_alex 2169451
author block added 481945
candidates 2651396

real	1m30.986s
user	1m22.322s
sys	0m8.215s
~~~~

### [call 16] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/features.py <<'EOF'
"""Pair features for matching."""
import os, json, re
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
from common import *

def name_keys(authors_json):
    if not authors_json:
        return [], set(), set()
    names = json.loads(authors_json)
    last, full = [], set()
    for n in names:
        t = tokens(n)
        if not t:
            continue
        last.append(t[-1])
        full.add(t[-1] + '_' + t[0][0])
    return last, set(last), full

def jac(a, b):
    if not a or not b:
        return np.nan
    return len(a & b) / len(a | b)

def num(x):
    try:
        return float(x)
    except Exception:
        return np.nan

def build_records():
    N = load_norm()
    R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
    R['tk'] = R.title.map(title_key)
    R['ttok'] = R.title.map(lambda t: set(tokens(t)))
    R['ttxt'] = R.title.map(lambda t: ' '.join(tokens(t)))
    k = R.authors.map(name_keys)
    R['alast'] = k.map(lambda x: x[0])
    R['aset'] = k.map(lambda x: x[1])
    R['afull'] = k.map(lambda x: x[2])
    R['jtok'] = R.journal.map(lambda t: set(tokens(t)))
    R['yr'] = R.publication_year.map(num)
    return R

def eq(a, b):
    if a == '' or b == '':
        return np.nan
    return float(a.lower() == b.lower())

def pair_features(R, pairs):
    a = R.loc[pairs.id1.values]
    b = R.loc[pairs.id2.values]
    F = {}
    sa, sb = a.source.values, b.source.values
    F['sp'] = np.array([{('crossref', 'dblp'): 0, ('crossref', 'open_alex'): 1, ('dblp', 'open_alex'): 2}[(x, y)] for x, y in zip(sa, sb)])
    ta, tb = a.ttxt.values, b.ttxt.values
    F['t_ratio'] = np.array([fuzz.ratio(x, y) for x, y in zip(ta, tb)]) / 100
    F['t_tsr'] = np.array([fuzz.token_set_ratio(x, y) for x, y in zip(ta, tb)]) / 100
    F['t_partial'] = np.array([fuzz.partial_ratio(x, y) if x and y else 0 for x, y in zip(ta, tb)]) / 100
    F['t_exact'] = (a.tk.values == b.tk.values) & (a.tk.values != '')
    ka, kb = a.tk.values, b.tk.values
    F['t_prefix'] = np.array([bool(x) and bool(y) and (x.startswith(y) or y.startswith(x)) for x, y in zip(ka, kb)])
    F['t_jac'] = np.array([jac(x, y) for x, y in zip(a.ttok.values, b.ttok.values)])
    la, lb = a.tk.str.len().values, b.tk.str.len().values
    F['t_minlen'] = np.minimum(la, lb)
    F['t_lenratio'] = np.minimum(la, lb) / np.maximum(np.maximum(la, lb), 1)
    F['a_jac'] = np.array([jac(x, y) for x, y in zip(a.aset.values, b.aset.values)])
    F['a_fjac'] = np.array([jac(x, y) for x, y in zip(a.afull.values, b.afull.values)])
    F['a_first'] = np.array([(x[0] == y[0]) if x and y else np.nan for x, y in zip(a.alast.values, b.alast.values)], dtype=float)
    na, nb = a.alast.map(len).values, b.alast.map(len).values
    F['a_ndiff'] = np.where((na > 0) & (nb > 0), np.abs(na - nb), np.nan)
    F['a_nmin'] = np.minimum(na, nb)
    F['yr_diff'] = (a.yr.values - b.yr.values)
    F['yr_absdiff'] = np.abs(F['yr_diff'])
    for c in ('volume', 'issue', 'first_page', 'last_page', 'type'):
        F[c + '_eq'] = np.array([eq(x, y) for x, y in zip(a[c].values, b[c].values)], dtype=float)
        F[c + '_pres'] = (a[c].values != '').astype(int) * 2 + (b[c].values != '').astype(int)
    F['type_a'] = a.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
    F['type_b'] = b.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
    F['j_jac'] = np.array([jac(x, y) for x, y in zip(a.jtok.values, b.jtok.values)])
    F['j_pres'] = (a.journal.values != '').astype(int) * 2 + (b.journal.values != '').astype(int)
    ca, cb = a.cited_by_count.map(num).values, b.cited_by_count.map(num).values
    F['cite_rel'] = np.abs(ca - cb) / np.maximum(np.maximum(ca, cb), 1)
    ra, rb = a.referenced_works_count.map(num).values, b.referenced_works_count.map(num).values
    F['ref_diff'] = np.abs(ra - rb)
    return pd.DataFrame({k: np.asarray(v, dtype=float) for k, v in F.items()})
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat > work/src/featurize.py <<'EOF'
import os, sys, time
import pandas as pd
from common import *
from features import build_records, pair_features
t = time.time()
R = build_records()
P = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
F = pair_features(R, P)
F.insert(0, 'id1', P.id1.values); F.insert(1, 'id2', P.id2.values)
F.to_parquet(os.path.join(CACHE, 'features.parquet'))
print(F.shape, time.time() - t)
EOF
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -c "import pyarrow" || /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -m pip install pyarrow|tail -1; time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/featurize.py
~~~~

#### [output of call 16]
~~~~
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ModuleNotFoundError: No module named 'pyarrow'
Successfully installed pyarrow-26.0.1
(2651396, 34) 97.52622127532959

real	1m38.761s
user	1m35.971s
sys	0m2.309s
~~~~

### [call 17] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import pandas as pd, numpy as np
F=pd.read_parquet('work/cache/features.parquet')
e=F[F.t_exact==1]
print('exact',len(e), e.groupby('sp').size().to_dict())
print('exact & ajac<0.3', (e.a_jac<0.3).sum(), 'exact & vol conflict',(e.volume_eq==0).sum(),'fp conflict',(e.first_page_eq==0).sum(),'yr>1',(e.yr_absdiff>1).sum())
# per pair & source, how many exact matches per id1
for sp in range(3):
    x=e[e.sp==sp]; print(sp,'id1 multi',(x.id1.value_counts()>1).sum(),'id2 multi',(x.id2.value_counts()>1).sum())
# exact title multi with author agreement
print(e[(e.a_jac>=0.5)].groupby('sp').size())
EOF
~~~~

#### [output of call 17]
~~~~
exact 135025 {0.0: 39416, 1.0: 50999, 2.0: 44610}
exact & ajac<0.3 1024 exact & vol conflict 285 fp conflict 460 yr>1 892
0 id1 multi 53 id2 multi 20
1 id1 multi 384 id2 multi 330
2 id1 multi 100 id2 multi 94
sp
0.0    38963
1.0    49849
2.0    43813
dtype: int64
~~~~

### [call 18] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','cited_by_count']
def show(q,n=6):
    x=F.query(q).sample(min(n,len(F.query(q))),random_state=1)
    for _,r in x.iterrows():
        print('---')
        for i in (r.id1,r.id2): print(i, '|'.join(str(R.loc[i][c])[:70] for c in cols))
print('#### vol conflict'); show('t_exact==1 and volume_eq==0')
print('#### author low'); show('t_exact==1 and a_jac<0.3 and t_minlen>30')
print('#### yr>1'); show('t_exact==1 and yr_absdiff>1')
EOF
~~~~

#### [output of call 18]
~~~~
#### vol conflict
---
crossref-39167 article|A protocol to evaluate RNA sequencing normalization methods|["Zachary B. Abrams", "Travis S. Johnson", "Kun Huang", "Philip R. O. |2019|BMC Bioinformatics|20|S24|||91
dblp-41906 article|A protocol to evaluate RNA sequencing normalization methods|["Zachary B. Abrams", "Travis S. Johnson", "Kun Huang", "Philip R. O. |2019|BMC Bioinform.|20-S|24|||
---
crossref-43311 article|ELSA|["Elham Azari", "Sarma Vrudhula"]|2020|ACM Transactions on Embedded Computing Systems|19|1|1|21|17
open_alex-31786 article|ELSA|["Luca Cagliero", "Paolo Garza", "Elena Baralis"]|2019|ACM transactions on office information systems|37|2|1|33|29
---
dblp-26750 article|Natural language processing for populating lung cancer clinical resear|["Liwei Wang", "Lei Luo", "Yanshan Wang", "Jason A. Wampfler", "Ping Y|2019|BMC Medical Informatics Decis. Mak.|19-S|5|||
open_alex-31124 article|Natural language processing for populating lung cancer clinical resear|["Liwei Wang", "Lei Luo", "Yanshan Wang", "Jason A. Wampfler", "Ping Y|2019|BMC Medical Informatics and Decision Making|19|S5|||32
---
dblp-41905 article|MEGADOCK-Web: an integrated database of high-throughput structure-base|["Takanori Hayashi", "Yuri Matsuzaki", "Keisuke Yanagisawa", "Masahito|2018|BMC Bioinform.|19-S|4|||
open_alex-11610 article|MEGADOCK-Web: an integrated database of high-throughput structure-base|["Takanori Hayashi", "Yuri Matsuzaki", "Keisuke Yanagisawa", "Masahito|2018|BMC Bioinformatics|19|S4|||26
---
dblp-47413 article|K-Nearest Neighbor Learning based Diabetes Mellitus Prediction and Ana|["Iqbal H. Sarker", "Md. Faisal Faruque", "Hamed AlQahtani", "Asra Kal|2020|EAI Endorsed Trans. Scalable Inf. Syst.|7|26|||
open_alex-11064 article|K-Nearest Neighbor Learning based Diabetes Mellitus Prediction and Ana|["Iqbal H. Sarker", "Md Faruque", "Hamed Alqahtani", "Asra Kalim"]|2018|ICST Transactions on Scalable Information Systems|0|0|162737|162737|28
---
dblp-42073 article|Computed tomography angiography-based analysis of high-risk intracereb|["Le Zhang", "Jin Li", "Kaikai Yin", "Zhouyang Jiang", "Tingting Li", |2019|BMC Bioinform.|20-S|7|||
open_alex-32539 article|Computed tomography angiography-based analysis of high-risk intracereb|["Le Zhang", "Jin Li", "Kaikai Yin", "Zhouyang Jiang", "Jianrong Li", |2019|BMC Bioinformatics|20|S7|||27
#### author low
---
crossref-22929 article|An intelligent fuzzy rule-based e-learning recommendation system for d|["Sankar Pariserum Perumal", "Ganapathy Sannasi", "Kannan Arputharaj"]|2019|The Journal of Supercomputing|75|8|5145|5160|42
open_alex-26778 article|An intelligent fuzzy rule-based e-learning recommendation system for d|["Sankar Pariserum Perumal", "Sannasi Ganapathy", "A. Kannan"]|2019|The Journal of Supercomputing|75|8|5145|5160|53
---
dblp-41209 article|An efficient clustering and load balancing of distributed cloud data c|["Kanniga Devi Rangaswamy", "Murugaboopathi Gurusamy"]|2019|Int. J. Commun. Syst.|32|5|||
open_alex-41137 article|An efficient clustering and load balancing of distributed cloud data c|["R. Kanniga Devi", "G. Murugaboopathi"]|2019|International Journal of Communication Systems|32|5|||12
---
dblp-52456 article|A data mining-based framework for supply chain risk management|["Merve Er Kara", "Seniye Ümit Oktay Firat", "Abhijeet Ghadge"]|2020|Comput. Ind. Eng.|139||||
open_alex-01631 article|A data mining-based framework for supply chain risk management|["Merve Er", "Seniye Ümit Oktay Fırat", "Abhijeet Ghadge"]|2018|Computers & Industrial Engineering|139||105570|105570|132
---
crossref-49329 article|A Comparative Analysis of Incremental and Disruptive Innovation Polici|["Hasan Dinçer", "Serhat Yüksel", "Luis Martínez"]|2020|International Journal of Fuzzy Systems|22|4|1158|1176|23
open_alex-48528 article|A Comparative Analysis of Incremental and Disruptive Innovation Polici|["Hasan Dınçer", "Serhat Yüksel", "Luis Martı́nez"]|2020|International Journal of Fuzzy Systems|22|4|1158|1176|41
---
dblp-37102 article|Dynamic Land Cover Mapping of Urbanized Cities with Landsat 8 Multi-te|["Ugur Alganci"]|2019|ISPRS Int. J. Geo Inf.|8|3|||
open_alex-38825 article|Dynamic Land Cover Mapping of Urbanized Cities with Landsat 8 Multi-te|["Uğur Algancı"]|2019|ISPRS International Journal of Geo-Information|8|3|139|139|15
---
crossref-44600 article|Weighted quasi‐arithmetic mean based score level fusion for multi‐biom|["Herbadji Abderrahmane", "Guermat Noubeil", "Ziet Lahcene", "Zahid Ak|2020|IET Biometrics|9|3|91|99|24
dblp-49362 article|Weighted quasi-arithmetic mean based score level fusion for multi-biom|["Abderrahmane Herbadji", "Noubeil Guermat", "Lahcene Ziet", "Zahid Ak|2020|IET Biom.|9|3|||
#### yr>1
---
crossref-42266 article|Ambient Assisted living system’s models and architectures: A survey of|["Amina El murabet", "Anouar Abtoy", "Abdellah Touhafi", "Abderahim Ta|2020|Journal of King Saud University - Computer and Information Sciences|32|1|1|10|26
open_alex-04085 article|Ambient Assisted living system’s models and architectures: A survey of|["A. El murabet", "Anouar Abtoy", "Abdellah Touhafi", "Abderahim Tahir|2018|Journal of King Saud University - Computer and Information Sciences|32|1|1|10|69
---
crossref-15563 article|Adapting Thurstone’s Law of Comparative Judgment to fuse preference or|["F. Franceschini", "D. Maisano"]|2020|Journal of Intelligent Manufacturing|31|2|387|402|13
open_alex-18359 article|Adapting Thurstone’s Law of Comparative Judgment to fuse preference or|["Fiorenzo Franceschini", "Domenico Maisano"]|2018|Journal of Intelligent Manufacturing|31|2|387|402|14
---
crossref-09247 article|5G/IoT-enabled UAVs for multimedia delivery in industry-oriented appli|["Fadi Al-Turjman", "Sinem Alturjman"]|2020|Multimedia Tools and Applications|79|13-14|8627|8648|65
open_alex-02359 article|5G/IoT-enabled UAVs for multimedia delivery in industry-oriented appli|["Fadi Al‐Turjman", "Sinem Alturjman"]|2018|Multimedia Tools and Applications|79|13-14|8627|8648|103
---
crossref-43916 article|Weakly-paired deep dictionary learning for cross-modal retrieval|["Huaping Liu", "Feng Wang", "Xinyu Zhang", "Fuchun Sun"]|2020|Pattern Recognition Letters|130||199|206|12
open_alex-16070 article|Weakly-paired deep dictionary learning for cross-modal retrieval|["Huaping Liu", "Feng Wang", "Xinyu Zhang", "Fuchun Sun"]|2018|Pattern Recognition Letters|130||199|206|17
---
crossref-18982 article|Adaptive optimal multi key based encryption for digital image security|["K. Shankar", "S.K. Lakshmanaprabu", "Deepak Gupta", "Ashish Khanna",|2020|Concurrency and Computation: Practice and Experience|32|4|||24
open_alex-09224 article|Adaptive optimal multi key based encryption for digital image security|["K. Shankar", "S. K. Lakshmanaprabu", "Deepak Gupta", "Ashish Khanna"|2018|Concurrency and Computation Practice and Experience|32|4|||34
---
crossref-17068 article|Modelling the scores and performance statistics of NBA basketball game|["Kai Song", "Qingrong Zou", "Jian Shi"]|2020|Communications in Statistics - Simulation and Computation|49|10|2604|2616|10
open_alex-21115 article|Modelling the scores and performance statistics of NBA basketball game|["Kai Song", "Qingrong Zou", "Jian Shi"]|2018|Communications in Statistics - Simulation and Computation|49|10|2604|2616|11
~~~~

### [call 19] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/features.py'
s=open(p).read()
s=s.replace("""    R['jtok'] =""","""    R['ntok'] = R.authors.map(lambda s: set(t for n in json.loads(s) for t in tokens(n) if len(t) > 1) if s else set())
    R['vnum'] = R.volume.map(lambda v: re.match(r'\\d*', v).group())
    R['inum'] = R.issue.map(lambda v: re.sub(r'[^0-9]', '', v))
    R['jtok'] =""")
s=s.replace("""    F['a_first'] =""","""    F['a_tokjac'] = np.array([jac(x, y) for x, y in zip(a.ntok.values, b.ntok.values)])
    F['a_tokcont'] = np.array([len(x & y) / min(len(x), len(y)) if x and y else np.nan for x, y in zip(a.ntok.values, b.ntok.values)])
    F['vnum_eq'] = np.array([eq(x, y) for x, y in zip(a.vnum.values, b.vnum.values)], dtype=float)
    F['inum_eq'] = np.array([eq(x, y) for x, y in zip(a.inum.values, b.inum.values)], dtype=float)
    F['a_first'] =""")
open(p,'w').write(s)
EOF
time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/featurize.py
~~~~

#### [output of call 19]
~~~~
(2651396, 38) 109.52479195594788

real	1m50.894s
user	1m47.715s
sys	0m2.727s
~~~~

### [call 20] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/matching.py <<'EOF'
"""Stage 4: self-supervised matcher (weak labels -> LightGBM), scores every candidate pair."""
import os, sys
import numpy as np, pandas as pd, lightgbm as lgb
from common import *

THRESH = 0.5
F = pd.read_parquet(os.path.join(CACHE, 'features.parquet'))
X = F.drop(columns=['id1', 'id2'])
nz = lambda c: F[c].fillna(-1)

# --- weak labels
no_conflict = (nz('vnum_eq') != 0) & (nz('first_page_eq') != 0)
pos1 = (F.t_exact == 1) & (F.t_minlen >= 20) & ((nz('a_tokjac') >= 0.4) | (nz('a_first') == 1)) & (F.yr_absdiff <= 2) & no_conflict
pos2 = (F.t_tsr >= 0.6) & ((F.t_prefix == 1) | (F.t_partial >= 0.9)) & (nz('a_tokjac') >= 0.7) & (F.yr_absdiff <= 2) \
    & (nz('vnum_eq') == 1) & (nz('first_page_eq') != 0) & (nz('a_nmin') >= 2)
pos = pos1 | pos2
easy_neg = (F.t_tsr < 0.6) & (nz('a_tokjac') < 0.2) & (nz('a_first') != 1)
# hard negatives: other candidates of a record that already has a confident partner in that source
P = F[pos]
anchor1 = set(zip(P.id1, F.loc[pos, 'id2'].str.split('-').str[0]))
anchor2 = set(zip(P.id2, F.loc[pos, 'id1'].str.split('-').str[0]))
s1 = F.id1.str.rsplit('-', n=1).str[0]; s2 = F.id2.str.rsplit('-', n=1).str[0]
pos1_by = dict(zip(zip(P.id1, P.id2.str.rsplit('-', n=1).str[0]), P.id2))
pos2_by = dict(zip(zip(P.id2, P.id1.str.rsplit('-', n=1).str[0]), P.id1))
k1 = [pos1_by.get((a, b)) for a, b in zip(F.id1, s2)]
k2 = [pos2_by.get((a, b)) for a, b in zip(F.id2, s1)]
hard_neg = ~pos & ((pd.Series(k1).notna() & (pd.Series(k1) != F.id2)).values |
                   (pd.Series(k2).notna() & (pd.Series(k2) != F.id1)).values)
neg = (easy_neg | hard_neg) & ~pos
print('pos', pos.sum(), 'pos2only', (pos2 & ~pos1).sum(), 'easy_neg', easy_neg.sum(), 'hard_neg', hard_neg.sum())

lab = pd.Series(np.nan, index=F.index)
lab[neg] = 0; lab[pos] = 1
L = lab.dropna().index.values
rng = np.random.RandomState(0)
# subsample easy negatives to keep balance
easy_only = np.where((easy_neg & ~hard_neg & ~pos).values)[0]
keep_easy = rng.choice(easy_only, size=min(len(easy_only), 600000), replace=False)
L = np.union1d(np.where((pos | hard_neg).values & lab.notna().values)[0], keep_easy)
y = lab.values[L]
params = dict(objective='binary', learning_rate=0.05, num_leaves=63, min_data_in_leaf=50,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, verbose=-1, seed=0)
# 4-fold cross-fitting so labelled pairs get out-of-fold scores
fold = rng.randint(0, 4, size=len(L))
score = np.zeros(len(F))
unl = np.setdiff1d(np.arange(len(F)), L)
acc = np.zeros(len(unl))
for k in range(4):
    tr = L[fold != k]
    m = lgb.train(params, lgb.Dataset(X.values[tr], y[fold != k]), num_boost_round=300)
    score[L[fold == k]] = m.predict(X.values[L[fold == k]])
    acc += m.predict(X.values[unl]) / 4
    if k == 0:
        imp = pd.Series(m.feature_importance('gain'), index=X.columns).sort_values(ascending=False)
        print(imp.head(15).round(0).to_dict())
score[unl] = acc
oof = score[L]
print('oof agreement with weak labels', ((oof >= THRESH) == (y == 1)).mean(),
      'pos recall', (oof[y == 1] >= THRESH).mean(), 'neg acc', (oof[y == 0] < THRESH).mean())
out = pd.DataFrame({'id1': F.id1, 'id2': F.id2, 'score': np.round(score, 5), 'decision': (score >= THRESH).astype(int)})
write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
print('decisions', out.decision.sum(), 'unlabelled positive', (score[unl] >= THRESH).sum(), 'of', len(unl))
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/matching.py
~~~~

#### [output of call 20]
~~~~
pos 135248 pos2only 7001 easy_neg 1084148 hard_neg 2195054
{'t_prefix': 4380179.0, 't_jac': 1401174.0, 'a_tokjac': 310891.0, 'a_tokcont': 177260.0, 'a_fjac': 135495.0, 't_partial': 12171.0, 'vnum_eq': 7077.0, 'volume_eq': 4639.0, 't_exact': 4353.0, 'last_page_eq': 3590.0, 'first_page_eq': 1840.0, 't_tsr': 1754.0, 't_minlen': 926.0, 'a_jac': 913.0, 'j_jac': 800.0}
oof agreement with weak labels 0.9999979585062309 pos recall 0.9999778185259671 neg acc 0.9999991356729802
decisions 140564 unlabelled positive 5317 of 202209

real	5m46.093s
user	5m41.978s
sys	0m2.592s
~~~~

### [call 21] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
S=pd.read_csv('submission/matching/scored_pairs.csv')
F=pd.read_parquet('work/cache/features.parquet')
S['s1']=S.id1.str.rsplit('-',n=1).str[0];S['s2']=S.id2.str.rsplit('-',n=1).str[0]
print(S[S.decision==1].groupby(['s1','s2']).size())
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','cited_by_count']
# records with no match in other source pair
for a,b in [('crossref','dblp'),('crossref','open_alex'),('dblp','open_alex')]:
    x=S[(S.s1==a)&(S.s2==b)]
    m1=set(x[x.decision==1].id1); m2=set(x[x.decision==1].id2)
    print(a,'unmatched to',b, len(N[a])-len(m1), b,'unmatched to',a,len(N[b])-len(m2))
# score distribution of unlabelled band
print(pd.cut(S.score,[0,0.01,0.1,0.3,0.5,0.7,0.9,0.99,1]).value_counts().sort_index())
def show(df,n=8):
    for _,r in df.sample(min(n,len(df)),random_state=2).iterrows():
        print('--- %.3f'%r.score)
        for i in (r.id1,r.id2): print(i, '|'.join(str(R.loc[i][c])[:60] for c in cols))
print('#### band 0.3-0.7'); show(S[(S.score>0.3)&(S.score<0.7)])
EOF
~~~~

#### [output of call 21]
~~~~
s1        s2       
crossref  dblp         42483
          open_alex    50470
dblp      open_alex    47611
dtype: int64
crossref unmatched to dblp 18324 dblp unmatched to crossref 18138
crossref unmatched to open_alex 10329 open_alex unmatched to crossref 10276
dblp unmatched to open_alex 13078 open_alex unmatched to dblp 13193
score
(0.0, 0.01]      2122
(0.01, 0.1]       190
(0.1, 0.3]         81
(0.3, 0.5]         55
(0.5, 0.7]         82
(0.7, 0.9]        149
(0.9, 0.99]      4047
(0.99, 1.0]    136286
Name: count, dtype: int64
#### band 0.3-0.7
--- 0.495
dblp-03866 inproceedings|Wireless attacks on aircraft landing systems: demo|["Harshad Sathaye", "Domien Schepers", "Aanjhan Ranganathan"|2019||||||
open_alex-41465 article|Wireless attacks on aircraft landing systems|["Harshad Sathaye", "Domien Schepers", "Aanjhan Ranganathan"|2019||||295|297|12
--- 0.368
dblp-05191 inproceedings|Xilinx Adaptive Compute Acceleration Platform: Versal|["Brian Gaide", "Dinesh Gaitonde", "Chirag Ravishankar", "Tr|2019||||||
open_alex-23557 article|Xilinx Adaptive Compute Acceleration Platform|["Brian Gaide", "Dinesh Gaitonde", "Chirag Ravishankar", "Tr|2019||||||104
--- 0.688
crossref-26717 inproceedings|JeL|["John Desnoyers-Stewart", "Ekaterina R. Stepanova", "Philip|2019||||1|6|25
open_alex-47404 article|JeL|["Ekaterina R. Stepanova", "John Desnoyers-Stewart", "Philip|2020||||||50
--- 0.444
crossref-00892 article|[Retracted] A Survey on Management Frameworks and Open Chall|["Farzad Kiani"]|2018|Wireless Communications and Mobile Computing|2018|1|||17
open_alex-13336 article|A Survey on Management Frameworks and Open Challenges in IoT|["Farzad Kiani"]|2018|Wireless Communications and Mobile Computing|2018|1|||22
--- 0.699
crossref-19041 article|Smart Data for Genomic Information Systems: the SILE Method|["Research Center on Software Production Methods (PROS)", "U|2018|Complex Systems Informatics and Modeling Quarterly||17|1|23|8
open_alex-19354 article|Smart Data for Genomic Information Systems: the SILE Method|["Ana León Palacio", "Óscar Pastor"]|2018|Complex Systems Informatics and Modeling Quarterly||17|1|23|13
--- 0.435
crossref-00470 article|RESTful APIs for the 5G ServiceBased Architecture|["Georg Mayer", "3GPP CT Chairman", "Huawei", "Vienna", "Aus|2018|Journal of ICT Standardization|6|1|101|116|19
dblp-25119 article|RESTful APIs for the 5G Service Based Architecture|["Georg Mayer"]|2018|J. ICT Stand.|6|1-2|||
--- 0.425
crossref-09164 inproceedings|SpWA|["Liqiang Lu", "Yun Liang"]|2018||||1|6|24
open_alex-04155 article|SpWA|["Liqiang Lu", "Yun Liang"]|2018||||||68
--- 0.582
dblp-06103 inproceedings|Teaching Accessibility to Software Engineering Students|["Yasmine N. El-Glaly"]|2020||||||
open_alex-49573 article|Teaching Accessibility to Software Engineering Students|["Yasmine N. Elglaly"]|2020||||121|127|35
~~~~

### [call 22] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
S=pd.read_csv('submission/matching/scored_pairs.csv')
S['s1']=S.id1.str.rsplit('-',n=1).str[0];S['s2']=S.id2.str.rsplit('-',n=1).str[0]
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','cited_by_count']
x=S[(S.s1=='crossref')&(S.s2=='dblp')]
m=set(x[x.decision==1].id2)
un=x[~x.id2.isin(m)].sort_values('score').groupby('id2').tail(1)
print(len(un)); 
print(pd.cut(un.score,[-.01,0.001,0.01,0.1,0.5]).value_counts())
for _,r in un.sample(12,random_state=3).iterrows():
    print('--- %.4f'%r.score)
    for i in (r.id2,r.id1): print(i, '|'.join(str(R.loc[i][c])[:60] for c in cols))
# dblp with no crossref candidate at all
print('dblp no cr cand', len(N['dblp'])-x.id2.nunique())
EOF
~~~~

#### [output of call 22]
~~~~
18138
score
(-0.01, 0.001]    17992
(0.01, 0.1]          87
(0.1, 0.5]           48
(0.001, 0.01]        11
Name: count, dtype: int64
--- 0.0000
dblp-14322 inproceedings|Good KPI, Good Influencer?: Evaluating Success Metrics for S|["Jan-Frederik Gräve", "Annika Greff"]|2018||||||
crossref-22786 article|Analyzing stock market trends using social media user moods |["Daifeng Li", "Yintian Wang", "Andrew Madden", "Ying Ding",|2019|Journal of the Association for Information Science and Techn|70|9|1000|1013|28
--- 0.0000
dblp-30831 article|Software Code Smell Prediction Model Using Shannon, Rényi an|["Aakanshi Gupta", "Bharti Suri", "Vijay Kumar", "Sanjay Mis|2018|Entropy|20|5|||
crossref-15833 article|Software Design Smell Detection: a systematic mapping study|["Khalid Alkharabsheh", "Yania Crespo", "Esperanza Manso", "|2019|Software Quality Journal|27|3|1069|1148|48
--- 0.0000
dblp-12218 inproceedings|Red or blue pill: fostering identification and transportatio|["Jason T. Bowey", "Maximilian A. Friehs", "Regan L. Mandryk|2019||||1|11|
crossref-15611 inproceedings|An About Face|["Cale J. Passmore", "Regan Mandryk"]|2018||||365|380|12
--- 0.0000
dblp-11799 inproceedings|Towards Building an Intelligent Chatbot for Customer Service|["Che Liu", "Junfeng Jiang", "Chao Xiong", "Yi Yang", "Jiepi|2020||||||
crossref-54580 inproceedings|Towards Building an Intelligent Chatbot for Customer Service|["Che Liu", "Junfeng Jiang", "Chao Xiong", "Yi Yang", "Jiepi|2020||||3377|3385|18
--- 0.0000
dblp-02784 inproceedings|Dream Lens: Exploration and Visualization of Large-Scale Gen|["Justin Matejka", "Michael Glueck", "Erin Bradner", "Ali Ha|2018||||||
crossref-22660 article|Statistical assessment and visualization of synergies for la|["Arnaud Amzallag", "Sridhar Ramaswamy", "Cyril H. Benes"]|2019|BMC Bioinformatics|20|1|||32
--- 0.0000
dblp-10157 inproceedings|GMOD: a dynamic GPU memory overflow detector|["Bang Di", "Jianhua Sun", "Dong Li", "Hao Chen", "Zhe Quan"|2018||||1|13|
crossref-16670 inproceedings|GMOD|["Bang Di", "Jianhua Sun", "Dong Li", "Hao Chen", "Zhe Quan"|2018||||1|13|15
--- 0.0000
dblp-30867 article|Chaotic Map with No Fixed Points: Entropy, Implementation an|["Van Van Huynh", "Adel Ouannas", "Xiong Wang", "Viet-Thanh |2019|Entropy|21|3|||
crossref-22354 article|Entropy Analysis and Neural Network-Based Adaptive Control o|["Hadi Jahanshahi", "Maryam Shahriari-Kahkeshi", "Raúl Alcar|2019|Entropy|21|2|156|156|86
--- 0.0000
dblp-04475 inproceedings|TweetScore: Scoring Tweets via Social Attribute Relationship|["Yihe Zhang", "Hao Zhang", "Xu Yuan", "Nian-Feng Tzeng"]|2019||||||
crossref-22804 article|Tweeting for social justice in #Ferguson: Affective discours|["Jeffrey Layne Blevins", "James Jaehoon Lee", "Erin E McCab|2019|New Media & Society|21|7|1636|1653|52
--- 0.0000
dblp-15337 inproceedings|TilePoP: Tile-type Pop-up Prop for Virtual Reality|["Shan-Yuan Teng", "Cheng-Lung Lin", "Chi-Huan Chiang", "Tzu|2019||||||
crossref-27045 inproceedings|Aarnio|["Shan-Yuan Teng", "Da-Yuan Huang", "Chi Wang", "Jun Gong", |2019||||1|13|14
--- 0.0000
dblp-27540 article|Fixed-time synchronization of inertial memristor-based neura|["Chuan Chen", "Lixiang Li", "Haipeng Peng", "Yixian Yang"]|2019|Neural Networks|109||||
crossref-22318 article|Exponential Synchronization of Stochastic Memristive Neural |["Ruoxia Li", "Xingbao Gao", "Jinde Cao"]|2019|Neural Processing Letters|50|1|459|475|26
--- 0.0000
dblp-07520 inproceedings|Maximum Signed (k, r)-Truss Identification in Signed Network|["Yanping Wu", "Renjie Sun", "Chen Chen", "Xiaoyang Wang", "|2020||||||
crossref-16156 article|Learning node and edge embeddings for signed networks|["Wenzhuo Song", "Shengsheng Wang", "Bo Yang", "You Lu", "Xu|2018|Neurocomputing|319||42|54|28
--- 0.0000
dblp-35313 article|The Novel Sensor Network Structure for Classification Proces||2019|Sensors|19|14|||
crossref-31472 article|RETRACTED: The Novel Sensor Network Structure for Classifica|["Yuantao Chen", "Jiajun Tao", "Jin Wang", "Xi Chen", "Jingb|2019|Sensors|19|14|3145|3145|12
dblp no cr cand 0
~~~~

### [call 23] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
pd.set_option('display.width',250); pd.set_option('display.max_columns',50)
S=pd.read_csv('submission/matching/scored_pairs.csv')
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
for i in ['crossref-54580','dblp-11799','crossref-16670','dblp-10157']:
    x=S[((S.id1==i)|(S.id2==i))].sort_values('score').tail(3); print(i); print(x)
print(F[(F.id1=='crossref-54580')&(F.id2=='dblp-11799')].T)
print(R.loc[['crossref-54580','dblp-11799']].T)
EOF
~~~~

#### [output of call 23]
~~~~
crossref-54580
                    id1              id2    score  decision
1611596  crossref-54580  open_alex-55836  0.00000         0
1611571  crossref-54580       dblp-11799  0.00001         0
1611595  crossref-54580  open_alex-54966  1.00000         1
dblp-11799
                    id1              id2    score  decision
1956834      dblp-11799  open_alex-44983  0.00000         0
1956836      dblp-11799  open_alex-55836  0.00000         0
1611571  crossref-54580       dblp-11799  0.00001         0
crossref-16670
                   id1              id2    score  decision
492780  crossref-16670  open_alex-22742  0.00000         0
492782  crossref-16670  open_alex-47693  0.00000         0
492778  crossref-16670  open_alex-20087  0.96003         1
dblp-10157
                id1              id2  score  decision
1934806  dblp-10157  open_alex-24304    0.0         0
1934807  dblp-10157  open_alex-31797    0.0         0
1934808  dblp-10157  open_alex-38441    0.0         0
                        1611571
id1              crossref-54580
id2                  dblp-11799
sp                          0.0
t_ratio                0.731707
t_tsr                       1.0
t_partial                   1.0
t_exact                     0.0
t_prefix                    1.0
t_jac                  0.533333
t_minlen                   53.0
t_lenratio             0.588889
a_jac                       1.0
a_fjac                      1.0
a_tokjac                    1.0
a_tokcont                   1.0
vnum_eq                     NaN
inum_eq                     NaN
a_first                     1.0
a_ndiff                     0.0
a_nmin                      5.0
yr_diff                     0.0
yr_absdiff                  0.0
volume_eq                   NaN
volume_pres                 0.0
issue_eq                    NaN
issue_pres                  0.0
first_page_eq               NaN
first_page_pres             2.0
last_page_eq                NaN
last_page_pres              2.0
type_eq                     1.0
type_pres                   3.0
type_a                      1.0
type_b                      1.0
j_jac                       NaN
j_pres                      0.0
cite_rel                    NaN
ref_diff                    NaN
record_id                                                  crossref-54580                                         dblp-11799
type                                                        inproceedings                                      inproceedings
title                   Towards Building an Intelligent Chatbot for Cu...  Towards Building an Intelligent Chatbot for Cu...
authors                 ["Che Liu", "Junfeng Jiang", "Chao Xiong", "Yi...  ["Che Liu", "Junfeng Jiang", "Chao Xiong", "Yi...
publication_year                                                     2020                                               2020
journal                                                                                                                     
volume                                                                                                                      
issue                                                                                                                       
first_page                                                           3377                                                   
last_page                                                            3385                                                   
referenced_works_count                                                 32                                                   
cited_by_count                                                         18                                                   
source                                                           crossref                                               dblp
~~~~

### [call 24] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/matching.py <<'EOF'
"""Stage 4: rule-based additive log-odds matcher over the pair features; scores every candidate pair."""
import os
import numpy as np, pandas as pd
from common import *

THRESH = 2.5

def score_pairs(F):
    g = lambda c: F[c].values
    tr = np.maximum(g('t_ratio'), 0.95 * g('t_tsr'))
    T = np.clip((tr - 0.75) * 16, -5, 3.5)
    T = np.where(g('t_prefix') == 1, np.where(g('t_minlen') >= 8, 2.5, 1.5), T)
    T = np.where(g('t_exact') == 1, np.where(g('t_minlen') >= 8, 4.0, 2.5), T)
    T = np.where(g('t_minlen') == 0, -1.0, T)
    A = np.where(np.isnan(g('a_tokcont')), 0.0, (np.nan_to_num(g('a_tokcont')) - 0.5) * 6)
    A = A + np.where(g('a_first') == 1, 0.5, 0.0)
    def tri(c, p, n):
        v = g(c)
        return np.where(v == 1, p, np.where(v == 0, -n, 0.0))
    B = tri('vnum_eq', 1.0, 2.0) + tri('first_page_eq', 1.5, 1.5) + tri('last_page_eq', 0.5, 0.5) + tri('inum_eq', 0.5, 1.0)
    yd = g('yr_absdiff')
    Y = np.select([yd == 0, yd == 1, yd == 2], [0.0, -0.5, -1.5], -4.0)
    # crossref and dblp both distinguish article / inproceedings
    Ty = np.where((g('sp') == 0) & (g('type_eq') == 0), -0.5, 0.0)
    return T + A + B + Y + Ty

def main():
    F = pd.read_parquet(os.path.join(CACHE, 'features.parquet'))
    s = score_pairs(F)
    prob = 1 / (1 + np.exp(-(s - THRESH)))
    out = pd.DataFrame({'id1': F.id1, 'id2': F.id2, 'score': np.round(prob, 5),
                        'decision': (s >= THRESH).astype(int)})
    write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
    print('decisions', out.decision.sum())

if __name__ == '__main__':
    main()
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/matching.py
~~~~

#### [output of call 24]
~~~~
decisions 159954
~~~~

### [call 25] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/cluster.py <<'EOF'
"""Stage 5: greedy one-to-one + source-consistent clustering (at most one record per source per entity)."""
import os
import numpy as np, pandas as pd
from common import *

def main():
    S = pd.read_csv(os.path.join(SUB, 'matching', 'scored_pairs.csv'), dtype={'id1': str, 'id2': str})
    S = S[S.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
    N = load_norm()
    ids = [r for s in SOURCES for r in N[s].record_id]
    src = {r: r.rsplit('-', 1)[0] for r in ids}
    parent = {r: r for r in ids}
    members = {r: {src[r]: r} for r in ids}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    acc = []
    for a, b, sc in zip(S.id1, S.id2, S.score):
        ra, rb = find(a), find(b)
        if ra == rb:
            # already in same cluster through a third record: keep edge if consistent
            if members[ra].get(src[a]) == a and members[ra].get(src[b]) == b:
                acc.append((a, b, sc))
            continue
        if set(members[ra]) & set(members[rb]):
            continue
        parent[rb] = ra
        members[ra].update(members.pop(rb))
        acc.append((a, b, sc))
    write_csv(pd.DataFrame(acc, columns=['id1', 'id2', 'score']), os.path.join(SUB, 'correspondences.csv'))
    rows = []
    for r in ids:
        root = find(r)
        rows.append((r, src[r], root))
    M = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
    # stable cluster id: smallest member id
    M['cluster_id'] = 'c_' + M.groupby('root').record_id.transform('min')
    M = M.drop(columns='root')
    M.to_csv(os.path.join(CACHE, 'membership.csv'), index=False)
    print('accepted edges', len(acc), 'clusters', M.cluster_id.nunique(),
          M.groupby('cluster_id').size().value_counts().sort_index().to_dict())

if __name__ == '__main__':
    main()
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/cluster.py
~~~~

#### [output of call 25]
~~~~
accepted edges 156567 clusters 75952 {1: 20334, 2: 5129, 3: 50489}
~~~~

### [call 26] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat > work/src/inspect_pairs.py <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
S=pd.read_csv('submission/matching/scored_pairs.csv')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page']
def show(df,n=8,seed=0):
    for _,r in df.sample(min(n,len(df)),random_state=seed).iterrows():
        print('--- %.3f'%r.score)
        for i in (r.id1,r.id2): print('  ',i, '|'.join(str(R.loc[i][c])[:55] for c in cols))
q=sys.argv[1]; n=int(sys.argv[2]) if len(sys.argv)>2 else 8
if q=='rej':
    C=pd.read_csv('submission/correspondences.csv'); k=set(zip(C.id1,C.id2))
    d=S[S.decision==1]; d=d[[ (a,b) not in k for a,b in zip(d.id1,d.id2)]]; print(len(d)); show(d,n)
elif q=='single':
    M=pd.read_csv('work/cache/membership.csv'); sz=M.groupby('cluster_id').size(); sg=set(M[M.cluster_id.isin(sz[sz==1].index)].record_id)
    d=S[S.id1.isin(sg)|S.id2.isin(sg)].sort_values('score').groupby('id1').tail(1); d=d[(d.id1.isin(sg))&(d.id2.isin(sg))]
    print(len(d)); print(pd.cut(d.score,[0,.01,.1,.3,.5,1]).value_counts().sort_index()); show(d[d.score>float(sys.argv[3])],n)
else:
    lo,hi=map(float,q.split(':')); d=S[(S.score>=lo)&(S.score<hi)]; print(len(d)); show(d,n)
EOF
P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/inspect_pairs.py rej 10
~~~~

#### [output of call 26]
~~~~
3387
--- 0.961
   crossref-39604 article|Spoken conversational search|["Johanne R. Trippas"]|2019|ACM SIGIR Forum|53|2|106|107
   dblp-04207 inproceedings|Informing the Design of Spoken Conversational Search: P|["Johanne R. Trippas", "Damiano Spina", "Lawrence Caved|2018|||||
--- 0.622
   crossref-21059 article|DeepXplore|["Kexin Pei", "Yinzhi Cao", "Junfeng Yang", "Suman Jana|2019|GetMobile: Mobile Computing and Communications|22|3|36|38
   dblp-29608 article|DeepXplore: automated whitebox testing of deep learning|["Kexin Pei", "Yinzhi Cao", "Junfeng Yang", "Suman Jana|2019|Commun. ACM|62|11||
--- 0.668
   crossref-20359 inproceedings|End-to-end Deep Reinforcement Learning Based Coreferenc|["Hongliang Fei", "Xu Li", "Dingcheng Li", "Ping Li"]|2019|||||
   open_alex-35682 article|Reinforcement Learning|["Zhiyi Li"]|2019||||1295|1295
--- 0.773
   dblp-28127 article|Intelligent spectrum management based on reinforcement |["Amandeep Kaur", "Krishan Kumar"]|2020|Phys. Commun.|43|||
   open_alex-50122 article|A Reinforcement Learning based evolutionary multi-objec|["Amandeep Kaur", "Krishan Kumar"]|2020|Physical Communication|43||101196|101196
--- 0.982
   crossref-57599 article|How Do Classifiers Induce Agents to Invest Effort Strat|["Jon Kleinberg", "Manish Raghavan"]|2020|ACM Transactions on Economics and Computation|8|4|1|23
   dblp-04828 inproceedings|How Do Classifiers Induce Agents to Invest Effort Strat|["Jon M. Kleinberg", "Manish Raghavan"]|2019|||||
--- 0.758
   crossref-49934 article|A Systematic Literature Review on Online Medical Servic|["Nohman Khan", "Muhammad Imran Qureshi"]|2020|International Journal of Online and Biomedical Engineer|16|06|107|118
   open_alex-48040 article|A Systematic Literature Review Paper on Online Medical |["Nohman Khan", "Muhammad Imran Qureshi", "Ishamuddin M|2020|International Journal of Online and Biomedical Engineer|16|01|63|82
--- 0.790
   dblp-22198 article|Unsupervised feature selection by self-paced learning r|["Wei Zheng", "Xiaofeng Zhu", "Guoqiu Wen", "Yonghua Zh|2020|Pattern Recognit. Lett.|132|||
   open_alex-07950 article|Supervised feature selection by self-paced learning reg|["Jiangzhang Gan", "Guoqiu Wen", "Hao Yu", "Wei Zheng",|2018|Pattern Recognition Letters|132||30|37
--- 0.668
   crossref-22911 inproceedings|Reinforcement Learning|["Zhiyi Li"]|2019||||1295|1295
   dblp-14803 inproceedings|Paraphrase Generation with Deep Reinforcement Learning|["Zichao Li", "Xin Jiang", "Lifeng Shang", "Hang Li"]|2018|||||
--- 0.755
   dblp-24625 article|Priority evacuation from a disk: The case of|["Jurek Czyzowicz", "Konstantinos Georgiou", "Ryan Kill|2020|Theor. Comput. Sci.|806|||
   open_alex-57500 article|Priority evacuation from a disk: The case of n ≥ 4|["Jurek Czyzowicz", "Kyriakos Georgiou", "Ryan Killick"|2020|Theoretical Computer Science|846||91|102
--- 0.521
   crossref-08898 article|TM02 Quarter-Mode Substrate-Integrated Waveguide Resona|["Ahmed Salim", "Sungjoon Lim"]|2018|Sensors|18|6|1964|1964
   open_alex-09856 article|Simultaneous Detection of Two Chemicals Using a TE20-Mo|["Ahmed Salim", "Muhammad Usman Memon", "Sungjoon Lim"]|2018|Sensors|18|3|811|811
~~~~

### [call 27] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
e=F[(F.t_exact==1)&(F.sp==0)&(F.type_eq==0)&(F.a_tokjac>0.5)]
a=R.loc[e.id1]; b=R.loc[e.id2]
print(len(e)); print(pd.crosstab(a.type.values,b.type.values))
print(a.journal.value_counts().head(15)); print(b.journal.value_counts().head(10))
print(pd.Series(a.publisher if 'publisher' in a else 0).head(0))
EOF
~~~~

#### [output of call 27]
~~~~
1067
col_0           article  inproceedings
row_0                                 
article               0            995
incollection          0             65
inproceedings         4              0
posted-content        3              0
journal
Proceedings of the AAAI Conference on Artificial Intelligence                641
Procedia Computer Science                                                    264
                                                                              72
Proceedings of the Association for Information Science and Technology         29
CTE Workshop Proceedings                                                      18
IFAC-PapersOnLine                                                             15
Proceedings of the AAAI Conference on Human Computation and Crowdsourcing      8
Electronic Notes in Theoretical Computer Science                               4
Proceedings of the ACM on Measurement and Analysis of Computing Systems        3
ACM Transactions on Database Systems                                           2
Artificial Intelligence                                                        2
Empirical Software Engineering                                                 1
Journal of the ACM                                                             1
Journal of Ambient Intelligence and Humanized Computing                        1
ACM SIGCOMM Computer Communication Review                                      1
Name: count, dtype: int64
journal
                                       1060
PeerJ Prepr.                              3
Empir. Softw. Eng.                        1
Found. Trends Inf. Retr.                  1
ACM Trans. Economics and Comput.          1
Proc. ACM Meas. Anal. Comput. Syst.       1
Name: count, dtype: int64
Series([], dtype: int64)
~~~~

### [call 28] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
for sp in (1,2):
    e=F[(F.t_exact==1)&(F.sp==sp)&(F.a_tokjac>0.5)&(F.t_minlen>25)]
    a=R.loc[e.id1]; b=R.loc[e.id2]
    j=b.journal.values!=''
    print(pd.crosstab([a.type.values,a.journal.values!=''],j))
e=F[(F.t_exact==1)&(F.sp==2)&(F.a_tokjac>0.5)]
a=R.loc[e.id1]; b=R.loc[e.id2]
print(b.journal[(a.type=='inproceedings').values].value_counts().head(25))
print(b.journal[(a.type=='article').values & (a.journal=='').values].value_counts().head(5))
EOF
~~~~

#### [output of call 28]
~~~~
col_0                 False  True 
row_0          row_1              
article        True      22  35409
incollection   False      0     65
inproceedings  False   6430    897
posted-content False      3      0
col_0                False  True 
row_0         row_1              
article       True      18  36529
inproceedings False   4869   2086
journal
                                                                                                                                    4947
Proceedings of the AAAI Conference on Artificial Intelligence                                                                        826
Procedia Computer Science                                                                                                            284
Proceedings of the 30th ACM International Conference on Multimedia                                                                   158
Proceedings of the 2021 Conference on Empirical Methods in Natural Language Processing                                               127
Proceedings of the 17th international conference on Computational linguistics -                                                       87
Proceedings of the Genetic and Evolutionary Computation Conference                                                                    52
Lecture notes in computer science                                                                                                     49
Proceedings of the 2022 ACM SIGSAC Conference on Computer and Communications Security                                                 45
Proceedings of the Association for Information Science and Technology                                                                 32
Proceedings of the 2022 International Conference on Management of Data                                                                27
Proceedings of the 17th International Joint Conference on Computer Vision, Imaging and Computer Graphics Theory and Applications      24
Medical Imaging 2022: Image Processing                                                                                                23
Proceedings of the Genetic and Evolutionary Computation Conference Companion                                                          21
Proceedings of the 44th International Conference on Software Engineering                                                              18
IFAC-PapersOnLine                                                                                                                     17
CTE Workshop Proceedings                                                                                                              16
Companion Proceedings of the The Web Conference 2018                                                                                  16
Annual Computer Security Applications Conference                                                                                      16
Studies in health technology and informatics                                                                                          15
Medical Imaging 2018: Computer-Aided Diagnosis                                                                                        14
Proceedings of the 17th International Conference on Availability, Reliability and Security                                            14
Proceedings of the 15th International Joint Conference on Biomedical Engineering Systems and Technologies                             13
Proceedings of the Australasian Computer Science Week Multiconference                                                                 11
Proceedings of the 14th International Conference on Agents and Artificial Intelligence                                                10
Name: count, dtype: int64
Series([], Name: count, dtype: int64)
~~~~

### [call 29] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; grep -c '"venue_name":"CoRR"' task/input/data/dblp.jsonl; grep -c '"work_kind":"preprint"' task/input/data/open_alex.jsonl; grep -m3 '"work_kind":"preprint"' task/input/data/open_alex.jsonl | cut -c1-400
~~~~

#### [output of call 29]
~~~~
0
32
{"id":"open_alex-00988","work_kind":"preprint","display_title":"ranacapa: An R package and Shiny web app to explore environmental DNA data with exploratory statistics and interactive visualizations","authors_list":["Gaurav S. Kandlikar","Zachary Gold","Madeline C. Cowen","Rachel S. Meyer","Amanda C. Freise","Nathan J. B. Kraft","Jordan Moberg Parker","Joshua Sprague","David J. Kushner","Emily Curd
{"id":"open_alex-02049","work_kind":"preprint","display_title":"Swimming downstream: statistical analysis of differential transcript usage following Salmon quantification","authors_list":["Michael I. Love","Charlotte Soneson","Rob Patro"],"year_published":2018,"source_name":"F1000Research","topic_terms":"Bioconductor, R package, Software package, RNA-Seq","volume_tag":"7","issue_tag":null,"start_p
{"id":"open_alex-03216","work_kind":"preprint","display_title":"Carrying out streamlined routine data analyses with reports for observational studies: introduction to a series of generic SAS® macros","authors_list":["Yuan Liu","Dana Nickleach","Chao Zhang","Jeffrey M. Switchenko","Jeanne Kowalski"],"year_published":2018,"source_name":"F1000Research","topic_terms":"Open peer review, Macro","volume_
~~~~

### [call 30] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/features.py'
s=open(p).read()
s=s.replace("""def build_records():""","""PROC = re.compile(r'proceed|procedia|conference|symposium|workshop|papersonline|lecture notes|congress|meeting|'
                  r'companion|medical imaging|studies in health|multiconference|colloquium|summit|convention|'
                  r'notes in theoretical|eptcs|lipics|ceur', re.I)

def venue_kind(r):
    j = r['journal']
    if r['source'] == 'dblp':
        return 'C' if r['type'] in ('inproceedings', 'incollection') else 'J'
    if r['type'] in ('inproceedings', 'incollection', 'book-chapter'):
        return 'C'
    if j:
        return 'C' if PROC.search(j) else 'J'
    return 'U'

def prefix_kind(ra, rb, sa, sb):
    # 2: shorter title is a prefix of the longer one ending at a separator (main title vs title+subtitle),
    # or the shorter one is a dblp title (dblp drops text after inline markup); 0 otherwise
    a, b = fold(ra).strip(), fold(rb).strip()
    if not a or not b or a == b:
        return 0
    if len(a) > len(b):
        a, b, sa, sb = b, a, sb, sa
    ka, kb = re.sub(r'[^a-z0-9]+', '', a), re.sub(r'[^a-z0-9]+', '', b)
    if not ka or not kb.startswith(ka):
        return 0
    if sa == 'dblp':
        return 2
    # find where the shorter one ends in the longer raw string
    n, i = 0, 0
    while i < len(b) and n < len(ka):
        if b[i].isalnum():
            n += 1
        i += 1
    rest = b[i:].lstrip()
    if not rest or rest[0] in ':.?!-–—(,;[':
        return 2
    return 1

def build_records():""")
s=s.replace("""    R['yr'] =""","""    R['vkind'] = [venue_kind(r) for r in R[['journal', 'source', 'type']].to_dict('records')]
    R['yr'] =""")
s=s.replace("""    F['t_jac'] =""","""    F['t_prefix2'] = np.array([prefix_kind(x, y, p, q) for x, y, p, q in zip(a.title.values, b.title.values, sa, sb)])
    va, vb = a.vkind.values, b.vkind.values
    F['kind_conflict'] = ((va == 'C') & (vb == 'J')) | ((va == 'J') & (vb == 'C'))
    F['t_jac'] =""")
open(p,'w').write(s)
EOF
time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/featurize.py
~~~~

#### [output of call 30]
~~~~
(2651396, 40) 179.24667382240295

real	3m0.711s
user	2m57.144s
sys	0m2.809s
~~~~

### [call 31] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/matching.py'
s=open(p).read()
s=s.replace("tr = np.maximum(g('t_ratio'), 0.95 * g('t_tsr'))","tr = np.maximum(g('t_ratio'), np.nan_to_num(g('t_jac')))")
s=s.replace("T = np.where(g('t_prefix') == 1,","T = np.where(g('t_prefix2') == 2,")
s=s.replace("""    Ty = np.where((g('sp') == 0) & (g('type_eq') == 0), -0.5, 0.0)""","""    Ty = np.where((g('sp') == 0) & (g('type_eq') == 0), -0.5, 0.0)
    # journal version vs proceedings version of the same paper are different entities
    Ty = Ty - 3.0 * g('kind_conflict')""")
open(p,'w').write(s)
EOF
P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/matching.py && $P work/src/cluster.py && $P work/src/inspect_pairs.py rej 12
~~~~

#### [output of call 31]
~~~~
decisions 157493
accepted edges 156093 clusters 76196 {1: 20598, 2: 5333, 3: 50265}
1400
--- 0.500
   dblp-28972 article|An ℓ|["Alessandro Buccini", "Lothar Reichel"]|2019|J. Sci. Comput.|78|3||
   open_alex-54205 article|Anℓp-ℓqminimization method with cross-validation for th|["Alessandro Buccini", "Lothar Reichel"]|2020|Journal of Computational and Applied Mathematics|375||112824|112824
--- 0.600
   crossref-22001 article|Covering based multigranulation(I,T)-fuzzy rough set mo|["Jianming Zhan", "Bingzhen Sun", "José Carlos R. Alcan|2019|Information Sciences|476||290|318
   dblp-56994 article|Covering-based intuitionistic fuzzy rough sets and appl|["Jianming Zhan", "Bingzhen Sun"]|2020|Artif. Intell. Rev.|53|1||
--- 0.731
   dblp-03536 inproceedings|Prayana: Intermediated Financial Management in Resource|["Apurv Mehra", "Udayan Tandon", "Sambhav Satija", "Jac|2018|||||
   open_alex-11859 article|Prayana|["Apurv Mehra", "Srihari Hulikal Muralidhar", "Sambhav |2018||||1|13
--- 0.881
   crossref-35138 inproceedings|AttentivU|["Nataliya Kosmyna", "Caitlin Morris", "Thanh Nguyen", |2019||||355|368
   dblp-03654 inproceedings|AttentivU: A Biofeedback System for Real-time Monitorin|["Nataliya Kosmyna", "Caitlin Morris", "Utkarsh Sarawgi|2019|||||
--- 0.536
   dblp-24785 article|MobilityDB: A Mobility Database Based on PostgreSQL and|["Esteban Zimányi", "Mahmoud Attia Sakr", "Arthur Lesui|2020|ACM Trans. Database Syst.|45|4|1|42
   open_alex-38477 article|MobilityDB|["Esteban Zimányi", "Mahmoud Sakr", "Arthur Lesuisse", |2019||||206|209
--- 0.989
   dblp-54772 article|Heavy Hitters and the Structure of Local Privacy|["Mark Bun", "Jelani Nelson", "Uri Stemmer"]|2019|ACM Trans. Algorithms|15|4|1|40
   open_alex-02553 article|Heavy Hitters and the Structure of Local Privacy|["Mark Bun", "Jelani Nelson", "Uri Stemmer"]|2018|||||
--- 0.823
   dblp-51653 article|Log4Perf: suggesting and updating logging locations for|["Kundi Yao", "Guilherme B. de Pádua", "Weiyi Shang", "|2020|Empir. Softw. Eng.|25|1||
   open_alex-11175 article|Log4Perf|["Kundi Yao", "Guilherme B. de Pádua", "Weiyi Shang", "|2018||||127|138
--- 0.993
   crossref-33493 article|Skin‐Inspired Electronics and Its Applications in Advan|["Jie-an Li", "Zhong Ma", "Hui-ting Wang", "Xing-xun Ga|2019|Advanced Intelligent Systems|1|6||
   open_alex-38713 article|Skin‐Inspired Electronics and Its Applications in Advan|["Jiean Li", "Zhong Ma", "Hui‐Ting Wang", "Xingxun Gao"|2019|Advanced Intelligent Systems|1|6||
--- 0.881
   dblp-15317 inproceedings|cARe: An Augmented Reality Support System for Dementia |["Dennis Wolf", "Daniel Besserer", "Karolina Sejunaite"|2018|||||
   open_alex-37267 article|cARe|["Dennis Wolf", "Daniel Besserer", "Karolina Sejunaite"|2019||||1|11
--- 0.999
   crossref-36975 article|Untethered Soft Actuators by Liquid–Vapor Phase Transit|["Jie Han", "Weitao Jiang", "Dong Niu", "Yiding Li", "Y|2019|Advanced Intelligent Systems|1|8||
   dblp-47696 article|Untethered Soft Actuators by Liquid-Vapor Phase Transit|["Jie Han", "Weitao Jiang", "Dong Niu", "Yiding Li", "Y|2019|Adv. Intell. Syst.|1|8||
--- 0.974
   crossref-11033 article|Projective Skinning|["Martin Komaritzan", "Mario Botsch"]|2018|Proceedings of the ACM on Computer Graphics and Interac|1|1|1|19
   open_alex-37192 article|Fast Projective Skinning|["Martin Komaritzan", "Mario Botsch"]|2019||||1|10
--- 0.773
   dblp-26586 article|Group Decision Making Based on Power Heronian Aggregati|["Peide Liu", "Tahir Mahmood", "Qaisar Khan"]|2018|Int. J. Fuzzy Syst.|20|3||
   open_alex-34290 article|Group decision making based on power Heronian aggregati|["Пэйдэ Лю", "Qaisar Khan", "Tahir Mahmood"]|2019|Soft Computing|24|3|1971|1997
~~~~

### [call 32] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/inspect_pairs.py single 14 0.05
~~~~

#### [output of call 32]
~~~~
2269
score
(0.0, 0.01]    2041
(0.01, 0.1]     175
(0.1, 0.3]       32
(0.3, 0.5]       12
(0.5, 1.0]        0
Name: count, dtype: int64
--- 0.168
   crossref-17581 article|Latency-Aware Application Module Management for Fog Com|["Redowan Mahmud", "Kotagiri Ramamohanarao", "Rajkumar |2019|ACM Transactions on Internet Technology|19|1|1|21
   dblp-56880 article|Profit-aware application placement for integrated Fog-C|["Md. Redowan Mahmud", "Satish Narayana Srirama", "Kota|2020|J. Parallel Distributed Comput.|135|||
--- 0.087
   crossref-47028 article|Joint dimensionality reduction and metric learning for |["Wenzhu Yan", "Quansen Sun", "Huaijiang Sun", "Yanmeng|2020|Information Sciences|516||109|124
   dblp-43184 article|Multiple kernel dimensionality reduction based on linea|["Wenzhu Yan", "Quansen Sun", "Huaijiang Sun", "Yanmeng|2019|Neurocomputing|361|||
--- 0.092
   crossref-54747 article|Change Detection of Remote Sensing Images Based on Atte|["Long Chen", "Dezheng Zhang", "Peng Li", "Peng Lv"]|2020|Computational Intelligence and Neuroscience|2020||1|11
   open_alex-56693 article|SLAM: A Malware Detection Method Based on Sliding Local|["Jun Chen", "Shize Guo", "Xin Ma", "Haiying Li", "Jinh|2020|Security and Communication Networks|2020||1|11
--- 0.269
   dblp-10684 inproceedings|Utilizing BERT for Aspect-Based Sentiment Analysis via |["Chi Sun", "Luyao Huang", "Xipeng Qiu"]|2019|||||
   open_alex-41230 article||["Chi Sun", "Xipeng Qiu", "Xuanjing Huang"]|2019||||2710|2719
--- 0.144
   crossref-08861 article|Designing rule‐based expert systems with the aid of the|["Aleksandr Yurievich Yurin", "Nikita Olegovich Dorodny|2018|Expert Systems|35|5||
   open_alex-20551 article|Prototyping Rule-Based Expert Systems with the Aid of M|["Aleksandr Yu. Yurin", "Nikita O. Dorodnykh", "Olga Ni|2018|Journal of Computer Science|14|5|680|698
--- 0.352
   crossref-40714 inproceedings|Uncertainty-Aware Curriculum Learning for Neural Machin|["Yikai Zhou", "Baosong Yang", "Derek F. Wong", "Yu Wan|2020|||||
   dblp-08395 inproceedings|Norm-Based Curriculum Learning for Neural Machine Trans|["Xuebo Liu", "Houtim Lai", "Derek F. Wong", "Lidia S. |2020|||||
--- 0.378
   crossref-20107 inproceedings||["Dheeru Dua", "Yizhong Wang", "Pradeep Dasigi", "Gabri|2019|||||
   open_alex-51059 article|Benefits of Intermediate Annotations in Reading Compreh|["Dheeru Dua", "Sameer Singh", "Matt Gardner"]|2020||||5627|5634
--- 0.400
   crossref-08050 article|Adaptive robust tracking control for uncertain nonlinea|["Ping Gong", "Weiyao Lan"]|2018|Automatica|92||92|99
   dblp-55194 article|Robust adaptive fault-tolerant consensus control for un|["Ping Gong", "Weiyao Lan", "Qing-Long Han"]|2020|Autom.|117|||
--- 0.152
   crossref-55505 article|A hybrid cooperative co-evolution algorithm framework f|["Mehdi Neshat", "Bradley Alexander", "Markus Wagner"]|2020|Information Sciences|534||218|244
   open_alex-35123 article|A hybrid evolutionary algorithm framework for optimisin|["Mehdi Neshat", "Bradley Alexander", "Nataliia Y. Serg|2019|Proceedings of the Genetic and Evolutionary Computation|||1293|1301
--- 0.220
   crossref-52536 article|Iterative Learning Control for Locally Lipschitz Nonlin|["Dahui Luo", "JinRong Wang", "Dong Shen"]|2020|Journal of the Franklin Institute|357|11|6671|6693
   dblp-19840 article|Iterative learning control for fractional-order multi-a|["Dahui Luo", "JinRong Wang", "Dong Shen", "Michal Feck|2019|J. Frankl. Inst.|356|12||
--- 0.121
   dblp-01408 inproceedings|Compiling Bayesian Network Classifiers into Decision Gr|["Andy Shih", "Arthur Choi", "Adnan Darwiche"]|2019|||||
   open_alex-01141 article|A Symbolic Approach to Explaining Bayesian Network Clas|["Andy Shih", "Arthur Choi", "Adnan Darwiche"]|2018|||||
--- 0.263
   dblp-19301 article|Ranking objects from group decision making with interva|["Jie Tang", "Fanyong Meng"]|2018|Knowl. Based Syst.|162|||
   open_alex-09404 article|Decision making with interval-valued intuitionistic fuz|["Jie Tang", "Fanyong Meng", "Yongliang Zhang"]|2018|Information Sciences|467||115|134
--- 0.055
   crossref-37732 article|Decentralized optimal control of Connected Automated Ve|["Yue Zhang", "Christos G. Cassandras"]|2019|Automatica|109||108563|108563
   dblp-55121 article|A decentralized energy-optimal control framework for co|["Andreas A. Malikopoulos", "Christos G. Cassandras", "|2018|Autom.|93|||
--- 0.353
   dblp-22901 article|Some induced generalized interval-valued Pythagorean fu|["Khaista Rahman", "Saleem Abdullah"]|2019|Comput. Appl. Math.|38|3||
   open_alex-08506 article|Some Interval-Valued Pythagorean Fuzzy Einstein Weighte|["Khaista Rahman", "Saleem Abdullah", "Madad Khan"]|2018|Journal of Intelligent Systems|29|1|393|408
~~~~

### [call 33] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/inspect_pairs.py 0.5:0.8 12; $P work/src/inspect_pairs.py 0.25:0.5 12
~~~~

#### [output of call 33]
~~~~
1205
--- 0.603
   crossref-49934 article|A Systematic Literature Review on Online Medical Servic|["Nohman Khan", "Muhammad Imran Qureshi"]|2020|International Journal of Online and Biomedical Engineer|16|06|107|118
   open_alex-48040 article|A Systematic Literature Review Paper on Online Medical |["Nohman Khan", "Muhammad Imran Qureshi", "Ishamuddin M|2020|International Journal of Online and Biomedical Engineer|16|01|63|82
--- 0.772
   crossref-00389 inproceedings|Corpus Creation and Emotion Prediction for Hindi-Englis|["Deepanshu Vijay", "Aditya Bohra", "Vinay Singh", "Sye|2018|||||
   dblp-13157 inproceedings|Named Entity Recognition for Hindi-English Code-Mixed S|["Vinay Singh", "Deepanshu Vijay", "Syed Sarfaraz Akhta|2018|||||
--- 0.731
   crossref-43375 article|ν-projection twin support vector machine for pattern cl|["Wei-Jie Chen", "Yuan-Hai Shao", "Chun-Na Li", "Ming-Z|2020|Neurocomputing|376||10|24
   dblp-43223 article||["Wei-Jie Chen", "Yuan-Hai Shao", "Chun-Na Li", "Ming-Z|2020|Neurocomputing|376|||
--- 0.593
   crossref-25519 article|3D Printed Sensors for Biomedical Applications: A Revie|["Tao Han", "Sudip Kundu", "Anindya Nag", "Yongzhao Xu"|2019|Sensors|19|7|1706|1706
   open_alex-22866 review|Silicon-Based Sensors for Biomedical Applications: A Re|["Yongzhao Xu", "Xiduo Hu", "Sudip Kundu", "Anindya Nag|2019|Sensors|19|13|2908|2908
--- 0.731
   dblp-42277 article||["Jacques-Donald Tournier", "Robert E. Smith", "David R|2019|NeuroImage|202|||
   open_alex-21322 review|MRtrix3: A fast, flexible and open software framework f|["Jacques‐Donald Tournier", "Robert E. Smith", "David R|2019|NeuroImage|202||116137|116137
--- 0.535
   dblp-20834 article|Research on the information security of sharing economy||2020|Inf. Syst. E Bus. Manag.|18|4||
   open_alex-18490 article|RETRACTED ARTICLE: Research on the information security|["Shuyang Xiao"]|2018|Information Systems and e-Business Management|18|4|487|496
--- 0.731
   crossref-25198 article|VATE: A trade-off between memory and preserving time fo|["Jie Xu", "Wei Ding", "Xiaoyan Hu", "Qiushi Gong"]|2019|Computer Communications|138||20|31
   dblp-46626 article||["Jie Xu", "Wei Ding", "Xiaoyan Hu", "Qiushi Gong"]|2019|Comput. Commun.|138|||
--- 0.529
   crossref-37615 article|Adaptive finite-time control of stochastic nonlinear sy|["Fang Wang", "Zhi Liu", "Yun Zhang", "C.L. Philip Chen|2019|Fuzzy Sets and Systems|374||170|183
   dblp-57279 article|Observer-based finite time control of nonlinear systems|["Fang Wang", "Zhi Liu", "Xuehua Li", "Yun Zhang", "C. |2019|Inf. Sci.|500|||
--- 0.731
   crossref-48912 article|A priori analysis of reduced description of dynamical s|["Maryam Akram", "Malik Hassanaly", "Venkat Raman"]|2020|Journal of Computational Physics|409||109344|109344
   dblp-41409 article||["Maryam Akram", "Malik Hassanaly", "Venkat Raman"]|2020|J. Comput. Phys.|409|||
--- 0.550
   dblp-46225 article|Network security situation analysis based on a dynamic ||2020|J. Supercomput.|76|2||
   open_alex-16799 article|RETRACTED ARTICLE: Network security situation analysis |["Zaiyi Pu"]|2018|The Journal of Supercomputing|76|2|1342|1357
--- 0.731
   dblp-25263 article||["Chen Avin", "Alexandr Hercules", "Andreas Loukas", "S|2018|Inf. Process. Lett.|133|||
   open_alex-11082 article|rDAN : Toward robust demand-aware network designs|["Chen Avin", "Alexandr Hercules", "Andreas Loukas", "S|2018|Information Processing Letters|133||5|9
--- 0.766
   dblp-57083 article|Group decision making based on acceptable multiplicativ|["Zhiming Zhang", "Shyi-Ming Chen"]|2020|Inf. Sci.|541|||
   open_alex-27864 article|Group decision making based on multiplicative consisten|["Zhiming Zhang", "Shyi‐Ming Chen", "Chao Wang"]|2019|Information Sciences|509||71|86
909
--- 0.375
   crossref-31242 inproceedings|Novel ensemble genetic programming hyper-heuristics for|["Shaolin Wang", "Yi Mei", "Mengjie Zhang"]|2019||||1093|1101
   open_alex-31011 article|Genetic programming hyper-heuristic with knowledge tran|["Mazhar Ansari Ardeh", "Yi Mei", "Mengjie Zhang"]|2019|Proceedings of the Genetic and Evolutionary Computation||||
--- 0.269
   dblp-14151 inproceedings||["Zhengxiong Li", "Baicheng Chen", "Zhuolin Yang", "Hui|2019|||||
   open_alex-54025 article|ThermoWave|["Baicheng Chen", "Huining Li", "Zhengxiong Li", "Xingy|2020|Proceedings of the 28th Annual International Conference|||1|14
--- 0.473
   dblp-04208 inproceedings|Automatic Persona Generation (APG): A Rationale and Dem|["Soon-Gyo Jung", "Joni Salminen", "Haewoon Kwak", "Jis|2018|||||
   open_alex-08982 article|Automatic Persona Generation (APG)|["Soon‐gyo Jung", "Joni Salminen", "Haewoon Kwak", "Jis|2018||||321|324
--- 0.420
   dblp-30200 article|Correlation and correlation coefficient of generalized |["Wen Sheng Du"]|2019|Int. J. Intell. Syst.|34|4||
   open_alex-11434 article|Research on arithmetic operations over generalized orth|["Wen Sheng Du"]|2018|International Journal of Intelligent Systems||||
--- 0.382
   crossref-18241 article|IoT‐based wireless body area networks for disaster case|["Murtaza Cicioğlu", "Ali Çalhan"]|2020|International Journal of Communication Systems|33|13||
   open_alex-59445 article|Channel aware wireless body area network with cognitive|["Murtaza Ci̇ci̇oğlu", "Ali Çalhan"]|2020|International Journal of Communication Systems|33|16||
--- 0.378
   crossref-32200 inproceedings|From Theory Bias to Theory Dialogue|["Yasmin Kafai", "Chris Proctor", "Debora Lui"]|2019||||101|109
   dblp-46575 article|From theory bias to theory dialogue: embracing cognitiv|["Yasmin B. Kafai", "Chris Proctor", "Debora Lui"]|2020|Inroads|11|1||
--- 0.298
   crossref-06129 article|Interactive search algorithm: A new hybrid metaheuristi|["Ali Mortazavi", "Vedat Toğan", "Ayhan Nuhoğlu"]|2018|Engineering Applications of Artificial Intelligence|71||275|292
   dblp-38331 article|Interactive fuzzy search algorithm: A new self-adaptive|["Ali Mortazavi"]|2019|Eng. Appl. Artif. Intell.|81|||
--- 0.417
   dblp-16328 article|A Non-Local Low-Rank Algorithm for Sub-Bottom Profile S|["Shaobo Li", "Jianhu Zhao", "Hongmei Zhang", "Zijun Bi|2020|Remote. Sens.|12|14||
   open_alex-57438 article|A Novel Horizon Picking Method on Sub-Bottom Profiler S|["Shaobo Li", "Jianhu Zhao", "Hongmei Zhang", "Zijun Bi|2020|Remote Sensing|12|20|3322|3322
--- 0.398
   crossref-12212 inproceedings|Exploring user gains in participatory design processes |["Selina Schepers", "Katrien Dreessen", "Bieke Zaman"]|2018||||1|5
   open_alex-14219 article|Fun as a user gain in participatory design processes in|["Selina Schepers", "Katrien Dreessen", "Bieke Zaman"]|2018||||396|404
--- 0.277
   crossref-01167 inproceedings|Are All Languages Equally Hard to Language-Model?|["Ryan Cotterell", "Sebastian J. Mielke", "Jason Eisner|2018||||536|541
   dblp-08400 inproceedings|What Kind of Language Is Hard to Language-Model?|["S. J. Mielke", "Ryan Cotterell", "Kyle Gorman", "Bria|2019|||||
--- 0.298
   crossref-46006 inproceedings|VersaTouch|["Yilei Shi", "Haimo Zhang", "Jiashuo Cao", "Suranga Na|2020||||1|12
   open_alex-50075 article|Ready, Steady, Touch!|["Yilei Shi", "Haimo Zhang", "Kaixing Zhao", "Jiashuo C|2020|Proceedings of the ACM on Interactive Mobile Wearable a|4|2|1|25
--- 0.266
   crossref-43764 article|Design of approximate adders and multipliers for error |["G. Anusha", "P. Deepa"]|2020|Microprocessors and Microsystems|72||102940|102940
   dblp-28435 article|Design of Approximate Subtractors and Dividers for Erro|["Anusha Gorantla", "Deepa P"]|2019|J. Electron. Test.|35|6||
~~~~

### [call 34] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/features.py'
s=open(p).read()
s=s.replace("""    R['tk'] = R.title.map(title_key)""","""    R['title'] = R.title.str.replace(RETR, '', regex=True)
    R['tk'] = R.title.map(title_key)""")
s=s.replace("""def venue_kind(r):""","""RETR = re.compile(r'^\\s*(\\[retracted\\]|retracted article:|retracted:|retraction:|withdrawn:)\\s*', re.I)

def venue_kind(r):""")
open(p,'w').write(s)
p='work/src/matching.py'
s=open(p).read()
s=s.replace("T = np.clip((tr - 0.75) * 16, -5, 3.5)","T = np.clip((tr - 0.8) * 20, -8, 3.5)")
open(p,'w').write(s)
EOF
grep -n "RETR\|clip" work/src/*.py; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/featurize.py && $P work/src/matching.py && $P work/src/cluster.py && $P work/src/inspect_pairs.py 0.5:0.8 12
~~~~

#### [output of call 34]
~~~~
work/src/matching.py:11:    T = np.clip((tr - 0.8) * 20, -8, 3.5)
work/src/features.py:36:RETR = re.compile(r'^\s*(\[retracted\]|retracted article:|retracted:|retraction:|withdrawn:)\s*', re.I)
work/src/features.py:75:    R['title'] = R.title.str.replace(RETR, '', regex=True)
(2651396, 40) 178.78803944587708
decisions 157177
accepted edges 156050 clusters 76224 {1: 20631, 2: 5351, 3: 50242}
842
--- 0.758
   dblp-01386 inproceedings|Fair Updates in Two-Sided Market Platforms: On Incremen|["Gourab K. Patro", "Abhijnan Chakraborty", "Niloy Gang|2020|||||
   open_alex-48165 article|Incremental Fairness in Two-Sided Market Platforms: On |["Gourab K Patro", "Abhijnan Chakraborty", "Niloy Gangu|2020|Proceedings of the AAAI Conference on Artificial Intell|34|01|181|188
--- 0.731
   dblp-38059 article|Game Input with Delay - Moving Target Selection with a |["Mark Claypool"]|2018|ACM Trans. Multim. Comput. Commun. Appl.|14|3s|1|22
   open_alex-41544 article|Game input with delay|["Mark Claypool", "Andy Cockburn", "Carl Gutwin"]|2019||||25|35
--- 0.500
   dblp-30080 article|DeepXplore: Automated Whitebox Testing of Deep Learning|["Kexin Pei", "Yinzhi Cao", "Junfeng Yang", "Suman Jana|2018|GetMobile Mob. Comput. Commun.|22|3||
   open_alex-23058 article|DeepXplore|["Kexin Pei", "Yinzhi Cao", "Junfeng Yang", "Suman Jana|2019|Communications of the ACM|62|11|137|145
--- 0.731
   dblp-49832 article|A Special Section on Approaches and Techniques for Biom|["Luís Gómez Déniz", "Eddie Y. K. Ng"]|2019|J. Medical Imaging Health Informatics|9|7||
   open_alex-41079 article|A Special Section on Approaches and Techniques for Biom|["Luis Gómez", "E. Y. K. Ng"]|2019|Journal of Medical Imaging and Health Informatics|9|1|43|46
--- 0.788
   dblp-38659 article|Correction to: Editorial for EAIT issue 2, 2020|["Arthur Tatnall"]|2020|Educ. Inf. Technol.|25|6||
   open_alex-52520 article|Editorial for EAIT issue 2, 2020|["Arthur Tatnall"]|2020|Education and Information Technologies|25|2|647|657
--- 0.731
   dblp-01960 inproceedings|WiTAG: Seamless WiFi Backscatter Communication|["Ali Abedi", "Farzan Dehbashi", "Mohammad Hossein Maza|2020|||||
   open_alex-13444 article|WiTAG|["Ali Abedi", "Mohammad Hossein Mazaheri", "Omid Abari"|2018||||148|154
--- 0.731
   dblp-23832 article||["Mingsong Li", "Linda Hinnov", "Lee Kump"]|2019|Comput. Geosci.|127|||
   open_alex-21413 article|Acycle: Time-series analysis software for paleoclimate |["Mingsong Li", "Linda A. Hinnov", "Lee R. Kump"]|2019|Computers & Geosciences|127||12|22
--- 0.731
   crossref-43542 article|H∞ bumpless transfer reliable control of Markovian swit|["Dong Yang", "Guangdeng Zong", "Sing Kiong Nguang"]|2020|Information Sciences|512||431|445
   dblp-57185 article||["Dong Yang", "Guangdeng Zong", "Sing Kiong Nguang"]|2020|Inf. Sci.|512|||
--- 0.598
   dblp-10626 inproceedings|Corpus Creation and Emotion Prediction for Hindi-Englis|["Deepanshu Vijay", "Aditya Bohra", "Vinay Singh", "Sye|2018|||||
   open_alex-04252 article|Named Entity Recognition for Hindi-English Code-Mixed S|["Vinay Singh", "Deepanshu Vijay", "Syed Sarfaraz Akhta|2018||||27|35
--- 0.599
   dblp-36825 article|Finite Time Anti-synchronization of Quaternion-Valued N|["Zihan Li", "Xiwei Liu"]|2020|Neural Process. Lett.|52|3||
   open_alex-48317 article|Finite time anti-synchronization of complex-valued neur|["Xiwei Liu", "Zihan Li"]|2020|Neurocomputing|387||129|138
--- 0.562
   dblp-22192 article||["Sergio Gastón Burdisso", "Marcelo Errecalde", "Manuel|2020|Pattern Recognit. Lett.|138|||
   open_alex-58215 article|τ-SS3: A text classifier with dynamic n-grams for early|["Sergio Burdisso", "Marcelo Luis Errecalde", "Manuel M|2020|Pattern Recognition Letters|138||130|137
--- 0.567
   dblp-09571 inproceedings|Weakly Supervised Multi-Label Learning via Label Enhanc|["Jiaqi Lv", "Ning Xu", "RenYi Zheng", "Xin Geng"]|2019|||||
   open_alex-24002 article|Partial Label Learning via Label Enhancement|["Ning Xu", "Jiaqi Lv", "Xin Geng"]|2019|Proceedings of the AAAI Conference on Artificial Intell|33|01|5557|5564
~~~~

### [call 35] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import pandas as pd
F=pd.read_parquet('work/cache/features.parquet')
x=F[((F.id1=='dblp-10626')&(F.id2=='open_alex-04252'))|((F.id1=='dblp-09571')&(F.id2=='open_alex-24002'))|((F.id1=='dblp-36825')&(F.id2=='open_alex-48317'))]
pd.set_option('display.width',250)
print(x.T)
EOF
~~~~

#### [output of call 35]
~~~~
                         1925465          1941058          2311133
id1                   dblp-09571       dblp-10626       dblp-36825
id2              open_alex-24002  open_alex-04252  open_alex-48317
sp                           2.0              2.0              2.0
t_ratio                 0.788462         0.794872         0.894977
t_tsr                   0.882353         0.786325         0.943005
t_partial               0.939759         0.877698         0.869159
t_exact                      0.0              0.0              0.0
t_prefix                     0.0              0.0              0.0
t_prefix2                    0.0              0.0              0.0
kind_conflict                0.0              0.0              0.0
t_jac                        0.5              0.5              0.8
t_minlen                    39.0             61.0             94.0
t_lenratio              0.735849         0.835616         0.959184
a_jac                       0.75              0.8              1.0
a_fjac                      0.75              0.8              1.0
a_tokjac                    0.75         0.818182              1.0
a_tokcont                    1.0              1.0              1.0
vnum_eq                      NaN              NaN              0.0
inum_eq                      NaN              NaN              NaN
a_first                      0.0              0.0              0.0
a_ndiff                      1.0              1.0              0.0
a_nmin                       3.0              4.0              2.0
yr_diff                      0.0              0.0              0.0
yr_absdiff                   0.0              0.0              0.0
volume_eq                    NaN              NaN              0.0
volume_pres                  1.0              0.0              3.0
issue_eq                     NaN              NaN              NaN
issue_pres                   1.0              0.0              2.0
first_page_eq                NaN              NaN              NaN
first_page_pres              1.0              1.0              1.0
last_page_eq                 NaN              NaN              NaN
last_page_pres               1.0              1.0              1.0
type_eq                      0.0              0.0              1.0
type_pres                    3.0              3.0              3.0
type_a                       1.0              1.0              0.0
type_b                       0.0              0.0              0.0
j_jac                        NaN              NaN              0.0
j_pres                       1.0              0.0              3.0
cite_rel                     NaN              NaN              NaN
ref_diff                     NaN              NaN              NaN
~~~~

### [call 36] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; sed -i "s/tr = np.maximum(g('t_ratio'), np.nan_to_num(g('t_jac')))/tr = 0.5 * (g('t_ratio') + np.nan_to_num(g('t_jac')))/" work/src/matching.py; grep -n "tr = " work/src/matching.py; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/matching.py && $P work/src/cluster.py && $P work/src/inspect_pairs.py 0.5:0.9 10 5; $P work/src/inspect_pairs.py 0.2:0.5 10 5
~~~~

#### [output of call 36]
~~~~
sed: preserving permissions for ‘work/src/sedOIY2GI’: Invalid argument
10:    tr = 0.5 * (g('t_ratio') + np.nan_to_num(g('t_jac')))
decisions 156832
accepted edges 155988 clusters 76257 {1: 20670, 2: 5372, 3: 50215}
1284
--- 0.500
   dblp-10803 inproceedings|Riemannian Normalizing Flow on Variational Wasserstein |["Prince Zizhuang Wang", "William Yang Wang"]|2019|||||
   open_alex-38448 article||["Prince Zizhuang Wang", "William Yang Wang"]|2019||||284|294
--- 0.838
   dblp-03674 inproceedings|HapCube: A Wearable Tactile Device to Provide Tangentia|["Hwan Kim", "Hyeon-Beom Yi", "Hyein Lee", "Woohun Lee"|2018|||||
   open_alex-05710 article|HapCube|["Hwan Kim", "HyeonBeom Yi", "Hyein Lee", "Woohun Lee"]|2018|||||
--- 0.622
   crossref-48880 article|The Alon–Tarsi number of planar graphs without cycles o|["Huajing Lu", "Xuding Zhu"]|2020|Discrete Mathematics|343|5|111797|111797
   dblp-27488 article|The Alon-Tarsi number of planar graphs|["Xuding Zhu"]|2019|J. Comb. Theory B|134|||
--- 0.881
   crossref-19518 inproceedings||["Jun Seok Kang", "Robert Logan", "Zewei Chu", "Yang Ch|2019||||826|838
   open_alex-41313 article||["J. KANG", "Robert Logan", "Zewei Chu", "Yang Chen", "|2019||||826|838
--- 0.712
   dblp-57418 article|Semi-Supervised Multi-view clustering based on orthonor|["Hao Cai", "Bo Liu", "Yanshan Xiao", "Luyue Lin"]|2020|Inf. Sci.|536|||
   open_alex-29909 article|Semi-supervised multi-view clustering based on constrai|["Hao Cai", "Bo Liu", "Yanshan Xiao", "Luyue Lin"]|2019|Knowledge-Based Systems|182||104798|104798
--- 0.818
   dblp-11717 inproceedings|CrowdQuake: A Networked System of Low-Cost Sensors for |["Xin Huang", "Jangsoo Lee", "Young-Woo Kwon", "Chul-Ho|2020|||||
   open_alex-53998 article|CrowdQuake|["Xin Huang", "Jang‐Soo Lee", "Youngwoo Kwon", "Chul‐Ho|2020||||3261|3271
--- 0.864
   dblp-37351 article|Reconsidering the Voice Prinicple with Non-native Langu|["Robert Otto Davis", "Joseph Vincent", "Taejung Park"]|2019|Comput. Educ.|140|||
   open_alex-26944 article|Reconsidering the Voice Principle with Non-native Langu|["R. O. Davis", "Joseph Vincent", "Tae Jung Park"]|2019|Computers & Education|140||103605|103605
--- 0.731
   crossref-58438 article|Minisurf – A minimal surface generator for finite eleme|["Meng-Ting Hsieh", "Lorenzo Valdevit"]|2020|Software Impacts|6||100026|100026
   dblp-29004 article||["Meng-Ting Hsieh", "Lorenzo Valdevit"]|2020|Softw. Impacts|6|||
--- 0.786
   dblp-06953 inproceedings|ALICE: autonomous link-based cell scheduling for TSCH|["Seohyang Kim", "Hyung-Sin Kim", "Chongkwon Kim"]|2019|||||
   open_alex-23938 article|ALICE|["Seohyang Kim", "Hyung‐Sin Kim", "Chong-kwon Kim"]|2019||||121|132
--- 0.622
   dblp-45218 article||["Xuan Zhao", "Md. Zakirul Alam Bhuiyan", "Lianyong Qi"|2020|J. Syst. Archit.|102|||
   open_alex-42888 article|TrCMP: A dependable app usage inference design for user|["Xuan Zhao", "Md Zakirul Alam Bhuiyan", "Lianyong Qi",|2019|Journal of Systems Architecture|102||101665|101665
372
--- 0.269
   crossref-40244 article|I Know What You Did Last Summer|["Nikita Ivkin", "Ran Ben Basat", "Zaoxing Liu", "Gil E|2019|Proceedings of the ACM on Measurement and Analysis of C|3|3|1|28
   open_alex-09977 article|I Know What You Did Last Summer|["Gokila Dorai", "Shiva Houshmand", "Ibrahim Baggili"]|2018|Proceedings of the 17th International Conference on Ava|||1|10
--- 0.333
   crossref-41113 inproceedings|Modelling Suspense in Short Stories as Uncertainty Redu|["David Wilmot", "Frank Keller"]|2020||||1763|1788
   dblp-08616 inproceedings|Suspense in Short Stories is Predicted By Uncertainty R|["David Wilmot", "Frank Keller"]|2020|||||
--- 0.274
   dblp-27268 article|Introduction paper special issue computers in human beh|["Omid Noroozi", "Sanna Järvelä", "Paul A. Kirschner"]|2019|Comput. Hum. Behav.|100|||
   open_alex-34876 article|Multidisciplinary innovations and technologies for faci|["Omid Noroozi", "Sanna Järvelä", "Paul A. Kirschner"]|2019|Computers in Human Behavior|100||295|297
--- 0.261
   crossref-19483 inproceedings|An Encoding Strategy Based Word-Character|["Wei Liu", "Tongge Xu", "Qinghua Xu", "Jiayu Song", "Y|2019|||||
   dblp-10833 inproceedings|An Encoding Strategy Based Word-Character LSTM for Chin|["Wei Liu", "Tongge Xu", "QingHua Xu", "Jiayu Song", "Y|2019|||||
--- 0.269
   dblp-39148 article|Mortar: An Open Testbed for Portable Building Analytics|["Gabe Fierro", "Marco Pritoni", "Moustafa AbdelBaky", |2020|ACM Trans. Sens. Networks|16|1|1|31
   open_alex-15718 article|Mortar|["Gabe Fierro", "Marco Pritoni", "Moustafa AbdelBaky", |2018||||172|181
--- 0.454
   crossref-43504 article|Variable-domain fuzzy sets—Part I: Representation|["Libor Běhounek", "Martina Daňková"]|2020|Fuzzy Sets and Systems|380||1|18
   dblp-48050 article|Variable-domain fuzzy sets - Part II: Apparatus|["Libor Behounek", "Martina Danková"]|2020|Fuzzy Sets Syst.|380|||
--- 0.285
   crossref-13178 inproceedings|On sociocultural-centered graphical passwords|["Argyris Constantinides", "Christos Fidas", "Marios Be|2018||||277|284
   open_alex-13292 article|On Cultural-centered Graphical Passwords|["Argyris Constantinides", "Marios Belk", "Christos Fid|2018||||245|249
--- 0.450
   crossref-47778 article|Native Language Identification of Fluent and Advanced N|["Raheem Sarwar", "Attapol T. Rutherford", "Saeed-Ul Ha|2020|ACM Transactions on Asian and Low-Resource Language Inf|19|4|1|19
   dblp-54676 article||["Raheem Sarwar", "Thanasarn Porthaveepong", "Attapol R|2020|ACM Trans. Asian Low Resour. Lang. Inf. Process.|19|3|1|15
--- 0.294
   crossref-20943 article|Joint embeddings with multimodal cues for video-text re|["Niluthpol C. Mithun", "Juncheng Li", "Florian Metze",|2019|International Journal of Multimedia Information Retriev|8|1|3|18
   open_alex-00594 article|Learning Joint Embedding with Multimodal Cues for Cross|["Niluthpol Chowdhury Mithun", "Juncheng Li", "Florian |2018|||||
--- 0.284
   dblp-10311 inproceedings|Risk Effects of Surrounding Distractors Imposing Time P|["Shota Yamanaka"]|2018|||||
   open_alex-19093 article|Effect of gaps with penal distractors imposing time pen|["Shota Yamanaka"]|2018||||1|11
~~~~

### [call 37] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/features.py'
s=open(p).read()
old="""    if sa == 'dblp':
        return 2
    # find"""
new="""    # find"""
assert old in s; s=s.replace(old,new)
old="""    if not rest or rest[0] in ':.?!-–—(,;[':
        return 2
    return 1"""
new="""    if not rest or rest[0] in ':.?!-–—(,;[':
        return 2
    return 3 if sa == 'dblp' else 1"""
assert old in s; s=s.replace(old,new)
s=s.replace("""    # 2: shorter title is a prefix of the longer one ending at a separator (main title vs title+subtitle),
    # or the shorter one is a dblp title (dblp drops text after inline markup); 0 otherwise""","""    # 2: shorter title is a prefix of the longer one ending at a separator (main title vs title+subtitle);
    # 3: shorter one is a dblp title cut elsewhere (dblp drops text after inline markup); 1: other prefix; 0: none""")
open(p,'w').write(s)
p='work/src/matching.py'
s=open(p).read()
old="""    T = np.where(g('t_prefix2') == 2, np.where(g('t_minlen') >= 8, 2.5, 1.5), T)"""
new="""    pk = g('t_prefix2')
    T = np.where((pk == 1) & (g('t_minlen') >= 20), np.maximum(T, 1.0), T)
    T = np.where(pk == 3, 1.0, T)
    T = np.where(pk == 2, np.where(g('t_minlen') >= 8, 2.5, 1.5), T)"""
assert old in s; s=s.replace(old,new)
open(p,'w').write(s)
EOF
P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/featurize.py && $P work/src/matching.py && $P work/src/cluster.py && $P work/src/inspect_pairs.py 0.4:0.75 14 7
~~~~

#### [output of call 37]
~~~~
(2651396, 40) 176.38333082199097
decisions 157066
accepted edges 156237 clusters 76132 {1: 20545, 2: 5247, 3: 50340}
706
--- 0.731
   crossref-49200 article|Co-occurrence of deep convolutional features for image |["J.I. Forcen", "Miguel Pagola", "Edurne Barrenechea", |2020|Image and Vision Computing|97||103909|103909
   dblp-49498 article||["Juan I. Forcen", "Miguel Pagola", "Edurne Barrenechea|2020|Image Vis. Comput.|97|||
--- 0.731
   dblp-59161 article||["Pierre-Alain Fayolle", "Alexander G. Belyaev"]|2018|Comput. Aided Geom. Des.|67|||
   open_alex-17528 article|p-Laplace diffusion for distance function estimation, o|["Pierre‐Alain Fayolle", "Alexander Belyaev"]|2018|Computer Aided Geometric Design|67||1|20
--- 0.622
   crossref-27392 article|Strategyproof linear regression in high dimensions|["Yiling Chen", "Chara Podimata", "Ariel D. Procaccia",|2019|ACM SIGecom Exchanges|17|1|54|60
   open_alex-04596 article|Strategyproof Linear Regression in High Dimensions|["Yiling Chen", "Chara Podimata", "Ariel D. Procaccia",|2018||4||9|26
--- 0.731
   crossref-59811 article|EMUCF: Enhanced multistage user-based collaborative fil|["Ankush Jain", "Surendra Nagar", "Pramod Kumar Singh",|2020|Expert Systems with Applications|161||113724|113724
   dblp-50496 article||["Ankush Jain", "Surendra Nagar", "Pramod Kumar Singh",|2020|Expert Syst. Appl.|161|||
--- 0.731
   crossref-53883 article|Complexity of abstract argumentation under a claim-cent|["Wolfgang Dvořák", "Stefan Woltran"]|2020|Artificial Intelligence|285||103290|103290
   dblp-00870 inproceedings|Complexity of Abstract Argumentation under a Claim-Cent|["Wolfgang Dvorák", "Stefan Woltran"]|2019|||||
--- 0.696
   crossref-19477 article|A Special Section on Approaches and Techniques for Biom|["Luis Gomez Deniz", "Eddie Y. K. Ng"]|2019|Journal of Medical Imaging and Health Informatics|9|1|43|46
   open_alex-39852 article|A Special Section on Approaches and Techniques for Biom|["Luis Gómez", "E. Y. K. Ng"]|2019|Journal of Medical Imaging and Health Informatics|9|7|1415|1417
--- 0.500
   dblp-19924 article||["Yanmei Hu", "Guangren Duan"]|2019|J. Frankl. Inst.|356|12||
   open_alex-39846 article|H∞ finite-time control for LPV systems with parameter-v|["Yanmei Hu", "Guang‐Ren Duan"]|2019|Journal of the Franklin Institute|356|12|6303|6327
--- 0.731
   crossref-58446 article|Real-World Textured Things: A repository of textured mo|["Andrea Maggiordomo", "Federico Ponchio", "Paolo Cigno|2020|Computer Aided Geometric Design|83||101943|101943
   dblp-59162 article||["Andrea Maggiordomo", "Federico Ponchio", "Paolo Cigno|2020|Comput. Aided Geom. Des.|83|||
--- 0.731
   crossref-06177 article|KaraKter: An autonomously interacting Karate Kumite cha|["Liang Zhang", "Guido Brunnett", "Katharina Petri", "M|2018|Computers & Graphics|72||59|69
   dblp-26451 article||["Liang Zhang", "Guido Brunnett", "Katharina Petri", "M|2018|Comput. Graph.|72|||
--- 0.500
   dblp-05245 inproceedings|Progressive disclosure: empirically motivated approache|["Aaron Springer", "Steve Whittaker"]|2019|||||
   open_alex-47615 article|Progressive Disclosure|["Aaron Springer", "Steve Whittaker"]|2020|ACM Transactions on Interactive Intelligent Systems|10|4|1|32
--- 0.500
   dblp-15421 inproceedings|An automated new approach in fast text classification (|["Birol Kuyumcu", "Cüneyt Aksakalli", "Selman Delil"]|2019|||||
   open_alex-31661 article|An automated new approach in fast text classification (|["Birol Kuyumcu", "Cüneyt Aksakallı", "Selman Delıl"]|2019||||1|4
--- 0.424
   crossref-28269 article|DARPA's Explainable Artificial Intelligence Program|["David Gunning", "David W. Aha"]|2019|AI Magazine|40|2|44|58
   dblp-05254 inproceedings|DARPA's explainable artificial intelligence (XAI) progr|["David Gunning"]|2019|||||
--- 0.500
   dblp-05062 inproceedings||["Pedro Martins Pontes", "Bruno Lima", "João Pascoal Fa|2018|||||
   open_alex-18521 article|Izinto|["Pedro Martins Pontes", "Bruno Lima", "João Pascoal Fa|2018||||125|131
--- 0.500
   dblp-38058 article|Requet: Real-Time QoE Metric Detection for Encrypted Yo|["Craig Gutterman", "Katherine Guo", "Sarthak Arora", "|2020|ACM Trans. Multim. Comput. Commun. Appl.|16|2s|1|28
   open_alex-25207 article|Requet|["Craig Gutterman", "Katherine Guo", "Sarthak Arora", "|2019||||48|59
~~~~

### [call 38] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
e=F[(F.t_exact==1)&(F.a_tokjac>0.5)&(F.kind_conflict==1)]
print(e.groupby('sp').size())
cols=['type','title','publication_year','journal','volume','issue','first_page','last_page']
for _,r in e.sample(14,random_state=4).iterrows():
    print('---')
    for i in (r.id1,r.id2): print('  ',i, '|'.join(str(R.loc[i][c])[:50] for c in cols))
EOF
~~~~

#### [output of call 38]
~~~~
sp
0.0    365
1.0     31
2.0    396
dtype: int64
---
   dblp-50195 article|Autonomics: In search of a foundation for next-gen|2020|Proc. Natl. Acad. Sci. USA|117|30||
   open_alex-47619 article|Autonomics: In search of a foundation for next-gen|2020|Proceedings of the National Academy of Sciences|117|30|17491|17498
---
   dblp-41637 article|Combined radiogrammetry and texture analysis for e|2018|Comput. Medical Imaging Graph.|68|||
   open_alex-17297 article|Combined radiogrammetry and texture analysis for e|2018|Computerized Medical Imaging and Graphics|68||25|39
---
   crossref-55692 article|Battery-Free Game Boy|2020|Proceedings of the ACM on Interactive, Mobile, Wea|4|3|1|34
   dblp-39495 article|Battery-Free Game Boy|2020|Proc. ACM Interact. Mob. Wearable Ubiquitous Techn|4|3|1|34
---
   dblp-50196 article|The science of deep learning|2020|Proc. Natl. Acad. Sci. USA|117|48||
   open_alex-47894 article|The science of deep learning|2020|Proceedings of the National Academy of Sciences|117|48|30029|30032
---
   dblp-29181 article|ApproxHPVM: a portable compiler IR for accuracy-aw|2019|Proc. ACM Program. Lang.|3|OOPSLA|1|30
   open_alex-38551 article|ApproxHPVM: a portable compiler IR for accuracy-aw|2019|Proceedings of the ACM on Programming Languages|3|OOPSLA|1|30
---
   crossref-25597 article|Machine learning-assisted directed protein evoluti|2019|Proceedings of the National Academy of Sciences|116|18|8852|8858
   dblp-50203 article|Machine learning-assisted directed protein evoluti|2019|Proc. Natl. Acad. Sci. USA|116|18||
---
   dblp-40904 article|PD-DM: An efficient locality-preserving block devi|2019|Proc. Priv. Enhancing Technol.|2019|1||
   open_alex-20243 article|PD-DM: An efficient locality-preserving block devi|2018|Proceedings on Privacy Enhancing Technologies|2019|1|153|171
---
   crossref-22439 article|CoreSlicer: a web toolkit for analytic morphomics|2019|BMC Medical Imaging|19|1||
   dblp-35622 article|CoreSlicer: a web toolkit for analytic morphomics|2019|BMC Medical Imaging|19|1|1|14
---
   crossref-18932 article|Modeling stochastic processes in disease spread ac|2019|Proceedings of the National Academy of Sciences|116|2|401|406
   dblp-50216 article|Modeling stochastic processes in disease spread ac|2019|Proc. Natl. Acad. Sci. USA|116|2||
---
   crossref-15655 article|Sound deadlock prediction|2018|Proceedings of the ACM on Programming Languages|2|OOPSLA|1|29
   dblp-29149 article|Sound deadlock prediction|2018|Proc. ACM Program. Lang.|2|OOPSLA|1|29
---
   crossref-20618 article|Efficient parameterized algorithms for data packin|2019|Proceedings of the ACM on Programming Languages|3|POPL|1|28
   dblp-29215 article|Efficient parameterized algorithms for data packin|2019|Proc. ACM Program. Lang.|3|POPL|1|28
---
   dblp-35617 article|Structured reporting of x-rays for atraumatic shou|2018|BMC Medical Imaging|18|1|1|8
   open_alex-17379 article|Structured reporting of x-rays for atraumatic shou|2018|BMC Medical Imaging|18|1||
---
   dblp-39508 article|Enabling Public Cameras to Talk to the Public|2018|Proc. ACM Interact. Mob. Wearable Ubiquitous Techn|2|2|1|20
   open_alex-16102 article|Enabling Public Cameras to Talk to the Public|2018|Proceedings of the ACM on Interactive Mobile Weara|2|2|1|20
---
   dblp-39676 article|Soil-Monitoring Sensor Powered by Temperature Diff|2020|Proc. ACM Interact. Mob. Wearable Ubiquitous Techn|4|1|1|22
   open_alex-50267 article|Soil-Monitoring Sensor Powered by Temperature Diff|2020|Proceedings of the ACM on Interactive Mobile Weara|4|1|1|22
~~~~

### [call 39] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
p='work/src/features.py'
s=open(p).read()
i=s.index("PROC = re.compile"); j=s.index("RETR = ")
s=s[:i]+"""PROC = re.compile(r'proceed|procedia|conference|symposium|workshop|papersonline|lecture notes|congress|meeting|'
                  r'companion|studies in health|multiconference|colloquium|summit|convention|medical imaging 20|'
                  r'notes in theoretical|eptcs|lipics|ceur', re.I)
# journals whose names look like proceedings
JOUR = re.compile(r'proceedings of the (acm on|national academy|ieee|royal society|vldb|institution|romanian)|'
                  r'proceedings on privacy|proc\\. (acm|natl|vldb|ieee|r\\. soc)', re.I)

"""+s[j:]
s=s.replace("""        return 'C' if PROC.search(j) else 'J'""","""        return 'C' if PROC.search(j) and not JOUR.search(j) else 'J'""")
open(p,'w').write(s)
s=open('work/src/matching.py').read()
s=s.replace("Ty = Ty - 3.0 * g('kind_conflict')","Ty = Ty - 4.5 * g('kind_conflict')")
open('work/src/matching.py','w').write(s)
EOF
grep -n "kind_conflict\|JOUR" work/src/*.py; P=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python; $P work/src/featurize.py && $P work/src/matching.py && $P work/src/cluster.py && $P - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
F=pd.read_parquet('work/cache/features.parquet')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
e=F[(F.t_exact==1)&(F.a_tokjac>0.5)&(F.kind_conflict==1)]
print(e.groupby('sp').size())
cols=['type','title','publication_year','journal','volume','issue','first_page','last_page']
for _,r in e.sample(16,random_state=5).iterrows():
    print('---')
    for i in (r.id1,r.id2): print('  ',i, '|'.join(str(R.loc[i][c])[:50] for c in cols))
EOF
~~~~

#### [output of call 39]
~~~~
work/src/matching.py:29:    Ty = Ty - 4.5 * g('kind_conflict')
work/src/features.py:36:JOUR = re.compile(r'proceedings of the (acm on|national academy|ieee|royal society|vldb|institution|romanian)|'
work/src/features.py:48:        return 'C' if PROC.search(j) and not JOUR.search(j) else 'J'
work/src/features.py:112:    F['kind_conflict'] = ((va == 'C') & (vb == 'J')) | ((va == 'J') & (vb == 'C'))
(2651396, 40) 183.58655333518982
decisions 156983
accepted edges 156240 clusters 76130 {1: 20543, 2: 5245, 3: 50342}
sp
0.0    20
1.0    45
2.0    36
dtype: int64
---
   crossref-42199 article|Working principles of binary differential evolutio|2020|Theoretical Computer Science|801||110|142
   open_alex-18226 article|Working principles of binary differential evolutio|2018|Proceedings of the Genetic and Evolutionary Comput||||
---
   crossref-29564 article|Adaptive packet scheduling in IoT environment base|2020|Journal of Ambient Intelligence and Humanized Comp|11|6|2225|2235
   open_alex-12993 article|Adaptive Packet Scheduling in IoT Environment Base|2018|Procedia Computer Science|141||247|254
---
   dblp-06300 inproceedings|Loyalty Programs in the Sharing Economy: Optimalit|2018|||||
   open_alex-57091 article|Loyalty programs in the sharing economy: Optimalit|2020|Performance Evaluation|143||102105|102105
---
   crossref-09367 inproceedings|Neural Approaches to Conversational AI|2018||||1371|1374
   dblp-36701 article|Neural Approaches to Conversational AI|2019|Found. Trends Inf. Retr.|13|2-3||
---
   crossref-59983 article|SAT-based explicit LTLf satisfiability checking|2020|Artificial Intelligence|289||103369|103369
   dblp-01584 inproceedings|SAT-Based Explicit LTLf Satisfiability Checking|2019|||||
---
   crossref-33375 inproceedings|MobilityDB|2019||||206|209
   open_alex-46866 article|MobilityDB|2020|ACM Transactions on Database Systems|45|4|1|42
---
   crossref-08617 inproceedings|What Your DRAM Power Models Are Not Telling You|2018||||110|110
   open_alex-07255 article|What Your DRAM Power Models Are Not Telling You|2018|Proceedings of the ACM on Measurement and Analysis|2|3|1|41
---
   crossref-33219 article|On the Parameterized Complexity of Approximating D|2019|Journal of the ACM|66|5|1|38
   dblp-13188 inproceedings|On the parameterized complexity of approximating d|2018|||||
---
   dblp-03801 inproceedings|Spatial Encoding Strategy Theory: The Relationship|2019|||||
   open_alex-56445 article|Spatial encoding strategy theory: the relationship|2020|ACM Inroads|11|1|65|75
---
   dblp-44945 article|Complexity of abstract argumentation under a claim|2020|Artif. Intell.|285|||
   open_alex-38096 article|Complexity of Abstract Argumentation under a Claim|2019|Proceedings of the AAAI Conference on Artificial I|33|01|2801|2808
---
   crossref-21191 inproceedings|Machine learning and structural characteristics fo|2019||||96|103
   open_alex-39448 article|Machine learning and structural characteristics fo|2019|Integration|72||1|12
---
   dblp-05796 inproceedings|Discovering Graph Functional Dependencies|2018|||||
   open_alex-50806 article|Discovering Graph Functional Dependencies|2020|ACM Transactions on Database Systems|45|3|1|42
---
   crossref-16871 inproceedings|Summit|2018||||612|613
   open_alex-37972 article|Summit|2019|SIGSPATIAL Special|10|3|2|3
---
   crossref-53373 inproceedings|Reproducible and Portable Workflows for Scientific|2020||||311|320
   open_alex-59331 preprint|Reproducible and Portable Workflows for Scientific|2020|Practice and Experience in Advanced Research Compu|||311|320
---
   crossref-38396 inproceedings|A Hybrid Approach to Privacy-Preserving Federated |2019||||1|11
   open_alex-24507 article|A Hybrid Approach to Privacy-Preserving Federated |2019|Informatik-Spektrum|42|5|356|357
---
   crossref-51702 article|Adaptive Asynchronous Parallelization of Graph Alg|2020|ACM Transactions on Database Systems|45|2|1|45
   open_alex-11954 article|Adaptive Asynchronous Parallelization of Graph Alg|2018|Proceedings of the 2022 International Conference o|||1141|1156
~~~~

### [call 40] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import pandas as pd
M=pd.read_csv('work/cache/membership.csv')
g=M.groupby('cluster_id').source.apply(lambda x:'+'.join(sorted(x)))
print(g.value_counts())
EOF
~~~~

#### [output of call 40]
~~~~
source
crossref+dblp+open_alex    50342
crossref                   10235
dblp                        5166
open_alex                   5142
dblp+open_alex              5073
crossref+open_alex           162
crossref+dblp                 10
Name: count, dtype: int64
~~~~

### [call 41] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd
from common import *
M=pd.read_csv('work/cache/membership.csv'); sz=M.groupby('cluster_id').size()
cs=M[(M.source=='crossref')&M.cluster_id.isin(sz[sz==1].index)].record_id
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
x=R.loc[cs]
print(x.type.value_counts().head(), x.publication_year.value_counts(), (x.journal=='').mean(), x.journal.value_counts().head(10))
print(x.title.sample(15,random_state=1).tolist())
S=pd.read_csv('submission/matching/scored_pairs.csv'); 
b=S[S.id1.isin(set(cs))].sort_values('score').groupby('id1').tail(1)
print(pd.cut(b.score,[0,1e-4,1e-3,1e-2,.1,.5,1]).value_counts().sort_index(), len(b))
EOF
~~~~

#### [output of call 41]
~~~~
type
article          8815
inproceedings    1405
incollection       15
Name: count, dtype: int64 publication_year
2020    4296
2019    3590
2018    2348
2021       1
Name: count, dtype: int64 0.13873961895456766 journal
                                                                 1420
Sensors                                                           502
Neurocomputing                                                    356
Proceedings of the AAAI Conference on Artificial Intelligence     307
Remote Sensing                                                    303
Multimedia Tools and Applications                                 204
Information Sciences                                              204
Applied Soft Computing                                            147
Knowledge-Based Systems                                           141
Expert Systems with Applications                                  134
Name: count, dtype: int64
['Vehicle Trajectory Prediction Method Based on License Plate Information Obtained from Video-Imaging Detectors in Urban Road Environment', 'A Novel Method for Improving Air Pollution Prediction Based on Machine Learning Approaches: A Case Study Applied to the Capital City of Tehran', 'Finite Difference Method for Time-Space Fractional Advection–Diffusion Equations with Riesz Derivative', 'Solution of heterogeneous multi-attribute case-based decision making problems by using method based on TODIM', 'Speech recognition in English cultural promotion via recurrent neural network', 'Prediction of Sudden Cardiac Death Risk with a Support Vector Machine Based on Heart Rate Variability and Heartprint Indices', 'A human–robot interface for mobile manipulator', 'Exploring manycore architectures for next-generation HPC systems through the MANGO approach', 'Trademark image retrieval via transformation-invariant deep hashing', 'Black-box Adversarial Attacks on Video Recognition Models', 'Metaheuristics for solving a real-world electric vehicle charging scheduling problem', 'Hamiltonian path based image steganography scheme with improved imperceptibility and undetectability', 'Improving the prediction of protein–nucleic acids binding residues via multiple sequence profiles and the consensus of complementary methods', 'ReRAM-based processing-in-memory architecture for blockchain platforms', 'Deep sentiment hashing for text retrieval in social CIoT']
score
(0.0, 0.0001]      3134
(0.0001, 0.001]    1164
(0.001, 0.01]       473
(0.01, 0.1]         100
(0.1, 0.5]           18
(0.5, 1.0]            2
Name: count, dtype: int64 10231
~~~~

### [call 42] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python - <<'EOF'
import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
C=pd.read_csv('submission/correspondences.csv')
C=C[C.id1.str.startswith('crossref')&C.id2.str.startswith('open_alex')]
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
a=R.loc[C.id1]; b=R.loc[C.id2]
ra=pd.to_numeric(a.referenced_works_count.values); rb=pd.to_numeric(b.referenced_works_count.values)
print('ref eq',(ra==rb).mean(),'cr0',(ra==0).mean(),'oa0',(rb==0).mean(),'both>0 eq',(ra==rb)[(ra>0)&(rb>0)].mean())
d=(rb-ra)[(ra>0)&(rb>0)]; print(pd.Series(d).describe(), pd.Series(np.sign(d)).value_counts())
ca=pd.to_numeric(a.cited_by_count.values); cb=pd.to_numeric(b.cited_by_count.values)
print(pd.Series(cb-ca).describe(), pd.Series(np.sign(cb-ca)).value_counts())
for c in ['volume','issue','first_page','last_page','publication_year']:
    x,y=a[c].values,b[c].values; m=(x!='')&(y!='')
    print(c,'both',m.mean(),'eq',(x==y)[m].mean(),'cr only',((x!='')&(y=='')).mean(),'oa only',((x=='')&(y!='')).mean())
EOF
~~~~

#### [output of call 42]
~~~~
ref eq 0.11444244212527477 cr0 0.07333108897558271 oa0 0.01043626354040834 both>0 eq 0.11402213232303773
count    46719.000000
mean        -2.920825
std         11.330733
min      -1231.000000
25%         -5.000000
50%         -1.000000
75%          1.000000
max        276.000000
dtype: float64 -1    26791
 1    14601
 0     5327
Name: count, dtype: int64
count    50497.000000
mean         8.098501
std         42.482763
min       -568.000000
25%          1.000000
50%          3.000000
75%          8.000000
max       6416.000000
dtype: float64  1    41177
-1     4717
 0     4603
Name: count, dtype: int64
volume both 0.74752955621126 eq 1.0 cr only 5.94094698694972e-05 oa only 0.006178584866427708
issue both 0.48351387211121455 eq 0.9999590432503277 cr only 0.0001782284096084916 oa only 0.0
first_page both 0.854941877735311 eq 0.9999073473547669 cr only 0.06828128403667545 oa only 0.0002574410361011545
last_page both 0.854941877735311 eq 0.9996293894190679 cr only 0.06828128403667545 oa only 0.0002574410361011545
publication_year both 1.0 eq 0.8409212428461097 cr only 0.0 oa only 0.0
~~~~

### [call 43] Bash
~~~~
cat > /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/src/fusion.py <<'EOF'
"""Stage 6: conflict resolution per attribute -> fused.csv, membership.csv, provenance.csv."""
import os, json
from collections import Counter
import pandas as pd
from common import *

PRIO = {
    'type': ['dblp', 'crossref', 'open_alex'],
    'title': ['crossref', 'open_alex', 'dblp'],
    'authors': ['dblp', 'crossref', 'open_alex'],
    'publication_year': ['crossref', 'dblp', 'open_alex'],
    'volume': ['crossref', 'open_alex', 'dblp'],
    'issue': ['crossref', 'open_alex', 'dblp'],
    'first_page': ['crossref', 'open_alex', 'dblp'],
    'last_page': ['crossref', 'open_alex', 'dblp'],
}
FIRST = {  # first non-empty value by source priority
    'journal': ['crossref', 'open_alex', 'dblp'],
    'referenced_works_count': ['open_alex', 'crossref'],
    'cited_by_count': ['open_alex', 'crossref'],
}

def vote(cands, key, prio):
    """cands: list of (source, record_id, value). Majority over key(value); ties by source priority."""
    cands = [c for c in cands if c[2] != '']
    if not cands:
        return '', []
    cnt = Counter(key(v) for _, _, v in cands)
    rank = lambda c: (-cnt[key(c[2])], prio.index(c[0]))
    best = min(cands, key=rank)
    k = key(best[2])
    return best[2], [c[1] for c in cands if key(c[2]) == k]

def name_key(n):
    t = tokens(n)
    return (t[-1], t[0][0]) if t else None

def author_sim(a, b):
    ka = {name_key(n) for n in a} - {None}
    kb = {name_key(n) for n in b} - {None}
    if not ka or not kb:
        return 0.0
    return len(ka & kb) / max(len(ka), len(kb))

def fuse_authors(cands):
    cands = [(s, r, json.loads(v)) for s, r, v in cands if v]
    if not cands:
        return '', []
    prio = PRIO['authors']
    def rank(c):
        sup = sum(author_sim(c[2], o[2]) for o in cands if o is not c)
        return (-round(sup, 6), prio.index(c[0]))
    best = min(cands, key=rank)
    same = [c[1] for c in cands if author_sim(best[2], c[2]) == 1.0 and len(best[2]) == len(c[2])]
    return json.dumps(best[2], ensure_ascii=False), same

def main():
    N = load_norm()
    R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
    M = pd.read_csv(os.path.join(CACHE, 'membership.csv'), dtype=str)
    fused, prov = [], []
    for cid, g in M.groupby('cluster_id', sort=True):
        recs = [(s, r, R.loc[r]) for r, s in zip(g.record_id, g.source)]
        row = {'_id': cid}
        for a in ATTRS:
            cands = [(s, r, x[a]) for s, r, x in recs]
            if a == 'authors':
                v, src = fuse_authors(cands)
            elif a == 'title':
                v, src = vote(cands, title_key, PRIO[a])
            elif a in PRIO:
                v, src = vote(cands, lambda z: z.strip().lower(), PRIO[a])
            else:
                v, src = '', []
                for p in FIRST[a]:
                    hit = [(r, val) for s, r, val in cands if s == p and val != '']
                    if hit:
                        v = hit[0][1]
                        src = [r for _, r, val in cands if val == v]
                        break
            row[a] = v
            if v != '':
                prov.append({'_id': cid, 'attribute': a, 'record_ids': '|'.join(src)})
        fused.append(row)
    write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), os.path.join(SUB, 'fused.csv'))
    write_csv(M[['record_id', 'source', 'cluster_id']], os.path.join(SUB, 'membership.csv'))
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
    print('fused', len(fused))

if __name__ == '__main__':
    main()
EOF
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; time /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python work/src/fusion.py && head -5 submission/fused.csv && /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python scripts/self_check.py
~~~~

#### [output of call 43] (error)
~~~~
Exit code 1
fused 76130

real	0m59.312s
user	0m58.271s
sys	0m0.643s
_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
c_crossref-00000,inproceedings,A Simulation-driven Approach in Risk-aware Business Process Management: A Case Study in Healthcare,"[""Ilaria Angela Amantea"", ""Antonio Di Leva"", ""Emilio Sulis""]",2018,,,,98,105,38,24
c_crossref-00001,article,Group Recommendation Systems Based on External Social‐Trust Networks,"[""Guang Fang"", ""Lei Su"", ""Di Jiang"", ""Liping Wu""]",2018,Wireless Communications and Mobile Computing,2018,1,,,35,14
c_crossref-00002,article,"Relation of Country‐of‐Origin Effect, Culture, and Type of Product with the Consumer’s Shopping Intention: An Analysis for Small‐ and Medium‐Sized Enterprises","[""Juan Manuel Berbel-Pineda"", ""Beatriz Palacios-Florencio"", ""Luna Santos-Roldán"", ""José M. Ramírez Hurtado""]",2018,Complexity,2018,1,1,12,45,19
c_crossref-00003,inproceedings,SemEval-2018 Task 5: Counting Events and Participants in the Long Tail,"[""Marten Postma"", ""Filip Ilievski"", ""Piek Vossen""]",2018,,,,70,80,25,19
{
 "ok": false,
 "problems": [
  "missing: report.md"
 ],
 "warnings": []
}
~~~~

### [call 44] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat > work/rebuild.sh <<'EOF'
#!/usr/bin/env bash
# Regenerates every data file in submission/ from the source tables.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$PWD/work/pylibs${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p submission work/cache
$PY work/src/normalize.py    # schema mapping + normalization
$PY work/src/blocking.py     # candidates
$PY work/src/featurize.py    # pair features (cache)
$PY work/src/matching.py     # scored pairs
$PY work/src/cluster.py      # correspondences + membership (cache)
$PY work/src/fusion.py       # fused, membership, provenance
EOF
chmod +x work/rebuild.sh; mkdir -p /tmp/papers_rb && rm -rf /tmp/papers_rb/ws && mkdir /tmp/papers_rb/ws && cp -r refs scripts task work /tmp/papers_rb/ws/ && rm -rf /tmp/papers_rb/ws/work/cache && (time bash /tmp/papers_rb/ws/work/rebuild.sh) > /tmp/papers_rb/log 2>&1; tail -5 /tmp/papers_rb/log; for f in $(cd submission && find . -name '*.csv'); do if cmp -s <(sort submission/$f) <(sort /tmp/papers_rb/ws/submission/$f); then echo "same $f"; else echo "DIFF $f"; fi; done
~~~~

#### [output of call 44]
~~~~
fused 76130

real	6m9.437s
user	5m53.548s
sys	0m13.644s
same ./membership.csv
same ./correspondences.csv
same ./sm_mapping.csv
same ./fused.csv
same ./matching/scored_pairs.csv
same ./normalization/open_alex.csv
same ./normalization/dblp.csv
same ./normalization/crossref.csv
same ./fusion/provenance.csv
same ./blocking/candidates.csv
~~~~

### [agent message]
The rebuild in a fresh copy reproduces every file exactly. Writing the report and running the checker.

### [call 45] Bash
~~~~
cd /work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace; cat > submission/report.md <<'EOF'
# Papers integration: method per stage

Pipeline: `work/rebuild.sh` runs `work/src/{normalize,blocking,featurize,matching,cluster,fusion}.py`, which takes about 6 minutes on a GPU. The output is deterministic: a rebuild in a fresh copy was byte-identical after sorting.

## Schema matching (`sm_mapping.csv`)
Rule-based one-to-one mapping from source column to target attribute, using the column descriptions in the metadata files (score 1.0). Unmapped columns: crossref `publisher_name` and `abstract_text`, and open_alex `topic_terms`. dblp has no reference or citation counts.

## Normalization (`normalization/*.csv`)
- Strings: HTML/MathML tags are stripped (a tag glued between two word characters becomes a space), entities are unescaped, and whitespace is collapsed. `None`, `null` and empty values become empty cells.
- Titles: the trailing `.` that dblp adds is removed.
- Authors: written as JSON lists, with names trimmed (crossref has leading spaces) and dblp homonym numbers (`Bing Li 0005`) removed.
- Years and counts: integers. Volume, issue and pages are kept as strings, with float artefacts (`1.0` → `1`) removed.
- Type: kept as the source reports it (all values are in the target enum).

## Blocking (`blocking/candidates.csv`, 2.65M pairs)
- Title TF-IDF (char 3-grams over folded tokens). For every source pair and both directions, the top 8 cosine neighbours with similarity ≥ 0.25 are kept (computed on the GPU).
- Second block for records with ≤ 3 title tokens (dblp loses titles at inline markup; crossref/ACM sometimes gives only the acronym): same first or last author key (surname + first initial), year within ±1, skipping blocks with more than 600 records.

## Matching (`matching/scored_pairs.csv`)
A hand-built additive log-odds score; the decision is `score_raw ≥ 2.5`, and the reported score is `sigmoid(raw − 2.5)`.
- **Title:** blend of char ratio and word Jaccard, scaled to [−8, 3.5].
  - Exact folded key: +4.
  - Shorter title is a prefix of the longer, ending at a separator (main title vs. title with subtitle): +2.5.
  - Shorter dblp title truncated elsewhere: +1.
  - Empty title: −1.
  - Leading `RETRACTED` and similar markers are ignored.
- **Authors:** containment of name tokens, (c − 0.5)·6, plus 0.5 if the first author agrees.
- **Bibliographic fields:** agreement or conflict on volume number, issue number, first and last page.
- **Year:** difference penalty (0 / −0.5 / −1.5 / −4). OpenAlex years are often off by 1–2.
- **Venue kind:** conflict penalty −4.5 when one record is a proceedings paper and the other a journal paper. dblp/crossref types and venue-name regexes are used, with exceptions for journals named "Proceedings of the ACM on…", PNAS, PVLDB and similar. This keeps conference and journal versions of the same paper as separate entities, as the brief requires.

I first tried a LightGBM model trained on self-generated weak labels. It only reproduced the labeling rules: same-title-with-subtitle pairs scored 0. I dropped it in favour of the transparent score, which I tuned by reading samples in each score band, among rejected edges, and among the best candidates of singletons.

## Clustering (`correspondences.csv`, `membership.csv`)
Accepted pairs are processed globally in descending score order and merged with union-find. A merge is refused if it would put two records from the same source into one cluster, so the result is one-to-one per source pair. Accepted edges: 156,240.

Clusters: 76,130 in total.
- 50,342 contain all three sources.
- 5,073 are dblp+open_alex and 172 are other pairs.
- 20,543 are singletons. Most of these are crossref records that have no counterpart.

## Fusion (`fused.csv`, `fusion/provenance.csv`)
- **type, year, volume, issue, pages:** majority vote over non-empty values, ties broken by source priority.
  - type: dblp > crossref > open_alex.
  - year: crossref > dblp > open_alex.
  - volume, issue, pages: crossref > open_alex > dblp.
- **title:** majority over the folded key, ties broken crossref > open_alex > dblp. dblp comes last because it truncates titles.
- **authors:** the medoid list, i.e. the list with the highest name-key agreement with the other lists. Ties go to dblp, which has the cleanest full names.
- **journal:** first non-empty of crossref > open_alex > dblp, because dblp uses abbreviations.
- **referenced_works_count, cited_by_count:** open_alex first, then crossref. The target attribute names are OpenAlex's, and the two sources disagree in about 89% of reference counts.

## Known weaknesses
- No ground truth was available. Thresholds and weights are hand-tuned on inspected samples only, and I did not measure precision or recall.
- Records whose dblp title is empty are matched on authors and bibliographic fields alone.
- When the crossref and OpenAlex titles lack the subtitle, the vote prefers the short title.
- Which source each fused attribute should come from (counts, type) is a guess.
EOF
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python scripts/self_check.py
~~~~

#### [output of call 45]
~~~~
{
 "ok": true,
 "problems": [],
 "warnings": []
}
~~~~

### [agent message]
I've built the full pipeline and filled `submission/` with all required files. `scripts/self_check.py` reports no problems, and `work/rebuild.sh` regenerates every file identically in a fresh copy of the workspace (about 6 minutes on the GPU). No labelled data was available, so match quality is not measured: the weights and thresholds are hand-tuned from samples I read.

**Result:** 76,130 entities from about 182k records.
- 50,342 entities contain a record from all three sources.
- 5,073 are dblp + OpenAlex pairs, and 172 are other pairs.
- 20,543 are single records with no match, mostly Crossref records. The samples I checked genuinely had no counterpart.

**How it works:**
- **Normalization:** HTML and MathML tags are stripped from titles, along with dblp's trailing full stop. Author names are trimmed, and dblp's disambiguation numbers (e.g. "Bing Li 0005") are removed. Missing-value markers like `None` become empty cells.
- **Blocking:** 2.65M candidate pairs, from title similarity plus a second pass on first/last author and year for records whose titles are empty or very short.
- **Matching:** a hand-built score combining title, authors, volume/issue/pages and year. A heavy penalty for one record being a conference paper and the other a journal paper keeps the two versions of a paper as separate entities, as the brief requires. I tried a LightGBM model trained on labels I generated myself and dropped it: it only reproduced those labelling rules and missed obvious matches, such as the same title with and without a subtitle.
- **Clustering:** accepted pairs are merged highest score first, and a merge is refused if it would put two records from the same source into one entity.
- **Fusion:**
  - Most fields use a majority vote with a source priority for ties.
  - Authors use the list that agrees best with the other sources.
  - Venue comes from Crossref, then OpenAlex, then dblp, because dblp uses abbreviations.
  - Reference and citation counts come from OpenAlex.

**Weak spots:**
- Where the fused values should come from is a guess for some fields. Crossref and OpenAlex disagree on about 89% of reference counts; I chose OpenAlex because the target field names are OpenAlex's.
- When Crossref and OpenAlex both give a title without its subtitle, the vote picks the short title.
- dblp records whose title was lost entirely are matched on authors and volume/pages alone.

SUBMISSION READY
