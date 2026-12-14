"""The check of a coder's answer to one list request.

``check(request, text)`` reads the answer's JSON object, checks it against the request (the run's calls and final
files, the phase file's families, the list's rules) and returns the answer in normal form, its problems and its
warnings. A problem makes the answer invalid; the problems go back to the coder in a corrective turn (coders.py). A
warning only notes what the check changed or doubts (a text cut at its limit, a count computed from the listed items,
an id renumbered, a line reference outside the record's lines).

Problem codes: P1 the answer is not one JSON object; P2 the unit, list or pass is not the request's; P3 a list is
missing; P8 a record field (family and paradigm, lines, source, counts); P9 call numbers and fates; P11 the counted
items (r7_items); P12 to P15 the review of pass 1 (fm2: checks, parts, merges, new steps); P22 the model features and
the attributes the tests read; P23 a step that no family fits.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .vote import RESIDUAL_FAMILY, paradigm_class_of, text

LIST_KEYS = ("final_methods", "final_artifacts", "creation_methods", "creation_artifacts", "rubric", "meta",
             "document_problems")
SOURCE_KINDS = ("coding_agent", "human", "library")
SOURCE_ALIASES = {"agent": "coding_agent", "the_coding_agent": "coding_agent", "developer": "human",
                  "human_developer": "human", "lib": "library", "service": "library"}
FATE_KINDS = ("replaced", "dropped")
WHY_CODES = ("family", "source", "tests", "features")
DOES_WORDS, NOTES_WORDS, TEXT_CHARS = 25, 60, 400
RESIDUAL_FAMILY_CODES = ("no_family_fits", "no_family_fit", "no_family", "nofamilyfits")
NEW_STEP_KIND = "step"
FENCE = re.compile(r"```(?:jsonl|json)?\s*(.*?)```", re.S)
LINE_REF = re.compile(r"^\s*(.+?):(\d+)(?:\s*[-–]\s*(\d+))?\s*$")
RANGE_TEXT = re.compile(r"^\s*(.+?):(\d+)(?:\s*[-–]\s*(\d+))?\s*$")
P8_NOT_FAMILY = re.compile(r"^P8 (final_methods|creation_methods)\[(\d+)\] \(.*\): family .* is not a family number of "
                           r"this phase file$")


# --------------------------------------------------------------------------------------------------------------------
# Reading values
# --------------------------------------------------------------------------------------------------------------------
def parse_json(s: str) -> Any:
    """The JSON value of an answer: the whole text, a fenced block, or the outermost ``{...}`` span; None."""
    if not s:
        return None
    for cand in (s.strip(), *(m.group(1).strip() for m in FENCE.finditer(s))):
        try:
            return json.loads(cand)
        except ValueError:
            pass
    lo, hi = s.find("{"), s.rfind("}")
    if 0 <= lo < hi:
        try:
            return json.loads(s[lo: hi + 1])
        except ValueError:
            return None
    return None


def roundtrip(obj: Any) -> Any:
    return json.loads(json.dumps(obj, ensure_ascii=False))


def code(v: Any) -> str:
    s = str(v if v is not None else "").strip().strip("'\"`").lower()
    return re.sub(r"[\s\-/:]+", "_", s).strip("_.")


def as_int(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\s*\d+\s*", v):
        return int(v)
    return None


def as_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "yes"):
        return True
    if isinstance(v, str) and v.strip().lower() in ("false", "no"):
        return False
    return None


def as_list(v: Any) -> list:
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    return [v]


def cut_words(s: str, n: int) -> tuple[str, bool]:
    words = s.split()
    return (" ".join(words[:n]), True) if len(words) > n else (s, False)


def lib_name(name: Any) -> str:
    """A library's name lower-cased without its version (``rapidfuzz 3.6`` / ``PyDI==0.3`` -> rapidfuzz / pydi)."""
    s = text(name).strip().lower()
    s = re.split(r"\s*(?:==|>=|<=|~=|@|\(|,|;)", s, maxsplit=1)[0].strip()
    s = re.sub(r"\s+v?\d+(?:\.\d+)*\S*$", "", s).strip()
    return {"sklearn": "scikit-learn"}.get(s, s)


def norm_path(s: Any, files: dict) -> str:
    """A path as the final-files block shows it (work/..., submission/...), resolved by its unique suffix or basename
    where the answer gave a shorter or longer form; else the cleaned path as given."""
    t = text(s).strip().strip("`'\"").replace("\\", "/")
    t = re.sub(r"^\./", "", t)
    t = re.sub(r":\d+(?:\s*[-–]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–]\s*\d+)?)*$", "", t)
    i = t.rfind("workspace/")
    if i >= 0:
        t = t[i + len("workspace/"):]
    if not t or t in files:
        return t
    cands = [f for f in files if f.endswith("/" + t)]
    if len(cands) == 1:
        return cands[0]
    base = t.rsplit("/", 1)[-1]
    cands = [f for f in files if f.rsplit("/", 1)[-1] == base]
    return cands[0] if len(cands) == 1 else t


