"""The final-files block of a run: the files of workspace/work/ and workspace/submission/ as the run left them. Code,
Markdown, the schema mapping and small files follow in full, each line numbered; every other file gets one line of
facts (size, rows and header of a CSV, the shape of a JSON file)."""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .blind import mask_text
from .texts import Prompts, fill

TOPS = ("work", "submission")
SKIP_DIRS = {"pylibs", "bin", "__pycache__", ".git", ".ipynb_checkpoints"}
CODE_EXT = {".py", ".sh", ".sql", ".r", ".yaml", ".yml", ".toml", ".cfg", ".ini"}
MD_EXT = {".md"}
FULL_ALWAYS = {"submission/sm_mapping.csv"}
SMALL_MAX_CHARS = 2000
BINARY_EXT = {".npz", ".npy", ".pkl", ".pickle", ".joblib", ".parquet", ".feather", ".pt", ".pth", ".bin", ".h5",
              ".zip", ".gz", ".bz2", ".xz", ".safetensors"}
CSV_EXT = {".csv", ".tsv"}
JSON_EXT = {".json"}
HEADER_MAX_CHARS = 300
JSON_VALUE_COUNTS_MAX = 5


@dataclass
class Entry:
    rel: str                       # relative to the workspace: work/..., submission/...
    kind: str = "file"             # full, facts, pointer (the same bytes as a file shown) or symlink
    path: Path | None = None
    size: int | None = None
    sha256: str | None = None
    text: str | None = None
    lines: int | None = None       # line count (None for a binary file)
    facts: str = ""
    group: int = 9                 # order of the files in full: 0 rebuild.sh, 1 code, 2 Markdown, 3 mapping, 4 small


@dataclass
class FilesBlock:
    text: str
    entries: list[Entry]

    def line_counts(self) -> dict[str, int | None]:
        return {e.rel: e.lines for e in self.entries if e.kind in ("full", "facts", "pointer")}


def line_count(data: bytes) -> int:
    return 0 if not data else data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def json_type(v: Any) -> str:
    if isinstance(v, dict):
        return "object"
    if isinstance(v, list):
        return "list"
    if isinstance(v, str):
        return "string"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    return "null"


def json_shape(obj: Any) -> str:
    if isinstance(obj, list):
        s = f"JSON list of {len(obj):,} items"
        return s + (f", the first {'an' if json_type(obj[0])[0] in 'aeiou' else 'a'} {json_type(obj[0])}" if obj else "")
    if isinstance(obj, dict):
        s = f"JSON object of {len(obj):,} keys"
        if not obj:
            return s
        k0 = next(iter(obj))
        types = sorted({json_type(v) for v in obj.values()})
        s += f", the first key {json.dumps(k0, ensure_ascii=False)[:80]}, values {' / '.join(types)}"
        vals = list(obj.values())
        if all(not isinstance(v, (dict, list)) for v in vals):
            counts = Counter(json.dumps(v, ensure_ascii=False) for v in vals)
            if len(counts) <= JSON_VALUE_COUNTS_MAX:
                s += "; value counts " + ", ".join(f"{k[:40]}: {n:,}" for k, n in sorted(counts.items()))
        return s
    return f"JSON {json_type(obj)}"


def facts_of(e: Entry, data: bytes) -> str:
    ext = Path(e.rel).suffix.lower()
    size = f"{e.size:,} bytes"
    if ext in CSV_EXT:
        rows = max(0, line_count(data) - 1)
        head = data.split(b"\n", 1)[0].decode("utf-8", "replace").rstrip("\r")
        head = head if len(head) <= HEADER_MAX_CHARS else head[:HEADER_MAX_CHARS] + " [...]"
        return f"{size}; CSV, {rows:,} data rows; header: {head}"
    if ext in JSON_EXT:
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return f"{size}; JSON that does not parse"
        return f"{size}; {json_shape(obj)}"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return f"{size}; not UTF-8 text, not shown"
    return f"{size}; text, {line_count(data):,} lines"


