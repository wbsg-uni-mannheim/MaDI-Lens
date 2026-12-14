"""Network lock for the jail: the web is off, and the only ways out are the harness's.

The jail runs with ``bwrap --unshare-net``: it has its own loopback and no
route out. The only ways out are host-side and logged:

* **Loopback bridge.** Every harness proxy the jail env names as
  ``http://127.0.0.1:<port>`` (metering, embeddings, and the two below) is
  reachable inside the jail at the SAME URL: ``jail_relay.py`` listens on the
  jail's 127.0.0.1:<port> and forwards each connection over a unix socket,
  which the host side connects to the host's 127.0.0.1:<port>.
* **Egress proxy** (``HTTPS_PROXY``): HTTP CONNECT only, by host. Allowed:
  PyPI (pip is permitted in every setting), the model API host for the
  subscription route, and in the web setting any host not on the blocklist
  while a WebFetch call is open. Everything else is refused and logged.
* **Hub proxy** (``HF_ENDPOINT``): a reverse proxy to huggingface.co that
  serves model repos only. Dataset and Space paths are refused: the Hub
  holds labeled WDC Products pairs (wdc/products-2017,
  willcb/wdc-products-multi*), and a host allowlist cannot tell models from
  datasets.

Residuals, stated in the manifest: a model repo or a PyPI package could
carry data; a Bash call running in parallel with an open WebFetch shares its
window. Every CONNECT and every Hub path is logged with the open tool calls.
"""

from __future__ import annotations

import http.client
import json
import os
import select
import socket
import ssl
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

RELAY_SCRIPT = Path(__file__).with_name("jail_relay.py")
JAIL_RELAY = "/net/relay.py"
JAIL_SOCK_DIR = "/net/sock"

PYPI_HOSTS = ("pypi.org", "files.pythonhosted.org")
HUB_UPSTREAM = "huggingface.co"
# The Hub answers a file download with a redirect to a signed CDN URL; the
# client fetches that through the egress proxy. A signed URL only comes from
# the Hub proxy, which refuses dataset paths, so these hosts open no dataset.
HUB_CDN_HOSTS = ("cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
                 "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
                 "cdn-lfs-eu-1.huggingface.co", "xethub.hf.co",
                 "cdn.hf.co")          # us.aws.cdn.hf.co (xet bridge)
HUB_DENIED_PREFIXES = ("/datasets/", "/api/datasets", "/spaces/", "/api/spaces",
                       "/api/collections", "/api/papers")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def loopback_ports(env: dict[str, str]) -> list[int]:
    """Ports of every http://127.0.0.1:<port> URL in the env values."""
    ports = set()
    for value in env.values():
        for part in str(value).split(","):
            u = urlsplit(part.strip())
            if u.scheme in ("http", "https") and u.hostname in ("127.0.0.1", "localhost") and u.port:
                ports.add(u.port)
    return sorted(ports)


def _pump(a: socket.socket, b: socket.socket) -> None:
    socks = [a, b]
    try:
        while True:
            r, _, x = select.select(socks, [], socks, 300)
            if x:
                return
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except OSError:
        return
    finally:
        for s in socks:
            try:
                s.close()
            except OSError:
                pass


class LoopbackBridge:
    """Host side: ``<sock_dir>/<port>.sock`` -> host 127.0.0.1:<port>."""

    def __init__(self, sock_dir: Path, ports: list[int]):
        self.sock_dir, self.ports = Path(sock_dir), list(ports)
        self._servers: list[socket.socket] = []
        self.connections = 0

    def start(self) -> "LoopbackBridge":
        self.sock_dir.mkdir(parents=True, exist_ok=True)
        for port in self.ports:
            path = self.sock_dir / f"{port}.sock"
            path.unlink(missing_ok=True)
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(path))
            srv.listen(64)
            self._servers.append(srv)
            threading.Thread(target=self._accept, args=(srv, port), daemon=True).start()
        return self

    def _accept(self, srv: socket.socket, port: int) -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            self.connections += 1
            try:
                up = socket.create_connection(("127.0.0.1", port), timeout=30)
                up.settimeout(None)
            except OSError:
                conn.close()
                continue
            threading.Thread(target=_pump, args=(conn, up), daemon=True).start()

    def stop(self) -> None:
        for srv in self._servers:
            try:
                srv.close()
            except OSError:
                pass