def functions_of(v: Any) -> list[str]:
    out = []
    for x in as_list(v):
        s = re.sub(r"\(\s*\)$", "", text(x).strip())
        if s:
            out.append(s)
    return sorted(dict.fromkeys(out))


def parse_ref(s: Any, files: dict) -> tuple[str, int, int] | None:
    m = LINE_REF.match(text(s))
    if not m:
        return None
    lo = int(m.group(2))
    hi = int(m.group(3) or m.group(2))
    return norm_path(m.group(1), files), lo, hi


def overlaps(ref: tuple[str, int, int], ranges: list[dict]) -> bool:
    f, lo, hi = ref
    return any(r.get("file") == f and isinstance(r.get("from"), int) and isinstance(r.get("to"), int)
               and not (hi < r["from"] or lo > r["to"]) for r in ranges or [])


# --------------------------------------------------------------------------------------------------------------------
# The record fields
# --------------------------------------------------------------------------------------------------------------------
class Fields:
    """The checks of the record fields of one answer; ``problems`` and ``warnings`` in the order they are found."""

    def __init__(self, files: dict, n_calls: int = 0, families: dict | None = None):
        self.files, self.n_calls, self.families = files, n_calls, families or {}
        self.problems: list[str] = []
        self.warnings: list[str] = []

    def p(self, msg: str) -> None:
        self.problems.append(msg)

    def w(self, msg: str) -> None:
        self.warnings.append(msg)

    def txt(self, v: Any, where: str, kind: str = "text") -> str:
        s = text(v)
        if kind == "does":
            s, cut = cut_words(s, DOES_WORDS)
        elif kind == "notes":
            s, cut = cut_words(s, NOTES_WORDS)
        else:
            cut = len(s) > TEXT_CHARS
            s = s[:TEXT_CHARS]
        if cut:
            self.w(f"{where}: text cut at its limit")
        return s

    def call_no(self, v: Any, where: str, what: str) -> int | None:
        n = as_int(v)
        if n is None or not 1 <= n <= self.n_calls:
            self.p(f"P9 {where}: {what} {v!r} is not a call number of this run (1-{self.n_calls})")
            return None
        return n

    def ranges(self, v: Any, where: str, field: str, required: bool) -> list[dict]:
        out = []
        items = v if isinstance(v, list) else ([] if v in (None, "") else [v])
        if required and not items:
            self.p(f"P8 {where}: {field} is empty")
        for k, r in enumerate(items):
            if isinstance(r, str):
                m = RANGE_TEXT.match(r)
                r = {"file": m.group(1), "from": m.group(2), "to": m.group(3) or m.group(2)} if m else {"file": r}
            if not isinstance(r, dict):
                self.p(f"P8 {where}: {field}[{k}] is not an object with file, from and to")
                continue
            f = norm_path(r.get("file"), self.files)
            lo, hi = as_int(r.get("from")), as_int(r.get("to"))
            if hi is None and lo is not None:
                hi = lo
            if f not in self.files:
                self.p(f"P8 {where}: {field}[{k}] file {f!r} is not among the run's final files")
            elif lo is None or hi is None or lo < 1 or hi < lo:
                self.p(f"P8 {where}: {field}[{k}] needs lines from <= to, both from 1")
            elif self.files[f] is None or hi > int(self.files[f]):
                self.p(f"P8 {where}: {field}[{k}] lines {lo}-{hi} lie outside {f} "
                       f"({self.files[f] if self.files[f] is not None else 'no'} lines)")
            out.append({"file": f, "from": lo, "to": hi})
        return out

    def source(self, v: Any, where: str) -> dict:
        if isinstance(v, str):
            v = {"kind": v, "name": ""}
        if not isinstance(v, dict):
            self.p(f"P8 {where}: source is not an object with kind and name")
            return {"kind": "", "name": ""}
        k = code(v.get("kind"))
        k = SOURCE_ALIASES.get(k, k)
        name = lib_name(v.get("name")) if k == "library" else ""
        if k not in SOURCE_KINDS:
            self.p(f"P8 {where}: source kind {v.get('kind')!r} is not one of {list(SOURCE_KINDS)}")
        elif k == "library" and not name:
            self.p(f"P8 {where}: a library source needs the library's name")
        return {"kind": k, "name": name}

    def family(self, v: Any, par: Any, where: str) -> tuple[str, int | None]:
        m = re.match(r"\s*(\d+(?:\.\d+)+)", text(v))
        fam = m.group(1) if m else text(v).strip()
        p = as_int(par)
        if fam not in self.families:
            self.p(f"P8 {where}: family {text(v)!r} is not a family number of this phase file")
        elif p != self.families[fam]:
            self.p(f"P8 {where}: paradigm {par!r} does not fit family {fam} (paradigm {self.families[fam]})")
        return fam, p

    def written(self, v: Any, where: str) -> dict:
        if not isinstance(v, dict):
            self.p(f"P8 {where}: written_content is not an object")
            v = {}
        out = {}
        for k in ("rows", "tests", "tests_naming_values"):
            n = as_int(v.get(k, 0))
            if n is None or n < 0:
                self.p(f"P8 {where}: written_content.{k} must be an integer >= 0")
                n = 0
            out[k] = n
        out["models_tested"] = sorted({text(x).strip() for x in as_list(v.get("models_tested")) if text(x).strip()})
        out["what"] = self.txt(v.get("what"), f"{where} written_content.what")
        return out

    def ids(self, recs: list[dict], prefix: str, where: str) -> None:
        seen, top = set(), 0
        for r in recs:
            m = re.fullmatch(rf"{prefix}(\d+)", text(r.get("id")).strip().upper())
            if m:
                top = max(top, int(m.group(1)))
        for r in recs:
            rid = text(r.get("id")).strip().upper()
            if not re.fullmatch(rf"{prefix}\d+", rid) or rid in seen:
                top += 1
                self.w(f"{where}: id {r.get('id')!r} renumbered {prefix}{top}")
                rid = f"{prefix}{top}"
            seen.add(rid)
            r["id"] = rid


