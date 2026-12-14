#!/usr/bin/env python3
"""Claude Code command hook: hand the payload to the capture daemon.

Runs inside the jail as `python -I hook.py <socket> <token>` (-I: the agent's
PYTHONPATH and site dirs cannot shadow the stdlib). Stdlib only. Prints the
daemon's answer as the hook's JSON output. Exit 2 when the daemon cannot be
reached, so PreToolUse refuses the call and onFailure:"block" stops the loop.
"""
import json
import socket
import sys


def main() -> int:
    sock_path, token = sys.argv[1], sys.argv[2]
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = {"_unparsed": raw}
    message = {"token": token, "event": payload.get("hook_event_name"),
               "payload": payload}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(3600)
            conn.connect(sock_path)
            conn.sendall(json.dumps(message).encode() + b"\n")
            conn.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        answer = json.loads(b"".join(chunks) or b"null")
        if not isinstance(answer, dict):
            raise ValueError(f"bad answer {answer!r}")
    except Exception as exc:  # noqa: BLE001 - any failure is a capture failure
        print(f"capture unavailable: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
