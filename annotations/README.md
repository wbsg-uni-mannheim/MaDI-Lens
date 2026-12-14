# Annotations of the 42 runs

## Layout

```
votes/<run tag>/<task>/fm.json           final pipeline: the combined functional units
votes/<run tag>/<task>/cm.json           creation process: the combined versions that the agent replaced or dropped
coders/<run tag>/<task>/fm1.<A|B|C>.json     one coder's functional units of the final pipeline
coders/<run tag>/<task>/fm2.<A|B|C>.json     the same coder's self-review
coders/<run tag>/<task>/cm.<A|B|C>.json      one coder's versions of the creation process
recoding/coders/<run tag>/2_normalization/fam.<A|B|C>.json   second annotation of five functional units, technique only
recoding/recoded_steps.json              the five functional units and each coder's technique from that annotation
human_check/sample.json                  the 30 functional units that two human annotators checked
human_check/annotator_<1|2>.json         each annotator's answers
human_check/evaluation.json              the counts of the check
```

The task folders are `1_schema_matching`, `2_normalization` (value normalization), `3_blocking`, `4_entity_matching`
and `5_data_fusion`. Post-clustering is part of `4_entity_matching`: its techniques are numbered 4.1 to 4.9.
Run tags are explained in [`../runs/README.md`](../runs/README.md).

There are 1,679 coder answers and 9 answers of the second annotation. A `C` file exists only where coder C was
consulted. Three answers failed the format check (`"valid": false`, all from coder B). In a file of `votes/`,
`a_valid` and `b_valid` tell whether the combination could use the answer of A and of B. In
`DOPUSprb1/1_schema_matching`, B's first answer failed, so B has no self-review there.

`python -m madilens vote` makes the files of `votes/` from the coder answers and `recoding/recoded_steps.json`, byte
for byte.

## Combined annotations (`votes/`)

`items.final_methods` (in `fm.json`) and `items.creation_methods` (in `cm.json`) list the annotated functional units.
A task of a run without replaced or dropped versions has no `creation_methods`. Each item has:

- `fid`: the functional unit's id within the task of the run.
- `fields.family`: the technique, as its number in
  [`../annotation_schema/annotation_schema.md`](../annotation_schema/annotation_schema.md). For example, `1.1` in
  `2_normalization` is "Text normalization".
- `fields.paradigm_class`: the group of the technique (`P1` non-learning, `P2` unsupervised, `P3` supervised, `G4`
  the post-clustering techniques of entity matching, which work on accepted pairs).
- `fields.source`: whether the agent implemented the technique itself or a library call makes the decision.
- `fields.fate` (creation process only): whether the version was replaced or dropped, and the tool call of the
  change.
- `record`: the entry of one coder (`record_from`) for the functional unit. It holds what the functional unit does
  (`does`), its functions (`function`) and code lines (`where`: file paths relative to the run's workspace, first and
  last line) and the coder's notes. `support` names the entry of each coder that was paired with it.
- `decided_by`: which coders agreed on each field (`A+B`, `A+C` or `B+C`, for counts `median`, for lists
  `per_element`). `status` and `unresolved_fields` mark what stays undecided.
- `ballots`: the coders' values where they differed.
- `family_source` (five functional units only): the technique comes from the second annotation (`ballots` there), and
  `replaced` holds the ballots of the first one.

The other fields of an item count what a functional unit covers: the attributes it handles, its hard-coded values
(`rows`), its written rules (`tests`), the features of a learned model (`features`) and similar.

Further keys per file: `matching` (how the entries of A, B and C were paired), `dropped`, `unresolved` and
`kept_for_check` (entries that the combination set aside, mostly with the reason in `why`), `document_problems`
(passages of the schema that a coder found unclear), `models` (the three coders' model ids).

## Coder answers

Each answer file holds the coder's parsed answer (`answer`), the LLM and its provider, whether the answer passed the
format check (`valid`, `problems`, `warnings`), the turn it came from (`turn`: `first`, `corrective`, or a fresh
sample of the request), the request's cache key and the sha256 of every input of the request (`inputs`: the system
message, the trace view and its cut, the final files, the file of the task, the coder's earlier answer and the whole
request).

## Human check

Two human annotators checked the techniques of 30 functional units of the final pipelines, five of each of the six
tasks (`sample_group` in `sample.json`). The functional units were drawn at random from those whose technique was
decided and that cite at most 400 lines, with different techniques first where a task has them. `population` gives
for each task the functional units, those left out (`not_settled`, `over_the_cap`), the eligible ones and the number
of techniques among them.

Each functional unit in `sample.json` names its run, its task folder (`phase`), its item in the combined annotation
(`fid` in `votes/<run>/<task>/fm.json`), its technique (`family`, `name`) and the code lines it cites (`where`,
relative to `runs/<run>/workspace/`, and their number, `lines`). For each functional unit, the annotators saw the
cited lines with five lines before and after them (and could open the whole file), the technique with its
definition, and the definitions of all techniques of the task with the classification rules they refer to.

An answer in `annotator_1.json` and `annotator_2.json` is `confirmed`, `rejected` with what fits instead
(`alternative`: a technique of the task, or `no step of this phase` where the code is no functional unit of the
task), or `cannot tell` (the annotator could not tell from the code). `evaluation.json` counts the answers of each
annotator and the functional units that both or at least one of them confirmed, gives for the answers `cannot tell`
how often the other annotator confirmed the technique, and lists the functional units that not both of them
confirmed.
