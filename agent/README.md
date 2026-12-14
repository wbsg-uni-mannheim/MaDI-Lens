# agent: the harness that did the 42 runs

One run is one Claude Code session on one use case of MaDI-Bench. Claude Code runs headless (`-p`, stream-json
output) in a bubblewrap jail with its own network namespace. The agent works in a workspace that holds the input files
of the use case (read-only), the brief, the submission specification and a self-check script. The harness records
every tool call as a snapshot of the workspace, meters the LLM traffic, and stops the run at its time or spending
limit.

The prompt templates (`prompts/`), the skill files (`skills_guided/`) and the workspace scripts (`kit/`) are byte for
byte the files of the runs, and the harness renders the four texts that every run froze (`runs/<tag>/prompts/`) byte
for byte.

## Agent configurations and arms

An arm is an agent configuration and an LLM:

| Arm | LLM | Route | Spending guard (alert / stop, USD) |
|---|---|---|---|
| `D-OPUS`, `G-OPUS` | Claude Opus 5.5 (`claude-opus-5-5`) | Anthropic, Claude subscription | 60 / 200 |
| `D-SOL`, `G-SOL` | GPT-6.1 Sol (`openai/gpt-6.1-sol`) | OpenRouter, provider OpenAI | 30 / 100 |
| `D-GLM`, `G-GLM` | GLM-5.3-Flash (`z-ai/glm-5.3-flash`) | OpenRouter, provider Z.ai | 2 / 10 |

- **Default (`D-`)**: the use case only. The agent may install packages and use the GPU. It can compute embeddings
  through a harness proxy that serves the OpenAI embeddings API (the agent holds a placeholder key).