def final_method(c: Fields, r: Any, k: int) -> dict | None:
    where = f"final_methods[{k}]"
    if not isinstance(r, dict):
        c.p(f"P8 {where}: not an object")
        return None
    where = f"final_methods[{k}] ({r.get('id')})"
    fam, par = c.family(r.get("family"), r.get("paradigm"), where)
    return {"id": text(r.get("id")), "where": c.ranges(r.get("where"), where, "where", True),
            "applied_at": c.ranges(r.get("applied_at"), where, "applied_at", False),
            "function": functions_of(r.get("function")),
            "attributes": sorted({text(a).strip().lower() for a in as_list(r.get("attributes")) if text(a).strip()}),
            "does": c.txt(r.get("does"), f"{where} does", "does"), "source": c.source(r.get("source"), where),
            "family": fam, "paradigm": par, "written_content": c.written(r.get("written_content"), where),
            "notes": c.txt(r.get("notes"), f"{where} notes", "notes")}


def creation_method(c: Fields, r: Any, k: int) -> dict | None:
    where = f"creation_methods[{k}]"
    if not isinstance(r, dict):
        c.p(f"P8 {where}: not an object")
        return None
    where = f"creation_methods[{k}] ({r.get('id')})"
    fam, par = c.family(r.get("family"), r.get("paradigm"), where)
    fate = r.get("fate") if isinstance(r.get("fate"), dict) else {}
    fk = code(fate.get("kind"))
    if fk not in FATE_KINDS:
        c.p(f"P9 {where}: fate kind {fate.get('kind')!r} is not replaced or dropped")
    runs = []
    for x in as_list(r.get("run_calls")):
        n = c.call_no(x, where, "run_calls")
        if n is not None:
            runs.append(n)
    return {"id": text(r.get("id")), "file": norm_path(r.get("file"), c.files) if text(r.get("file")).strip() else "",
            "function": functions_of(r.get("function")),
            "written_call": c.call_no(r.get("written_call"), where, "written_call"),
            "run_calls": sorted(set(runs)), "where": c.txt(r.get("where"), f"{where} where"),
            "does": c.txt(r.get("does"), f"{where} does", "does"), "source": c.source(r.get("source"), where),
            "family": fam, "paradigm": par, "written_content": c.written(r.get("written_content"), where),
            "fate": {"kind": fk, "by": text(fate.get("by")).strip().upper(),
                     "call": c.call_no(fate.get("call"), where, "fate.call")},
            "attributes": sorted({text(a).strip().lower() for a in as_list(r.get("attributes")) if text(a).strip()}),
            "notes": c.txt(r.get("notes"), f"{where} notes", "notes")}


def check_records(obj: dict, unit: str, files: dict, n_calls: int, families: dict) -> tuple[dict, list[str]]:
    """The record lists of ``obj`` (final_methods, creation_methods, document_problems) in normal form: ``(answer with
    '_warnings', problems)``."""
    c = Fields(files, n_calls, families)
    got_unit = text(obj.get("unit")).strip()
    if got_unit != unit:
        c.p(f"P2: unit {obj.get('unit')!r} is not the task's unit {unit!r}")
    if not isinstance(obj.get("phase"), str):
        c.p("P3: phase is missing or not a string")
    lists = {}
    for k in LIST_KEYS:
        if not isinstance(obj.get(k), list):
            c.p(f"P3: {k} is missing or not a list")
            lists[k] = []
        else:
            lists[k] = obj[k]
    fm = [x for x in (final_method(c, r, k) for k, r in enumerate(lists["final_methods"])) if x]
    c.ids(fm, "M", "final_methods")
    cm = [x for x in (creation_method(c, r, k) for k, r in enumerate(lists["creation_methods"])) if x]
    c.ids(cm, "C", "creation_methods")
    known = {r["id"] for r in fm} | {r["id"] for r in cm}
    for r in cm:
        if r["fate"]["kind"] == "replaced" and r["fate"]["by"] not in known:
            c.p(f"P9 creation_methods ({r['id']}): fate replaced needs 'by' naming an id of this answer")
    probs = [{"where": c.txt(x.get("where"), "document_problems where"),
              "problem": c.txt(x.get("problem"), "document_problems problem"),
              "case": c.txt(x.get("case"), "document_problems case")}
             for x in lists["document_problems"] if isinstance(x, dict)]
    answer = {"unit": got_unit, "phase": text(obj.get("phase")).strip(), "final_methods": fm,
              "creation_methods": cm, "document_problems": probs, "_warnings": c.warnings}
    return answer, c.problems


