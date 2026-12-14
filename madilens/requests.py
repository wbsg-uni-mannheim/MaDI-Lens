"""The coders' requests: for one run and phase, the lists fm1 (final methods, pass 1), fm2 (their review, pass 2) and
cm (creation methods).

A request is a system message (the coding instructions) and a user message: the run's trace view (for fm1 and fm2 the
cut of the calls that show what the task gives and which skills the agent read; for cm the whole view), the run's
final files, the phase file, the coder's own earlier answer where the list builds on one, and the task.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from .texts import Prompts, fill

LIST_NAMES = {"fm1": "final_methods", "fm2": "final_methods", "cm": "creation_methods"}
TRACE_KIND = {"fm1": "CUT OF THE TRACE VIEW", "fm2": "CUT OF THE TRACE VIEW", "cm": "TRACE VIEW"}
ANSWER_MARK = "ANSWER. ONE JSON object"
EXAMPLES_FM = {"2_normalization": ("W1", "W3"), "5_data_fusion": ("W2", "W3")}
EXAMPLES_FM_DEFAULT = ("W3",)
STEPS_KINDS = ("own", "pair", "none")


# --------------------------------------------------------------------------------------------------------------------
# The trace view
# --------------------------------------------------------------------------------------------------------------------
CALL_HEAD = re.compile(r"^### \[call (\d+)\] ")
OUT_HEAD = re.compile(r"^#### \[output of call (\d+)\](?: \(error\))?$")
MSG_HEAD = "### [agent message]"
HEAD_END = "## Messages and tool calls in order"
FENCE = "~~~~"


class ViewError(ValueError):
    pass


@dataclass
class Block:
    kind: str                      # call or message
    call: int                      # the call's number; for a message the last call before it (0 before call 1)
    start: int                     # index of the block's first line
    end: int                       # index after the block's last line
    input_lines: list[str] = field(default_factory=list)
    output_lines: list[str] = field(default_factory=list)
    has_output: bool = False

    @property
    def input_text(self) -> str:
        return "\n".join(self.input_lines)


@dataclass
class View:
    lines: list[str]               # the view as the coders read it: output lines numbered, messages marked
    head_end: int                  # index of the first block (the head is lines[:head_end])
    blocks: list[Block]

    @property
    def calls(self) -> dict[int, Block]:
        return {b.call: b for b in self.blocks if b.kind == "call"}

    @property
    def n_calls(self) -> int:
        return len(self.calls)

    def message_after(self) -> list[int]:
        return [b.call for b in self.blocks if b.kind == "message"]


def parse_view(text: str) -> View:
    """The blocks of a trace view, and its lines as the coders read them: each output line numbered within its call
    ('  12| ...'), each agent message marked with the call before it."""
    lines = text.split("\n")
    out: list[str] = []
    blocks: list[Block] = []
    state, head_fence, head_end, last_call, k = "head", False, -1, 0, 0
    cur: Block | None = None

    def close(i: int) -> None:
        nonlocal cur
        if cur is not None:
            cur.end = i
            blocks.append(cur)
            cur = None

    i = 0
    while i < len(lines):
        ln = lines[i]
        if state == "head":
            out.append(ln)
            if ln == FENCE:
                head_fence = not head_fence
            elif ln == HEAD_END and not head_fence:
                state = "body"
            i += 1
            continue
        if state == "in_output":
            if ln == FENCE:
                state = "body"
                out.append(ln)
            else:
                k += 1
                if cur is not None:
                    cur.output_lines.append(ln)
                out.append(f"{k:>4}| {ln}")
            i += 1
            continue
        if state == "await_out_fence":
            if ln != FENCE:
                raise ViewError(f"line {i + 1}: an output header without its fence")
            out.append(ln)
            state, k = "in_output", 0
            i += 1
            continue
        if state == "in_input_fence":
            out.append(ln)
            if ln == FENCE:
                state = "after_input"
            elif cur is not None:
                cur.input_lines.append(ln)
            i += 1
            continue
        if state in ("call_start", "after_file"):
            if ln == FENCE:
                out.append(ln)
                state = "in_input_fence"
                i += 1
                continue
            if state == "call_start" and ln.startswith("file: "):
                out.append(ln)
                if cur is not None:
                    cur.input_lines.append(ln)
                state = "after_file"
                i += 1
                continue
            state = "body"                 # no fence: the line is read again as a body line
            continue
        m = CALL_HEAD.match(ln)
        if (m or ln == MSG_HEAD) and head_end < 0:
            head_end = i
        if m:
            close(i)
            last_call = int(m.group(1))
            cur = Block(kind="call", call=last_call, start=i, end=i)
            out.append(ln)
            state = "call_start"
            i += 1
            continue
        if ln == MSG_HEAD:
            close(i)
            cur = Block(kind="message", call=last_call, start=i, end=i)
            out.append(f"{MSG_HEAD} (after call {last_call})")
            state = "body"
            i += 1
            continue
        mo = OUT_HEAD.match(ln)
        if mo:
            if cur is None or cur.kind != "call" or cur.call != int(mo.group(1)) or cur.has_output:
                raise ViewError(f"line {i + 1}: the output of call {mo.group(1)} does not follow its call")
            cur.has_output = True
            out.append(ln)
            state = "await_out_fence"
            i += 1
            continue
        if state == "after_input":
            state = "body"
        out.append(ln)
        if cur is not None and cur.kind == "call" and not cur.has_output:
            cur.input_lines.append(ln)
        i += 1
    if state in ("in_output", "await_out_fence", "in_input_fence"):
        raise ViewError(f"the view ends inside a fence ({state})")
    if head_end < 0:
        raise ViewError(f"no line {HEAD_END!r} with calls after it")
    close(len(lines))
    nums = [b.call for b in blocks if b.kind == "call"]
    if nums != list(range(1, len(nums) + 1)):
        raise ViewError(f"the calls are not numbered 1..{len(nums)} in order")
    return View(lines=out, head_end=head_end, blocks=blocks)


def calls_text(nums: list[int]) -> str:
    """'1-3, 21-23, 34, 42, 43' (runs of three or more as a range)."""
    xs = sorted(set(int(x) for x in nums))
    out, i = [], 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{xs[i]}-{xs[j]}")
        else:
            out += [str(x) for x in xs[i:j + 1]]
        i = j + 1
    return ", ".join(out)


def and_list(items: list[str]) -> str:
    items = [str(x) for x in items]
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else "".join(items)


def method_cut(view: View, given: list[str], skills: list[str]) -> tuple[list[int], bool]:
    """The calls of the final-methods cut: each call whose input names a file the task gives or a skill or an install;
    and whether one names a skill or an install."""
    g = [n for n, b in sorted(view.calls.items()) if any(x in b.input_text for x in given)]
    s = [n for n, b in sorted(view.calls.items()) if any(x in b.input_text for x in skills)]
    return sorted(set(g) | set(s)), bool(s)


def render_whole(view: View, header: str) -> str:
    return header + "\n" + "\n".join(view.lines)


def render_cut(view: View, calls: list[int], header: str) -> str:
    keep = set(calls)
    parts = list(view.lines[:view.head_end])
    for b in view.blocks:
        if b.kind == "call" and b.call in keep:
            parts += view.lines[b.start:b.end]
    return header + "\n" + "\n".join(parts)


# --------------------------------------------------------------------------------------------------------------------
# Phase files
# --------------------------------------------------------------------------------------------------------------------
MASTER_TOKEN = re.compile(r"\[master @([A-Za-z0-9.]+)\]")
MASTER_MARK = re.compile(r"^<!-- master lines (\d+)-(\d+) -->\s*$")


def phase_heading(text: str, name: str) -> str:
    m = re.search(r"^# Phase file: (.+)$", text, re.M)
    return m.group(1).strip() if m else name


SECTION = re.compile(r"^#### (\d)\.(\d) ")
LABEL = re.compile(r"^\s*- \*\*(\d+(?:\.\d+)*)(?: ([^*]*?))?:?\*\*\s*(.*)$")


def families_of(phase_text: str) -> dict[str, int]:
    """Family number -> paradigm of the phase file's methods section ('#### <phase>.1'): a family's paradigm is its
    group's number (in entity matching, group 4, filtering and clustering, is paradigm 1)."""
    m = re.search(r"^# Phase file: (.+)$", phase_text, re.M)
    mn = re.match(r"\s*(\d)", m.group(1).strip()) if m else None
    num = int(mn.group(1)) if mn else None
    out: dict[str, int] = {}
    methods = False
    for ln in phase_text.splitlines():
        if ln.startswith("#"):
            ms = SECTION.match(ln)
            methods = bool(ms and num is not None and int(ms.group(1)) == num and ms.group(2) == "1")
            continue
        ml = LABEL.match(ln) if methods else None
        if ml and "." in ml.group(1):
            group = int(ml.group(1).split(".")[0])
            out[ml.group(1)] = 1 if (num == 4 and group == 4) else group
    return out


