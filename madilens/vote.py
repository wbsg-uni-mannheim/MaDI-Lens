"""The vote: the method records of three coders merged into one record list per unit and list.

A unit is one phase of one agent run. Coders A and B annotate every unit. Two lists are voted per unit:

- ``fm``, the final methods (the methods of the pipeline the run delivered): a coder's review pass (``fm2``) when it
  is valid, else its first pass (``fm1``);
- ``cm``, the creation methods (the methods the agent ran while it built the pipeline).

Where A's and B's records of a list differ, coder C annotates the list too (``c_asked``).

Matching. Two coders' records are linked by their overlap: final methods by the Jaccard of the (file, line) sets of
their deciding lines (``where``), creation methods by a pairing on the call that wrote the code (the same written call,
else the same call that replaced it, else both paired with one record of C). Where C is asked, two records are only
linked where they share an attribute (a record that names no attribute or all of them links to every record). The
linked records of A and B form clusters: aligned (A and B cut the step alike: one-to-one pairs), presence (only one of
A and B has it) or cut (A and B cut it differently).

Voting. Each field of an item is decided by two of three coders: the value two coders give; a set field by the
elements two coders list; a count by the median of three. An aligned pair is one item with C's best matching record.
A presence record becomes an item where C has it too. In a cut cluster the cut that C's records repeat one to one
wins; each of the winner's records is an item with its best matching record of the loser and of C. Records that end in
no item are listed as dropped, unresolved, or (final methods) kept for a check.

Rules for the final methods only:

- a record that the vote matched to nothing (a presence record without C, a record only C has) is attached to the item
  that lacks a record of its coder and shares the most deciding lines with it (``reattached``);
- two pairs of a cluster swap partners where their summed overlaps differ by at most 0.05 and the families of both
  swapped pairs agree (the same for C's partners of two pairs);
- an item whose family A and B decided but C codes otherwise is marked ``disputed (2 of 3)``;
- a record that is not in an item is kept for a check (``kept_for_check``) where C's or the losing coder's cut is finer
  than the winning cut, or where only one coder has the step.

For both lists, a losing record that is the best match of two or more winning records votes in one item only: the one
whose record shares the most deciding lines with it (ties: the item whose voted family is the record's family, then
the better match, then the first item).

Data fusion: the target schema's ``id`` attribute (the fused row's own identifier) has no method record. It is dropped
from every record's attributes before any comparison; a record that names only it is left out.

Re-coding: for five final-method steps of the normalization phase, the three coders' family ballots come from a
re-coding of the step (``annotations/recoding/recoded_steps.json``) instead of the coders' first answers.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

SCHEMA = "madilens-method-vote"
VOTERS = ("A", "B", "C")
LISTS = {"fm": "final_methods", "cm": "creation_methods"}
PHASES = ("1_schema_matching", "2_normalization", "3_blocking", "4_entity_matching", "5_data_fusion")
FID_PREFIX = {"final_methods": "FM", "creation_methods": "CM"}
RESIDUAL_FAMILY = "no_family_fits"
PARADIGM_OF_CLASS = {"P1": 1, "P2": 2, "P3": 3, "G4": 1}
SWAP_EPS = 0.05                # partners swap where the summed overlaps differ by at most this
SWAP_TOL = 1e-9
DISPUTED = "disputed (2 of 3)"
REATTACH_HOWS = ("presence", "c_only")
ID_RULE_PHASE = "5_data_fusion"
ID_ATTRIBUTE = "id"
MODELS = {"A": "meta/muse-ember", "B": "qwen/qwen3.8-flash", "C": "google/gemini-4-hydrogen"}

CAT, SET, COUNT = "categorical", "set", "count"
BASE_FIELDS = {"family": CAT, "source": CAT, "r7_kind": CAT, "rows": COUNT, "tests": COUNT,
               "tests_naming_values": COUNT, "models_tested": SET, "attributes": SET}
EXTRA_FIELDS = {"features": COUNT, "features_naming_values": COUNT, "paradigm_class": CAT, "residual_nearest": CAT,
                "member_sources": SET}
FINAL_EXTRA_FIELDS = {"test_attributes": SET, "feature_attributes": SET}
SPEC = {"final_methods": {**BASE_FIELDS, **EXTRA_FIELDS, **FINAL_EXTRA_FIELDS},
        "creation_methods": {**BASE_FIELDS, "fate": CAT, **EXTRA_FIELDS}}


class _NoVote:
    """A coder without a value for a field: it votes for nothing."""

    def __repr__(self) -> str:
        return "NO_VOTE"


NO_VOTE = _NoVote()


@dataclass
class Side:
    """One coder's answer to a list: its records (and document problems) when valid, else None."""
    answer: dict | None
    valid: bool


# --------------------------------------------------------------------------------------------------------------------
# The compared fields of a record
# --------------------------------------------------------------------------------------------------------------------
def text(v: Any) -> str:
    return "" if v is None else (v if isinstance(v, str) else str(v))


def base_fields(kind: str, rec: dict) -> dict:
    """The fields that match and pair records: family, source, written content and attributes (creation: the fate)."""
    wc = rec.get("written_content") or {}
    src = rec.get("source") or {}
    rows, tests = int(wc.get("rows") or 0), int(wc.get("tests") or 0)
    out = {"family": text(rec.get("family")), "source": (text(src.get("kind")), text(src.get("name"))),
           "r7_kind": "rows_and_tests" if rows and tests else "rows" if rows else "tests" if tests else "generic",
           "rows": rows, "tests": tests, "tests_naming_values": int(wc.get("tests_naming_values") or 0),
           "models_tested": frozenset(text(x).strip().lower() for x in wc.get("models_tested") or []),
           "attributes": frozenset(rec.get("attributes") or [])}
    if kind == "creation_methods":
        f = rec.get("fate") or {}
        out["fate"] = (text(f.get("kind")), f.get("call"))
    return out


def paradigm_class(family: Any, phase: str) -> str:
    first = text(family).split(".")[0]
    if phase.startswith("4_") and first == "4":
        return "G4"
    return f"P{first}" if first in ("1", "2", "3") else "?"


def paradigm_class_of(rec: dict, phase: str) -> str:
    """P1, P2, P3 or G4: the family's; a record of no family keeps its own paradigm (entity matching: group 4)."""
    if rec.get("family") == RESIDUAL_FAMILY:
        if (rec.get("residual") or {}).get("group_4"):
            return "G4"
        p = rec.get("paradigm")
        return f"P{p}" if p in (1, 2, 3) else "?"
    return paradigm_class(text(rec.get("family")), phase)


def read_attributes(rec: dict, key: str) -> frozenset | None:
    """The attributes the tests or the model features of a final-method record read (None without r7_items)."""
    r7 = rec.get("r7_items")
    if not isinstance(r7, dict):
        return None
    return frozenset(str(a) for t in r7.get(key) or [] if isinstance(t, dict) for a in t.get("attributes") or [])


def extra_fields(rec: dict | None, phase: str) -> dict:
    """The further voted fields of a record (NO_VOTE for a missing record); r7_kind counts the model features too."""
    if not isinstance(rec, dict):
        return {f: NO_VOTE for f in (*EXTRA_FIELDS, *FINAL_EXTRA_FIELDS, "r7_kind")}
    wc = rec.get("written_content") or {}
    resid = rec.get("family") == RESIDUAL_FAMILY
    parts = [p for p in ("rows", "tests", "features") if int(wc.get(p) or 0)]
    return {"features": int(wc.get("features") or 0),
            "features_naming_values": int(wc.get("features_naming_values") or 0),
            "paradigm_class": rec.get("paradigm_class") or paradigm_class_of(rec, phase),
            "residual_nearest": (rec.get("residual") or {}).get("nearest") if resid else None,
            "member_sources": frozenset((text(x.get("kind")), text(x.get("name")))
                                        for x in rec.get("member_sources") or [] if isinstance(x, dict)),
            "test_attributes": read_attributes(rec, "tests"), "feature_attributes": read_attributes(rec, "features"),
            "r7_kind": "_and_".join(parts) if parts else "generic"}


