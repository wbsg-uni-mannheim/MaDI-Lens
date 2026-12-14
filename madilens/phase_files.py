"""The five phase files the coders receive, made from the two texts of the annotation schema: ``schema.md`` (the
method types of every phase and the classification rules) and ``level4.md`` (the detailed coding rules, one section
per phase). A phase file holds the phase's part of ``schema.md``, the rules for all phases and of every phase, the
level-4 intro and the phase's level-4 section, the level-4 rules of other sections it cites, and an index of all
method families. Headings give the line ranges in ``schema.md`` (the "master" of the coder prompts) for citing."""
from __future__ import annotations

import re
from pathlib import Path

PHASES = [("1_schema_matching.md", "1. Schema matching", "", ""),
          ("2_normalization.md", "2. Normalization", "2. Normalization", "2"),
          ("3_blocking.md", "3. Blocking", "3. Blocking", "3"),
          ("4_entity_matching.md", "4. Entity matching", "4. Entity matching", "4"),
          ("5_data_fusion.md", "5. Data fusion", "5. Data fusion", "5")]   # (file, schema section, level-4 section,
#                                                                              number of the phase's own section)
L4_SECTION = re.compile(r"^[2-5]\. [A-Z]")
HEADER = ("This file holds one part of the method schema for coders: the method types of the phase, the rules for all "
          "phases and the additional rules of every phase (N, B, E, D), level 4 for the phase with the level-4 rules "
          "of other sections it cites as 'section N, rule M', and an index of all method families. Entries and rules "
          "keep the master's numbers; section headings give the master's line ranges for citing.")
RULES_ALL = "Classification rules (for all phases)"
PHASE_RULES = ("Additional classification rules for normalization", "Additional classification rules for blocking",
               "Additional classification rules for entity matching", "Additional classification rules for data fusion")


def md_section(md: list[str], head: str) -> tuple[list[str], int, int]:
    """The lines of the section '### <head>...' of schema.md (to the next '### '), with its first and last line."""
    start = next(k for k, ln in enumerate(md) if ln.startswith(f"### {head}"))
    end = next((k for k in range(start + 1, len(md)) if md[k].startswith("### ")), len(md))
    return md[start:end], start + 1, end


def l4_intro(l4: list[str]) -> list[str]:
    return l4[:next(k for k, ln in enumerate(l4) if L4_SECTION.match(ln))]


def l4_section(l4: list[str], head: str) -> list[str]:
    start = next(k for k, ln in enumerate(l4) if ln.startswith(head))
    end = next((k for k in range(start + 1, len(l4)) if L4_SECTION.match(l4[k])), len(l4))
    return l4[start:end]


def l4_rule(l4: list[str], s: str, r: str) -> list[str]:
    """Rule ``r`` of level-4 section ``s``: its line and the lines below it up to the next rule or heading."""
    out, insec, p = [], False, False
    for ln in l4:
        if re.match(rf"^{s}\. [A-Z]", ln):
            insec = True
            continue
        if insec and re.match(r"^[1-5]\. [A-Z]", ln):
            insec = False
        if insec and p and re.match(r"^([0-9]+ |[A-Z])", ln):
            break
        if insec and ln.startswith(f"{r} "):
            p = True
        if insec and p:
            out.append(ln)
    return out


def l4_name(l4: list[str], s: str) -> str:
    return next(ln for ln in l4 if re.match(rf"^{s}\. [A-Z]", ln))


def family_index(md: list[str]) -> list[str]:
    """The names of all method families of all phases."""
    out = ["### Index of all method families (names only; the full text is in the file of each phase)", ""]
    for p in ("1. Schema matching", "2. Normalization", "3. Blocking", "4. Entity matching", "5. Data fusion"):
        out += [f"- **{p}**", ""]
        sec, _a, _b = md_section(md, p)
        m = False
        for ln in sec:
            if re.match(r"^#### [0-9]\.1 ", ln):
                m = True
                continue
            if ln.startswith("#### "):
                m = False
            if m and re.match(r"^ *- \*\*[0-9]", ln):
                ind = re.match(r"^ *", ln).group(0)
                s = re.sub(r"^ *- \*\*", "", ln)
                if re.match(r"^[0-9.]+\*\* ", s):
                    n = re.sub(r"\*\*.*$", "", s)
                    t = re.sub(r"^[0-9.]+\*\* ", "", s)
                    t = re.sub(r" \(.*$|[,:;.] .*$", "", t, count=1)
                    s = f"{n} {t}"
                else:
                    s = re.sub(r":\*\*.*$", "", s, count=1)
                    s = re.sub(r"\*\*.*$", "", s, count=1)
                out.append(f"  {ind}- {s}")
    return out


def phase_file(md: list[str], l4: list[str], title: str, l4_head: str, own: str) -> str:
    """The phase file of the phase ``title``."""
    out = ["<!-- Generated from schema.md and level4.md (annotation_schema/); edit those and generate again. -->", "",
           f"# Phase file: {title}", "", HEADER, ""]
    for h in (title, RULES_ALL, *PHASE_RULES):
        sec, a, b = md_section(md, h)
        out += [f"<!-- master lines {a}-{b} -->", *sec, ""]
    out += ["### Level 4 for this phase (from level4.md)", ""]
    if l4_head:
        out += [*l4_intro(l4), *l4_section(l4, l4_head)]
    else:
        out += ["Level 4 has no section for this phase; the rules above and the level-4 intro below apply.", "",
                *l4_intro(l4)]
    out.append("")
    cited = sorted({(m.group(1), m.group(2))
                    for m in re.finditer(r"section ([0-9]), rule ([0-9]+)", "\n".join(out))})
    for s, r in cited:
        if s != own:
            out += [f"#### Level 4, {l4_name(l4, s)}, rule {r} (cited above)", "", *l4_rule(l4, s, r), ""]
    out += family_index(md)
    return "\n".join(out) + "\n"


def lines_of(path: Path) -> list[str]:
    """The file's lines as written (no newline translation; a final newline ends the last line)."""
    lines = path.read_bytes().decode("utf-8").split("\n")
    return lines[:-1] if lines and lines[-1] == "" else lines


def write_all(schema_dir: str | Path, out: str | Path | None = None) -> list[Path]:
    """Write the five phase files from ``<schema_dir>/schema.md`` and ``level4.md`` into ``out`` (default
    ``<schema_dir>/phase_files``)."""
    schema_dir = Path(schema_dir)
    md, l4 = lines_of(schema_dir / "schema.md"), lines_of(schema_dir / "level4.md")
    folder = Path(out) if out else schema_dir / "phase_files"
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name, title, l4_head, own in PHASES:
        f = folder / name
        f.write_bytes(phase_file(md, l4, title, l4_head, own).encode("utf-8"))
        written.append(f)
    return written