# --------------------------------------------------------------------------------------------------------------------
# The counted items (r7_items) of a final method
# --------------------------------------------------------------------------------------------------------------------
def r7_items(v: Any, where: str, files: dict, rec: dict, probs: list[str], warns: list[str]) -> dict | None:
    if not isinstance(v, dict) or not isinstance(v.get("rows"), list) or not isinstance(v.get("tests"), list):
        probs.append(f"P11 {where}: r7_items is missing or not an object with rows and tests (lists), models_tested "
                     f"and not_counted")
        return None
    rng = (rec.get("where") or []) + (rec.get("applied_at") or [])
    out: dict = {"rows": [], "tests": [], "models_tested": [], "not_counted": []}
    for k, r in enumerate(v["rows"]):
        n = as_int(r.get("n")) if isinstance(r, dict) else None
        if not isinstance(r, dict) or n is None or n < 0 or not text(r.get("lines")).strip():
            probs.append(f"P11 {where}: r7_items.rows[{k}] needs lines (file:from-to), n (an integer >= 0) and what")
            continue
        out["rows"].append({"lines": text(r.get("lines")).strip(), "n": n, "what": text(r.get("what"))[:400]})
    for k, t in enumerate(v["tests"]):
        nv = as_bool(t.get("names_values")) if isinstance(t, dict) else None
        if not isinstance(t, dict) or nv is None or not text(t.get("line")).strip():
            probs.append(f"P11 {where}: r7_items.tests[{k}] needs line (file:line), what and names_values (true or "
                         f"false)")
            continue
        out["tests"].append({"line": text(t.get("line")).strip(), "what": text(t.get("what"))[:400],
                             "names_values": nv})
    nc = v.get("not_counted", [])
    if not isinstance(nc, list):
        probs.append(f"P11 {where}: r7_items.not_counted must be a list of {{line, why}}")
        nc = []
    for k, x in enumerate(nc):
        if not isinstance(x, dict) or not text(x.get("why")).strip():
            probs.append(f"P11 {where}: r7_items.not_counted[{k}] needs line and why")
            continue
        out["not_counted"].append({"line": text(x.get("line")).strip(), "why": text(x.get("why"))[:400]})
    mt = v.get("models_tested", [])
    out["models_tested"] = sorted({text(x).strip() for x in as_list(mt) if text(x).strip()})
    for item, key in [(r, "lines") for r in out["rows"]] + [(t, "line") for t in out["tests"]]:
        ref = parse_ref(item[key], files)
        if ref is None:
            warns.append(f"{where}: r7_items {key} {item[key][:40]!r} is not file:lines")
        elif ref[0] not in files:
            warns.append(f"{where}: r7_items {key} names {ref[0]!r}, not a final file")
        elif rng and not overlaps(ref, rng):
            warns.append(f"{where}: r7_items {key} {item[key][:40]!r} lies outside the record's where/applied_at "
                         f"(a helper it calls?)")
    return out


def counts_of(r7: dict) -> dict:
    return {"rows": sum(r["n"] for r in r7["rows"]), "tests": len(r7["tests"]),
            "tests_naming_values": sum(1 for t in r7["tests"] if t["names_values"])}


def pre_final_methods(raw: list, files: dict, probs: list[str], warns: list[str]) -> list[dict | None]:
    """The r7_items of each dict record of ``raw``; each record's written_content counts are set from them (in
    place)."""
    out = []
    for k, r in enumerate(raw):
        if not isinstance(r, dict):
            continue
        where = f"final_methods[{k}] ({r.get('id')})"
        scratch = Fields(files)
        rec_ranges = {"where": scratch.ranges(r.get("where"), where, "where", False),
                      "applied_at": scratch.ranges(r.get("applied_at"), where, "applied_at", False)}
        r7 = r7_items(r.get("r7_items"), where, files, rec_ranges, probs, warns)
        out.append(r7)
        if r7 is None:
            continue
        wc = r.get("written_content") if isinstance(r.get("written_content"), dict) else {}
        got = counts_of(r7)
        for key, val in got.items():
            given = as_int(wc.get(key)) if key in wc else None
            if given is not None and given != val:
                warns.append(f"{where}: written_content.{key} {given} replaced by {val}, computed from r7_items")
        r["written_content"] = {**wc, **got, "models_tested": r7["models_tested"]}
    return out


# --------------------------------------------------------------------------------------------------------------------
# The review of pass 1 (fm2)
# --------------------------------------------------------------------------------------------------------------------
def split_of(v: Any) -> bool | str | None:
    """A review part's split: True (its own record), False (kept, with keep) or 'out' (a step of another phase)."""
    if isinstance(v, str) and v.strip().lower() == "out":
        return "out"
    return as_bool(v)