def all_fields(kind: str, rec: dict, phase: str) -> dict:
    return {**base_fields(kind, rec), **extra_fields(rec, phase)}


# --------------------------------------------------------------------------------------------------------------------
# Overlaps
# --------------------------------------------------------------------------------------------------------------------
FN_FILE = re.compile(r"^\s*[\w./-]+\.(?:py|sh|sql|r|js|ts)\b[:\s]*")
FN_LEAD = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)")
DESCRIPTION = re.compile(r"^\s*[A-Za-z][A-Za-z-]*(?:\s+[A-Za-z][A-Za-z-]*)+\s*$")
FILE_NAME = re.compile(r"[\w./-]*\w\.(?:py|sh|sql|r|js|ts|ipynb)\b", re.I)
WILDCARD = (r"\*|all|any|each|every|everything|all of them|(?:all|any|each|every)(?: of)?(?: the)?(?: \d+)?"
            r"(?: (?:target|schema|output|other|the))*(?: (?:attributes?|fields?|columns?))")


def line_set(ranges: list[dict] | None) -> set[tuple[str, int]]:
    out = set()
    for r in ranges or []:
        lo, hi = r.get("from"), r.get("to")
        if isinstance(lo, int) and isinstance(hi, int) and hi >= lo and hi - lo < 100000:
            out.update((r.get("file"), n) for n in range(lo, hi + 1))
    return out


def fn_name(s: Any) -> str:
    """The function an entry names: its leading identifier (a qualified name by its last part, a leading file name
    skipped); '' where it opens with no identifier."""
    m = FN_LEAD.match(FN_FILE.sub("", str(s or "")))
    return m.group(1).rsplit(".", 1)[-1] if m else ""


def fn_names(rec: dict) -> frozenset[str]:
    return frozenset(n for n in (fn_name(s) for s in rec.get("function") or []) if n)


def method_overlap(x: dict, y: dict) -> float:
    """Final methods: the Jaccard of the deciding lines; records without lines: 0.5 for the same file and functions."""
    lx, ly = line_set(x.get("where")), line_set(y.get("where"))
    if lx & ly:
        return len(lx & ly) / len(lx | ly)
    if lx and ly:
        return 0.0
    fx = {r.get("file") for r in x.get("where") or [] if r.get("file")}
    fy = {r.get("file") for r in y.get("where") or [] if r.get("file")}
    nx = fn_names(x)
    if (not fx or not fy or fx & fy) and nx and nx == fn_names(y):
        return 0.5
    return 0.0


def creation_overlap(x: dict, y: dict) -> float:
    """Creation methods: the Jaccard of the calls (written call and run calls) of two records of one written call."""
    wx, wy = x.get("written_call"), y.get("written_call")
    if wx is None or wx != wy:
        return 0.0
    if x.get("file") and y.get("file") and x.get("file") != y.get("file"):
        return 0.0
    nx, ny = fn_names(x), fn_names(y)
    if nx and ny and not nx & ny:
        return 0.0
    cx, cy = {wx, *(x.get("run_calls") or [])}, {wy, *(y.get("run_calls") or [])}
    return len(cx & cy) / len(cx | cy)


def overlap_for(kind: str) -> Callable[[dict, dict], float]:
    return method_overlap if kind == "final_methods" else creation_overlap


def link_attributes(rec: dict) -> frozenset | None:
    """The attributes a record touches (letters and digits, lower case); None (links to all) for none or 'all'."""
    keys = []
    for a in rec.get("attributes") or []:
        phrase = re.sub(r"[\s_\-]+", " ", str(a).strip().strip("()[]{}\"'`").strip().lower()).strip()
        if phrase and re.fullmatch(WILDCARD, phrase):
            return None
        k = re.sub(r"[\W_]+", "", str(a).lower())
        if k:
            keys.append(k)
    return frozenset(keys) if keys else None


def linkable(x: dict, y: dict) -> bool:
    a, b = link_attributes(x), link_attributes(y)
    return a is None or b is None or bool(a & b)


class Gated:
    """The overlap of a unit C is asked about: 0 for two records that share no attribute. Matching the final methods
    with it repairs the greedy pairs (``swap_pairs``)."""

    def __init__(self, kind: str):
        self.ov = overlap_for(kind)
        self.repair = kind == "final_methods"

    def __call__(self, x: dict, y: dict) -> float:
        return self.ov(x, y) if linkable(x, y) else 0.0


# --------------------------------------------------------------------------------------------------------------------
# The pairing of creation methods (a unit C is asked about)
# --------------------------------------------------------------------------------------------------------------------
def cm_fn_names(rec: dict) -> frozenset:
    """The functions a creation record names; an entry that is a description (words only) names none."""
    f = rec.get("function") or []
    ents = [e for e in ([f] if isinstance(f, str) else list(f)) if not DESCRIPTION.match(str(e))]
    return frozenset(n for n in (fn_name(s) for s in ents) if n)


def cm_file_set(rec: dict) -> frozenset:
    """The base names (lower case) of the file names in a record's ``file`` and ``where``."""
    w = rec.get("where")
    texts = [str(rec.get("file") or "")] + ([str(t) for t in w] if isinstance(w, list) else [str(w or "")])
    return frozenset(m.group(0).rsplit("/", 1)[-1].lower() for t in texts for m in FILE_NAME.finditer(t))


def cm_files_ok(x: dict, y: dict) -> bool:
    if x.get("file") and y.get("file") and x.get("file") != y.get("file"):
        return bool(cm_file_set(x) & cm_file_set(y))
    return True


def fate_call(rec: dict) -> Any:
    return (rec.get("fate") or {}).get("call")


def same_paradigm(x: dict, y: dict) -> bool:
    px, py = (str(r.get("family")).split(".", 1)[0] if r.get("family") not in (None, "") else None for r in (x, y))
    return px is None or py is None or px == py


def call_jaccard(x: dict, y: dict) -> float:
    a = {x.get("written_call"), *(x.get("run_calls") or [])}
    b = {y.get("written_call"), *(y.get("run_calls") or [])}
    return len(a & b) / len(a | b)


def same_written_call(x: dict, y: dict) -> bool:
    w = x.get("written_call")
    if w is None or w != y.get("written_call") or not cm_files_ok(x, y):
        return False
    nx, ny = cm_fn_names(x), cm_fn_names(y)
    return not (nx and ny and not nx & ny)


def same_fate_call(x: dict, y: dict) -> bool:
    """Two written calls whose code the same later call replaced."""
    wx, wy = x.get("written_call"), y.get("written_call")
    if wx is None or wy is None or wx == wy or not cm_files_ok(x, y):
        return False
    if fate_call(x) is None or fate_call(x) != fate_call(y):
        return False
    nx, ny = cm_fn_names(x), cm_fn_names(y)
    return not (nx and ny and not nx & ny)


def greedy(edges: dict) -> list:
    """One-to-one pairs from ``edges`` {(i, j): order}, smallest order first."""
    ui, uj, out = set(), set(), []
    for _o, i, j in sorted((o, i, j) for (i, j), o in edges.items()):
        if i not in ui and j not in uj:
            ui.add(i)
            uj.add(j)
            out.append((i, j))
    return out