def master_line_of(phase_text: str, rule: str) -> int | None:
    """The schema line of a rule or family (R1, D7, 4.9) in a phase file: its first '- **<rule> ' line after a
    '<!-- master lines a-b -->' mark, at a + its offset after the mark - 1; None when the file has none."""
    pat = re.compile(rf"^\s*- \*\*{re.escape(rule)}[ :]")
    mark: tuple[int, int, int] | None = None
    for i, ln in enumerate(phase_text.split("\n")):
        m = MASTER_MARK.match(ln)
        if m:
            mark = (int(m.group(1)), int(m.group(2)), i)
            continue
        if mark is not None and pat.match(ln):
            n = mark[0] + (i - mark[2] - 1)
            return n if n <= mark[1] else None
    return None


def resolve_master_refs(text: str, phase_text: str) -> str:
    """``text`` with every '[master @<rule>]' replaced by '[master N]', N the rule's schema line (a rule the phase file
    does not hold keeps its token)."""
    def rep(m: re.Match) -> str:
        n = master_line_of(phase_text, m.group(1))
        return f"[master {n}]" if n is not None else m.group(0)
    return MASTER_TOKEN.sub(rep, text)


# --------------------------------------------------------------------------------------------------------------------
# A coder's earlier answer as context
# --------------------------------------------------------------------------------------------------------------------
def where_text(ranges: list[dict] | None) -> list[str]:
    out = []
    for r in ranges or []:
        if isinstance(r, dict) and r.get("file"):
            lo, hi = r.get("from"), r.get("to")
            out.append(f"{r['file']}:{lo}-{hi}" if lo is not None and hi is not None and hi != lo else
                       f"{r['file']}:{lo}" if lo is not None else str(r["file"]))
    return out