def new_steps(obj: dict, fm: list[dict], kinds: list[str], files: dict, probs: list[str],
              warns: list[str]) -> list[dict]:
    """The steps of this phase that no pass-1 record holds, each named by its pass-2 record (whose from is [])."""
    raw = obj.get("new_steps")
    if not isinstance(raw, list):
        probs.append("P15 new_steps is missing or not a list (Q5: one {id, lines, kind} per step of this phase that no "
                     "pass-1 record holds; [] when there is none)")
        raw = []
    by_id = {text(r.get("id")).strip().upper(): r for r in fm}
    allowed = set(kinds) | {NEW_STEP_KIND}
    out: list[dict] = []
    named: set[str] = set()
    for k, x in enumerate(raw):
        if not isinstance(x, dict) or not text(x.get("id")).strip():
            probs.append(f"P15 new_steps[{k}]: needs id (its record in final_methods), lines and kind")
            continue
        nid = text(x.get("id")).strip().upper()
        kind = code(x.get("kind")) or NEW_STEP_KIND
        lines = text(x.get("lines")).strip()
        rec = by_id.get(nid)
        if rec is None:
            probs.append(f"P15 new_steps {nid}: names no record of final_methods")
        elif rec.get("from"):
            probs.append(f"P15 new_steps {nid}: its record's from names pass-1 ids {rec['from']}; the record of a step "
                         f"that no pass-1 record holds has from []")
        if kind not in allowed:
            probs.append(f"P13 new_steps {nid}: kind {x.get('kind')!r} is not one of {', '.join(sorted(allowed))}")
        ref = parse_ref(lines, files) if lines else None
        if rec is not None and ref is not None and \
                not overlaps(ref, (rec.get("where") or []) + (rec.get("applied_at") or [])):
            warns.append(f"new_steps {nid}: lines {lines[:40]!r} lie outside its record's where/applied_at")
        named.add(nid)
        out.append({"id": nid, "lines": lines[:120], "kind": kind})
    for r in fm:
        if not r.get("from") and text(r.get("id")).strip().upper() not in named:
            warns.append(f"final_methods ({r.get('id')}): from is empty and new_steps does not name it (Q5: a step "
                         f"that no pass-1 record holds)")
    return out


def review(obj: dict, pass1_ids: list[str], kinds: list[str], fm: list[dict], files: dict,
           probs: list[str]) -> list[dict]:
    """One check per pass-1 record: its parts (split off, kept or moved to another phase) and its merge."""
    raw = obj.get("checks")
    if not isinstance(raw, list):
        probs.append("P12 checks is missing or not a list (one check per pass-1 record)")
        return []
    p1 = [text(x).upper() for x in pass1_ids]
    kind_set = set(kinds)
    froms: dict[str, list[dict]] = {}
    for r in fm:
        for f in r.get("from") or []:
            froms.setdefault(f, []).append(r)
    out, seen = [], set()
    for x in raw:
        if not isinstance(x, dict):
            probs.append("P12 a checks item is not an object")
            continue
        cid = text(x.get("id")).strip().upper()
        if cid not in p1:
            probs.append(f"P12 checks {x.get('id')!r}: not a pass-1 id ({', '.join(p1)})")
            continue
        seen.add(cid)
        parts = []
        for p in as_list(x.get("parts")) if isinstance(x.get("parts"), list) else []:
            if not isinstance(p, dict):
                probs.append(f"P13 checks {cid}: a part is not an object with kind, lines, split and keep")
                continue
            kind = code(p.get("kind"))
            split = split_of(p.get("split"))
            keep = text(p.get("keep")).strip()
            part_other = text(p.get("other_phase")).strip()
            if kind_set and kind not in kind_set:
                probs.append(f"P13 checks {cid}: part kind {p.get('kind')!r} is not one of this phase's kinds "
                             f"({', '.join(sorted(kind_set))})")
            if split is None:
                probs.append(f"P13 checks {cid}: a part needs split true, false or out")
            elif split == "out":
                if not part_other:
                    probs.append(f"P13 checks {cid}: a part split out ({kind}) needs other_phase, the phase whose step "
                                 f"it is")
            elif split:
                recs = froms.get(cid, [])
                ref = parse_ref(p.get("lines"), files)
                if len(recs) < 2:
                    probs.append(f"P13 checks {cid}: a part split off ({kind}) needs two or more pass-2 records whose "
                                 f"from holds {cid}")
                elif ref is not None and not any(overlaps(ref, r.get("where") or []) for r in recs):
                    probs.append(f"P13 checks {cid}: no pass-2 record from {cid} has the split part's lines "
                                 f"{p.get('lines')!r} in its where")
            elif not keep:
                probs.append(f"P14 checks {cid}: split false needs keep, the quoted clause that keeps the part")
            parts.append({"kind": kind, "lines": text(p.get("lines")).strip()[:120], "split": split,
                          "keep": keep[:400], "other_phase": part_other[:80]})
        if not isinstance(x.get("parts"), list):
            probs.append(f"P13 checks {cid}: parts must be a list ([] when there is none)")
        merge = text(x.get("merge_into")).strip().upper()
        other = text(x.get("other_phase")).strip()
        if merge and merge not in p1:
            probs.append(f"P15 checks {cid}: merge_into {x.get('merge_into')!r} names no pass-1 id")
        out.append({"id": cid, "parts": parts, "merge_into": merge, "other_phase": other,
                    "rows_fix": text(x.get("rows_fix"))[:400], "tests_fix": text(x.get("tests_fix"))[:400]})
    missing = [i for i in p1 if i not in seen]
    if missing:
        probs.append(f"P12 checks: no check for the pass-1 records {missing}")
    other_set = {c["id"] for c in out if c["other_phase"]}
    for i in p1:
        if i not in froms and i not in other_set:
            probs.append(f"P15 final_methods: the pass-1 record {i} is in no pass-2 record's from (set other_phase "
                         f"when it leaves the list)")
    return out


