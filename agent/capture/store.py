"""Git object store for run snapshots (format proposal section 2).

Every file version goes into a bare repo outside the jail. The store walks
the roots itself instead of `git add`, so an agent's own .gitignore or .git
cannot hide a file. A snapshot whose tree equals the previous one makes no
commit; its record points at the previous commit.

Hashes: the raw-content sha256 (what MaDI-Lens keys on) and the git blob id
are computed in one read. git's own id must match ours, otherwise the file
changed while it was stored and is read again.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path

ZERO_OID = "0" * 40
_CHUNK = 1 << 20
_GIT_ENV = {
    "GIT_AUTHOR_NAME": "agenticdi-capture", "GIT_AUTHOR_EMAIL": "capture@agenticdi",
    "GIT_COMMITTER_NAME": "agenticdi-capture", "GIT_COMMITTER_EMAIL": "capture@agenticdi",
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
}


class StoreError(RuntimeError):
    """A snapshot could not be stored completely (a capture failure)."""


@dataclass(frozen=True)
class Root:
    """One snapshot root. ``name`` prefixes its paths in the commit tree;
    ``exclude`` holds root-relative globs (``task/**``, ``.cache/pip/**``)."""

    name: str
    path: Path
    exclude: tuple[str, ...] = ()


# Everywhere: compiled-python caches. Under home: credential files, which
# must never reach an artifact.
GLOBAL_EXCLUDE = ("**/__pycache__/**", "__pycache__/**")
CREDENTIAL_NAMES = (".credentials.json", ".claude.json", "remote-settings.json",
                    ".netrc")


def _excluded(rel: str, root: Root) -> bool:
    if any(fnmatchcase(rel, g) for g in GLOBAL_EXCLUDE + root.exclude):
        return True
    base = rel.rsplit("/", 1)[-1]
    return root.name == "home" and (base in CREDENTIAL_NAMES
                                    or base.startswith("policy-limits.json"))


def tree_sha256(entries) -> str:
    """sha256 over sorted ``path NUL sha256 LF`` lines (MaDI-Lens' tree hash)."""
    h = hashlib.sha256()
    for path, sha in sorted(entries):
        h.update(f"{path}\x00{sha}\n".encode("utf-8", "surrogateescape"))
    return h.hexdigest()


# The code tree: the workspace's code files by suffix, without the task inputs,
# refs and installed packages, on workspace-relative paths (code_tree_sha256).
CODE_SUFFIXES = (".py", ".sh", ".bash", ".json", ".yaml", ".yml")
CODE_TREE_SKIP_TOP = ("task", "refs")
CODE_TREE_SKIP_ANY = (".git", ".venv", "__pycache__", "node_modules", "revisions")


def in_code_tree(path: str) -> bool:
    parts = path.split("/")
    if parts[0] in CODE_TREE_SKIP_TOP or any(p in CODE_TREE_SKIP_ANY for p in parts[:-1]):
        return False
    return path.endswith(CODE_SUFFIXES)


@dataclass
class Entry:
    mode: str
    oid: str
    sha256: str
    size: int


@dataclass
class Scan:
    files: dict[str, tuple[str, Path, tuple]] = field(default_factory=dict)
    special: dict[str, str] = field(default_factory=dict)
    links: dict[str, bytes] = field(default_factory=dict)


class GitStore:
    def __init__(self, capture_dir: Path, roots: list[Root],
                 big_file_threshold: str = "32m"):
        self.dir = Path(capture_dir)
        self.git_dir = self.dir / "store.git"
        self.index = self.dir / "store.index"
        self.objects_log = self.dir / "objects.jsonl"
        self.roots = roots
        self.entries: dict[str, Entry] = {}
        self.head: str | None = None
        self._tree: str | None = None
        self._stat_cache: dict[str, tuple[tuple, Entry]] = {}
        self._known: set[str] = set()
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.git_dir.exists():
            self._git("init", "--bare", "-q", str(self.git_dir), git_dir=False)
            for key, value in (("core.bigFileThreshold", big_file_threshold),
                               ("gc.auto", "0"), ("core.compression", "1")):
                self._git("config", key, value)

    # ---- git plumbing -----------------------------------------------------
    def _git(self, *args: str, input: bytes | None = None, git_dir: bool = True,
             index: bool = False) -> str:
        env = {**os.environ, **_GIT_ENV}
        if git_dir:
            env["GIT_DIR"] = str(self.git_dir)
        if index:
            env["GIT_INDEX_FILE"] = str(self.index)
        proc = subprocess.run(["git", *args], input=input, env=env,
                              capture_output=True)
        if proc.returncode != 0:
            raise StoreError(f"git {args[0]} failed: {proc.stderr.decode(errors='replace')[:400]}")
        return proc.stdout.decode().strip()

    def put_blob(self, data: bytes) -> tuple[str, str]:
        """Store bytes that are not part of the tree (tool outputs)."""
        oid = self._git("hash-object", "-w", "--no-filters", "--stdin", input=data)
        sha = hashlib.sha256(data).hexdigest()
        self._log_object(oid, sha, len(data), kind="tool_output")
        return oid, sha

    def read_blob(self, oid: str) -> bytes:
        env = {**os.environ, **_GIT_ENV, "GIT_DIR": str(self.git_dir)}
        return subprocess.run(["git", "cat-file", "blob", oid], env=env,
                              capture_output=True, check=True).stdout

    def _log_object(self, oid: str, sha: str, size: int, **extra) -> None:
        if oid in self._known:
            return
        self._known.add(oid)
        with open(self.objects_log, "a") as f:
            f.write(json.dumps({"oid": oid, "sha256": sha, "size": size, **extra}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    # ---- walking ----------------------------------------------------------
    def scan(self) -> Scan:
        scan = Scan()
        for root in self.roots:
            base = Path(root.path)
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                rel_dir = os.path.relpath(dirpath, base)
                rel_dir = "" if rel_dir == "." else rel_dir + "/"
                # prune excluded dirs early (a glob "x/**" also matches "x/")
                dirnames[:] = [d for d in dirnames
                               if not _excluded(f"{rel_dir}{d}/", root)]
                # dirnames also lists symlinks to dirs; walk never enters them
                for name in dirnames + filenames:
                    full = Path(dirpath) / name
                    rel = f"{rel_dir}{name}"
                    try:
                        st = full.lstat()
                    except FileNotFoundError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        continue
                    if _excluded(rel, root):
                        continue
                    tree_path = f"{root.name}/{rel}"
                    if stat.S_ISLNK(st.st_mode):
                        scan.links[tree_path] = os.fsencode(os.readlink(full))
                    elif stat.S_ISREG(st.st_mode):
                        mode = "100755" if st.st_mode & 0o111 else "100644"
                        key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns,
                               st.st_ctime_ns, mode)
                        scan.files[tree_path] = (mode, full, key)
                    else:
                        scan.special[tree_path] = (
                            "fifo" if stat.S_ISFIFO(st.st_mode) else
                            "socket" if stat.S_ISSOCK(st.st_mode) else "device")
        return scan

    @staticmethod
    def _hash_file(path: Path) -> tuple[str, str, int]:
        """(sha256, git blob id, size) in one read; raises on instability."""
        with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW)) as fh:
            before = os.fstat(fh.fileno())
            size = before.st_size
            sha, blob = hashlib.sha256(), hashlib.sha1(f"blob {size}\x00".encode())
            n = 0
            while chunk := fh.read(_CHUNK):
                sha.update(chunk)
                blob.update(chunk)
                n += len(chunk)
            after = os.fstat(fh.fileno())
        if n != size or (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            raise BlockingIOError(f"{path} changed while it was read")
        return sha.hexdigest(), blob.hexdigest(), size

    # ---- one snapshot -------------------------------------------------------
    def snapshot(self, seq: int, message: str, retries: int = 3) -> dict:
        """Store the current state of all roots; returns the record fields."""
        scan = self.scan()
        current: dict[str, Entry] = {}
        to_write: list[tuple[str, Path, str, str, int]] = []
        unstable: list[str] = []
        for tree_path, (mode, full, key) in scan.files.items():
            cached = self._stat_cache.get(tree_path)
            if cached and cached[0] == key:
                current[tree_path] = cached[1]
                continue
            for attempt in range(retries + 1):
                try:
                    sha, oid, size = self._hash_file(full)
                    break
                except BlockingIOError:
                    if attempt == retries:
                        unstable.append(tree_path)
                        sha = oid = None
                except FileNotFoundError:
                    sha = oid = None
                    break
            if sha is None:
                if tree_path in self.entries:   # keep the last stored version
                    current[tree_path] = self.entries[tree_path]
                continue
            entry = Entry(mode, oid, sha, size)
            current[tree_path] = entry
            self._stat_cache[tree_path] = (key, entry)
            if oid not in self._known:
                to_write.append((tree_path, full, oid, sha, size))
        for tree_path, target in scan.links.items():
            blob = hashlib.sha1(f"blob {len(target)}\x00".encode() + target).hexdigest()
            entry = Entry("120000", blob, hashlib.sha256(target).hexdigest(), len(target))
            current[tree_path] = entry
            if blob not in self._known:
                got = self._git("hash-object", "-w", "--no-filters", "--stdin", input=target)
                if got != blob:
                    raise StoreError(f"symlink blob mismatch for {tree_path}")
                self._log_object(blob, entry.sha256, entry.size, first_snapshot=seq)

        if to_write:
            paths = "\n".join(str(full) for _, full, *_ in to_write) + "\n"
            if any("\n" in str(full) for _, full, *_ in to_write):
                raise StoreError("a path with a newline cannot be stored")
            try:
                oids = self._git("hash-object", "-w", "--no-filters", "--stdin-paths",
                                 input=paths.encode()).splitlines()
            except StoreError:
                # a file vanished between our read and git's (e.g. a background
                # job's .tmp + rename): store the files one by one below
                oids = [None] * len(to_write)
            for (tree_path, full, expected, sha, size), got in zip(to_write, oids):
                if got != expected:
                    # changed between our read and git's: read and store again
                    try:
                        data = full.read_bytes()
                    except FileNotFoundError:
                        self._stat_cache.pop(tree_path, None)
                        if tree_path in self.entries:   # keep the last stored version
                            current[tree_path] = self.entries[tree_path]
                        else:
                            current.pop(tree_path, None)
                        unstable.append(tree_path)
                        continue
                    got = self._git("hash-object", "-w", "--no-filters", "--stdin", input=data)
                    sha, size = hashlib.sha256(data).hexdigest(), len(data)
                    current[tree_path] = Entry(current[tree_path].mode, got, sha, size)
                    self._stat_cache.pop(tree_path, None)
                    unstable.append(tree_path)
                self._log_object(got, sha, size, first_snapshot=seq)

        added = sorted(set(current) - set(self.entries))
        deleted = sorted(set(self.entries) - set(current))
        changed = sorted(p for p in set(current) & set(self.entries)
                         if (current[p].oid, current[p].mode)
                         != (self.entries[p].oid, self.entries[p].mode))
        if added or deleted or changed or self._tree is None:
            lines = [f"{current[p].mode} {current[p].oid}\t{p}" for p in added + changed]
            lines += [f"0 {ZERO_OID}\t{p}" for p in deleted]
            if lines:
                self._git("update-index", "-z", "--add", "--remove", "--index-info",
                          input=("\0".join(lines) + "\0").encode(), index=True)
            tree = self._git("write-tree", index=True)
        else:
            tree = self._tree
        new_commit = tree != self._tree or self.head is None
        if new_commit:
            args = ["commit-tree", tree, "-m", message]
            if self.head:
                args += ["-p", self.head]
            self.head = self._git(*args)
            self._git("update-ref", "refs/heads/capture", self.head)
            self._tree = tree
        self.entries = current

        def diff_rows(paths):
            return [{"path": p, "sha256": current[p].sha256, "size": current[p].size}
                    for p in paths]

        return {
            "commit": self.head, "new_commit": new_commit,
            "added": diff_rows(added), "changed": diff_rows(changed),
            "deleted": deleted, "special": scan.special, "unstable": sorted(set(unstable)),
            "tree_sha256": tree_sha256((p, e.sha256) for p, e in current.items()),
            "code_tree_sha256": tree_sha256(
                (p[len("workspace/"):], e.sha256) for p, e in current.items()
                if p.startswith("workspace/") and in_code_tree(p[len("workspace/"):])),
            "n_files": len(current),
        }

    def store_bytes(self) -> int:
        total = 0
        for dirpath, _, filenames in os.walk(self.git_dir):
            total += sum((Path(dirpath) / f).stat().st_size for f in filenames)
        return total

    def gc(self) -> None:
        """Delta compression; after the run only, never inside a hook."""
        self._git("gc", "-q", "--aggressive", "--prune=now")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