def cm_pairing(xs: list[dict], ys: list[dict]) -> tuple[dict, dict, list, list]:
    """Pass 1 pairs records of one written call, pass 2 the records left with the same fate call; both need a shared
    attribute and one paradigm. Returns (pass-1 edges, pass-2 edges, pass-1 pairs, pass-2 pairs)."""
    def ok(x: dict, y: dict) -> bool:
        return linkable(x, y) and same_paradigm(x, y)
    e1: dict = {}
    ok1 = [[same_written_call(x, y) and ok(x, y) for y in ys] for x in xs]
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            if not ok1[i][j]:
                continue
            agree = int(x.get("family") == y.get("family")) + int(fate_call(x) == fate_call(y))
            competes = sum(ok1[i]) > 1 or sum(ok1[k][j] for k in range(len(xs))) > 1
            if agree == 0 and competes:
                continue
            named = int(bool(cm_fn_names(x) & cm_fn_names(y)))
            e1[(i, j)] = (-named, -agree, -call_jaccard(x, y))
    p1 = greedy(e1)
    e2: dict = {}
    fi, fj = {i for i, _ in p1}, {j for _, j in p1}
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            if i in fi or j in fj:
                continue
            if same_fate_call(x, y) and ok(x, y):
                named = int(bool(cm_fn_names(x) & cm_fn_names(y)))
                e2[(i, j)] = (-named, -int(x.get("family") == y.get("family")),
                              abs(x["written_call"] - y["written_call"]), -call_jaccard(x, y))
    return e1, e2, p1, greedy(e2)


def cm_bridges(xs: list[dict], ys: list[dict], cs: list[dict], ab_pairs: list) -> dict:
    """Pass 3: an A record and a B record left unpaired whose partner in C's list is one record of C."""
    _e1, _e2, p1, p2 = cm_pairing(xs, cs)
    a_of_c = {k: i for i, k in p1 + p2}
    _e1, _e2, p1, p2 = cm_pairing(ys, cs)
    b_of_c = {k: j for j, k in p1 + p2}
    fi, fj = {i for i, _ in ab_pairs}, {j for _, j in ab_pairs}
    out = {}
    for k in sorted(set(a_of_c) & set(b_of_c)):
        i, j = a_of_c[k], b_of_c[k]
        if i not in fi and j not in fj:
            out[(i, j)] = ()
    return out


class Edge(float):
    """A creation-method edge: its value is the call Jaccard; ``pass_no`` 1 (same written call), 2 (same fate call) or
    3 (bridged by C); ``order`` its rank within the pass."""

    def __new__(cls, value: float, pass_no: int, order: tuple):
        obj = float.__new__(cls, value)
        obj.pass_no = pass_no
        obj.order = tuple(order)
        return obj

    @property
    def sortkey(self) -> tuple:
        return (self.pass_no, *self.order)


def is_edge(w: Any) -> bool:
    return isinstance(w, Edge) or w > 0


def sk(w: Any) -> tuple:
    """The order of an edge, best first."""
    return w.sortkey if isinstance(w, Edge) else (-w,)


def better(a: Any, b: Any) -> Any:
    if not is_edge(b):
        return a
    if not is_edge(a):
        return b
    return b if sk(b) < sk(a) else a


def is_fate(w: Any) -> bool:
    return isinstance(w, Edge) and w.pass_no == 2


def is_bridge(w: Any) -> bool:
    return isinstance(w, Edge) and w.pass_no == 3


class CmOverlap:
    """The creation-method overlap of two record lists: the ``Edge`` of a pair of the pairing, else 0.0. ``bridge``
    (C's list) adds pass 3."""

    def __init__(self, xs: list[dict], ys: list[dict], bridge: list[dict] | None = None):
        self.xs, self.ys = list(xs or []), list(ys or [])
        self.ix = {id(x): i for i, x in enumerate(self.xs)}
        self.iy = {id(y): j for j, y in enumerate(self.ys)}
        e1, e2, p1, p2 = cm_pairing(self.xs, self.ys)
        e3 = cm_bridges(self.xs, self.ys, list(bridge), p1 + p2) if bridge is not None else {}
        self.edges = {}
        for p, e in ((1, e1), (2, e2), (3, e3)):
            for (i, j), order in e.items():
                self.edges[(i, j)] = Edge(call_jaccard(self.xs[i], self.ys[j]), p, order)

    def __call__(self, x: dict, y: dict) -> Any:
        return self.edges.get((self.ix[id(x)], self.iy[id(y)]), 0.0)


# --------------------------------------------------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------------------------------------------------
@dataclass
class Cluster:
    a: list[int] = field(default_factory=list)
    b: list[int] = field(default_factory=list)
    pairs: list[tuple[int, int, float]] = field(default_factory=list)

    @property
    def kind(self) -> str:
        if self.a and self.b and len(self.pairs) == len(self.a) == len(self.b):
            return "aligned"
        return "presence" if not self.a or not self.b else "cut"


def swap_ok(diff: float, agree_after: int, taken: bool) -> bool:
    return diff <= SWAP_EPS + SWAP_TOL and agree_after == 2 and not taken


def swap_pairs(pairs: list, xs: list[dict], ys: list[dict], ov: Callable) -> list:
    """Two pairs of a cluster swap partners where both swapped edges exist, the swap makes the families agree in both
    pairs and costs at most SWAP_EPS of summed overlap. Candidates: most agreeing pairs gained first, then the smallest
    difference, then the positions; each pair swaps once."""
    pairs = list(pairs)
    cands = []
    for p in range(len(pairs)):
        for q in range(p + 1, len(pairs)):
            i1, j1, w1 = pairs[p]
            i2, j2, w2 = pairs[q]
            w12, w21 = ov(xs[i1], ys[j2]), ov(xs[i2], ys[j1])
            if not (is_edge(w12) and is_edge(w21)):
                continue
            ag = int(xs[i1].get("family") == ys[j1].get("family")) + int(xs[i2].get("family") == ys[j2].get("family"))
            ag2 = int(xs[i1].get("family") == ys[j2].get("family")) + int(xs[i2].get("family") == ys[j1].get("family"))
            if ag2 <= ag:
                continue
            diff = (float(w1) + float(w2)) - (float(w12) + float(w21))
            cands.append((ag2 - ag, diff, p, q, ag2, (i1, j2, w12), (i2, j1, w21)))
    used: set[int] = set()
    for _gain, diff, p, q, ag2, new_p, new_q in sorted(cands, key=lambda t: (-t[0], t[1], t[2], t[3])):
        if swap_ok(diff, ag2, p in used or q in used):
            pairs[p], pairs[q] = new_p, new_q
            used.update((p, q))
    return pairs


def match(xs: list[dict], ys: list[dict], ov: Callable) -> list[Cluster]:
    """The clusters of two coders' records (connected components of the overlap graph, singletons included), each with
    its greedy one-to-one pairs; ordered by their first record."""
    edges = [(i, j, w) for i in range(len(xs)) for j in range(len(ys)) if is_edge(w := ov(xs[i], ys[j]))]
    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def find(n):
        parent.setdefault(n, n)
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    for i in range(len(xs)):
        find(("a", i))
    for j in range(len(ys)):
        find(("b", j))
    for i, j, _w in edges:
        ra, rb = find(("a", i)), find(("b", j))
        if ra != rb:
            parent[rb] = ra
    comps: dict[tuple[str, int], Cluster] = {}
    for i in range(len(xs)):
        comps.setdefault(find(("a", i)), Cluster()).a.append(i)
    for j in range(len(ys)):
        comps.setdefault(find(("b", j)), Cluster()).b.append(j)
    used_a, used_b = set(), set()
    for i, j, w in sorted(edges, key=lambda e: (sk(e[2]), e[0], e[1])):
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        comps[find(("a", i))].pairs.append((i, j, w))
    if getattr(ov, "repair", False):
        for c in comps.values():
            if len(c.pairs) > 1:
                c.pairs[:] = swap_pairs(c.pairs, xs, ys, ov)
    return sorted(comps.values(), key=lambda c: (min(c.a) if c.a else 10 ** 6, min(c.b) if c.b else 10 ** 6))


def pairs_of(xs: list[dict], ys: list[dict], ov: Callable) -> list[tuple[int, int, float]]:
    return [p for c in match(xs, ys, ov) for p in c.pairs]


def one_to_one(xs: list[dict], ys: list[dict], ov: Callable) -> tuple[bool, list]:
    """Whether the pairs of ``xs`` and ``ys`` cover both sides (the same cut), and the pairs."""
    pairs = pairs_of(xs, ys, ov)
    return bool(xs) and len(pairs) == len(xs) == len(ys), pairs