- **Guided (`G-`)**: in addition, the eight skill files of `skills_guided/` (their index is appended to the system
  prompt) and the labeling service. The service labels record pairs for entity matching harness-side: it runs the
  committee labeling script of [Automatic-data-labeling](https://github.com/wbsg-uni-mannheim/Automatic-data-labeling)
  (ADL) as the 42 runs ran it (`labeling/adl/active_learning_ml.py`), with DeepSeek V4 Flash
  (`deepseek/deepseek-v4-flash-0731` on OpenRouter) as the teacher. The workspace gets its client
  (`kit/adl_label.py`), a script that embeds records for it (`kit/embed_records.py`) and a script that splits labeled
  pairs and scores predictions (`kit/eval_self.py`).

In both agent configurations the web tools (WebSearch, WebFetch) are denied, and the jail reaches nothing but the
harness's proxies, PyPI and the Hugging Face model hub.

## Requirements

- Linux with bubblewrap (`bwrap`) and unprivileged user namespaces, `git`, and an NVIDIA GPU (both agent
  configurations give the agent a GPU, and the harness does not start without one).
- Claude Code 2.1.308, the version of the runs:
  `npm install --prefix vendor/claude-code @anthropic-ai/claude-code@2.1.308`. The runs' binary
  (`bin/claude.exe`) has the sha256 `356733f185fa988e6bf3aa9a555269fdd167982a2e2a80d3c8a78037bb92ad58`. Each run
  records it in `manifest.json` (`config.claude_code_binary_sha256`).
- Python 3.12 for the harness, with `pandas`, `numpy` and `openai` (and `python-dotenv` to read a `.env` file at the
  repository root).
- The agent's Python environment: Python 3.12 with the packages of `agent_env.txt`, the environment of all 42 runs
  (Python 3.12.13), and ADL's Ditto port: `third_party/ditto_modern` of ADL commit
  [`e0e4010`](https://github.com/wbsg-uni-mannheim/Automatic-data-labeling/tree/e0e401049ceee137cca22de11df68849ddac16c8/third_party/ditto_modern),
  copied into the environment's `site-packages` as the package `ditto_modern`. The labeling service (Guided) runs
  ADL's script with this environment too.
- MaDI-Bench with the base variants of its five use cases. The harness copies the files listed in
  `tasks/<use_case>_base.json` into the workspace and checks their sha256 before and after the run.
- Keys, in the environment or in `.env`:

  | Variable | Needed by |
  |---|---|
  | `CLAUDE_CODE_OAUTH_TOKEN` | the Opus arms (Claude subscription) |
  | `OPENROUTER_API_KEY` | the SOL and GLM arms |
  | `OPENAI_API_KEY` | every arm: the embeddings proxy (the agent never sees this key) |
  | `OPEN_ROUTER_API_KEY` | the Guided arms: the labeling teacher |

Paths are set by environment variables (defaults relative to the repository root, see `config.py`):

| Variable | What | Default |
|---|---|---|
| `MADI_BENCH_ROOT` | MaDI-Bench's use case folders, `<root>/<domain>/base/` | `MaDI-Bench/use cases` |
| `CLAUDE_CODE_BIN` | the Claude Code binary | `vendor/claude-code/node_modules/@anthropic-ai/claude-code/bin/claude.exe` |
| `AGENT_ENV` | the agent's Python environment | `.venv-agent` |
| `ADL_SCRIPT` | the labeling script (Guided) | `agent/labeling/adl/active_learning_ml.py` |
| `ADL_PYTHON` | the Python that runs it | `<AGENT_ENV>/bin/python` |
| `AGENT_RUNS_ROOT` | where runs are written | `agent_runs` |

## Running

```bash
python -m agent --arm G-SOL --task music_base --replicate 2
```

The defaults are those of the 42 runs: effort `medium`, a time limit of 24 hours, the tools Bash, Read, Edit and
Write. `--task` takes the use case in its base variant. The 42 runs are listed in `../runs/runs.tsv`. A tag gives the
arm, the use case and the repetition: `GSOLmub2` is `--arm G-SOL --task music_base --replicate 2`.

A run is written to `agent_runs/<use_case>_base_2611-<arm>-<use_case>_base-r<repetition>/<UTC run id>/`, for example
`agent_runs/music_base_2611-G-SOL-music_base-r2/20261210T201500Z/`. Keep this form (it is the default, and
`--campaign` changes its first part): MaDI-Lens masks run folders of this form, and the timestamps, in what the coders
see, so that they cannot tell the agent configuration and the LLM of a run. The folder holds:

- `manifest.json`: the parameters, the versions and the sha256 of every prompt, skill file and harness module.
- `prompts/`: the texts the agent received (system prompt addition, brief, submission specification, kit.json).
- `tasks/<domain>/`: `workspace/` (the agent's files), `submission/`, `claude_stream.jsonl` (the session, the trace of
  the run), `capture/` (the snapshots of every tool call in a git store, hooks and file reads), `network/`,
  `metering/`, `installs/`, `metadata.json` (outcome, costs, checks).

`python -m madilens inputs <run folder>` turns a run into the coder input of MaDI-Lens (see the main README).

## Code

| File | Content |
|---|---|
| `campaign.py` | arms and agent configurations, the workspace, the texts, the jail, one run from start to end |
| `claudecode.py` | the Claude Code side: providers, environment, costs, the stream |
| `workspace.py`, `tasks/` | the input files of a use case and the workspace |
| `capture/` | the recording: hook, snapshot store, file reads, metering proxy, session ledger |
| `sandbox/` | the bwrap specification and the network lock |
| `labeling/` | the labeling service (Guided): broker, configuration, provider proxy, pair labeling. `adl/` holds ADL's labeling script |
| `agent_openai.py` | the agent's embeddings access through the proxy |
| `layout.py`, `skillindex.py`, `entity_definitions.py` | run folders, the index of the skill files, the entity definition of a use case |
| `prompts/`, `skills_guided/`, `kit/` | what the agent reads, as in the runs |
| `agent_env.txt` | the agent's environment in the runs (`pip freeze`) |
