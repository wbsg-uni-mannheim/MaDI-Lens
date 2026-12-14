"""Capture daemon, stream watchdog and hook settings.

The daemon runs outside the jail and is the only writer of capture/. CC's
hooks reach it through a Unix socket bound into the jail (hook.py). It
answers PostToolUse only after the snapshot, the run record and the hook log
line are on disk, so the next model call waits for the capture.

Fail-closed: any capture error puts the daemon into FAILED. Every later hook
gets ``continue: false``; the ``on_failure`` callback lets the runner stop
the CLI, and the run is marked ``recording_incomplete``. The watchdog checks
the stream independently of the hooks.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from pathlib import Path
from typing import Callable

from agent.capture.store import GitStore, Root, StoreError, now

SPEC = "agenticdi-capture-3.0"
POST_EVENTS = ("PostToolUse", "PostToolUseFailure")
LOGGED_EVENTS = ("SubagentStart", "SubagentStop", "PreCompact", "PostCompact",
                 "UserPromptSubmit", "InstructionsLoaded", "ConfigChange", "SessionEnd",
                 "Notification")
_EXIT_CODE_RE = re.compile(r"^\s*Exit code (\d+)")
# How long PostToolBatch waits for the watchdog to see a permission_denied.
DENIAL_WAIT_S = 3.0


def _append(path: Path, row: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(row, default=str) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _write_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class CaptureDaemon:
    def __init__(self, capture_dir: Path, roots: list[Root], socket_path: Path,
                 token: str, on_failure: Callable[[str], None] | None = None,
                 pre_guard: Callable[[dict], str | dict | None] | None = None):
        self.dir = Path(capture_dir)
        # Harness-side veto on PreToolUse (the web setting's URL blocklist):
        # returns a reason to deny the call, or None. Lives outside the jail,
        # so the agent never sees what is blocked.
        self.pre_guard = pre_guard
        (self.dir / "snapshots").mkdir(parents=True, exist_ok=True)
        self.store = GitStore(self.dir, roots)
        self.socket_path = Path(socket_path)
        self.token = token
        self.on_failure = on_failure
        self.failure: dict | None = None
        self.seq = 0
        self.lock = threading.Lock()          # one snapshot at a time
        self.open_calls: dict[str, dict] = {}  # tool_use_id -> PreToolUse facts
        self.rewrites: list[dict] = []          # PreToolUse input rewrites
        self.snapshotting = False
        self.post_snapshot: dict[str, int] = {}
        self.rejected: set[str] = set()
        self.hooks_received: dict[str, int] = {}
        self.hook_ms: list[float] = []
        self.capture_seconds = 0.0
        self.first_hook_at: float | None = None
        self.triggers: dict[str, int] = {}
        self._server: socket.socket | None = None
        self._stop = threading.Event()

    # ---- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink()
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        server.listen(16)
        server.settimeout(0.5)
        self._server = server
        threading.Thread(target=self._serve, name="capture-accept", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.close()
        if self.socket_path.exists():
            self.socket_path.unlink()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except (socket.timeout, OSError):
                continue
            threading.Thread(target=self._handle_conn, args=(conn,), daemon=True).start()

    def _handle_conn(self, conn: socket.socket) -> None:
        with conn:
            chunks = []
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            try:
                message = json.loads(b"".join(chunks))
            except ValueError:
                message = {"event": None, "payload": {}, "token": None}
            answer = self.handle(message)
            try:
                conn.sendall(json.dumps(answer).encode())
            except OSError:
                pass   # the hook process is gone (CLI stopped); already logged

    # ---- failure ----------------------------------------------------------
    def fail(self, reason: str, tool_use_id: str | None = None) -> None:
        if self.failure is not None:
            return
        self.failure = {"reason": reason, "t": now(), "tool_use_id": tool_use_id}
        _append(self.dir / "hooks.jsonl", {"n": None, "t_recv": now(),
                                            "event": "RecordingFailure", **self.failure})
        if self.on_failure is not None:
            self.on_failure(reason)

    def _stop_answer(self) -> dict:
        return {"continue": False,
                "stopReason": f"capture failed: {self.failure['reason']}"}

    # ---- snapshots --------------------------------------------------------
    def take_snapshot(self, trigger: str, hook_event: str | None = None,
                      tool_use_id: str | None = None, tool_name: str | None = None,
                      agent_id: str | None = None, batch: list[str] | None = None,
                      t_hook: str | None = None) -> dict:
        """One snapshot record; trigger names are MaDI-Lens' STATE_TRIGGERS."""
        with self.lock:
            started = time.monotonic()
            self.seq += 1
            seq = self.seq
            self.snapshotting = True          # the read watcher leaves these reads out
            try:
                stored = self.store.snapshot(seq, f"{seq} {trigger} {tool_use_id or ''}".strip())
            finally:
                self.snapshotting = False
            record = {
                "schema_version": "3.0", "seq": seq, "name": f"{seq:06d}.json",
                "prev": seq - 1 or None, "trigger": trigger, "hook_event": hook_event,
                "tool_use_id": tool_use_id, "tool_name": tool_name, "agent_id": agent_id,
                "batch": batch, "t_hook": t_hook, "t_written": now(),
                **stored,
                "open_tool_calls": sorted(k for k in self.open_calls if k != tool_use_id),
                "background_tasks": [],
                "errors": [],
            }
            record["quiescent"] = not record["open_tool_calls"]
            _write_atomic(self.dir / "snapshots" / record["name"], record)
            self.triggers[trigger] = self.triggers.get(trigger, 0) + 1
            self.capture_seconds += time.monotonic() - started
            return record

    # ---- hooks --------------------------------------------------------------
    def handle(self, message: dict) -> dict:
        received = time.monotonic()
        t_recv = now()
        payload = message.get("payload") or {}
        event = payload.get("hook_event_name") or message.get("event")
        foreign = message.get("token") != self.token
        answer: dict = {}
        snapshot_seq = None
        if not foreign:   # a wrong token is logged and answered {}, nothing else
            if self.first_hook_at is None:
                self.first_hook_at = time.time()
            self.hooks_received[event] = self.hooks_received.get(event, 0) + 1
            try:
                answer, snapshot_seq = self._dispatch(event, payload, t_recv)
            except (StoreError, OSError) as exc:
                self.fail(f"{type(exc).__name__}: {exc}", payload.get("tool_use_id"))
                answer = self._stop_answer()
        answer_ms = round((time.monotonic() - received) * 1000, 1)
        if not foreign and event in POST_EVENTS:
            self.hook_ms.append(answer_ms)
        try:
            _append(self.dir / "hooks.jsonl", {
                "t_recv": t_recv, "event": event, "payload": payload, "answer": answer,
                "answer_ms": answer_ms, "snapshot": snapshot_seq, "foreign": foreign})
        except OSError as exc:
            self.fail(f"hook log: {exc}")
            answer = self._stop_answer()
        return answer

    def _dispatch(self, event: str, payload: dict, t_recv: str) -> tuple[dict, int | None]:
        tool_use_id = payload.get("tool_use_id")
        if event == "PreToolUse":
            if self.failure:
                return self._stop_answer(), None
            verdict = self.pre_guard(payload) if self.pre_guard else None
            if isinstance(verdict, str) and verdict:
                # Denied before it ran: no post snapshot is owed.
                self.mark_rejected(tool_use_id)
                return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                               "permissionDecision": "deny",
                                               "permissionDecisionReason": verdict}}, None
            self.open_calls[tool_use_id] = {"t_pre": t_recv,
                                            "state_before": self.seq or None,
                                            "tool_name": payload.get("tool_name")}
            if isinstance(verdict, dict):
                # The guard rewrote the input (WebSearch blocked_domains);
                # the original stays in the hook log, the rewrite in rewrites.
                self.rewrites.append({"tool_use_id": tool_use_id, "t": t_recv,
                                      "updated_input": verdict})
                return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                               "permissionDecision": "allow",
                                               "updatedInput": verdict}}, None
            return {}, None
        if event in POST_EVENTS:
            pre = self.open_calls.get(tool_use_id, {})
            record = self.take_snapshot("post-call", event, tool_use_id,
                                        payload.get("tool_name"), payload.get("agent_id"),
                                        t_hook=t_recv)
            self.open_calls.pop(tool_use_id, None)
            self.post_snapshot[tool_use_id] = record["seq"]
            self._run_record(event, payload, pre, record, t_recv)
            return (self._stop_answer() if self.failure else {}), record["seq"]
        if event == "PostToolBatch":
            calls = payload.get("tool_calls") or []
            ids = [c.get("tool_use_id") for c in calls]
            # A call CC rejected before running it (invalid input, a stale
            # Write) fires neither PreToolUse nor a Post hook. Without a
            # PreToolUse it cannot have run: that hook blocks on failure.
            for i in ids:
                if i not in self.post_snapshot and i not in self.open_calls \
                        and i not in self.rejected:
                    self.mark_rejected(i)
            missing = [i for i in ids if i in self.open_calls]
            # A call CC's own permission check denied after PreToolUse (e.g.
            # "Dangerous rm operation") never ran and fires no Post hook.
            # The stream's permission_denied event says so; give the
            # watchdog a moment to read it (it lands ~30 ms before this hook).
            deadline = time.monotonic() + DENIAL_WAIT_S
            while missing and time.monotonic() < deadline:
                time.sleep(0.05)
                missing = [i for i in ids if i in self.open_calls]
            if missing:
                self.fail(f"no post snapshot for {missing}", missing[0])
            if self.failure:
                return {"decision": "block", "reason": "capture incomplete",
                        **self._stop_answer()}, None
            if len(ids) > 1:
                return {}, self.take_snapshot("batch", event, batch=ids, t_hook=t_recv)["seq"]
            return {}, None
        if event == "Stop":
            # never block Stop: a block would send the agent back to work
            return {}, self.take_snapshot("stop", event, t_hook=t_recv)["seq"]
        return {}, None

    def _run_record(self, event: str, payload: dict, pre: dict, record: dict,
                    t_post: str) -> None:
        response = payload.get("tool_response")
        output = json.dumps(response, sort_keys=True, default=str).encode()
        oid, sha = self.store.put_blob(output)
        error = payload.get("error")
        exit_code = 0
        if event == "PostToolUseFailure":
            match = _EXIT_CODE_RE.match(str(error or ""))
            exit_code = int(match.group(1)) if match else None
        _append(self.dir / "runs.jsonl", {
            "seq": record["seq"], "tool_use_id": payload.get("tool_use_id"),
            "agent_id": payload.get("agent_id"), "tool_name": payload.get("tool_name"),
            "input": payload.get("tool_input"), "cwd": payload.get("cwd"),
            "t_pre": pre.get("t_pre"), "t_post": t_post,
            "duration_ms": payload.get("duration_ms"),
            "outcome": "failure" if event == "PostToolUseFailure" else "success",
            "exit_code": exit_code, "error": error,
            "interrupted": payload.get("is_interrupt"),
            "output": {"oid": oid, "sha256": sha, "bytes": len(output)},
            "state_before": pre.get("state_before"), "state_after": record["seq"],
            "written": record["added"] + record["changed"], "deleted": record["deleted"],
            "effort": (payload.get("effort") or {}).get("level")
            if isinstance(payload.get("effort"), dict) else payload.get("effort"),
            "issued_by": None,
        })

    # ---- watchdog facts ---------------------------------------------------
    def open_tool_ids(self, tool_name: str | None = None) -> list[str]:
        """Calls between PreToolUse and their post hook, optionally of one tool."""
        return [tid for tid, facts in list(self.open_calls.items())
                if tool_name is None or facts.get("tool_name") == tool_name]

    def mark_denied(self, tool_use_id: str) -> None:
        """CC denied a call after its PreToolUse: it never ran, so no post
        snapshot is owed."""
        if tool_use_id in self.post_snapshot:
            return
        self.open_calls.pop(tool_use_id, None)
        self.mark_rejected(tool_use_id)

    def mark_rejected(self, tool_use_id: str) -> None:
        if tool_use_id in self.rejected:
            return
        self.rejected.add(tool_use_id)
        _append(self.dir / "hooks.jsonl", {"t_recv": now(), "event": "Rejected",
                                            "payload": {"tool_use_id": tool_use_id},
                                            "answer": None, "snapshot": None,
                                            "foreign": False})

    def summary(self, stream_tool_calls: int | None = None) -> dict:
        p = sorted(self.hook_ms)

        def pct(q):
            return p[min(len(p) - 1, int(q * len(p)))] if p else None

        missing = sorted(set(self.open_calls) - set(self.post_snapshot) - self.rejected)
        return {
            "spec": SPEC, "hook_route": "command+unix-socket",
            "complete": self.failure is None and not missing,
            "failure": self.failure,
            "tool_calls_in_stream": stream_tool_calls,
            "post_snapshots": self.triggers.get("post-call", 0),
            "batch_snapshots": self.triggers.get("batch", 0),
            "snapshots_total": self.seq, "triggers": self.triggers,
            "missing": missing, "rejected": sorted(self.rejected),
            "hooks_received": self.hooks_received,
            "store_bytes": self.store.store_bytes(),
            "capture_seconds": round(self.capture_seconds, 2),
            "hook_ms_p50": pct(0.5), "hook_ms_p95": pct(0.95),
        }


