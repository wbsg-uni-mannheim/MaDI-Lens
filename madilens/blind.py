"""Blinding: the coders must not learn which setting and which model made a run. The run folders name both
(runs/<task>_base_2611-<setting letter>-<model>-<task>_base-r<k>/<timestamp>), so every run folder, in every form a
run shows it, becomes '<run>', every run's timestamp '<ts>', the solver's model id '<model>' and the harness profile
'<profile>'. Each rule is applied to each line on its own; no rule spans a line break."""
from __future__ import annotations

import re

RUN_TOKEN = "<run>"
TS_TOKEN = "<ts>"
PROFILE_TOKEN = "<profile>"
MODEL_TOKEN = "<model>"
MODEL_ENV_TOKEN = "<model setting>"
_TASKS = r"(?:products|music|companies|games|papers)"
_FOLDER6 = rf"{_TASKS}_base_2611-[A-Z]-[A-Za-z0-9.]+-{_TASKS}_base-r\d+"
# the same in Claude Code's dashed form ('-runs-<folder>-<ts>-...'); a separator may also be '_'
_FOLDER6_DASHED = rf"{_TASKS}[-_]base[-_]2611-[A-Z]-[A-Za-z0-9.]+-{_TASKS}[-_]base[-_]r\d+"
_FOLDER_SMOKE = r"smoke_2611-[A-Z]-[A-Za-z0-9.]+-products_base-r\d+"
_FOLDER_SMOKE_DASHED = r"smoke-2611-[A-Z]-[A-Za-z0-9.]+-products-base-r\d+"
_FOLDER = rf"(?:{_FOLDER6}|{_FOLDER_SMOKE})"
_FOLDER_DASHED = rf"(?:{_FOLDER6_DASHED}|{_FOLDER_SMOKE_DASHED})"
_TS = r"\d{8}T\d{6}Z"
_MODEL_WORD = r"(?i:opus|claude|sonnet|haiku|gpt|glm|z-ai|openai|anthropic)"

# (name, pattern, replacement), applied in this order
MASK_RULES = (
    ("folder_ts", re.compile(rf"runs/{_FOLDER}/{_TS}"), f"runs/{RUN_TOKEN}"),
    ("folder", re.compile(rf"runs/{_FOLDER}(?:/\d[0-9T]{{0,15}}(?=$|[^0-9A-Za-z_]))?"), f"runs/{RUN_TOKEN}"),
    ("folder_bare", re.compile(_FOLDER), RUN_TOKEN),
    ("dashed_ts", re.compile(rf"runs-{_FOLDER_DASHED}-{_TS}"), f"runs-{RUN_TOKEN}"),
    # a run folder cut short at the end of a line (the view's index cuts command lines at 110 characters)
    ("dashed_cut", re.compile(rf"runs-{_TASKS}[-_]base[-_][A-Za-z0-9._-]*$"), f"runs-{RUN_TOKEN}"),
    ("dashed", re.compile(rf"{_FOLDER_DASHED}(?:-{_TS})?"), RUN_TOKEN),
    ("folder_cut", re.compile(rf"runs/{_TASKS}_base_[A-Za-z0-9._/-]*$"), f"runs/{RUN_TOKEN}"),
    # the solver model where a run shows it ('--model <id>' in a process listing), and the three models' ids anywhere
    ("model_flag", re.compile(rf"(?<=--model )(?=\S*{_MODEL_WORD})\S+|(?<=--model=)(?=\S*{_MODEL_WORD})\S+"),
     MODEL_TOKEN),
    ("model_id", re.compile(r"(?i)\b(?:claude-opus-5-5|openai/gpt-6\.1-sol|gpt-6\.1-sol|z-ai/glm-5\.3-flash|"
                            r"glm-5\.3-flash)\b"), MODEL_TOKEN),
    # the harness's model settings ('--setenv ANTHROPIC_DEFAULT_OPUS_MODEL <id>'; set on the OpenRouter route only)
    ("model_env", re.compile(r"\bANTHROPIC_(?:DEFAULT_[A-Z]+_MODEL|MODEL|SMALL_FAST_MODEL)\b"), MODEL_ENV_TOKEN),
    ("profile", re.compile(r"claudecode_(?:default|guided|web)\b"), PROFILE_TOKEN),
)


def mask_line(line: str, timestamps: tuple[str, ...] = ()) -> str:
    for _name, pat, rep in MASK_RULES:
        line = pat.sub(rep, line)
    for t in timestamps:
        line = line.replace(t, TS_TOKEN)
    return line


def mask_text(text: str, timestamps: tuple[str, ...] = ()) -> str:
    """``text`` blinded line by line (the line count and every line break stay)."""
    return "\n".join(mask_line(ln, timestamps) for ln in text.split("\n"))