def compact_step(rec: dict) -> str:
    return json.dumps({"id": rec.get("id"), "where": where_text(rec.get("where")),
                       "function": rec.get("function") or [], "attributes": rec.get("attributes") or [],
                       "family": rec.get("family"), "paradigm": rec.get("paradigm"), "does": rec.get("does") or ""},
                      ensure_ascii=False)


# --------------------------------------------------------------------------------------------------------------------
# The requests
# --------------------------------------------------------------------------------------------------------------------
def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class RunInput:
    """A run as the coders see it: its label, its trace view and its final-files block."""
    run: str
    label: str
    view: View
    view_sha256: str
    files: str
    file_lines: dict[str, int | None] = field(default_factory=dict)   # line count per file of the block

    @classmethod
    def of(cls, run: str, label: str, view_text: str, files_text: str,
           file_lines: dict[str, int | None] | None = None) -> "RunInput":
        return cls(run=run, label=label, view=parse_view(view_text), view_sha256=sha256(view_text),
                   files=files_text, file_lines=dict(file_lines or {}))


@dataclass
class Request:
    run: str
    phase: str
    list: str                      # fm1, fm2 or cm
    label: str                     # the run's label in the request
    system: str
    user: str
    n_calls: int
    message_calls: list[int]
    cut_calls: list[int] | None    # fm1 and fm2: the calls of the cut
    file_lines: dict[str, int | None]
    context_kind: str | None = None          # cm: own, pair or none
    context_pass: int | None = None          # cm with own steps: the pass they come from
    context_records: list[dict] = field(default_factory=list)
    pass1_records: list[dict] = field(default_factory=list)       # fm2: the coder's pass-1 records
    families: dict[str, int] = field(default_factory=dict)        # the phase file's families and their paradigms
    kinds: list[str] = field(default_factory=list)                # the phase's step kinds (fm2's review)
    inputs: dict[str, str] = field(default_factory=dict)          # sha256 of the request and its parts

    @property
    def unit(self) -> str:
        return f"{self.run}/{self.phase}"

    @property
    def list_name(self) -> str:
        return LIST_NAMES[self.list]

    def messages(self) -> list[dict]:
        return [{"role": "system", "content": self.system}, {"role": "user", "content": self.user}]