def shared_lines(kind: str, x: dict, y: dict) -> int:
    """The deciding lines two records share: final methods the (file, line) pairs, creation methods the calls."""
    if kind == "final_methods":
        return len(line_set(x.get("where")) & line_set(y.get("where")))
    cx = {x.get("written_call"), *(x.get("run_calls") or [])} - {None}
    cy = {y.get("written_call"), *(y.get("run_calls") or [])} - {None}
    return len(cx & cy)


def line_jaccard(x: dict, y: dict) -> float:
    lx, ly = line_set(x.get("where")), line_set(y.get("where"))
    return len(lx & ly) / len(lx | ly) if lx | ly else 0.0


# --------------------------------------------------------------------------------------------------------------------
# Deciding a field
# --------------------------------------------------------------------------------------------------------------------
def majority(votes: dict[str, Any]) -> tuple[Any, frozenset[str]]:
    """The value at least two coders give, and who gives it; (NO_VOTE, {}) where no value has two votes."""
    counts = Counter(v for v in votes.values() if v is not NO_VOTE)
    for value, n in counts.most_common(1):
        if n >= 2:
            return value, frozenset(s for s, v in votes.items() if v is not NO_VOTE and v == value)
    return NO_VOTE, frozenset()


def pair_of(holders) -> str | None:
    h = set(holders)
    for a, b in (("A", "B"), ("A", "C"), ("B", "C")):
        if a in h and b in h:
            return f"{a}+{b}"
    return None


def decided_by_of(ballots: dict[str, dict]) -> str | None:
    """Who decided an item: the pairs that decided the fields A and B answer differently ('A+B' where there is none);
    None where one of them is undecided."""
    ab = [b for b in ballots.values() if b.get("A", NO_VOTE) != b.get("B", NO_VOTE)]
    if not ab:
        return "A+B"
    pairs = [b.get("decided_by") for b in ab]
    return ",".join(sorted({p for p in pairs if p})) if all(pairs) else None


def decide(spec: dict[str, str], vals: dict[str, dict | None], c_state: str,
           strict: bool = False) -> tuple[dict, dict, dict, dict]:
    """One item's fields from the coders' fields (None: no record). Returns (values, who decided each field, the
    ballots of the fields A and B do not share, the outcome of each such field). ``strict`` (only one of A and B valid):
    a field two coders do not share stays unresolved, set fields too."""
    final, dec, ballots, outs = {}, {}, {}, {}
    for f, kind in spec.items():
        v = {s: (vals[s][f] if vals.get(s) is not None else NO_VOTE) for s in VOTERS}
        a, b, c = v["A"], v["B"], v["C"]
        if a is not NO_VOTE and b is not NO_VOTE and a == b:
            final[f], dec[f] = a, "A+B"
            continue
        if c is NO_VOTE and c_state != "valid":
            outs[f] = "c_invalid" if c_state == "invalid" else "c_missing"
            if kind == SET and isinstance(a, frozenset) and isinstance(b, frozenset):
                final[f], dec[f] = a & b, "A+B (intersection)"
            else:
                final[f], dec[f] = None, None
            ballots[f] = {**v, "decided_by": dec[f]}
            continue
        present = {s: x for s, x in v.items() if x is not NO_VOTE}
        if strict:
            win, holders = majority(v)
            if win is NO_VOTE:
                final[f], dec[f], outs[f] = None, None, "split"
            else:
                final[f], dec[f], outs[f] = win, pair_of(holders), "decided"
        elif kind == SET and all(isinstance(x, frozenset) for x in present.values()) and len(present) >= 2:
            counts = Counter(e for x in present.values() for e in x)
            win = frozenset(e for e, n in counts.items() if n >= 2)
            pair = pair_of(frozenset(s for s, x in present.items() if x == win))
            final[f], dec[f], outs[f] = win, pair or "per_element", "decided" if pair else "per_element"
        elif kind == COUNT and all(isinstance(x, int) for x in present.values()) and len(present) == 3:
            med = int(statistics.median(present.values()))
            pair = pair_of(frozenset(s for s, x in present.items() if x == med))
            final[f], dec[f], outs[f] = med, pair or "median", "decided" if pair else "median"
        else:
            win, holders = majority(v)
            if win is NO_VOTE:
                final[f], dec[f], outs[f] = None, None, "split"
            else:
                final[f], dec[f], outs[f] = win, pair_of(holders), "decided"
        ballots[f] = {**v, "decided_by": dec[f]}
    return final, dec, ballots, outs


def item_outcome(outs: dict, asked: bool) -> str:
    if not outs:
        return "decided" if asked else "not_asked"
    vals = set(outs.values())
    for o in ("c_invalid", "c_missing"):
        if o in vals:
            return o
    if vals == {"split"}:
        return "split"
    if "split" in vals:
        return "partly"
    for o in ("median", "per_element"):
        if o in vals:
            return o
    return "decided"


def with_family_ballots(spec: dict, vals: dict, ballots: dict) -> dict:
    """``vals`` with each coder's family ballot replaced by its re-coded ballot (a coder without a record in the item
    gets the family ballot alone)."""
    out: dict = {}
    for s in VOTERS:
        b = ballots.get(s)
        fam = text(b) if b is not None else NO_VOTE
        if vals.get(s) is not None:
            out[s] = {**vals[s], "family": fam}
        elif b is not None:
            out[s] = {**{f: NO_VOTE for f in spec}, "family": fam}
        else:
            out[s] = None
    return out


def plain(v: Any) -> Any:
    if v is NO_VOTE:
        return None
    if isinstance(v, frozenset):
        return sorted((plain(x) for x in v), key=str)
    if isinstance(v, tuple):
        return [plain(x) for x in v]
    return v


def json_copy(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: json_copy(v) for k, v in x.items()}
    if isinstance(x, list):
        return [json_copy(v) for v in x]
    return x


def apply_method(kind: str, owner: dict, final: dict, phase: str, recs_of: dict[str, dict | None]) -> dict:
    """The owner's record with the voted values put back (an unresolved field becomes None)."""
    fam = final.get("family")
    resid = fam == RESIDUAL_FAMILY
    rec = json_copy(owner)
    rec["family"] = fam
    first = None if resid or not fam else str(fam).split(".")[0]
    rec["paradigm"] = None if first is None else (1 if phase.startswith("4_") and first == "4" else int(first))
    src = final.get("source")
    rec["source"] = {"kind": src[0], "name": src[1]} if src else None
    wc = dict(rec.get("written_content") or {})
    for k in ("rows", "tests", "tests_naming_values"):
        wc[k] = final.get(k)
    mt = final.get("models_tested")
    wc["models_tested"] = sorted(mt) if mt is not None else None
    wc["features"], wc["features_naming_values"] = final.get("features"), final.get("features_naming_values")
    rec["written_content"] = wc
    at = final.get("attributes")
    rec["attributes"] = sorted(at) if at is not None else None
    if kind == "creation_methods":
        fate = final.get("fate")
        rec["fate"] = {"kind": fate[0], "call": fate[1], "by": (owner.get("fate") or {}).get("by", "")} if fate else None
    pc = final.get("paradigm_class")
    rec["paradigm_class"] = pc
    ms = final.get("member_sources")
    rec["member_sources"] = [{"kind": k, "name": n} for k, n in sorted(ms)] if ms is not None else None
    if resid:
        rec["paradigm"] = PARADIGM_OF_CLASS.get(pc) if pc else None
        src_rec = owner if owner.get("family") == RESIDUAL_FAMILY else \
            next((r for r in recs_of.values() if isinstance(r, dict) and r.get("family") == RESIDUAL_FAMILY), None)
        res = dict((src_rec or {}).get("residual") or {})
        res["nearest"] = final.get("residual_nearest")
        res["group_4"] = (pc == "G4") if pc else None
        rec["residual"] = res
    else:
        rec["residual"] = None
    return rec


def rid(r: dict | None) -> str | None:
    if r is None:
        return None
    return str(r.get("id") or r.get("entry") or "")