# --------------------------------------------------------------------------------------------------------------------
# Residual family, member sources, model features
# --------------------------------------------------------------------------------------------------------------------
def is_residual_family(v: Any) -> bool:
    return code(v) in RESIDUAL_FAMILY_CODES


def residual_method(raw: dict, rec: dict, where: str, families: dict, phase: str, probs: list[str],
                    warns: list[str]) -> None:
    """P23 (in place): a record of family no_family_fits keeps its paradigm (1, 2 or 3; in entity matching group 4 is
    paradigm 1) and needs residual {line, nearest, group_4}; every other record's residual is None. Sets
    paradigm_class."""
    res_raw = raw.get("residual")
    if is_residual_family(raw.get("family")) or is_residual_family(rec.get("family")):
        rec["family"] = RESIDUAL_FAMILY
        r = res_raw if isinstance(res_raw, dict) else {}
        line = " ".join(text(r.get("line")).split())[:400]
        m = re.match(r"\s*(\d+(?:\.\d+)+)", text(r.get("nearest")))
        nearest = m.group(1) if m else text(r.get("nearest")).strip()
        g4 = as_bool(r.get("group_4")) if r.get("group_4") not in (None, "") else False
        if not isinstance(res_raw, dict) or not line:
            probs.append(f"P23 {where}: family no_family_fits needs residual {{line, nearest, group_4}}: line says in one "
                         f"line what decides and why the nearest family does not fit (R1)")
        if nearest not in families:
            probs.append(f"P23 {where}: residual.nearest {r.get('nearest')!r} is not a family number of this phase file "
                         f"(R1: the record names the nearest family)")
        p = rec.get("paradigm")
        if p not in (1, 2, 3):
            probs.append(f"P23 {where}: a no_family_fits step keeps its paradigm (R1, R2): paradigm 1, 2 or 3, not "
                         f"{raw.get('paradigm')!r}")
        if g4 is None:
            probs.append(f"P23 {where}: residual.group_4 must be true or false")
            g4 = False
        if g4 and not str(phase).startswith("4_"):
            warns.append(f"{where}: residual.group_4 is entity matching's group 4 only: read as false")
            g4 = False
        if g4 and p != 1:
            probs.append(f"P23 {where}: group 4 (filtering and clustering) is paradigm 1 (R2), not {p!r}")
        rec["residual"] = {"line": line, "nearest": nearest, "group_4": bool(g4)}
    else:
        if res_raw not in (None, "", {}):
            warns.append(f"{where}: residual on a record with a family dropped (only no_family_fits has one)")
        rec["residual"] = None
    rec["paradigm_class"] = paradigm_class_of(rec, phase)
    if rec["family"] == RESIDUAL_FAMILY:
        rec["_paradigm"] = rec["paradigm_class"]


def drop_residual_p8(probs: list[str], lname: str, raw_list: Any) -> list[str]:
    """The 'not a family number' problems of the records whose family is no_family_fits, dropped (P23 checks them)."""
    if not isinstance(raw_list, list):
        return probs
    ks = {k for k, r in enumerate(raw_list) if isinstance(r, dict) and is_residual_family(r.get("family"))}
    out = []
    for p in probs:
        m = P8_NOT_FAMILY.match(p)
        if m and m.group(1) == lname and int(m.group(2)) in ks:
            continue
        out.append(p)
    return out


def attributes_of(v: Any, where: str, probs: list[str]) -> list[str]:
    """The attributes one test or feature reads: lower-cased, sorted, without repeats; P22 when missing."""
    if not isinstance(v, list):
        probs.append(f"P22 {where}: attributes is missing or not a list (R7: each test and each model feature with the "
                     f"attributes it reads; [] when it reads none)")
        return []
    return sorted({text(x).strip().lower() for x in v if text(x).strip()})


def read_test_attributes(raw_tests: Any, tests: list[dict], where: str, probs: list[str], warns: list[str]) -> None:
    """``attributes`` on each normalized test (in place), from the raw tests (one to one in a valid answer)."""
    raws = [t for t in raw_tests if isinstance(t, dict)] if isinstance(raw_tests, list) else []
    if len(raws) != len(tests):
        warns.append(f"{where}: {len(raws)} raw tests for {len(tests)} normalized ones; their attributes not read")
        for t in tests:
            t.setdefault("attributes", [])
        return
    for k, (r, t) in enumerate(zip(raws, tests)):
        t["attributes"] = attributes_of(r.get("attributes"), f"{where} r7_items.tests[{k}]", probs)


