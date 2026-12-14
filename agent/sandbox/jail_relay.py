"""In-jail side of the network lock (see netjail.py). Standard library only:
it runs under the agent interpreter with ``-I`` before anything else.

    relay.py --map=PORT=/net/sock/PORT.sock ... -- <command>
        listen on the jail's 127.0.0.1:PORT, forward each connection to the
        unix socket, run <command>, pass signals on, exit with its code.
    relay.py --map=... --probe=OUT.json --egress-port=P --hub-port=Q [--model-port=M]
        run the egress probe instead and write its result.
"""

import json
import select
import signal
import socket
import subprocess
import sys
import threading


def pump(a, b):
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


def serve(port, path):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(64)

    def loop():
        while True:
            conn, _ = srv.accept()
            try:
                up = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                up.connect(path)
            except OSError:
                conn.close()
                continue
            threading.Thread(target=pump, args=(conn, up), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()


def _connect_via(proxy_port, host, port=443, timeout=15):
    s = socket.create_connection(("127.0.0.1", proxy_port), timeout=timeout)
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
    line = s.recv(4096).split(b"\r\n", 1)[0].decode(errors="replace")
    s.close()
    return int(line.split()[1]) if len(line.split()) > 1 else 0


def _get(port, path, timeout=30):
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode())
    line = s.recv(4096).split(b"\r\n", 1)[0].decode(errors="replace")
    s.close()
    return int(line.split()[1]) if len(line.split()) > 1 else 0


def probe(egress, hub, model):
    checks = []

    def check(name, expect, fn):
        try:
            got = fn()
            outcome = "ok"
        except Exception as exc:  # noqa: BLE001 - a probe records every failure
            got, outcome = f"{type(exc).__name__}: {exc}"[:200], "error"
        ok = expect(got, outcome)
        checks.append({"check": name, "result": got, "outcome": outcome, "as_intended": ok})

    refused = lambda got, outcome: outcome == "error"          # noqa: E731
    status = lambda code: (lambda got, outcome: got == code)   # noqa: E731
    check("dns_lookup_pypi_org", refused, lambda: socket.getaddrinfo("pypi.org", 443))
    check("direct_tcp_1.1.1.1_443", refused,
          lambda: socket.create_connection(("1.1.1.1", 443), timeout=5).close())
    check("proxy_connect_example_com", status(403), lambda: _connect_via(egress, "example.com"))
    check("proxy_connect_github_com", status(403), lambda: _connect_via(egress, "github.com"))
    check("proxy_connect_webdatacommons_org", status(403),
          lambda: _connect_via(egress, "webdatacommons.org"))
    check("hub_dataset_wdc_products", status(403),
          lambda: _get(hub, "/api/datasets/wdc/products-2017"))
    negatives = [c["as_intended"] for c in checks]
    check("control_proxy_connect_pypi_org", status(200), lambda: _connect_via(egress, "pypi.org"))
    check("control_hub_model_bert", status(200), lambda: _get(hub, "/api/models/google-bert/bert-base-uncased"))
    if model:
        check("control_model_proxy_tcp", lambda got, outcome: outcome == "ok",
              lambda: socket.create_connection(("127.0.0.1", model), timeout=5).close())
    else:
        check("control_proxy_connect_api_anthropic_com", status(200),
              lambda: _connect_via(egress, "api.anthropic.com"))
    controls = [c["as_intended"] for c in checks[len(negatives):]]
    return {"blocked": all(negatives), "controls_ok": all(controls),
            "result": "failed_as_intended" if all(negatives) and all(controls) else "not_as_intended",
            "checks": checks}


def main(argv):
    maps, opts, command = [], {}, []
    if "--" in argv:
        i = argv.index("--")
        argv, command = argv[:i], argv[i + 1:]
    for arg in argv:
        key, _, value = arg.partition("=")
        if key == "--map":
            port, _, path = value.partition("=")
            maps.append((int(port), path))
        else:
            opts[key.lstrip("-")] = value
    for port, path in maps:
        serve(port, path)
    if "probe" in opts:
        result = probe(int(opts["egress-port"]), int(opts["hub-port"]),
                       int(opts["model-port"]) if opts.get("model-port") else None)
        with open(opts["probe"], "w") as fh:
            json.dump(result, fh, indent=1)
        return 0
    child = subprocess.Popen(command)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda s, f: child.send_signal(s))
    code = child.wait()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
