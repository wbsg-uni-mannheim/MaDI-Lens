#!/usr/bin/env python3
"""Request committee-guided LLM labeling of entity-matching pairs.

You do NOT run the teacher yourself — this drops a request for the harness,
which labels the pairs and writes the result back. Blocks until done (up to
--timeout seconds); `--wait <request id>` waits for a request already filed.

First produce row-aligned embeddings with scripts/embed_records.py, then:

  python scripts/adl_label.py \
      --left-csv work/left.csv --right-csv work/right.csv \
      --embeddings-dir work/emb --left-emb left.npy --right-emb right.npy \
      --left-schema-map '{"id":"id","title":"name","price":"amount"}' \
      --right-schema-map '{"id":"id","title":"title","price":"cost"}' \
      --target-size 1500 --target-positives 250 --run-name pairA

Schema maps use {shared_target_field: source_column}; id is required. Domain
fields such as country, city, industry, or founded are supported and become
committee features when both sides map them. Output: a labels CSV path
(id1,id2,label TRUE/FALSE) plus full row-aligned embeddings for both input
CSVs, ready for an embedding blocker. The harness caps target-size, invocation
count, and teacher spend.
"""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent.parent
ADL = WORKSPACE / "work" / "adl"


def wait_for(rid: str, timeout: float) -> int:
    """Block until the response for request ``rid`` exists, then print it."""
    resp_path = ADL / "responses" / f"{rid}.json"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if resp_path.is_file():
            response = json.loads(resp_path.read_text())
            print(json.dumps(response, indent=1))
            if response.get("ok"):
                print(f"\nLABELS: {response['labels_csv']} "
                      f"({response['n_labeled']} pairs, "
                      f"{response['n_positive']} positive)")
                embeddings = response.get("embeddings") or {}
                for side in ("left", "right"):
                    artifact = embeddings.get(side) or {}
                    if artifact.get("npy"):
                        print(
                            f"{side.upper()} EMBEDDINGS: {artifact['npy']} "
                            f"({artifact.get('n_rows', '?')} rows; "
                            f"aligned with {artifact.get('csv')})"
                        )
                return 0
            print(f"\nLABELING FAILED: {response.get('error')}", file=sys.stderr)
            return 1
        time.sleep(5.0)
    print(f"request {rid} is still running harness-side. Wait again with "
          f"`python scripts/adl_label.py --wait {rid}`; the response will appear "
          f"at work/adl/responses/{rid}.json. Do NOT resubmit: a new request "
          f"starts and charges a second labeling run.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--wait", metavar="REQUEST_ID", default=None,
                   help="only wait for an already filed request")
    # The broker bounds one ADL run at 7200 s; the default wait covers it.
    p.add_argument("--timeout", type=float, default=7500.0)
    if "--wait" in sys.argv[1:]:
        args, _ = p.parse_known_args()
        return wait_for(args.wait, args.timeout)
    p.add_argument("--left-csv", required=True)
    p.add_argument("--right-csv", required=True)
    p.add_argument("--embeddings-dir", required=True)
    p.add_argument("--left-emb", required=True)
    p.add_argument("--right-emb", required=True)
    p.add_argument(
        "--left-schema-map",
        required=True,
        help="JSON {shared_target_field: left_source_column}; id required",
    )
    p.add_argument(
        "--right-schema-map",
        required=True,
        help="JSON {shared_target_field: right_source_column}; id required",
    )
    p.add_argument("--target-size", type=int, default=1500)
    p.add_argument("--target-positives", type=int, default=250)
    # Tunable labeling knobs (harness-clamped; omit for sane defaults):
    p.add_argument("--seed-size", type=int, default=None,
                   help="bootstrap queries before active rounds (10-150)")
    p.add_argument("--seed-positives", type=int, default=None,
                   help="seed phase stops early at this many positives (2-40)")
    p.add_argument("--faiss-k", type=int, default=None,
                   help="candidate neighbors per query record (5-50); widen "
                        "when positives are scarce despite real overlap")
    p.add_argument("--labels-per-iteration", type=int, default=None,
                   help="labels per active round (50-500)")
    p.add_argument("--run-name", default=None)
    args = p.parse_args()

    # Record-richness preflight: the teacher judges each pair on the CSV's
    # columns ALONE. Title-only records ('NVC' vs 'Northland Valley
    # Consolidated Bank' — abbreviation vs full legal name, nothing else to
    # compare) tank its recall — warn loudly, don't block.
    import csv as _csv
    for side, path in (("left", args.left_csv), ("right", args.right_csv)):
        try:
            with open(WORKSPACE / path, newline="") as f:
                header = next(_csv.reader(f), [])
        except OSError:
            continue
        informative = [c for c in header if c.lower() not in ("id",)
                       and not c.lower().endswith("_id")]
        if len(informative) < 3:
            print(f"WARNING: {side} CSV has only {len(informative)} "
                  f"informative column(s) {informative} — the teacher judges "
                  f"pairs on these alone; include more columns (country, "
                  f"industry, description, ...) for usable labels.",
                  file=sys.stderr)

    rid = uuid.uuid4().hex[:12]
    request = {
        "id": rid,
        "left_csv": args.left_csv, "right_csv": args.right_csv,
        "embeddings_dir": args.embeddings_dir,
        "left_emb": args.left_emb, "right_emb": args.right_emb,
        "left_schema_map": json.loads(args.left_schema_map),
        "right_schema_map": json.loads(args.right_schema_map),
        "target_size": args.target_size, "target_positives": args.target_positives,
        **{key: value for key, value in (
            ("seed_size", args.seed_size),
            ("seed_positives", args.seed_positives),
            ("faiss_k", args.faiss_k),
            ("labels_per_iteration", args.labels_per_iteration),
        ) if value is not None},
        "run_name": args.run_name or rid,
    }
    (ADL / "requests").mkdir(parents=True, exist_ok=True)
    (ADL / "responses").mkdir(parents=True, exist_ok=True)
    req_path = ADL / "requests" / f"{rid}.json"
    tmp = ADL / "requests" / f"{rid}.json.tmp"          # atomic publish:
    tmp.write_text(json.dumps(request, indent=1))       # broker must never
    tmp.rename(req_path)                                 # see a partial write

    print(f"labeling request {rid} submitted; waiting for the harness…", flush=True)
    return wait_for(rid, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
