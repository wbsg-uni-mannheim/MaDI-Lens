"""MaDI-Lens on the command line.

    python -m madilens inputs RUN_FOLDER... --out runs [--tags ...] [--labels ...]
        the coder input of each run (its blinded trace view and final-files block) from the harness's run folders
    python -m madilens code --runs TAG... [--inputs runs] [--out annotations] [--max-calls N] [--workers N]
        the coders' answers (P1-P3, C1-C3) and their vote; calls OpenRouter with OPENROUTER_API_KEY
    python -m madilens vote [--annotations annotations] [--out annotations/votes]
        the vote of the coders' answers
    python -m madilens phase-files [--schema annotation_schema/coders] [--out annotation_schema/coders/phase_files]
        the five phase files the coders receive, from the schema's schema.md and level4.md
"""
from __future__ import annotations

import argparse
import json
import random
import string
import sys
from pathlib import Path

from . import coders as K
from . import files as F
from . import phase_files as PF
from . import pipeline as P
from . import views as W
from . import vote as V
from .texts import Prompts

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts" / "coders"
SCHEMA = ROOT / "annotation_schema" / "coders"     # the schema texts as the coders receive them
PHASE_FILES = SCHEMA / "phase_files"


def default_labels(n: int, seed: int = 7) -> list[str]:
    pool = [a + b for a in string.ascii_uppercase for b in string.ascii_uppercase]
    random.Random(seed).shuffle(pool)
    return pool[:n]


def cmd_inputs(args: argparse.Namespace) -> int:
    runs = [Path(p) for p in args.run_folders]
    tags = args.tags or [p.parent.name for p in runs]
    labels = args.labels or default_labels(len(runs))
    if not (len(tags) == len(labels) == len(runs)) or len(set(tags)) != len(tags) or len(set(labels)) != len(labels):
        print("one unique tag and one unique label per run folder", file=sys.stderr)
        return 2
    timestamps = tuple(sorted({p.name for p in runs}))         # the run ids, masked in every view
    prompts = Prompts(args.prompts)
    for p, tag, label in zip(runs, tags, labels):
        tasks = sorted(x for x in (p / "tasks").iterdir() if x.is_dir())
        if len(tasks) != 1:
            print(f"{p}: one task folder expected under tasks/, found {len(tasks)}", file=sys.stderr)
            return 2
        view = W.build_view(tasks[0], label, timestamps)
        fb = F.files_block(tasks[0] / "workspace", prompts, timestamps)
        P.write_input(Path(args.out) / tag / "coder_input", tag, label, view, fb.text, fb.line_counts())
        print(f"{tag}: label {label}, {len(view)} characters of view, {len(fb.line_counts())} files", file=sys.stderr)
    return 0


def cmd_code(args: argparse.Namespace) -> int:
    client = None if args.cached_only else K.Client()
    rep = P.code_runs(Path(args.inputs), args.runs, Path(args.prompts), Path(args.phase_files), Path(args.out),
                      Path(args.cache), client, max_calls=args.max_calls, workers=args.workers, phases=args.phases,
                      log=lambda m: print(m, file=sys.stderr, flush=True))
    print(json.dumps(rep, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m madilens", description="MaDI-Lens: code agent runs with three "
                                 "LLM coders and vote their method annotations.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("inputs", help="the coder input of each run from the harness's run folders")
    a.add_argument("run_folders", nargs="+", help="run folders <experiment>/<run id>/ holding prompts/ and tasks/")
    a.add_argument("--out", required=True, help="writes <out>/<tag>/coder_input/")
    a.add_argument("--tags", nargs="*", help="the runs' names (default: the experiment folders' names)")
    a.add_argument("--labels", nargs="*", help="the neutral names the coders see (default: two letters each)")
    a.add_argument("--prompts", default=str(PROMPTS))
    a.set_defaults(fn=cmd_inputs)
    c = sub.add_parser("code", help="the coders' answers and their vote")
    c.add_argument("--runs", nargs="+", required=True, help="the runs' tags")
    c.add_argument("--inputs", default=str(ROOT / "runs"), help="the folder of <tag>/coder_input/")
    c.add_argument("--phases", nargs="*", choices=V.PHASES, help="only these phases")
    c.add_argument("--out", default=str(ROOT / "annotations"), help="writes <out>/coders/ and <out>/votes/")
    c.add_argument("--cache", default=str(ROOT / "cache"), help="one file per model call")
    c.add_argument("--prompts", default=str(PROMPTS))
    c.add_argument("--phase-files", default=str(PHASE_FILES))
    c.add_argument("--max-calls", type=int, help="stop after this many paid calls")
    c.add_argument("--workers", type=int, default=1, help="units coded at the same time")
    c.add_argument("--cached-only", action="store_true", help="no calls: answers from the cache only")
    c.set_defaults(fn=cmd_code)
    v = sub.add_parser("vote", help="the vote of the coders' answers")
    v.add_argument("--annotations", default=str(ROOT / "annotations"))
    v.add_argument("--out", default=None, help="default: <annotations>/votes")
    v.add_argument("--runs", nargs="*")
    v.set_defaults(fn=lambda x: V.main(["--annotations", x.annotations, "--out", x.out or str(Path(x.annotations) /
                                        "votes"), *(["--runs", *x.runs] if x.runs else [])]))
    f = sub.add_parser("phase-files", help="the five phase files from schema.md and level4.md")
    f.add_argument("--schema", default=str(SCHEMA), help="the folder of schema.md and level4.md")
    f.add_argument("--out", default=None, help="default: <schema>/phase_files")
    f.set_defaults(fn=lambda x: print("\n".join(str(w) for w in PF.write_all(x.schema, x.out))))
    args = ap.parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
