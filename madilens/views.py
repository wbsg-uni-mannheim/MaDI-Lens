"""The trace view of a run: the agent's prompts, an index of its tool calls, then its messages and tool calls in order,
each call with its output, from the run's Claude Code stream (claude_stream.jsonl). The agent's thinking is never
read. Then the view is blinded (``blind_view``): the coders see the run under a neutral label, and no line names the
setting or the model that made the run.

Calls the agent issued together (before any of their outputs) stand one after another, each followed by its output; a
note names the calls of such a batch. The background tasks' ends and updates, a resumed session and a compaction of the
agent's context are shown at their places.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .blind import mask_line

FENCE = "~~~~"
TITLE = "# Trace of run {label}, without thinking"
HEAD_INDEX = "## Index of tool calls"
SOURCE_NOTE = ("(assistant text and tool_use blocks, user tool_result blocks; thinking blocks and system lines dropped, "
               "except the background tasks' ends and updates)")


# --------------------------------------------------------------------------------------------------------------------
# Values as the view prints them
# --------------------------------------------------------------------------------------------------------------------
_SURROGATE = re.compile("[\ud800-\udfff]")


def as_json(v: Any) -> str:
    """Compact JSON (a tool's input; a number or a missing value in a line)."""
    return json.dumps(v, ensure_ascii=False, separators=(",", ":")).replace("\x7f", "\\u007f")


def as_text(v: Any) -> str:
    """A value in a line: a string as it is, anything else as JSON ('null' for a missing value)."""
    return v if isinstance(v, str) else as_json(v)


def part(v: Any) -> str:
    """A string part of a line; a missing one is empty."""
    if v is None:
        return ""
    if not isinstance(v, str):
        raise TypeError(f"not a string: {v!r}")
    return v


def set_(v: Any) -> bool:
    """A value that is there (not missing, not false)."""
    return v is not None and v is not False


def one_line(v: Any) -> str:
    return re.sub(r"\r?\n", " / ", as_text(v))


def and_names(ns: list[Any]) -> str:
    xs = [as_text(n) for n in ns]
    return "".join(xs) if len(xs) <= 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def blocks_of(r: dict) -> list:
    c = (r.get("message") or {}).get("content")
    return c if isinstance(c, list) else []


# --------------------------------------------------------------------------------------------------------------------
# The view
# --------------------------------------------------------------------------------------------------------------------
def read_stream(path: Path) -> list[dict]:
    recs = []
    for ln in path.read_bytes().decode("utf-8").split("\n"):
        if ln.strip():
            recs.append(json.loads(ln))
    return [r for r in recs if not set_(r.get("isReplay"))]


def prompt_label(name: str) -> str:
    if name.startswith("claudecode_task_brief") and "-resume-" in name:
        return "first user message of the resumed session"
    if name.startswith("claudecode_task_brief"):
        return "first user message: the task brief in full"
    return "appended to the agent's system prompt"


def call_numbers(recs: list[dict]) -> dict[str, int]:
    num: dict[str, int] = {}
    n = 0
    for r in recs:
        if r.get("type") == "assistant":
            for b in blocks_of(r):
                if b.get("type") == "tool_use":
                    n += 1
                    num[b.get("id")] = n
    return num


def index_lines(recs: list[dict], num: dict[str, int]) -> list[str]:
    out = []
    for r in recs:
        if r.get("type") != "assistant":
            continue
        for b in blocks_of(r):
            if b.get("type") != "tool_use":
                continue
            inp = b.get("input") or {}
            if b.get("name") == "Bash":
                what = inp["command"].split("\n")[0][:110]
            else:
                what = next((v for v in (inp.get("file_path"), inp.get("query"), inp.get("url")) if set_(v)), "")
            out.append(f"- call {as_text(num.get(b.get('id')))}: {as_text(b.get('name'))} " + what)
    return out


def body_lines(recs: list[dict], num: dict[str, int]) -> list[str]:
    systems = [r for r in recs if r.get("type") == "system"]
    bg = {r.get("task_id") for r in systems if r.get("subtype") == "task_started" and r.get("is_backgrounded") is True}
    bg |= {r.get("task_id") for r in systems if r.get("subtype") == "task_updated"}
    tcall: dict[str, str] = {}
    for r in systems:
        if r.get("subtype") in ("task_started", "task_notification") and r.get("tool_use_id") is not None:
            tcall[r.get("task_id")] = r.get("tool_use_id")
    nstat: dict[str, list[str]] = {}
    for r in systems:
        if r.get("subtype") == "task_notification":
            nstat.setdefault(r.get("task_id"), []).append(as_text(r.get("status")))
    inits = [r for r in systems if r.get("subtype") == "init"]
    init1 = inits[0].get("uuid") if inits else None

    def call_of(t: Any) -> str:
        u = tcall.get(t)
        return f"call {num[u]}" if set_(u) and num.get(u) is not None else "an unknown call"

    def call_in(b: dict) -> str:
        name, inp = b.get("name"), b.get("input") or {}
        head = f"\n### [call {as_text(num.get(b.get('id')))}] {as_text(name)}\n"
        if name == "Bash":
            return head + FENCE + "\n" + part(inp.get("command")) + "\n" + FENCE
        if name == "Write":
            return head + "file: " + part(inp.get("file_path")) + "\n" + FENCE + "\n" + part(inp.get("content")) + \
                "\n" + FENCE
        if name == "Read":
            return head + "file: " + part(inp.get("file_path")) + " (offset " + as_json(inp.get("offset")) + \
                ", limit " + as_json(inp.get("limit")) + ")"
        return head + as_text(b.get("input"))

    def result_out(tr: dict) -> str:
        c = tr.get("content")
        if isinstance(c, str):
            text = c
        else:
            text = "\n".join(as_text(x.get("text")) if isinstance(x, dict) and set_(x.get("text")) else ""
                             for x in c)
        return (f"\n#### [output of call {as_text(num.get(tr.get('tool_use_id')))}]"
                + (" (error)" if set_(tr.get("is_error")) else "") + "\n" + FENCE + "\n" + text + "\n" + FENCE)

    def sysline(r: dict) -> list[str]:
        sub, t = r.get("subtype"), r.get("task_id")
        if sub == "task_notification" and t in bg:
            status = r.get("status") if set_(r.get("status")) else "no status"
            return [f"\n### [background task of {call_of(t)}] {as_text(status)}\n"
                    f"summary: {one_line(r.get('summary') if set_(r.get('summary')) else '')}\n"
                    f"output file: {one_line(r.get('output_file') if set_(r.get('output_file')) else '')}"]
        if sub == "task_updated" and t in bg:
            patch = r.get("patch") or {}
            what = ["moved to the background"] if patch.get("is_backgrounded") is True else []
            st = patch.get("status")
            if set_(st) and as_text(st) not in nstat.get(t, []):
                what.append("status " + as_text(st))
            return [f"\n### [background task of {call_of(t)}] " + "; ".join(what)] if what else []
        if sub == "init" and len(inits) > 1 and r.get("uuid") != init1:
            return ["\n### [the agent's session was resumed]"]
        if sub == "compact_boundary":
            trig = (r.get("compact_metadata") or {}).get("trigger")
            how = f" ({trig})" if trig in ("auto", "manual") else ""
            return [f"\n### [the agent's context was compacted here{how}: from here on the agent works from a summary "
                    f"of its earlier turns; the turns stay in this view]"]
        return []

    out: list[str] = []
    batch: list[dict] = []          # the agent's calls (and messages) since the last call whose outputs all came
    res: dict[str, str] = {}
    pending: list[str] = []
    notes: list[str] = []

    def busy() -> bool:
        return bool(pending) or bool(batch)

    def put(xs: list[str]) -> None:
        (notes if busy() else out).extend(xs)

    def flush() -> None:
        ns = [it["n"] for it in batch if it["k"] == "call"]
        for it in batch:
            if it["k"] == "text":
                out.append(it["s"])
                continue
            out.append(it["s"] + (f"\n(calls {and_names(ns)} were issued together, before any of their outputs; each "
                                  f"output follows its call here)" if len(ns) > 1 else ""))
            if set_(res.get(it["id"])):
                out.append(res[it["id"]])
        out.extend(notes)
        batch.clear()
        res.clear()
        notes.clear()

    for r in recs:
        kind = r.get("type")
        if kind == "assistant":
            for b in blocks_of(r):
                if b.get("type") == "text":
                    m = "\n### [agent message]\n" + part(b.get("text"))
                    if busy():
                        batch.append({"k": "text", "s": m})
                    else:
                        out.append(m)
                elif b.get("type") == "tool_use":
                    batch.append({"k": "call", "id": b.get("id"), "n": num.get(b.get("id")), "s": call_in(b)})
                    pending.append(b.get("id"))
        elif kind == "user":
            content = (r.get("message") or {}).get("content")
            for tr in content if isinstance(content, list) else []:
                if tr.get("type") != "tool_result":
                    continue
                if tr.get("tool_use_id") in pending:
                    res[tr.get("tool_use_id")] = result_out(tr)
                    pending[:] = [p for p in pending if p != tr.get("tool_use_id")]
                else:
                    put([result_out(tr)])
            if isinstance(content, str):
                ut = content
            else:
                ut = "\n".join(as_text(c.get("text")) if c.get("text") is not None else ""
                               for c in (content if isinstance(content, list) else []) if c.get("type") == "text")
            if ut:
                put(["\n### [message to the agent, not a tool result]\n" + "\n".join("> " + x for x in ut.split("\n"))])
            if not pending and batch:
                flush()
        elif kind == "system":
            put(sysline(r))
    if batch or notes:
        flush()
    return out


def view_text(task_dir: str | Path, title: str) -> str:
    """The view of the run whose task folder (holding claude_stream.jsonl and workspace/) is ``task_dir``, before
    blinding; the run folder (two levels up) holds the agent's prompts under prompts/."""
    t = str(task_dir)
    stream = f"{t}/claude_stream.jsonl"
    run = str(Path(t).parent.parent)
    recs = read_stream(Path(stream))
    num = call_numbers(recs)
    lines = [TITLE.format(label=title), "", f"Source: {stream} {SOURCE_NOTE}.", f"Final code and data: {t}/workspace/work/.",
             "", "## The agent's prompts", "", f"The stream does not hold them; these are the files frozen in {run}/prompts/."]
    text = "\n".join(lines) + "\n"
    for f in sorted(Path(run, "prompts").glob("claudecode_*.md"), key=lambda p: p.name.encode("utf-8")):
        text += f"\n### [{prompt_label(f.name)}] {run}/prompts/{f.name}\n{FENCE}\n"
        text += f.read_bytes().decode("utf-8") + f"{FENCE}\n"
    text += "\n## Index of tool calls (call number, tool, file or first command line)\n\n"
    text += "".join(s + "\n" for s in index_lines(recs, num))
    text += "\n## Messages and tool calls in order\n"
    text += "".join(s + "\n" for s in body_lines(recs, num))
    return _SURROGATE.sub("�", text)


# --------------------------------------------------------------------------------------------------------------------
# Blinding
# --------------------------------------------------------------------------------------------------------------------
STREAM_TOKEN = "<stream file>"
KIT_TOKEN = "<kit file>"
TITLE_LINE = re.compile(r"^# Trace of run (\S+), without thinking$")
SOURCE_LINE = re.compile(r"^Source: (\S+)/claude_stream\.jsonl " + re.escape(SOURCE_NOTE) + r"\.$")
SOURCE_TEXT = (f"Source: {{path}}/{STREAM_TOKEN} (the agent's text and tool calls, and the tool results; thinking and "
               f"system lines dropped, except the background tasks' ends and updates).")
PROMPT_HEADING = re.compile(r"^(### \[[^\]\n]+\] \S*/prompts/)claudecode_([A-Za-z0-9_.-]+)$")
PROMPT_TOKENS = ((re.compile(r"^task_brief.*-resume-.*\.md$"), "<resumed task brief file>"),
                 (re.compile(r"^task_brief.*\.md$"), "<task brief file>"),
                 (re.compile(r"^system_append.*\.md$"), "<system prompt file>"),
                 (re.compile(r".*"), "<prompt file>"))
# refs/kit.json as a cat prints it: '{', ' "kit": ...', one '"key": value' line per field, a line starting with '}'
KIT_OPEN = re.compile(r'^\s*"kit"\s*:')
KIT_FIELD = re.compile(r'^\s*"[A-Za-z0-9_]+"\s*:')


class BlindError(ValueError):
    pass


def head_lines(lines: list[str]) -> list[tuple[int, str]]:
    """The head lines the builder writes (before the index, outside the fences of the agent's prompts)."""
    end = next((i for i, ln in enumerate(lines) if ln.startswith(HEAD_INDEX)), len(lines))
    out, fence = [], False
    for i, ln in enumerate(lines[:end]):
        if ln == FENCE:
            fence = not fence
            continue
        if not fence:
            out.append((i, ln))
    return out


def blind_kit(lines: list[str]) -> None:
    """Every copy of the run's kit file (refs/kit.json, which names the setting) in ``lines``: each of its lines
    becomes '<kit file>' (on the closing line only the '}': the rest belongs to the next file a cat printed)."""
    i = 0
    while i < len(lines):
        if lines[i].strip() == "{" and i + 1 < len(lines) and KIT_OPEN.match(lines[i + 1]):
            j = i + 1
            while j < len(lines) and KIT_FIELD.match(lines[j]):
                j += 1
            if j >= len(lines) or not lines[j].startswith("}") or j - i > 40:
                raise BlindError(f"a kit block at line {i + 1} does not close like refs/kit.json")
            for k in range(i, j):
                lines[k] = KIT_TOKEN
            lines[j] = KIT_TOKEN + lines[j][1:]
            i = j + 1
        else:
            i += 1


def blind_view(text: str, label: str, timestamps: tuple[str, ...] = ()) -> str:
    """The view as the coders read it: every line blinded (``blind.mask_line``), the title with the run's ``label``,
    the stream file and the prompt files in neutral words, the kit file's lines replaced. The line count stays."""
    lines = [mask_line(ln, timestamps) for ln in text.split("\n")]
    if not lines or not TITLE_LINE.match(lines[0]):
        raise BlindError("line 1 is not the view's title")
    lines[0] = TITLE.format(label=label)
    s = SOURCE_LINE.match(lines[2] if len(lines) > 2 else "")
    if not s:
        raise BlindError("line 3 is not the view's source line")
    lines[2] = SOURCE_TEXT.format(path=s.group(1))
    for i, ln in head_lines(lines):
        p = PROMPT_HEADING.match(ln)
        if p:
            lines[i] = p.group(1) + next(tok for rx, tok in PROMPT_TOKENS if rx.match(p.group(2)))
    blind_kit(lines)
    return "\n".join(lines)


def build_view(task_dir: str | Path, label: str, timestamps: tuple[str, ...] = ()) -> str:
    return blind_view(view_text(task_dir, label), label, timestamps)