class StreamWatchdog:
    """Tails the stream file; independent of the hooks.

    Every tool_use must have a post snapshot once its tool_result is in the
    stream (plus a grace period), unless CC rejected it before it ran (no
    PreToolUse, error result). No hook at all within ``first_hook_s`` of the
    first tool_use means the hooks never loaded."""

    def __init__(self, stream_path: Path, daemon: CaptureDaemon,
                 grace_s: float = 5.0, first_hook_s: float = 60.0, poll_s: float = 0.5,
                 wedge_s: float = 1800.0, on_wedge: Callable[[str], None] | None = None):
        self.stream_path = Path(stream_path)
        self.daemon = daemon
        self.grace_s, self.first_hook_s, self.poll_s = grace_s, first_hook_s, poll_s
        # Wedge: no stream output and no hook for
        # wedge_s while no tool call is open. A long foreground job keeps its
        # call open, so it never counts.
        self.wedge_s, self.on_wedge = wedge_s, on_wedge
        self.last_activity = time.time()
        self.wedged: str | None = None
        self._hooks_seen = 0
        self.tool_uses: set[str] = set()
        self.first_tool_use_at: float | None = None
        self._pending: dict[str, float] = {}   # tool_use_id -> deadline
        self._stop = threading.Event()
        self._offset = 0
        self._partial = b""

    def start(self) -> None:
        threading.Thread(target=self._run, name="capture-watchdog", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.poll()
            self._stop.wait(self.poll_s)

    def poll(self) -> None:
        try:
            with open(self.stream_path, "rb") as f:
                f.seek(self._offset)
                data = f.read()
                self._offset = f.tell()
        except FileNotFoundError:
            return
        hooks = sum(self.daemon.hooks_received.values())
        if data or hooks != self._hooks_seen:
            self.last_activity, self._hooks_seen = time.time(), hooks
        lines = (self._partial + data).split(b"\n")
        self._partial = lines.pop()
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            self._see(event)
        t = time.time()
        d = self.daemon
        if (self.wedged is None and not d.open_calls and self.wedge_s
                and t - self.last_activity > self.wedge_s):
            self.wedged = f"no output and no hook for {t - self.last_activity:.0f}s"
            if self.on_wedge:
                self.on_wedge(self.wedged)
        if (self.first_tool_use_at is not None and d.first_hook_at is None
                and t - self.first_tool_use_at > self.first_hook_s):
            d.fail(f"no hook within {self.first_hook_s:.0f}s of the first tool_use")
        for tool_use_id, deadline in list(self._pending.items()):
            if tool_use_id in d.post_snapshot or tool_use_id in d.rejected:
                self._pending.pop(tool_use_id)
            elif t > deadline:
                d.fail(f"no post snapshot for {tool_use_id}", tool_use_id)
                self._pending.pop(tool_use_id)

    def _see(self, event: dict) -> None:
        if not isinstance(event, dict):
            return
        if event.get("type") == "system" and "task_notification" in str(event.get("subtype")):
            self.daemon.take_snapshot("background-done", "task_notification",
                                      t_hook=now())
            return
        if (event.get("type") == "system" and event.get("subtype") == "permission_denied"
                and event.get("tool_use_id")):
            self.daemon.mark_denied(event["tool_use_id"])
            return
        # System events such as permission_denied carry "message" as a string.
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                self.tool_uses.add(block.get("id"))
                if self.first_tool_use_at is None:
                    self.first_tool_use_at = time.time()
            elif block.get("type") == "tool_result":
                tool_use_id = block.get("tool_use_id")
                d = self.daemon
                if (block.get("is_error") and tool_use_id not in d.open_calls
                        and tool_use_id not in d.post_snapshot):
                    d.mark_rejected(tool_use_id)
                else:
                    self._pending[tool_use_id] = time.time() + self.grace_s


def hook_settings(python: str, hook_path: str, socket_in_jail: str, token: str) -> dict:
    """The ``hooks`` block for ``--settings`` (command hooks)."""
    command = f"{python} -I {hook_path} {socket_in_jail} {token}"

    def entry(timeout: int, block: bool = False, matcher: bool = False) -> list:
        hook = {"type": "command", "command": command, "timeout": timeout}
        if block:
            hook["onFailure"] = "block"
        return [{**({"matcher": "*"} if matcher else {}), "hooks": [hook]}]

    hooks = {
        "PreToolUse": entry(120, block=True, matcher=True),
        "PostToolUse": entry(900, matcher=True),
        "PostToolUseFailure": entry(900, matcher=True),
        "PostToolBatch": entry(900, block=True),
        "Stop": entry(900),
    }
    for event in LOGGED_EVENTS:
        hooks[event] = entry(30)
    return hooks