def group_of(e: Entry, chars: int) -> int | None:
    """The file's group when it is shown in full, else None."""
    ext = Path(e.rel).suffix.lower()
    if e.rel == "work/rebuild.sh":
        return 0
    if ext in CODE_EXT:
        return 1
    if ext in MD_EXT:
        return 2
    if e.rel in FULL_ALWAYS:
        return 3
    if chars <= SMALL_MAX_CHARS:
        return 4
    return None


def list_workspace(ws: Path) -> list[Entry]:
    """Every file under workspace/work and workspace/submission (the skipped folders left out; symbolic links listed,
    not followed)."""
    out: list[Entry] = []
    for top in TOPS:
        base = ws / top
        if base.is_symlink():
            out.append(Entry(rel=top, kind="symlink", facts="a symbolic link, not followed"))
            continue
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            here = Path(dirpath)
            keep = []
            for d in sorted(dirnames):
                if d in SKIP_DIRS:
                    continue
                if (here / d).is_symlink():
                    out.append(Entry(rel=(here / d).relative_to(ws).as_posix(), kind="symlink",
                                     facts="a symbolic link, not followed"))
                    continue
                keep.append(d)
            dirnames[:] = keep
            for f in sorted(filenames):
                full = here / f
                rel = full.relative_to(ws).as_posix()
                if full.is_symlink():
                    out.append(Entry(rel=rel, kind="symlink", facts="a symbolic link, not followed"))
                    continue
                out.append(Entry(rel=rel, path=full, size=full.stat().st_size))
    return out


def files_block(ws: str | Path, prompts: Prompts, timestamps: tuple[str, ...] = ()) -> FilesBlock:
    """The block of the run whose workspace is ``ws``, blinded (``blind.mask_text`` with the runs' ``timestamps``)."""
    entries = list_workspace(Path(ws))
    order_top = {t: i for i, t in enumerate(TOPS)}

    def order(e: Entry) -> tuple:
        return (e.group, order_top.get(e.rel.split("/", 1)[0], 9), e.rel)

    for e in entries:
        if e.kind != "file":
            continue
        ext = Path(e.rel).suffix.lower()
        if ext in BINARY_EXT:
            e.kind, e.facts = "facts", f"{e.size:,} bytes; binary ({ext}), not opened"
            continue
        data = e.path.read_bytes()
        e.sha256, e.lines = hashlib.sha256(data).hexdigest(), line_count(data)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        g = group_of(e, len(text)) if text is not None else None
        if g is not None:
            e.kind, e.text, e.group = "full", text, g
        else:
            e.kind, e.facts = "facts", facts_of(e, data)
    seen: dict[str, str] = {}
    for e in sorted((x for x in entries if x.sha256), key=lambda x: (0 if x.kind == "full" else 1, *order(x))):
        if e.sha256 in seen:
            e.kind, e.text = "pointer", None
            e.facts = f"{e.size:,} bytes; the same bytes as {seen[e.sha256]} (shown once)"
        else:
            seen[e.sha256] = e.rel
    full = sorted((e for e in entries if e.kind == "full"), key=order)
    facts = sorted((e for e in entries if e.kind != "full"), key=lambda x: x.rel)
    head, facts_head = prompts.text("files_head").split("\n")[:2]
    parts = [fill(head, n_files=len(entries), n_full=len(full), n_facts=len(facts))]
    for e in full:
        body = e.text.split("\n")
        if e.text.endswith("\n"):
            body = body[:-1]
        n = len(body)
        parts.append(f"<<<FILE {e.rel} ({n} line{'' if n == 1 else 's'})>>>")
        parts.extend(f"{i:>4} {ln}" for i, ln in enumerate(body, 1))
        parts.append(f"<<<END FILE {e.rel}>>>")
    parts.append(facts_head)
    parts.extend(f"{e.rel}: {e.facts}" for e in facts)
    return FilesBlock(text=mask_text("\n".join(parts), timestamps), entries=entries)
