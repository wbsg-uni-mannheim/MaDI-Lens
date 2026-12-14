"""The coding of runs: the coders' requests stage by stage, their answers, and the vote.

For each run and phase (a unit):

- P1: coders A and B code the final methods, first pass (``fm1``; one request for both);
- P2: A and B review their first pass (``fm2``), each with its own records (only where its fm1 is valid);
- P3: A and B code the creation methods (``cm``), each with its own final steps: its fm2 records when valid, else
  its fm1 records when valid, else none;
- C1: coder C codes fm1 where A's and B's final methods differ (``vote.dispute``: both valid and differing, or only
  one of them valid);
- C2: C reviews its first pass where it is valid;
- C3: C codes cm where A's and B's creation methods differ, with its own final steps where it coded the final
  methods, else the records A and B agreed on (both valid), else none.

Each answer is written to ``<out>/coders/<run>/<phase>/<list>.<coder>.json``; ``vote.vote_all`` then votes them.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import coders as K
from . import requests as R
from . import validate as VAL
from . import vote as V
from .texts import SETTINGS, Prompts

ANSWER_SCHEMA = "madilens-coder-answer"
INPUT_SCHEMA = "madilens-coder-input"
PAIR, THIRD = ("A", "B"), "C"


# --------------------------------------------------------------------------------------------------------------------
# Settings and inputs
# --------------------------------------------------------------------------------------------------------------------
@dataclass
class Settings:
    """The method's settings beside the prompts (``texts.SETTINGS``): the cut of the trace view that the final-methods
    lists get (calls naming a given input or a skill) and each phase's step kinds (the review pass)."""
    given: list[str]
    skills: list[str]
    kinds: dict[str, list[str]]

    @classmethod
    def read(cls, path: Path) -> "Settings":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(list(d["cut"]["given"]), list(d["cut"]["skills"]), {k: list(v) for k, v in d["kinds"].items()})


def builder(prompts: Path, phase_files: Path, settings: Settings) -> R.Builder:
    phases = {p: (Path(phase_files) / f"{p}.md").read_bytes().decode("utf-8") for p in V.PHASES}
    return R.Builder(Prompts(prompts), phases, settings.given, settings.skills, settings.kinds)