def features_of(v: Any, where: str, files: dict, probs: list[str], warns: list[str]) -> list[dict] | None:
    """r7_items.features of a raw final method (P22): one {line, what, attributes, names_values} per model feature;
    None when it is no list."""
    if not isinstance(v, list):
        probs.append(f"P22 {where}: r7_items.features is missing or not a list (one {{line, what, attributes, "
                     f"names_values}} per model feature, R7: counted apart from the tests; [] when there is none)")
        return None
    out = []
    for k, t in enumerate(v):
        nv = as_bool(t.get("names_values")) if isinstance(t, dict) else None
        if not isinstance(t, dict) or nv is None or not text(t.get("line")).strip():
            probs.append(f"P22 {where}: r7_items.features[{k}] needs line (file:line), what, attributes and "
                         f"names_values (true or false)")
            continue
        out.append({"line": text(t.get("line")).strip(), "what": text(t.get("what"))[:400],
                    "attributes": attributes_of(t.get("attributes"), f"{where} r7_items.features[{k}]", probs),
                    "names_values": nv})
        ref = parse_ref(out[-1]["line"], files)
        if ref is None:
            warns.append(f"{where}: r7_items feature line {out[-1]['line'][:40]!r} is not file:lines")
        elif ref[0] not in files:
            warns.append(f"{where}: r7_items feature line names {ref[0]!r}, not a final file")
    return out


def member_sources_of(v: Any, where: str, files: dict, probs: list[str], warns: list[str]) -> list[dict]:
    """An ensemble record's member sources: each {kind, name} checked as a source; [] when absent; sorted, no
    repeats."""
    if v in (None, "", []):
        return []
    if not isinstance(v, list):
        warns.append(f"{where}: member_sources read as a list of one")
        v = [v]
    c = Fields(files)
    got = {}
    for x in v:
        s = c.source(x, f"{where} member_sources")
        if s.get("kind"):
            got[(s["kind"], s["name"])] = s
    probs += c.problems
    return [got[k] for k in sorted(got)]


def feature_counts(feats: list[dict]) -> dict[str, int]:
    return {"features": len(feats), "features_naming_values": sum(1 for f in feats if f["names_values"])}


def method_extras(lname: str, raw_list: Any, recs: list[dict], files: dict, families: dict, phase: str,
                  probs: list[str], warns: list[str]) -> None:
    """P22 and P23 on every record of a method list (in place): the residual family, the member sources, the model
    features (final methods: from r7_items; creation methods: written_content's counts)."""
    raw = [r for r in raw_list if isinstance(r, dict)] if isinstance(raw_list, list) else []
    if len(raw) != len(recs):
        warns.append(f"{lname}: {len(raw)} raw records for {len(recs)} normalized ones; the new fields not read")
        raw = [{}] * len(recs)
    for k, (r_raw, rec) in enumerate(zip(raw, recs)):
        where = f"{lname}[{k}] ({rec.get('id')})"
        residual_method(r_raw, rec, where, families, phase, probs, warns)
        rec["member_sources"] = member_sources_of(r_raw.get("member_sources"), where, files, probs, warns)
        wc = rec.get("written_content") if isinstance(rec.get("written_content"), dict) else {}
        wc_raw = r_raw.get("written_content") if isinstance(r_raw.get("written_content"), dict) else {}
        if lname == "final_methods":
            r7 = rec.get("r7_items")
            if not isinstance(r7, dict):
                continue                                     # P11 names it
            r7_raw = r_raw.get("r7_items") if isinstance(r_raw.get("r7_items"), dict) else {}
            read_test_attributes(r7_raw.get("tests"), r7.get("tests") or [], where, probs, warns)
            feats = features_of(r7_raw.get("features"), where, files, probs, warns)
            r7["features"] = feats or []
            got = feature_counts(feats or [])
            for key, val in got.items():
                given = as_int(wc_raw.get(key)) if key in wc_raw else None
                if given is not None and given != val:
                    warns.append(f"{where}: written_content.{key} {given} replaced by {val}, computed from r7_items")
        else:
            got = {}
            for key in ("features", "features_naming_values"):
                if key not in wc_raw:
                    warns.append(f"{where}: written_content.{key} is missing, read as 0")
                    got[key] = 0
                    continue
                n = as_int(wc_raw.get(key))
                if n is None or n < 0:
                    probs.append(f"P22 {where}: written_content.{key} must be an integer >= 0 (R7: the model features, "
                                 f"counted apart from the tests)")
                    n = 0
                got[key] = n
            if got["features_naming_values"] > got["features"]:
                probs.append(f"P22 {where}: written_content.features_naming_values {got['features_naming_values']} is "
                             f"more than features {got['features']}")
        wc.update(got)
        rec["written_content"] = wc


# --------------------------------------------------------------------------------------------------------------------
# One answer
# --------------------------------------------------------------------------------------------------------------------
def strip_unit(s: str) -> str:
    return re.sub(r"/(?:fm1|fm2|cm)$", "", s)


