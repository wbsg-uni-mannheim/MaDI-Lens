# The 42 runs

`runs.tsv` lists the runs: `tag`, `use_case`, `configuration` (the agent configuration: `default` or `guided`),
`llm`, `model_id`, `repetition` and `run_id` (the run's start, UTC). A tag gives the agent configuration (`D` Default,
`G` Guided), the LLM (`OPUS`, `SOL`, `GLM`), the use case (`co`, `ga`, `mu`, `pa`, `pr`), `b` for the base variant
and the repetition: `GSOLmub2` is the second Guided run of GPT-6.1 Sol on Music. With the harness,
`python -m agent --arm <configuration letter>-<LLM> --task <use_case>_base --replicate <repetition>` makes a new run
with the same agent configuration, LLM and use case (`agent/README.md`).

Each run's folder holds:

| Path | Content |
|---|---|
| `claude_stream.jsonl.gz` | The trace of the run: the Claude Code session as written by `--output-format stream-json`, with the LLM's messages (and its thinking blocks as the API returned them), the tool calls and their results. |
| `manifest.json` | The run's parameters and the sha256 of its prompts, skill files and harness modules, as the harness wrote it. Paths in it are those of the machine the runs were made on. |
| `prompts/` | The texts the agent received: `claudecode_system_append.md` (appended to Claude Code's system prompt), `claudecode_task_brief.md` (the first user message), `SUBMISSION_SPEC.md` and `kit.json` (both in the workspace's `refs/`). |
| `workspace/` | The final files of `work/` and `submission/` that the coders received in full: the code, the Markdown files with the run's report, the schema mapping and small files. |
| `coder_input/` | What MaDI-Lens sends to the coders about this run: `view.md` (the blinded trace view: the agent's text messages, tool calls and tool results), `files.md` (the final files with line numbers) and `input.json` (the run's neutral label and the sha256 of both). |

The coder inputs are those the coders received. `python -m madilens inputs` builds them from a harness run folder
(`agent/README.md`). For the 42 runs, it builds them byte for byte.