def records_of(side: Side | None, kind: str) -> list[dict] | None:
    if side is None or not side.valid or not isinstance(side.answer, dict):
        return None
    return list(side.answer.get(kind) or [])


# --------------------------------------------------------------------------------------------------------------------
# The vote of one list of one unit
# --------------------------------------------------------------------------------------------------------------------
class Unit:
    def __init__(self, unit: str, phase: str, list_id: str, sides: dict[str, Side | None], c_state: str,
                 asked: bool, recoded: list[dict]):
        self.unit, self.phase, self.list_id = unit, phase, list_id
        self.sides, self.c_state, self.asked = sides, c_state, asked
        self.recoded = recoded
        self.items: dict[str, list[dict]] = {}
        self.dropped: list[dict] = []
        self.unresolved: list[dict] = []
        self.matching: list[dict] = []
        self.kept: list[dict] = []
        self.sided: Counter = Counter()
        self.n: Counter = Counter()
        self.made: list | None = None        # the first pass's items (final methods)
        self.attach: dict = {}               # item key -> (slot, record, info): the second pass's re-attachments
        self.attached: set = set()

    def fid(self, kind: str) -> str:
        prefix = FID_PREFIX[kind]
        self.n[prefix] += 1
        return f"{prefix}{self.n[prefix]}"

    def note_sides(self, ballots: dict) -> None:
        """Count which of A and B C sides with on the fields they do not share."""
        for b in ballots.values():
            c = b.get("C", NO_VOTE)
            if c is NO_VOTE:
                continue
            if c == b.get("A", NO_VOTE) and c != b.get("B", NO_VOTE):
                self.sided["A"] += 1
            elif c == b.get("B", NO_VOTE) and c != b.get("A", NO_VOTE):
                self.sided["B"] += 1
            elif c != b.get("A", NO_VOTE) and c != b.get("B", NO_VOTE):
                self.sided["neither"] += 1

    def records_by_support(self, kind: str, support: dict) -> dict[str, dict | None]:
        out: dict[str, dict | None] = {}
        for s in VOTERS:
            r_id = support.get(s)
            recs = records_of(self.sides.get(s), kind) or []
            out[s] = next((r for r in recs if rid(r) == r_id), None) if r_id is not None else None
        return out

    # -- items --------------------------------------------------------------------------------------------------------
    def vote_item(self, kind: str, owner: dict, vals: dict, support: dict, how: str, strict: bool,
                  owner_slot: str | None, family_ballots: dict | None) -> dict:
        recs = self.records_by_support(kind, support)
        vals = {s: (None if vals.get(s) is None else {**vals[s], **extra_fields(recs[s], self.phase)})
                for s in VOTERS}
        spec = SPEC[kind]
        dvals = with_family_ballots(spec, vals, family_ballots) if family_ballots is not None else vals
        final, dec, ballots, outs = decide(spec, dvals, self.c_state, strict=strict)
        self.note_sides(ballots)
        rec = apply_method(kind, owner, final, self.phase, recs)
        unresolved = sorted(f for f in spec if final.get(f) is None and f in outs and outs[f] not in
                            ("decided", "median", "per_element"))
        out = {"fid": self.fid(kind), "status": "unresolved" if unresolved else "final", "how": how,
               "support": support, "record_from": owner_slot, "record": rec, "decided_by": dec,
               "decided_by_item": decided_by_of(ballots) if ballots else "A+B",
               "ballots": {f: {k: plain(x) for k, x in b.items()} for f, b in sorted(ballots.items())},
               "outcome": item_outcome(outs, self.asked), "unresolved_fields": unresolved,
               "fields": {f: plain(v) for f, v in final.items()}}
        if unresolved:
            self.unresolved.append({"list": kind, "fid": out["fid"], "fields": unresolved,
                                    "values": {s: ({f: plain(vals[s][f]) for f in unresolved} if vals.get(s) else None)
                                               for s in VOTERS}})
        self.items.setdefault(kind, []).append(out)
        return out

    def item(self, kind: str, owner: dict, vals: dict, support: dict, how: str, strict: bool = False,
             owner_slot: str | None = None) -> dict:
        """One item, with its re-attached record, its re-coded family ballots and the mark of a disputed family."""
        key = (kind, id(owner), how, tuple(sorted(support.items()))) if (self.attach or self.made is not None) \
            else None
        att = self.attach.get(key) if self.attach else None
        if att is not None:
            s, rec, _info = att
            vals = {**vals, s: base_fields(kind, rec)}
            support = {**support, s: rid(rec)}
        tgt = self.recoded_target(kind, owner)
        rb = tgt["ballots"] if tgt is not None else None
        it = self.vote_item(kind, owner, vals, support, how, strict, owner_slot, rb)
        if tgt is not None:
            self.mark_recoded(kind, it, tgt, vals)
        if self.made is not None:
            self.made.append((key, it))
        if att is not None:
            it["reattached"] = {"slot": att[0], "id": rid(att[1]), "shared_lines": att[2]["shared_lines"],
                                "was": att[2]["was"]}
        if kind == "final_methods" and \
                (all(vals.get(s) is not None for s in VOTERS) if rb is None
                 else all(rb.get(s) is not None for s in VOTERS)) \
                and (it.get("decided_by") or {}).get("family") == "A+B" \
                and (vals["C"].get("family") != vals["A"].get("family") if rb is None
                     else text(rb["C"]) != text(rb["A"])):
            if it.get("status") == "final":
                it["status"] = DISPUTED
            it["disputed_2_of_3"] = ["family"]
        return it

    def recoded_target(self, kind: str, owner: dict) -> dict | None:
        """The re-coded step whose deciding lines this item's record carries (final methods, second pass)."""
        if kind != "final_methods" or self.list_id != "fm" or self.made is not None or not self.recoded:
            return None
        lines = frozenset(line_set(owner.get("where")))
        hits = [t for t in self.recoded if t["lines"] == lines]
        return hits[0] if hits else None

    def mark_recoded(self, kind: str, it: dict, tgt: dict, vals: dict) -> None:
        rb = tgt["ballots"]
        if "family" in (it.get("unresolved_fields") or []):
            for u in reversed(self.unresolved):
                if u.get("list") == kind and u.get("fid") == it["fid"]:
                    u["values"] = {s: {**(v if v is not None else {f: None for f in u["fields"]}),
                                       "family": plain(text(rb[s]))} for s, v in (u.get("values") or {}).items()}
                    break
        replaced = {s: (vals[s].get("family") if vals.get(s) is not None else None) for s in VOTERS}
        it["family_source"] = {"source": "re-coding", "id": tgt["id"], "ballots": dict(rb), "replaced": replaced}

    def listed(self, kind: str, status: str, how: str, recs: dict[str, list[dict]], why: str) -> None:
        """Records in no item (one call is one group: one disputed span): dropped, unresolved or kept for a check."""
        key = "L" + FID_PREFIX[kind]
        self.n[key] += 1
        group = f"{FID_PREFIX[kind]}-L{self.n[key]}"
        for s, rs in recs.items():
            for r in rs:
                if self.attached and id(r) in self.attached:
                    continue
                entry = {"list": kind, "group": group, "slot": s, "id": r.get("id") or r.get("entry"), "how": how,
                         "why": why, "status": status, "record": r}
                split = self.gate_split(kind, s, r)
                if split:
                    entry["gate_split"] = split
                if status == "kept_for_check":
                    self.kept.append(entry)
                    continue
                (self.dropped if status == "dropped" else self.unresolved).append(entry)

    def gate_split(self, kind: str, slot: str, rec: dict) -> list[str]:
        """The other coders' records that overlap ``rec`` but share no attribute with it (the gate parted them)."""
        if not self.asked:
            return []
        out = []
        ov = overlap_for(kind)
        for t in VOTERS:
            ys = records_of(self.sides.get(t), kind) if t != slot else None
            if not ys:
                continue
            out += [f"{t}:{rid(y)}" for y in ys if ov(rec, y) > 0 and not linkable(rec, y)]
        return out

    # -- the list -----------------------------------------------------------------------------------------------------
    def records(self, kind: str) -> None:
        """The list's vote; the final methods are voted twice: the first pass finds the re-attachments."""
        if kind != "final_methods":
            self.vote_records(kind)
            return
        snap = {"had": kind in self.items, "items": list(self.items.get(kind, [])), "dropped": len(self.dropped),
                "unresolved": len(self.unresolved), "matching": len(self.matching), "kept": len(self.kept),
                "sided": Counter(self.sided), "n": Counter(self.n)}
        self.made = []
        self.vote_records(kind)
        plan = self.plan_reattach(kind, self.made, self.dropped[snap["dropped"]:] + self.kept[snap["kept"]:])
        self.made = None
        if snap["had"]:
            self.items[kind] = snap["items"]
        else:
            self.items.pop(kind, None)
        for name in ("dropped", "unresolved", "matching", "kept"):
            del getattr(self, name)[snap[name]:]
        self.sided, self.n = snap["sided"], snap["n"]
        self.attach, self.attached = plan, {id(v[1]) for v in plan.values()}
        try:
            self.vote_records(kind)
        finally:
            self.attach, self.attached = {}, set()

    def plan_reattach(self, kind: str, made: list, listed: list) -> dict:
        """Each record matched to nothing (a presence record, a record only C has) that backs no item goes to the item
        without a record of its coder whose voted record shares the most deciding lines with it (ties: the item whose
        voted family is the record's family, then the line Jaccard, then the item's order, then the record's)."""
        backing = {(s, v) for _k, it in made for s, v in (it.get("support") or {}).items() if v is not None}
        cands = []
        for ri, e in enumerate(listed):
            s, r = e.get("slot"), e.get("record")
            if not isinstance(r, dict) or (s, rid(r)) in backing or e.get("how") not in REATTACH_HOWS:
                continue
            rfam = base_fields(kind, r).get("family")
            for ii, (key, it) in enumerate(made):
                if (it.get("support") or {}).get(s) is not None:
                    continue
                sh = shared_lines(kind, r, it.get("record") or {})
                if sh:
                    fm = int(bool(rfam) and (it.get("fields") or {}).get("family") == rfam)
                    cands.append((sh, line_jaccard(r, it.get("record") or {}), ii, ri, key, e, fm))
        plan: dict = {}
        used_r: set = set()
        used_is: set = set()
        for sh, _jac, ii, ri, key, e, _fm in sorted(cands, key=lambda t: (-t[0], -t[6], -t[1], t[2], t[3])):
            s = e["slot"]
            if ri in used_r or (ii, s) in used_is:
                continue
            plan[key] = (s, e["record"], {"shared_lines": sh, "was": e.get("how")})
            used_r.add(ri)
            used_is.add((ii, s))
        return plan

    def overlap(self, kind: str, xs: list[dict], ys: list[dict], bridge: list[dict] | None = None) -> Callable:
        if self.asked and kind == "creation_methods":
            return CmOverlap(xs, ys, bridge=bridge if self.c_state == "valid" and bridge is not None else None)
        if self.asked:
            return Gated(kind)
        return overlap_for(kind)

    def vote_records(self, kind: str) -> None:
        final_m = kind == "final_methods"
        xa, xb, xc = (records_of(self.sides.get(s), kind) for s in VOTERS)
        if xa is None and xb is None:
            return
        if xa is None or xb is None:
            self.one_valid(kind, "A" if xa is not None else "B", xa if xa is not None else xb, xc)
            return
        clusters = match(xa, xb, self.overlap(kind, xa, xb, bridge=xc))
        att: dict[int, list[int]] = {}
        c_only: list[int] = []
        ov_ca = self.overlap(kind, xc, xa) if xc is not None else None
        ov_cb = self.overlap(kind, xc, xb) if xc is not None else None
        for k, cr in enumerate(xc or []):
            bw, bci = None, None
            for ci, cl in enumerate(clusters):
                for w in [ov_ca(cr, xa[i]) for i in cl.a] + [ov_cb(cr, xb[j]) for j in cl.b]:
                    if is_edge(w) and (bw is None or sk(w) < sk(bw)):
                        bw, bci = w, ci
            if bci is not None:
                att.setdefault(bci, []).append(k)
            else:
                c_only.append(k)
        for ci, cl in enumerate(clusters):
            cks = att.get(ci, [])
            cs = [xc[k] for k in cks] if xc is not None else []
            if cl.kind == "aligned":
                c_of = self.c_partners(cl.pairs, cks, xa, xb, xc, ov_ca, ov_cb, kind)
                for i, j, w in cl.pairs:
                    c_rec, c_w = c_of.get(i, (None, 0.0))
                    vals = {"A": base_fields(kind, xa[i]), "B": base_fields(kind, xb[j]),
                            "C": base_fields(kind, c_rec) if c_rec is not None else None}
                    it = self.item(kind, xa[i], vals, {"A": rid(xa[i]), "B": rid(xb[j]),
                                                       "C": rid(c_rec) if c_rec else None}, "aligned", owner_slot="A")
                    entry = {"list": kind, "A": rid(xa[i]), "B": rid(xb[j]), "C": rid(c_rec) if c_rec else None,
                             "overlap": round(w, 4), "overlap_C": round(c_w, 4), "fid": it["fid"]}
                    if is_fate(w):
                        entry["key"] = "fate"
                    if is_bridge(w):
                        entry["key"] = "bridge"
                    if is_fate(c_w):
                        entry["key_C"] = "fate"
                    self.matching.append(entry)
                used = {id(c) for c, _w in c_of.values()}
                extra = [xc[k] for k in cks if id(xc[k]) not in used] if xc is not None else []
                if extra:
                    self.listed(kind, "kept_for_check" if final_m else "dropped", "c_extra", {"C": extra},
                                "A+B (cut alike; C's record backs no pair)")
            elif cl.kind == "presence":
                x = "A" if cl.a else "B"
                xs = [xa[i] for i in cl.a] if x == "A" else [xb[j] for j in cl.b]
                self.presence(kind, x, "B" if x == "A" else "A", xs, cs)
            else:
                self.cut(kind, [xa[i] for i in cl.a], [xb[j] for j in cl.b], cs)
        if xc is not None and c_only:
            self.listed(kind, "kept_for_check" if final_m else "dropped", "c_only", {"C": [xc[k] for k in c_only]},
                        "A+B (both lack it)")

    def c_partners(self, pairs: list, cks: list[int], xa: list[dict], xb: list[dict], xc: list[dict] | None,
                   ov_ca: Any, ov_cb: Any, kind: str) -> dict[int, tuple[dict, float]]:
        """C's records of an aligned cluster assigned to its pairs one to one: best overlap first (with the pair's A or
        B record), then the C record that codes the pair's step alike, then the orders of the pairs and of C."""
        cand = []
        for i, j, _w in pairs:
            for k in cks:
                ea, eb = ov_ca(xc[k], xa[i]), ov_cb(xc[k], xb[j])
                cw = better(ea, eb)
                if is_edge(cw):
                    if isinstance(cw, Edge):
                        cw = Edge(max(float(ea), float(eb)), cw.pass_no, cw.order)
                    cand.append((cw, self.c_content(kind, xc[k], xa[i], xb[j]), i, k))
        out: dict[int, tuple[dict, float]] = {}
        used_k: set[int] = set()
        for cw, _cc, i, k in sorted(cand, key=lambda t: (sk(t[0]), -t[1], t[2], t[3])):
            if i in out or k in used_k:
                continue
            out[i] = (xc[k], cw)
            used_k.add(k)
        if len(out) > 1 and kind == "final_methods":
            out = self.swap_c_partners(pairs, out, xa, xb, ov_ca, ov_cb)
        return out

    @staticmethod
    def swap_c_partners(pairs: list, out: dict, xa: list[dict], xb: list[dict], ov_ca: Any, ov_cb: Any) -> dict:
        """Two pairs swap their C records under the rule of ``swap_pairs`` (C's family is A's or B's in a pair)."""
        jof = {i: j for i, j, _w in pairs}
        order = [i for i, _j, _w in pairs if i in out]
        out = dict(out)

        def weight(i: int, c: dict) -> float:
            return max(float(ov_ca(c, xa[i])), float(ov_cb(c, xb[jof[i]])))

        def agree(i: int, c: dict) -> int:
            return int(c.get("family") in (xa[i].get("family"), xb[jof[i]].get("family")))
        cands = []
        for p in range(len(order)):
            for q in range(p + 1, len(order)):
                i1, i2 = order[p], order[q]
                (c1, w1), (c2, w2) = out[i1], out[i2]
                w12, w21 = weight(i1, c2), weight(i2, c1)
                if not (w12 > 0 and w21 > 0):
                    continue
                ag, ag2 = agree(i1, c1) + agree(i2, c2), agree(i1, c2) + agree(i2, c1)
                if ag2 <= ag:
                    continue
                diff = (float(w1) + float(w2)) - (w12 + w21)
                cands.append((ag2 - ag, diff, p, q, ag2, i1, i2, (c2, w12), (c1, w21)))
        used: set[int] = set()
        for _gain, diff, p, q, ag2, i1, i2, new1, new2 in sorted(cands, key=lambda t: (-t[0], t[1], t[2], t[3])):
            if swap_ok(diff, ag2, p in used or q in used):
                out[i1], out[i2] = new1, new2
                used.update((p, q))
        return out

    @staticmethod
    def c_content(kind: str, c: dict, a: dict, b: dict) -> int:
        """2 where C's record has the fields of A's or B's record, 1 where its family is theirs, else 0."""
        fc = base_fields(kind, c)
        if fc == base_fields(kind, a) or fc == base_fields(kind, b):
            return 2
        return int(bool(c.get("family")) and c.get("family") in (a.get("family"), b.get("family")))

    def presence(self, kind: str, x: str, other: str, xs: list[dict], cs: list[dict]) -> None:
        final_m = kind == "final_methods"
        if self.c_state != "valid":
            for r in xs:
                self.listed(kind, "unresolved", "presence", {x: [r]}, f"presence dispute, C {self.c_state}")
            return
        pairs = pairs_of(xs, cs, self.overlap(kind, xs, cs))
        with_c = {i: j for i, j, _w in pairs}
        for i, r in enumerate(xs):
            if i in with_c:
                c_rec = cs[with_c[i]]
                vals = {x: base_fields(kind, r), other: None, "C": base_fields(kind, c_rec)}
                self.item(kind, r, vals, {x: rid(r), other: None, "C": rid(c_rec)}, f"presence {x}+C", owner_slot=x)
            else:
                self.listed(kind, "kept_for_check" if final_m else "dropped", "presence", {x: [r]},
                            f"{other}+C (only {x} has it)")
        extra = [c for j, c in enumerate(cs) if j not in set(with_c.values())]
        if extra:
            self.listed(kind, "kept_for_check" if final_m else "dropped", "c_extra", {"C": extra},
                        "A+B (no record of theirs pairs with it)")

    def cut(self, kind: str, sa: list[dict], sb: list[dict], cs: list[dict]) -> None:
        if self.c_state != "valid":
            self.listed(kind, "unresolved", "cut", {"A": sa, "B": sb}, f"cut dispute, C {self.c_state}")
            return
        eq_a, pa = one_to_one(cs, sa, self.overlap(kind, cs, sa))
        eq_b, pb = one_to_one(cs, sb, self.overlap(kind, cs, sb))
        if eq_a == eq_b:
            self.listed(kind, "unresolved", "cut_unresolved", {"A": sa, "B": sb, "C": cs},
                        "C's cut equals both or neither of A's and B's")
            return
        w, l, ws, ls, pw = ("A", "B", sa, sb, pa) if eq_a else ("B", "A", sb, sa, pb)
        partner = {i: cs[k] for k, i, _ in pw}
        ov_l = self.overlap(kind, ws, ls)
        sel = []
        for r in ws:
            lrec, lw = None, None
            for y in ls:
                yw = ov_l(r, y)
                if is_edge(yw) and (lw is None or sk(yw) < sk(lw)):
                    lrec, lw = y, yw
            sel.append((lrec, lw))

        def ballots_of(i: int, r: dict) -> dict:
            lrec = sel[i][0]
            return {w: base_fields(kind, r), l: base_fields(kind, lrec) if lrec is not None else None,
                    "C": base_fields(kind, partner[i]) if i in partner else None}
        voted = {i: plain(decide({"family": CAT}, ballots_of(i, r), self.c_state)[0].get("family"))
                 for i, r in enumerate(ws)}
        self.one_item(kind, ws, sel, voted)
        for i, r in enumerate(ws):
            lrec = sel[i][0]
            self.item(kind, r, ballots_of(i, r), {w: rid(r), l: rid(lrec) if lrec else None,
                                                  "C": rid(partner.get(i)) if i in partner else None},
                      f"cut {w}+C", owner_slot=w)
        kept = kind == "final_methods" and len(ls) > len(ws)
        self.listed(kind, "kept_for_check" if kept else "dropped", "cut", {l: ls}, f"{w}+C (the cut of {w} and C)")

    @staticmethod
    def one_item(kind: str, ws: list[dict], sel: list, voted: dict) -> None:
        """A losing record that is the best match of two or more winning records keeps its ballot in one item only:
        most shared deciding lines, then the item whose voted family is the record's, then the better match, then the
        first item. ``sel`` is changed in place."""
        groups: dict[int, list[int]] = {}
        for i, (lrec, _lw) in enumerate(sel):
            if lrec is not None:
                groups.setdefault(id(lrec), []).append(i)
        for idx in groups.values():
            if len(idx) < 2:
                continue
            lrec = sel[idx[0]][0]
            shared = {i: shared_lines(kind, lrec, ws[i]) for i in idx}
            top = max(shared.values())
            tied = [i for i in idx if shared[i] == top]
            lfam = base_fields(kind, lrec).get("family")
            fm = {i: int(bool(lfam) and voted.get(i) == lfam) for i in idx}
            keep = min(tied, key=lambda i: (-fm[i], sk(sel[i][1]), i))
            for i in idx:
                if i != keep:
                    sel[i] = (None, None)

    def one_valid(self, kind: str, x: str, xs: list[dict], xc: list[dict] | None) -> None:
        other = "B" if x == "A" else "A"
        if xc is None:
            for r in xs:
                self.listed(kind, "unresolved", "one_valid", {x: [r]}, f"only {x} valid, C {self.c_state}")
            return
        pairs = pairs_of(xs, xc, self.overlap(kind, xs, xc))
        with_c = {i: k for i, k, _w in pairs}
        for i, r in enumerate(xs):
            if i in with_c:
                vals = {x: base_fields(kind, r), other: None, "C": base_fields(kind, xc[with_c[i]])}
                self.item(kind, r, vals, {x: rid(r), other: None, "C": rid(xc[with_c[i]])}, f"one valid {x}+C",
                          strict=True, owner_slot=x)
            else:
                self.listed(kind, "unresolved", "one_valid", {x: [r]}, f"only {x} valid and C lacks it")
        for k in range(len(xc)):
            if k not in set(with_c.values()):
                self.listed(kind, "unresolved", "one_valid", {"C": [xc[k]]}, f"only {x} valid and it lacks it")