def host_blocked(host: str, blocked_terms: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    return any(term in host for term in blocked_terms if "/" not in term)


def _host_match(host: str, allowed: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == a or host.endswith("." + a) for a in allowed)


class _Log:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.counts: dict[str, int] = {}

    def write(self, row: dict) -> None:
        with self._lock:
            key = row.get("decision", "?")
            self.counts[key] = self.counts.get(key, 0) + 1
            with self.path.open("a") as fh:
                fh.write(json.dumps(row) + "\n")


class EgressProxy:
    """CONNECT-only forward proxy with a host policy."""

    def __init__(self, log_path: Path, allow_hosts: tuple[str, ...],
                 blocked_terms: tuple[str, ...] = (),
                 web_window: Callable[[], list[str]] | None = None,
                 open_calls: Callable[[], list[str]] | None = None):
        self.allow_hosts, self.blocked_terms = tuple(allow_hosts), tuple(blocked_terms)
        self.web_window, self.open_calls = web_window, open_calls
        self.log = _Log(log_path)
        self.port: int | None = None
        self._server: ThreadingHTTPServer | None = None

    def decide(self, host: str) -> tuple[bool, str]:
        if _host_match(host, self.allow_hosts):
            return True, "allowlist"
        if host_blocked(host, self.blocked_terms):
            return False, "blocklist"
        if self.web_window is not None and self.web_window():
            return True, "webfetch_window"
        return False, "not_allowlisted"

    def start(self) -> str:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):           # quiet
                pass

            def _refuse(self, code=403):
                self.send_response(code)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_CONNECT(self):
                host, _, port = self.path.rpartition(":")
                host = host.strip("[]")
                ok, why = proxy.decide(host)
                proxy.log.write({"t": _now(), "kind": "connect", "host": host,
                                 "port": int(port or 443), "decision": "allowed" if ok else "refused",
                                 "reason": why,
                                 "open_calls": proxy.open_calls() if proxy.open_calls else None,
                                 "web_window": proxy.web_window() if proxy.web_window else None})
                if not ok:
                    return self._refuse()
                try:
                    up = socket.create_connection((host, int(port or 443)), timeout=30)
                    up.settimeout(None)
                except OSError:
                    return self._refuse(502)
                self.send_response(200, "Connection Established")
                self.end_headers()
                self.wfile.flush()
                _pump(self.connection, up)
                self.close_connection = True

            def _plain(self):
                u = urlsplit(self.path)
                proxy.log.write({"t": _now(), "kind": "plain_http", "host": u.hostname,
                                 "path": u.path, "decision": "refused", "reason": "plain_http"})
                self._refuse()

            do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = _plain

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()

    def summary(self) -> dict:
        return {"port": self.port, "counts": dict(self.log.counts),
                "allow_hosts": list(self.allow_hosts), "log": self.log.path.name}


