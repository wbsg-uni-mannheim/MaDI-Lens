# The annotation schema

| File | Content |
|---|---|
| `schema.md` | For each task its techniques, grouped into non-learning, unsupervised and supervised techniques, and in entity matching also the post-clustering techniques, which work on accepted pairs. Each technique has a definition, example libraries and the boundaries to neighboring techniques. Then the classification rules for all tasks and the additional rules of each task. |
| `level4.md` | How the code of a run is segmented into functional units and what the coder records about each of them, then sections for value normalization, blocking, entity matching and data fusion with example libraries for each technique and the code that is no functional unit. `schema.md` and the prompts of the coders cite its lines. |
| `phase_files/` | The five files the coders receive, one for each task, where the entity matching file also holds post-clustering. Each holds the techniques of its task, all classification rules, the part of `level4.md` for its task with the rules it cites, and an index of the techniques of all tasks. `python -m madilens phase-files` makes them from `schema.md` and `level4.md`. |
