"""File reads by any process in the jail, including the files read by Bash
calls.

An inotify watcher on the snapshot roots, outside the jail. A read is a file
closed without writing (IN_CLOSE_NOWRITE): it fires for read(), mmap and
plain opens alike, from any program (cat, grep, python, the CLI's own Read
tool). inotify carries no PID, so each read is tagged with the tool calls
open at that moment (from the capture daemon). Reads while the daemon takes
a snapshot and no call is open are the daemon's own and are left out.

Output ``capture/reads.jsonl``, one row per (open calls, file):
``{"tool_use_ids": [...], "root": "workspace", "path": "task/input/data/a.csv",
"n": 3, "t_first": ..., "t_last": ..., "during_snapshot": false,
"via": "io_hook"}``. Directory listings are not reads. Excluded paths follow
the capture roots (installed packages, caches) plus __pycache__.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import fnmatch
import json
import os
import select
import struct
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

IN_ACCESS = 0x001
IN_CLOSE_NOWRITE = 0x010
IN_MOVED_TO = 0x080
IN_CREATE = 0x100
IN_DELETE_SELF = 0x400
IN_Q_OVERFLOW = 0x4000
IN_IGNORED = 0x8000
IN_ISDIR = 0x40000000
IN_NONBLOCK = 0o4000
IN_CLOEXEC = 0o2000000
MASK = IN_CLOSE_NOWRITE | IN_CREATE | IN_MOVED_TO | IN_DELETE_SELF
_HEADER = struct.Struct("iIII")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _libc():
    name = ctypes.util.find_library("c")
    if not name:
        return None
    lib = ctypes.CDLL(name, use_errno=True)
    return lib if hasattr(lib, "inotify_init1") else None


class ReadWatcher:
    def __init__(self, out_path: Path, roots: list, attribute: Callable[[], tuple[list[str], bool]],
                 extra_exclude: tuple[str, ...] = ("**/__pycache__/**", "__pycache__/**")):
        self.out_path = Path(out_path)
        self.roots = [(r.name, Path(r.path).resolve(), tuple(r.exclude) + extra_exclude)
                      for r in roots]
        self.attribute = attribute
        self._wd: dict[int, tuple[str, Path, Path, tuple[str, ...]]] = {}
        self._agg: dict[tuple, dict] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fd: int | None = None
        self.stats = {"available": False, "watches": 0, "watch_errors": 0, "events": 0,
                      "reads": 0, "dropped_daemon": 0, "overflows": 0}

    # -- watches ---------------------------------------------------------
    def _excluded(self, rel: str, exclude: tuple[str, ...], is_dir: bool) -> bool:
        probe = rel + "/x" if is_dir else rel
        return any(fnmatch.fnmatch(probe, pat) or fnmatch.fnmatch(rel, pat) for pat in exclude)

    def _watch_tree(self, name: str, base: Path, top: Path, exclude: tuple[str, ...]) -> None:
        for dirpath, dirnames, _ in os.walk(top):
            d = Path(dirpath)
            rel = "" if d == base else str(d.relative_to(base))
            if rel and self._excluded(rel, exclude, True):
                dirnames[:] = []
                continue
            wd = self._libc.inotify_add_watch(self._fd, str(d).encode(), MASK)
            if wd < 0:
                self.stats["watch_errors"] += 1
                continue
            self._wd[wd] = (name, base, d, exclude)
            self.stats["watches"] = len(self._wd)
            dirnames[:] = [x for x in dirnames
                           if not self._excluded(str((d / x).relative_to(base)), exclude, True)]

    # -- lifecycle -------------------------------------------------------
    def start(self) -> "ReadWatcher":
        self._libc = _libc()
        if self._libc is None:
            return self
        fd = self._libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if fd < 0:
            return self
        self._fd = fd
        self.stats["available"] = True
        for name, base, exclude in self.roots:
            if base.is_dir():
                self._watch_tree(name, base, base, exclude)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stop.is_set():
            r, _, _ = select.select([self._fd], [], [], 0.5)
            if r:
                self._drain()
        self._drain()

    def _drain(self) -> None:
        while True:
            try:
                buf = os.read(self._fd, 1 << 16)
            except BlockingIOError:
                return
            except OSError:
                return
            if not buf:
                return
            ids, snapshotting = self.attribute()
            t = _now()
            off = 0
            while off + _HEADER.size <= len(buf):
                wd, mask, _cookie, length = _HEADER.unpack_from(buf, off)
                raw = buf[off + _HEADER.size: off + _HEADER.size + length]
                off += _HEADER.size + length
                self.stats["events"] += 1
                if mask & IN_Q_OVERFLOW:
                    self.stats["overflows"] += 1
                    continue
                entry = self._wd.get(wd)
                if entry is None:
                    continue
                if mask & (IN_IGNORED | IN_DELETE_SELF):
                    self._wd.pop(wd, None)
                    continue
                name, base, d, exclude = entry
                fname = raw.split(b"\0", 1)[0].decode(errors="surrogateescape")
                path = d / fname if fname else d
                rel = str(path.relative_to(base))
                if mask & IN_ISDIR:
                    if mask & (IN_CREATE | IN_MOVED_TO) and not self._excluded(rel, exclude, True):
                        self._watch_tree(name, base, path, exclude)
                    continue
                if not (mask & IN_CLOSE_NOWRITE) or self._excluded(rel, exclude, False):
                    continue
                if snapshotting and not ids:
                    self.stats["dropped_daemon"] += 1
                    continue
                self._add(tuple(sorted(ids)), name, rel, t, bool(snapshotting))

    def _add(self, ids: tuple, root: str, rel: str, t: str, during_snapshot: bool) -> None:
        key = (ids, root, rel, during_snapshot)
        with self._lock:
            row = self._agg.get(key)
            if row is None:
                self._agg[key] = {"tool_use_ids": list(ids), "root": root, "path": rel, "n": 1,
                                  "t_first": t, "t_last": t, "during_snapshot": during_snapshot,
                                  "via": "io_hook"}
            else:
                row["n"] += 1
                row["t_last"] = t
            self.stats["reads"] += 1

    def stop(self) -> dict:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            rows = sorted(self._agg.values(), key=lambda r: (r["t_first"], r["root"], r["path"]))
        with self.out_path.open("w") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
        return self.summary()

    def summary(self) -> dict:
        return {**self.stats, "rows": len(self._agg), "file": self.out_path.name,
                "signal": "IN_CLOSE_NOWRITE (any process), tagged with the open tool calls"}
