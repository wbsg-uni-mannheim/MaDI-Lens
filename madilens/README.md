# madilens: the code of MaDI-Lens

```bash
python -m madilens inputs RUN_FOLDER... --out runs     # the coder input of each run
python -m madilens code --runs TAG...                  # the coders' answers and their combination
python -m madilens vote                                # the combination alone, from annotations/coders/
python -m madilens phase-files                         # the five files of annotation_schema/coders/phase_files/
```

Python 3.12, standard library only. `code` calls OpenRouter with `OPENROUTER_API_KEY`.

## Coder input (`inputs`)

From a harness run folder (`agent/README.md`), `inputs` writes `<out>/<tag>/coder_input/`: the trace view
(`view.md`: the agent's prompts, an index of its tool calls, then its text messages, tool calls and tool results in
order), the final files (`files.md`: the files of `workspace/work/` and `workspace/submission/`, the code, the
Markdown files, the schema mapping and small files in full with line numbers, one line of facts for each other file)
and `input.json`. Both texts are blinded (`blind.py`): run folders, timestamps, model ids and the harness profile are
masked, and the run gets a neutral two-letter label, so that the coders cannot tell the agent configuration and the
LLM.

## Annotation (`code`)

Each task of each run is annotated with these requests (`pipeline.py`):

| Answer | Coders | Content |
|---|---|---|
| `fm1` | A, B | the functional units of the final pipeline |
| `fm2` | A, B | the self-review: each coder checks its own `fm1` list and returns the corrected list |
| `cm` | A, B | the creation process: the versions that the agent replaced or dropped, each coder with its own functional units |
| `fm1`, `fm2`, `cm` | C | the same requests, only where the answers of A and B differ |

The coders (`coders.py`), all on OpenRouter, pinned to one provider without fallback, at temperature 0 and seed 7:

| Coder | LLM | Provider | Reasoning | max_tokens |
|---|---|---|---|---|
| A | `meta/muse-ember` | `google-vertex/global` | effort high | 128,000 |
| B | `qwen/qwen3.8-flash` | `Alibaba` | 32,000 tokens | 72,000 |
| C | `google/gemini-4-hydrogen` | `google-ai-studio/flex` | effort high | 64,000 |

Every answer is checked (`validate.py`). An answer with problems gets one corrective turn. An answer still invalid,
or cut at max_tokens, gets one fresh sample of the same request (seed 8). Every call is cached under `cache/` by the
sha256 of its model, messages and parameters, so a repeated run makes no call twice. `--max-calls N` stops after N
paid calls, and `--cached-only` makes none.

The requests (`requests.py`) are built from the prompts of the coders (`prompts/coders/`), the file of the task
(`annotation_schema/coders/phase_files/`) and the run's coder input.

## Combination (`vote`)

`vote.py` combines the entries of the coders into one list for each task of a run, one for the final pipeline and one
for the creation process: it pairs the entries of A, B and C, takes each field on which two coders agree, and marks
what stays undecided. The combination is deterministic: on the answers in `annotations/coders/`, it gives the files
in `annotations/votes/` byte for byte.

## Files

| File | Content |
|---|---|
| `views.py`, `files.py`, `blind.py` | the coder input |
| `texts.py`, `requests.py` | the requests of the coders |
| `coders.py`, `validate.py` | the calls and the check of an answer |
| `pipeline.py` | the requests for each task of a run |
| `vote.py` | the combination of the answers |
| `phase_files.py` | the five files of `annotation_schema/coders/phase_files/`, from the other two files in `annotation_schema/coders/` |
