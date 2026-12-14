#!/usr/bin/env python3
"""Embed a CSV's records into a row-aligned .npy (for scripts/adl_label.py).

OpenAI text-embedding-3-small, 256-dim (what the labeling committee expects).
Row i of the .npy corresponds to row i of the CSV. Needs OPENAI_API_KEY —
mention it once so the harness exports it into this shell, e.g. start with:
    OPENAI_API_KEY=$OPENAI_API_KEY python scripts/embed_records.py ...

The key is a placeholder and OPENAI_BASE_URL points at a harness proxy that
serves the EMBEDDINGS endpoint only; chat completions through it are refused.

  python scripts/embed_records.py --csv work/left.csv \
      --text-cols name,description --out-dir work/emb --out left.npy
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

MODEL = "text-embedding-3-small"
DIMS = 256
BATCH = 256


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True)
    p.add_argument("--text-cols", required=True, help="comma-separated columns to embed")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--out", required=True, help="output .npy filename")
    args = p.parse_args()

    from openai import OpenAI

    df = pd.read_csv(args.csv, dtype=str).fillna("")
    cols = [c.strip() for c in args.text_cols.split(",")]
    missing = [c for c in cols if c not in df.columns]
    if missing:
        print(f"columns not in CSV: {missing}; have {list(df.columns)}", file=sys.stderr)
        return 1
    texts = df[cols].agg(" ".join, axis=1).str.strip().replace("", " ").tolist()

    client = OpenAI()
    vectors = np.zeros((len(texts), DIMS), dtype=np.float32)
    tokens = 0
    for start in range(0, len(texts), BATCH):
        batch = texts[start:start + BATCH]
        resp = client.embeddings.create(model=MODEL, input=batch, dimensions=DIMS)
        for j, item in enumerate(resp.data):
            vectors[start + j] = item.embedding
        tokens += resp.usage.total_tokens
        print(f"  embedded {min(start + BATCH, len(texts))}/{len(texts)}", flush=True)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / args.out, vectors)
    # rough cost: text-embedding-3-small is $0.02 / 1M tokens
    cost = tokens / 1e6 * 0.02
    ledger = out_dir.parent / "embed_cost.jsonl"
    with open(ledger, "a") as f:
        f.write(json.dumps({
            "ts": time.time(), "out": args.out, "n": len(texts),
            "tokens": tokens, "cost_usd": round(cost, 6),
        }) + "\n")
    print(f"wrote {out_dir / args.out}  shape={vectors.shape}  "
          f"tokens={tokens}  ~${cost:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