class Builder:
    """The requests of the phases of a set of runs, from one prompt folder and the phase files."""

    def __init__(self, prompts: Prompts, phase_texts: dict[str, str], given: list[str], skills: list[str],
                 kinds: dict[str, list[str]]):
        self.p = prompts
        self.phase_texts = phase_texts
        self.given, self.skills, self.kinds = list(given), list(skills), kinds
        self.system = prompts.template("system")
        self.user_t = prompts.template("request")
        self.heads = prompts.blocks("trace_heads")
        self.context = prompts.blocks("context")
        self.examples = prompts.blocks("examples")
        self.norecord = prompts.blocks("check_norecord")

    # the parts of the task
    def checklist_fm(self, phase: str) -> str:
        return "\n".join([self.p.text("check_cut"), self.p.text(f"check_cut_{phase}"),
                          "No record (level 4 rule 5 or 6 of this section): " + self.norecord[phase],
                          self.p.text("check_r7"),
                          "WORKED EXAMPLES (applications of level 4's own examples; none is from this run):",
                          *(self.examples[k] for k in EXAMPLES_FM.get(phase, EXAMPLES_FM_DEFAULT))])

    def with_family(self, text: str) -> str:
        """``text`` with the family item before its answer form."""
        block = self.p.text("check_family")
        i = text.find(ANSWER_MARK)
        return text[:i] + block + "\n" + text[i:] if i >= 0 else text.rstrip("\n") + "\n" + block

    def task(self, run: RunInput, phase: str, lid: str, cut: list[int], steps_kind: str | None) -> str:
        ph = self.phase_texts[phase]
        base = {"unit": f"{run.label}/{phase}", "heading": phase_heading(ph, phase), "run": run.label}
        if lid == "fm1":
            v = {**base, "cut_calls": "calls " + calls_text(cut), "checklist": self.checklist_fm(phase)}
        elif lid == "fm2":
            kinds = self.kinds.get(phase) or ["fallback"]
            v = {**base, "kinds": ", ".join(kinds), "kind_example": kinds[0], "checklist": self.checklist_fm(phase)}
        elif lid == "cm":
            v = {**base, "steps_intro": self.context[f"cm_{steps_kind or 'own'}"], "no_record": self.norecord[phase],
                 "phase_cut": self.p.text(f"check_cut_{phase}"), "r7_items": self.p.text("check_r7"),
                 "example": self.examples["W6"]}
        else:
            raise ValueError(f"unknown list {lid}")
        text = self.with_family(fill(self.p.text(f"task_{lid}"), **v))
        return resolve_master_refs(text, ph)

    def trace(self, run: RunInput, lid: str) -> tuple[str, list[int] | None]:
        if lid == "cm":
            return render_whole(run.view, fill(self.heads["whole"], run=run.label)), None
        cut, skills = method_cut(run.view, self.given, self.skills)
        header = fill(self.heads["cut"], run=run.label, list="final_methods", n_calls=run.view.n_calls,
                      calls=calls_text(cut), skills_part=self.heads["skills_part"] if skills else "")
        return render_cut(run.view, cut, header), cut

    def pass1_block(self, records: list[dict]) -> str:
        lines = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records)
        return fill(self.context["pass1"], lines=lines)

    def steps_block(self, kind: str, phase: str, records: list[dict] | None, n_pass: int | None) -> str:
        if kind == "none":
            return fill(self.context["steps_none"], phase_file_name=f"{phase}.md")
        lines = "\n".join(compact_step(r) for r in records or [])
        return fill(self.context["steps_own" if kind == "own" else "steps_pair"], phase_file_name=f"{phase}.md",
                    n=n_pass or "", lines=lines)

    # the requests
    def request(self, run: RunInput, phase: str, lid: str, *, pass1: list[dict] | None = None,
                steps: tuple[str, list[dict] | None, int | None] | None = None) -> Request:
        """The request of list ``lid`` of ``run``'s ``phase``: fm1; fm2 with the coder's valid pass-1 records
        (``pass1``); cm with the final steps (``steps`` = (kind, records, pass): own, the coder's final methods of pass 2,
        else of pass 1; pair, the records A and B agreed on, for C where it was not asked the final methods; none,
        no valid final methods)."""
        trace, cut = self.trace(run, lid)
        context, kind, n_pass, recs = "", None, None, []
        if lid == "fm2":
            if pass1 is None:
                raise ValueError("fm2 needs the coder's pass-1 records")
            context = self.pass1_block(pass1)
        elif lid == "cm":
            if steps is None or steps[0] not in STEPS_KINDS:
                raise ValueError("cm needs the final steps (own, pair or none)")
            kind, recs, n_pass = steps[0], list(steps[1] or []), steps[2]
            context = self.steps_block(kind, phase, recs, n_pass)
        task = self.task(run, phase, lid, cut or [], kind)
        ph = self.phase_texts[phase]
        ctx_text = (context.rstrip("\n") + "\n\n") if context else ""
        user = fill(self.user_t, trace_kind=TRACE_KIND[lid], run=run.label, trace=trace.rstrip("\n"),
                    files=run.files.rstrip("\n"), phase_file_name=f"{phase}.md", phase_file=ph.rstrip("\n"),
                    context=ctx_text, task=task)
        inputs = {"view": run.view_sha256, "trace": sha256(trace), "phase_file": sha256(ph),
                  "files_block": sha256(run.files), "system": sha256(self.system), "context": sha256(ctx_text),
                  "prefix": sha256(self.system + user[:user.index("<<<END PHASE FILE")]),
                  "request": sha256(self.system + user)}
        return Request(run=run.run, phase=phase, list=lid, label=run.label, system=self.system, user=user,
                       n_calls=run.view.n_calls, message_calls=run.view.message_after(), cut_calls=cut,
                       file_lines=dict(run.file_lines), context_kind=kind, context_pass=n_pass,
                       context_records=recs, pass1_records=list(pass1 or []), families=families_of(ph),
                       kinds=list(self.kinds.get(phase) or []), inputs=inputs)