def differences(kind: str, a: dict, b: dict, phase: str) -> int:
    """The items in which A's and B's lists differ: each cluster that is not aligned, each aligned pair whose
    compared fields differ."""
    n = 0
    xa, xb = list(a.get(kind) or []), list(b.get(kind) or [])
    for cl in match(xa, xb, overlap_for(kind)):
        if cl.kind != "aligned":
            n += 1
            continue
        for i, j, _w in cl.pairs:
            if all_fields(kind, xa[i], phase) != all_fields(kind, xb[j], phase):
                n += 1
    return n


def dispute(list_id: str, a: Side | None, b: Side | None, phase: str) -> tuple[bool, str]:
    """Whether coder C is asked the list: A's and B's lists differ (``differences``), or only one of them is valid."""
    av, bv = bool(a and a.valid), bool(b and b.valid)
    if av and bv:
        d = differences(LISTS[list_id], a.answer, b.answer, phase)
        return d > 0, (f"{d} differing items" if d else "A and B agree")
    return (True, "one of A and B valid") if av != bv else (False, "both invalid")


def agreed_records(doc: dict) -> list[dict]:
    """The final-methods records A and B decided alike in a vote document (what C reads as the final steps of a phase
    where it was not asked the final methods)."""
    return [it["record"] for it in (doc.get("items") or {}).get(LISTS["fm"]) or []
            if it.get("status") == "final" and it.get("decided_by_item") == "A+B"]


