# MaDI-Lens

This repository accompanies the paper

> Ralph Peeters, Aaron Steiner, Christian Bizer:
> **[Agentic Data Integration: Towards Understanding Agent-generated Code](https://arxiv.org/abs/2612.28639)**.
> arXiv:2612.28639, 2026.

It holds what is needed to repeat the paper's experiments: the harness that ran the coding agents, the 42 agent runs,
MaDI-Lens (the annotation schema, the coders' prompts and the code that annotates a run) and the annotations of the
42 runs.

## Contents

| Path | Content |
|---|---|
| [`agent/`](agent) | The harness: one Claude Code run on one use case of MaDI-Bench, in the Default or the Guided agent configuration, and the eight skill files of the Guided configuration. See [`agent/README.md`](agent/README.md). |
| [`runs/`](runs) | The 42 runs: the trace, the texts the agent received, the final code and the coder input of each run. See [`runs/README.md`](runs/README.md). |
| [`madilens/`](madilens) | MaDI-Lens: the coder input of a run, the requests and answers of the coders, and the combination of their answers. See [`madilens/README.md`](madilens/README.md). |
| [`annotation_schema/`](annotation_schema) | The annotation schema: the 125 techniques of the six tasks with their definitions (`annotation_schema.md`) and the classification rules (`classification_rules.md`). `coders/` holds the schema files as the coders received them. See [`annotation_schema/README.md`](annotation_schema/README.md). |
| [`prompts/coders/`](prompts/coders) | The prompts of the coders. See [`prompts/coders/README.md`](prompts/coders/README.md). |
| [`annotations/`](annotations) | The answers of the coders and the combined annotations of the 42 runs, and the check of 30 annotated functional units by two human annotators. See [`annotations/README.md`](annotations/README.md). |

## Repeating the experiments

```bash
# 1. the agent runs (Linux, bubblewrap, a GPU, Claude Code 2.1.308 and API keys, see agent/README.md)
python -m agent --arm G-SOL --task music_base --replicate 2

# 2. the coder input of each run: the blinded trace view and the final code
#    (give all runs at once: every run's timestamp is masked in every view)
python -m madilens inputs agent_runs/<use_case>_base_2611-<arm>-<use_case>_base-r<n>/<run id> ... --out runs

# 3. the coders' answers and their combination (OpenRouter, every call is cached under cache/)
python -m madilens code --runs <tag> ...

# the combination alone, from the answers in annotations/coders/
python -m madilens vote
```

To annotate the 42 runs again, start at step 3 with the coder inputs in `runs/<tag>/coder_input/`.
MaDI-Lens needs Python 3.12 and nothing beyond the standard library. The harness's requirements are listed in
[`agent/README.md`](agent/README.md).

## Citation

If you use this repository, please cite the paper:

```bibtex
@misc{peeters2026agentic,
  title         = {Agentic Data Integration: Towards Understanding Agent-generated Code},
  author        = {Peeters, Ralph and Steiner, Aaron and Bizer, Christian},
  year          = {2026},
  eprint        = {2612.28639},
  archiveprefix = {arXiv},
  primaryclass  = {cs.CL},
  doi           = {10.48550/arXiv.2612.28639},
  url           = {https://arxiv.org/abs/2612.28639}
}
```
