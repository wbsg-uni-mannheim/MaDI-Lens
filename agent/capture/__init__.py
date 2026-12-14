"""The recording of a run.

    store.py    git object store: one snapshot per hook, a commit only on change
    daemon.py   the capture daemon outside the jail, the stream watchdog, hook settings
    hook.py     the command hook CC runs inside the jail (stdlib only, run with -I)
    ledger.py   the request ledger from CC's native session files (Opus first party)
"""
