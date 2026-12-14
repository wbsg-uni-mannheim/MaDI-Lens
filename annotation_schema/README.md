# The annotation schema

[`annotation_schema.md`](annotation_schema.md) lists the 125 techniques of the annotation schema for the six tasks:
schema matching, value normalization, blocking, entity matching, post-clustering and data fusion. Each technique has
a definition, example libraries and the boundaries to neighboring techniques.
[`classification_rules.md`](classification_rules.md) holds the rules for assigning them.

`coders/` holds the schema as the coders received it. MaDI-Lens builds the requests of the coders from these files.

| File | Content |
|---|---|
| `coders/schema.md` | The techniques and the classification rules in one file, as the coders received them. |
| `coders/level4.md` | How the code of a run is segmented into functional units and what the coder records about each of them, then sections for value normalization, blocking, entity matching and data fusion with example libraries for each technique and the code that is no functional unit. The other files cite its lines. |
| `coders/phase_files/` | The five files the coders receive, one for each task, where the entity matching file also holds post-clustering. Each holds the techniques of its task, all classification rules, the part of `level4.md` for its task with the rules it cites, and an index of the techniques of all tasks. `python -m madilens phase-files` makes them from `schema.md` and `level4.md`. |