def write_input(folder: Path, run: str, label: str, view: str, files: str, file_lines: dict) -> None:
    """A run's coder input: ``view.md`` (the blinded trace view), ``files.md`` (the final-files block) and
    ``input.json`` (the run, its label, the line count of every file of the block)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "view.md").write_bytes(view.encode("utf-8"))
    (folder / "files.md").write_bytes(files.encode("utf-8"))
    meta = {"schema": INPUT_SCHEMA, "run": run, "label": label, "view_sha256": R.sha256(view),
            "files_sha256": R.sha256(files), "file_lines": file_lines}
    (folder / "input.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def read_input(folder: Path) -> R.RunInput:
    meta = json.loads((folder / "input.json").read_text(encoding="utf-8"))
    view = (folder / "view.md").read_bytes().decode("utf-8")
    files = (folder / "files.md").read_bytes().decode("utf-8")
    if R.sha256(view) != meta["view_sha256"] or R.sha256(files) != meta["files_sha256"]:
        raise ValueError(f"{folder}: view.md or files.md is not the file input.json names")
    return R.RunInput.of(meta["run"], meta["label"], view, files, meta["file_lines"])


# --------------------------------------------------------------------------------------------------------------------
# Answers
# --------------------------------------------------------------------------------------------------------------------
def answer_file(q: R.Request, a: K.Answer) -> dict:
    out = {"schema": ANSWER_SCHEMA, "run": q.run, "phase": q.phase, "list": q.list, "coder": a.coder,
           "model": a.model, "provider": a.provider, "turn": a.turn, "finish_reason": a.finish_reason,
           "valid": a.valid, "problems": a.problems, "warnings": a.warnings, "inputs": q.inputs,
           "cache_key": a.cache_key, "answer": a.answer}
    if q.context_kind is not None:
        out["context"] = {"kind": q.context_kind, "pass": q.context_pass}
    return out


def final_records(answer: dict | None) -> list[dict]:
    return list(((answer or {}).get("answer") or {}).get("final_methods") or [])


def steps_of(fm1: dict | None, fm2: dict | None) -> tuple[str, list[dict] | None, int | None]:
    """A coder's final steps for its creation methods: its review pass when valid, else its first pass when valid,
    else none."""
    if fm2 is not None and fm2["valid"]:
        return "own", final_records(fm2), 2
    if fm1 is None or not fm1["valid"]:
        return "none", None, None
    return "own", final_records(fm1), 1


class Coding:
    """The coding of a set of runs into ``out`` (``out/coders/...``)."""

    def __init__(self, build: R.Builder, caller: K.Caller, runs: dict[str, R.RunInput], out: Path,
                 log: Callable[[str], None] = print):
        self.b, self.caller, self.runs, self.out, self.log = build, caller, runs, Path(out), log

    def ask(self, q: R.Request, slot: str) -> dict:
        a = self.caller.answer(q, K.CODERS[slot])
        d = answer_file(q, a)
        p = self.out / "coders" / q.run / q.phase / f"{q.list}.{slot}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(V.dumps(d), encoding="utf-8")
        self.log(f"{q.run}/{q.phase} {q.list}.{slot}: {a.turn}, "
                 f"{'valid' if a.valid else f'{len(a.problems)} problem(s)'}")
        return d

    def unit(self, run: str, phase: str) -> dict:
        """Stages P1-P3 and C1-C3 of one unit; returns what C was asked and why."""
        r, b = self.runs[run], self.b
        q1 = b.request(r, phase, "fm1")
        fm1 = {s: self.ask(q1, s) for s in PAIR}
        fm2 = {s: self.ask(b.request(r, phase, "fm2", pass1=final_records(fm1[s])), s)
               for s in PAIR if fm1[s]["valid"]}
        cm = {s: self.ask(b.request(r, phase, "cm", steps=steps_of(fm1[s], fm2.get(s))), s) for s in PAIR}
        fm_sides = {s: V.fm_side(fm1[s], fm2.get(s), phase) for s in PAIR}
        fm_asked, fm_why = V.dispute("fm", fm_sides["A"], fm_sides["B"], phase)
        cm_asked, cm_why = V.dispute("cm", V.side_of(cm["A"], phase), V.side_of(cm["B"], phase), phase)
        c1 = c2 = None
        if fm_asked:
            c1 = self.ask(q1, THIRD)
            if c1["valid"]:
                c2 = self.ask(b.request(r, phase, "fm2", pass1=final_records(c1)), THIRD)
        if cm_asked:
            if fm_asked:
                steps = steps_of(c1, c2)
            elif all(x is not None and x.valid for x in fm_sides.values()):
                doc = V.vote_list(run, phase, "fm", dict(fm_sides))
                steps = ("pair", V.agreed_records(doc), None)
            else:
                steps = ("none", None, None)
            self.ask(b.request(r, phase, "cm", steps=steps), THIRD)
        return {"unit": f"{run}/{phase}", "fm": {"c_asked": fm_asked, "why": fm_why},
                "cm": {"c_asked": cm_asked, "why": cm_why}}

    def run_all(self, units: list[tuple[str, str]], workers: int = 1) -> list[dict]:
        """Every unit, ``workers`` at a time (a unit's stages run in order); then the vote of the answers."""
        if workers <= 1:
            done = [self.unit(run, phase) for run, phase in units]
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                done = list(pool.map(lambda u: self.unit(*u), units))
        return done


def code_runs(inputs: Path, runs: list[str], prompts: Path, phase_files: Path, out: Path, cache: Path,
              client: K.Client | None, max_calls: int | None = None, workers: int = 1,
              phases: list[str] | None = None, log: Callable[[str], None] = print) -> dict:
    """Code ``runs`` (folders ``<inputs>/<run>/coder_input``) into ``out`` and vote them into ``out/votes``."""
    settings = Settings.read(Path(prompts) / SETTINGS)
    b = builder(prompts, phase_files, settings)
    run_inputs = {r: read_input(Path(inputs) / r / "coder_input") for r in runs}
    caller = K.Caller(K.Cache(cache), client, Prompts(prompts).template("corrective"), VAL.check,
                      max_calls=max_calls)
    coding = Coding(b, caller, run_inputs, out, log)
    units = [(r, p) for r in runs for p in (phases or V.PHASES)]
    done = coding.run_all(units, workers)
    n = V.vote_all(Path(out), Path(out) / "votes", runs)
    return {"units": len(done), "c_asked": {k: sum(1 for d in done if d[k]["c_asked"]) for k in ("fm", "cm")},
            "calls": caller.calls, "cost_usd": round(caller.cost_usd, 4), "vote_files": n}
