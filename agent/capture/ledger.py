"""Request ledger from CC's native session files (the Opus route, first party),
and the session archive.

Several assistant entries share one ``requestId`` (one per content block);
the LAST entry per request holds the final usage. Deduplicated this way the
sums match the CLI result exactly. Thinking tokens sit in
``usage.output_tokens_details.thinking_tokens`` and are part of output_tokens.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from agent.capture.store import CREDENTIAL_NAMES

# USD per token, Anthropic list prices as served by OpenRouter for
# anthropic/claude-opus-5.5 (listing of 2026-10-20). Cache writes at the 1h
# rate: CC 2.1.308 writes 1h cache entries, and only that rate reproduces its
# total_cost_usd to the cent.
PRICE_TABLE = {
    "version": "2026-10-26",
    "source": "OpenRouter model listing 2026-10-20, anthropic/claude-opus-5.5 (cache write: 1h rate)",
    "models": {
        "claude-opus-5-5": {"input": 4e-6, "output": 20e-6,
                            "cache_read": 0.2e-6, "cache_write": 8e-6},
    },
}

USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                "cache_read_input_tokens")


def _events(path: Path):
    with open(path) as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def session_files(session_dir: Path) -> list[Path]:
    """Main transcripts and subagent transcripts in an archived session."""
    return sorted(p for p in Path(session_dir).rglob("*.jsonl")
                  if "tool-results" not in p.parts)


def build_ledger(session_dir: Path, price_table: dict = PRICE_TABLE) -> list[dict]:
    """One row per request, in the requests.jsonl format (proposal section 3)."""
    rows = []
    for path in session_files(session_dir):
        last: dict[str, dict] = {}
        first_t: dict[str, str] = {}
        tool_ids: dict[str, list[str]] = {}
        for e in _events(path):
            if e.get("type") != "assistant" or not e.get("requestId"):
                continue
            rid = e["requestId"]
            last[rid] = e
            first_t.setdefault(rid, e.get("timestamp"))
            for block in (e.get("message") or {}).get("content") or ():
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_ids.setdefault(rid, []).append(block.get("id"))
        for rid, e in last.items():
            message = e.get("message") or {}
            usage = message.get("usage") or {}
            model = message.get("model")
            prices = price_table["models"].get(model)
            row = {
                "request_id": rid, "via": "session", "channel": "harness",
                "t_start": first_t.get(rid), "t_end": e.get("timestamp"), "latency_ms": None,
                "model_requested": None, "model": model,
                "provider": "anthropic-first-party",
                "tokens_in": usage.get("input_tokens"),
                "cache_read": usage.get("cache_read_input_tokens"),
                "cache_write": usage.get("cache_creation_input_tokens"),
                "tokens_out": usage.get("output_tokens"),
                "thinking_tokens": (usage.get("output_tokens_details") or {}).get("thinking_tokens"),
                "cost_usd": None, "cost_basis": "api_equivalent",
                "tool_use_ids": tool_ids.get(rid, []), "during_tool_use_id": None,
                "agent_id": e.get("agentId") if e.get("isSidechain") else None,
                "status": None, "retry_of": None,
                "source": {"file": path.name, "uuid": e.get("uuid")},
            }
            if prices:
                row["cost_usd"] = round(
                    (row["tokens_in"] or 0) * prices["input"]
                    + (row["tokens_out"] or 0) * prices["output"]
                    + (row["cache_read"] or 0) * prices["cache_read"]
                    + (row["cache_write"] or 0) * prices["cache_write"], 8)
            rows.append(row)
    rows.sort(key=lambda r: (r["t_start"] or "", r["request_id"]))
    return rows


def reconcile(rows: list[dict], cli_usage: dict | None, via: str = "session") -> dict:
    """Ledger sums against the CLI's final result (expected difference 0)."""
    harness = [r for r in rows if r["channel"] == "harness"]
    sums = {
        "input_tokens": sum(r["tokens_in"] or 0 for r in harness),
        "output_tokens": sum(r["tokens_out"] or 0 for r in harness),
        "cache_creation_input_tokens": sum(r["cache_write"] or 0 for r in harness),
        "cache_read_input_tokens": sum(r["cache_read"] or 0 for r in harness),
        "thinking_tokens": sum(r["thinking_tokens"] or 0 for r in harness),
    }
    cli = None
    if cli_usage:
        cli = {k: cli_usage.get(k) for k in USAGE_FIELDS}
        cli["thinking_tokens"] = (cli_usage.get("output_tokens_details") or {}).get(
            "thinking_tokens")
    return {
        "harness": {"via": via, "requests": len(harness), "sum": sums,
                    "cli_result": cli,
                    "match": None if cli is None else all(
                        (cli.get(k) or 0) == v for k, v in sums.items()),
                    "cost_usd": round(sum(r["cost_usd"] or 0 for r in harness), 6)},
        "price_table": {k: PRICE_TABLE[k] for k in ("version", "source")},
    }


def write_ledger(task_dir: Path, rows: list[dict], cli_usage: dict | None,
                 via: str = "session") -> dict:
    out = Path(task_dir) / "metering"
    out.mkdir(exist_ok=True)
    with open(out / "requests.jsonl", "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    report = reconcile(rows, cli_usage, via)
    (out / "reconcile.json").write_text(json.dumps(report, indent=1))
    return report


def archive_session(home: Path, dest: Path) -> dict:
    """Copy CC's projects folder (transcripts, subagents, tool-results) out of
    the jail HOME, group-readable, without credential files."""
    src = Path(home) / ".claude" / "projects"
    if not src.is_dir():
        return {"transcript": False, "files": 0}

    def ignore(_dir, names):
        return [n for n in names if n in CREDENTIAL_NAMES or n.startswith("policy-limits")]

    shutil.copytree(src, dest, ignore=ignore, symlinks=True)
    files = [p for p in Path(dest).rglob("*") if p.is_file()]
    # the root too: copytree keeps CC's 0700, and on the cluster the group
    # bits are the ACL mask, so a 0700 root locks the analysis side out
    for p in [Path(dest), *Path(dest).rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    return {"transcript": any(p.suffix == ".jsonl" and "subagents" not in p.parts
                              for p in files),
            "subagents": sum(1 for p in files if "subagents" in p.parts),
            "tool_results": sum(1 for p in files if "tool-results" in p.parts),
            "files": len(files)}