def vote_list(run: str, phase: str, list_id: str, sides: dict[str, Side | None], recoded: list[dict] = (),
              models: dict | None = None) -> dict:
    """The vote document of one list (``fm`` or ``cm``) of one unit from the coders' sides."""
    kind = LISTS[list_id]
    a, b = sides.get("A"), sides.get("B")
    av, bv = bool(a and a.valid), bool(b and b.valid)
    asked, why = dispute(list_id, a, b, phase)
    c = sides.get("C")
    state = "not_asked" if not asked else "missing" if c is None else "valid" if c.valid else "invalid"
    use = {"A": a, "B": b, **({"C": c} if state in ("valid", "invalid") else {})}
    doc = {"schema": SCHEMA, "unit": f"{run}/{phase}", "run": run, "phase": phase, "list_id": list_id,
           "models": dict(models or MODELS), "a_valid": av, "b_valid": bv, "c_asked": asked, "c_state": state,
           "dispute": why}
    if not av and not bv:
        return {**doc, "outcome": "both_invalid", "items": {}, "dropped": [], "unresolved": [], "matching": [],
                "document_problems": [], "counts": {"items": 0}, "sided": {}}
    u = Unit(f"{run}/{phase}", phase, list_id, use, state, asked, list(recoded))
    u.records(kind)
    probs, seen = [], set()
    for s in VOTERS:
        sd = use.get(s)
        if sd is None or not sd.valid:
            continue
        for p in sd.answer.get("document_problems") or []:
            key = str(p.get("where") or "").strip().lower()
            if key not in seen:
                seen.add(key)
                probs.append({**p, "from": s})
    items = [it for its in u.items.values() for it in its]
    listed = u.dropped + u.unresolved + u.kept
    counts = {"items": len(items), "final": sum(1 for it in items if it["status"] == "final"),
              "unresolved": len(u.unresolved), "dropped": len(u.dropped),
              "outcomes": dict(sorted(Counter(it["outcome"] for it in items).items())),
              "decided_by": dict(sorted(Counter(it["decided_by_item"] for it in items if it["decided_by_item"]).items())),
              "cuts": sum(1 for x in listed if x.get("how") in ("cut", "cut_unresolved")),
              "presence": sum(1 for x in listed if x.get("how") == "presence")}
    out = {**doc, "outcome": "not_asked" if not asked else ("decided" if not u.unresolved else "partly"),
           "items": u.items, "dropped": u.dropped, "unresolved": u.unresolved, "matching": u.matching,
           "document_problems": probs, "counts": counts, "sided": dict(u.sided)}
    if u.kept:
        out["kept_for_check"] = u.kept
        counts["kept_for_check"] = len(u.kept)
    return out


