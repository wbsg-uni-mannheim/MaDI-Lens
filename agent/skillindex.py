"""Skill frontmatter and the generated skills/INDEX.md.

Every SKILL.md opens with YAML-style frontmatter:

    ---
    name: schema-matching
    kind: knowledge          # capability | knowledge
    description: one line, shown in the index in the system prompt
    ---

The index the agent sees is GENERATED from these blocks, so the description that advertises a skill lives inside
the skill file and cannot drift. The workspace's INDEX.md is generated at build time from the skills present.
"""

from __future__ import annotations

import re
from pathlib import Path

REQUIRED_KEYS = ("name", "kind", "description")


def strip_blocks(text: str, name: str, enabled: bool) -> str:
    """Setting-aware prompt text: spans wrapped in
    ``<!-- <name>-start -->``/``<!-- <name>-end -->`` are removed when the
    corresponding capability is disabled; when enabled only the marker
    comments are dropped. A prompt never advertises a capability the
    setting does not have."""
    if enabled:
        return re.sub(rf"<!-- {name}-(start|end) -->\n?", "", text)
    return re.sub(rf"<!-- {name}-start -->\n?.*?<!-- {name}-end -->\n?",
                  "", text, flags=re.S)


KINDS = ("capability", "knowledge")

_HEADER = """# Skills index

Each skill is a file `skills/<name>/SKILL.md`. Read the relevant one
BEFORE you start or revise a stage — the knowledge skills carry method
choices, failure modes, and iteration recipes; the capability skills carry
the exact tool protocols. You do not need to read them all up front; pull
the one you need when you need it.
"""

_SECTION_TITLES = {
    "capability": "## Capabilities (how to use your tools)",
    "knowledge": "## Pipeline-step knowledge (what to do and why, per stage)",
}


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """(frontmatter dict, body). Raises ValueError on a malformed block —
    a skill without valid frontmatter must fail CI, not ship silently."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md must open with a '---' frontmatter block")
    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            body = "\n".join(lines[i + 1:]).lstrip("\n")
            missing = [k for k in REQUIRED_KEYS if k not in meta]
            if missing:
                raise ValueError(f"frontmatter missing {missing}")
            if meta["kind"] not in KINDS:
                raise ValueError(f"kind must be one of {KINDS}, "
                                 f"got {meta['kind']!r}")
            return meta, body
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith(" "):
            meta[key.strip()] = value.strip()
    raise ValueError("frontmatter never closed with '---'")


def read_skill_meta(skill_md: Path) -> dict:
    meta, _ = parse_frontmatter(skill_md.read_text())
    if meta["name"] != skill_md.parent.name:
        raise ValueError(
            f"{skill_md}: frontmatter name {meta['name']!r} != dir name "
            f"{skill_md.parent.name!r}")
    return meta


def render_index(skills_dir: Path) -> str:
    """The INDEX.md content for the skills actually present in the dir."""
    metas = [read_skill_meta(p) for p in sorted(skills_dir.glob("*/SKILL.md"))]
    parts = [_HEADER]
    for kind in KINDS:
        entries = [m for m in metas if m["kind"] == kind]
        if not entries:
            continue
        parts.append(_SECTION_TITLES[kind])
        for m in entries:
            parts.append(f"- **{m['name']}** — {m['description']}")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"
