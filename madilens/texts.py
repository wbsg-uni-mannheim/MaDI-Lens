"""The prompt files of the coders: plain texts with ``{{name}}`` placeholders, some split into ``@@ key`` blocks."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

PLACEHOLDER = re.compile(r"\{\{([a-z_][a-z0-9_]*)\}\}")
BLOCK_LINE = re.compile(r"^@@ (\S+)\s*$")

# Each text by its name in the code and its file in prompts/coders/: the main prompts at the top, the checklists and
# the smaller parts of the requests in subfolders.
FILES = {
    "system": "system_prompt.md",
    "request": "user_message.md",
    "task_fm1": "stage_1_final_pipeline.md",
    "task_fm2": "stage_1_self_review.md",
    "task_cm": "stage_2_creation_process.md",
    "check_cut": "checklists/segmentation.md",
    "check_cut_1_schema_matching": "checklists/segmentation_1_schema_matching.md",
    "check_cut_2_normalization": "checklists/segmentation_2_normalization.md",
    "check_cut_3_blocking": "checklists/segmentation_3_blocking.md",
    "check_cut_4_entity_matching": "checklists/segmentation_4_entity_matching.md",
    "check_cut_5_data_fusion": "checklists/segmentation_5_data_fusion.md",
    "check_family": "checklists/technique.md",
    "check_r7": "checklists/written_decision_logic.md",
    "check_norecord": "checklists/no_functional_unit.md",
    "context": "parts/earlier_answer.md",
    "trace_heads": "parts/trace_view_heads.md",
    "files_head": "parts/final_files_head.md",
    "examples": "parts/worked_examples.md",
    "corrective": "parts/corrective_turn.md",
}
SETTINGS = "parts/settings.json"   # the trace cut and the kinds of checklist items per phase (pipeline.Settings)


class TextError(ValueError):
    pass


def fill(template: str, **values: Any) -> str:
    """``template`` with every ``{{name}}`` replaced by ``values[name]`` (JSON braces stay); a placeholder without a
    value is an error."""
    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise TextError(f"placeholder {{{{{key}}}}} has no value")
        return str(values[key])
    return PLACEHOLDER.sub(sub, template)


def split_blocks(text: str) -> dict[str, str]:
    """The ``@@ key`` blocks of a text, each stripped."""
    out: dict[str, list[str]] = {}
    cur = None
    for ln in text.split("\n"):
        m = BLOCK_LINE.match(ln)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return {k: "\n".join(v).strip() for k, v in out.items()}


class Prompts:
    """The prompt folder (``prompts/coders/``), its files as in ``FILES``."""

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self._cache: dict[str, str] = {}

    def text(self, name: str) -> str:
        """The text of the file ``FILES[name]``, stripped."""
        if name not in self._cache:
            self._cache[name] = (self.folder / FILES[name]).read_text(encoding="utf-8").strip()
        return self._cache[name]

    def template(self, name: str) -> str:
        """The file's text as a message template: stripped, ending in one newline."""
        return self.text(name) + "\n"

    def blocks(self, name: str) -> dict[str, str]:
        return split_blocks(self.text(name))