# --------------------------------------------------------------------------------------------------------------------
# The sides of a list from the answer files
# --------------------------------------------------------------------------------------------------------------------
def is_id(a: Any) -> bool:
    k = re.sub(r"[\W_]+", "", str(a).lower())
    return bool(k) and k == ID_ATTRIBUTE


def drop_id(recs: list) -> list:
    """Records without the output id among their attributes; a record that names only it is left out."""
    out = []
    for r in recs:
        if isinstance(r, dict) and isinstance(r.get("attributes"), list) and any(is_id(a) for a in r["attributes"]):
            keep = [a for a in r["attributes"] if not is_id(a)]
            if any(str(a).strip() for a in keep):
                out.append({**r, "attributes": keep})
        else:
            out.append(r)
    return out


def side_of(answer_file: dict | None, phase: str) -> Side | None:
    """A coder's side of a list from its answer file: the list's records and document problems when valid."""
    if answer_file is None:
        return None
    if not answer_file.get("valid"):
        return Side(None, False)
    ans = answer_file["answer"]
    kind = ans.get("list")
    recs = list(ans.get(kind) or [])
    if phase == ID_RULE_PHASE:
        recs = drop_id(recs)
    return Side({kind: recs, "document_problems": list(ans.get("document_problems") or [])}, True)


def read_answer(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def fm_side(fm1: dict | None, fm2: dict | None, phase: str) -> Side | None:
    """A coder's final-methods side from its answer files: its review pass when it is valid, else its first pass."""
    s1, s2 = side_of(fm1, phase), side_of(fm2, phase)
    return next((x for x in (s2, s1) if x is not None and x.valid), s2 or s1)


def unit_sides(coders: Path, run: str, phase: str, list_id: str) -> dict[str, Side | None]:
    """The final methods: a coder's review pass when it is valid, else its first pass. The creation methods: its
    answer."""
    folder = coders / run / phase
    sides: dict[str, Side | None] = {}
    for s in VOTERS:
        if list_id == "cm":
            sides[s] = side_of(read_answer(folder / f"cm.{s}.json"), phase)
        else:
            sides[s] = fm_side(read_answer(folder / f"fm1.{s}.json"), read_answer(folder / f"fm2.{s}.json"), phase)
    return sides


def recoded_steps(path: Path) -> dict[str, list[dict]]:
    """The re-coded steps by unit ('<run>/<phase>'), with their deciding lines."""
    if not path.is_file():
        return {}
    out: dict[str, list[dict]] = {}
    for st in json.loads(path.read_text(encoding="utf-8"))["steps"]:
        out.setdefault(f"{st['run']}/{st['phase']}", []).append(
            {"id": st["id"], "lines": frozenset(line_set(st["where"])), "ballots": dict(st["ballots"])})
    return out


def dumps(obj: Any) -> str:
    def default(v: Any) -> Any:
        if isinstance(v, (set, frozenset)):
            return sorted(v, key=str)
        if isinstance(v, tuple):
            return list(v)
        return str(v)
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False, default=default) + "\n"


def vote_all(annotations: Path, out: Path, runs: list[str] | None = None) -> int:
    """Vote every unit of ``annotations/coders`` into ``out/<run>/<phase>/{fm,cm}.json``. Returns the files written."""
    coders = annotations / "coders"
    recoded = recoded_steps(annotations / "recoding" / "recoded_steps.json")
    n = 0
    for run_dir in sorted(p for p in coders.iterdir() if p.is_dir()):
        if runs and run_dir.name not in runs:
            continue
        for phase in PHASES:
            if not (run_dir / phase).is_dir():
                continue
            for list_id in LISTS:
                sides = unit_sides(coders, run_dir.name, phase, list_id)
                if sides["A"] is None and sides["B"] is None:
                    continue
                doc = vote_list(run_dir.name, phase, list_id, sides,
                                recoded.get(f"{run_dir.name}/{phase}", []) if list_id == "fm" else [])
                path = out / run_dir.name / phase / f"{list_id}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(dumps(doc), encoding="utf-8")
                n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vote the coders' method annotations (annotations/coders) into one "
                                             "record list per unit and list.")
    ap.add_argument("--annotations", type=Path, default=Path("annotations"),
                    help="the folder with coders/ and recoding/ (default: annotations)")
    ap.add_argument("--out", type=Path, required=True, help="where the votes go: <out>/<run>/<phase>/{fm,cm}.json")
    ap.add_argument("--runs", nargs="*", help="only these runs")
    args = ap.parse_args(argv)
    n = vote_all(args.annotations, args.out, args.runs)
    print(f"{n} vote files written to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