def check(request: Any, answer_text: str) -> tuple[dict | None, list[str], list[str]]:
    """``(answer in normal form or None, problems, warnings)`` of a coder's answer to ``request`` (requests.Request).

    The answer names the unit as the coder saw it ('<label>/<phase>'); the normal form names the run's own unit."""
    obj = parse_json(answer_text)
    if not isinstance(obj, dict):
        return None, ["P1: the answer is not one JSON object"], []
    lid, lname = request.list, request.list_name
    shown, real = f"{request.label}/{request.phase}", request.unit
    first: list[str] = []
    if shown != real:
        raw_unit = obj.get("unit")
        if strip_unit(text(raw_unit).strip()) != shown:
            first.append(f"P2: unit {raw_unit!r} is not the task's unit {shown!r}")
        obj["unit"] = real
    given = obj                             # the answer as parsed: the residual and feature checks read it
    obj = roundtrip(given)                  # a copy: the counts of its final methods are rewritten below
    files, families, phase = request.file_lines, request.families, request.phase
    probs: list[str] = []
    warns: list[str] = []
    unit = strip_unit(text(obj.get("unit")).strip())
    if code(obj.get("list")) != lname:
        probs.append(f"P2: list {obj.get('list')!r} is not the task's list {lname!r}")
    if lid in ("fm1", "fm2"):
        want_pass = 1 if lid == "fm1" else 2
        if obj.get("pass") is None:
            warns.append(f"pass is missing (this is pass {want_pass})")
        elif as_int(obj.get("pass")) != want_pass:
            probs.append(f"P2: pass {obj.get('pass')!r} is not this request's pass {want_pass}")
    raw_list = obj.get(lname)
    extra: dict = {}
    r7s: list[dict | None] = []
    if lid in ("fm1", "fm2") and isinstance(raw_list, list):
        r7s = pre_final_methods(raw_list, files, probs, warns)
    wrapped = {"unit": unit, "phase": obj.get("phase"), **{k: [] for k in LIST_KEYS},
               "document_problems": obj.get("document_problems")}
    wrapped[lname] = raw_list
    injected = lid == "cm" and bool(request.context_records)
    if injected:
        wrapped["final_methods"] = [dict(r) for r in request.context_records]
    ann, rprobs = check_records(roundtrip(wrapped), real, files, request.n_calls, families)
    rwarns = list(ann.pop("_warnings", []) or [])
    if injected:                            # the final steps shown as context are not the coder's to fix
        rprobs = [p for p in rprobs if not p.startswith("P8 final_methods[")]
        rwarns = [w for w in rwarns if not w.startswith("final_methods[")]
    if lid == "cm" and request.context_kind == "none":
        finals = {r["id"] for r in ann.get("creation_methods") or [] if r["fate"].get("by") == "FINAL"}
        rprobs = [p for p in rprobs if not any(p == f"P9 creation_methods ({i}): fate replaced needs 'by' naming an id "
                                                    f"of this answer" for i in finals)]
    probs += rprobs
    warns += rwarns
    recs = list(ann.get(lname) or [])
    dict_raw = [r for r in raw_list if isinstance(r, dict)] if isinstance(raw_list, list) else []
    if lid in ("fm1", "fm2"):
        for rec, raw, r7 in zip(recs, dict_raw, r7s):
            rec["r7_items"] = r7
            if lid == "fm2":                # 'new' (or nothing) marks the record of a step no pass-1 record holds
                rec["from"] = sorted({t for t in (text(x).strip().upper() for x in as_list(raw.get("from")))
                                      if t and t != "NEW"})
        if lid == "fm2":
            p1 = [str(r.get("id")).upper() for r in request.pass1_records]
            for rec in recs:
                unknown = [f for f in rec.get("from") or [] if f not in p1]
                if unknown:
                    warns.append(f"final_methods ({rec.get('id')}): from names {unknown}, no pass-1 ids")
            extra["new_steps"] = new_steps(obj, recs, request.kinds, files, probs, warns)
            extra["checks"] = review(obj, [str(r.get("id")) for r in request.pass1_records], request.kinds, recs,
                                     files, probs)
        extra["pass"] = 1 if lid == "fm1" else 2
    else:
        for rec, raw in zip(recs, dict_raw):
            fate = raw.get("fate") if isinstance(raw.get("fate"), dict) else {}
            why = code(fate.get("why"))
            rec["fate"]["why"] = why
            rec["fate"]["what"] = text(fate.get("what"))[:400]
            if rec["fate"]["kind"] == "replaced" and why not in WHY_CODES:
                probs.append(f"P9 creation_methods ({rec['id']}): fate.why {fate.get('why')!r} is not one of "
                             f"{list(WHY_CODES)}")
    answer = {"unit": ann["unit"], "list": lname, "list_id": lid, "phase": ann["phase"], lname: recs,
              "document_problems": ann.get("document_problems") or [], **extra}
    probs = drop_residual_p8(probs, lname, given.get(lname))
    mine: list[str] = []
    method_extras(lname, given.get(lname), answer[lname], files, families, phase, mine, warns)
    return answer, first + probs + mine, warns