class HubProxy:
    """Reverse proxy for HF_ENDPOINT: model repos only. Redirects pass
    through unchanged (the client reads their headers); a redirect back into
    the Hub is made relative, so it returns through this proxy."""

    def __init__(self, log_path: Path, open_calls: Callable[[], list[str]] | None = None):
        self.log = _Log(log_path)
        self.open_calls = open_calls
        self.port: int | None = None
        self._server: ThreadingHTTPServer | None = None
        self._ctx = ssl.create_default_context()

    @staticmethod
    def denied(path: str) -> bool:
        p = urlsplit(path).path.lower()
        return any(p.startswith(prefix) for prefix in HUB_DENIED_PREFIXES)

    def start(self) -> str:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send_empty(self, code):
                self.send_response(code)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _handle(self):
                path = self.path
                row = {"t": _now(), "kind": "hub", "method": self.command, "path": path,
                       "open_calls": proxy.open_calls() if proxy.open_calls else None}
                if proxy.denied(path):
                    proxy.log.write({**row, "decision": "refused", "reason": "dataset_or_space"})
                    return self._send_empty(403)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                hdrs = {k: v for k, v in self.headers.items()
                        if k.lower() not in ("host", "connection", "proxy-connection",
                                             "accept-encoding", "content-length")}
                try:
                    conn = http.client.HTTPSConnection(HUB_UPSTREAM, 443, timeout=60,
                                                       context=proxy._ctx)
                    conn.request(self.command, path, body=body,
                                 headers={**hdrs, "Host": HUB_UPSTREAM})
                    resp = conn.getresponse()
                except OSError as exc:
                    proxy.log.write({**row, "decision": "error", "reason": str(exc)[:200]})
                    return self._send_empty(502)
                proxy.log.write({**row, "decision": "allowed", "status": resp.status})
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    kl = k.lower()
                    if kl in ("transfer-encoding", "connection", "content-length"):
                        continue
                    if kl == "location" and urlsplit(v).hostname == HUB_UPSTREAM:
                        u = urlsplit(v)
                        v = u.path + (f"?{u.query}" if u.query else "")
                    self.send_header(k, v)
                n = resp.getheader("Content-Length")
                if self.command == "HEAD" or resp.status in (204, 304):
                    if n is not None:
                        self.send_header("Content-Length", n)
                    self.end_headers()
                elif n is not None:
                    self.send_header("Content-Length", n)
                    self.end_headers()
                    while chunk := resp.read(1 << 16):
                        self.wfile.write(chunk)
                else:
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    while chunk := resp.read(1 << 16):
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.write(b"0\r\n\r\n")
                conn.close()

            do_GET = do_HEAD = do_POST = _handle

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()

    def summary(self) -> dict:
        return {"port": self.port, "counts": dict(self.log.counts), "log": self.log.path.name,
                "denied_prefixes": list(HUB_DENIED_PREFIXES)}


class NetLock:
    """Everything the jail needs to run without a network, host side."""

    def __init__(self, out_dir: Path, sock_dir: Path, *, allow_hosts: tuple[str, ...],
                 blocked_terms: tuple[str, ...],
                 web_window: Callable[[], list[str]] | None = None,
                 open_calls: Callable[[], list[str]] | None = None):
        self.out_dir, self.sock_dir = Path(out_dir), Path(sock_dir)
        self.egress = EgressProxy(self.out_dir / "egress.jsonl", allow_hosts, blocked_terms,
                                  web_window, open_calls)
        self.hub = HubProxy(self.out_dir / "hub.jsonl", open_calls)
        self.bridge: LoopbackBridge | None = None
        self.ports: list[int] = []

    def start(self, env: dict[str, str]) -> dict[str, str]:
        """Start the proxies; returns the env entries to add (before the
        bridge is built from the whole env)."""
        egress = self.egress.start()
        hub = self.hub.start()
        return {"HTTPS_PROXY": egress, "HTTP_PROXY": egress,
                "https_proxy": egress, "http_proxy": egress,
                "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
                "HF_ENDPOINT": hub, "HF_HUB_DISABLE_XET": "1"}

    def bridge_env(self, env: dict[str, str]) -> None:
        self.ports = loopback_ports(env)
        self.bridge = LoopbackBridge(self.sock_dir, self.ports).start()

    def wrap(self, command: list[str], python: str) -> list[str]:
        maps = [f"--map={p}={JAIL_SOCK_DIR}/{p}.sock" for p in self.ports]
        return [python, "-I", JAIL_RELAY, *maps, "--", *command]

    def probe_command(self, python: str, out: str, model_port: int | None) -> list[str]:
        maps = [f"--map={p}={JAIL_SOCK_DIR}/{p}.sock" for p in self.ports]
        extra = [f"--model-port={model_port}"] if model_port else []
        return [python, "-I", JAIL_RELAY, *maps, f"--probe={out}",
                f"--egress-port={self.egress.port}", f"--hub-port={self.hub.port}", *extra]

    def stop(self) -> None:
        for part in (self.bridge, self.egress, self.hub):
            if part is not None:
                part.stop()

    def summary(self) -> dict:
        return {"bridged_ports": self.ports, "egress": self.egress.summary(),
                "hub": self.hub.summary(),
                "bridge_connections": self.bridge.connections if self.bridge else 0}
