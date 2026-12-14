"""The agent's OpenAI access.

The agent never holds the real OpenAI key. With access "embeddings" it gets a localhost proxy restricted to the
embeddings endpoint (labeling/proxy.py's TeacherProxy) that holds the real key harness-side; the agent's
OPENAI_BASE_URL points at it and its OPENAI_API_KEY is a placeholder. With "none" it gets no endpoint and no key.

  ``resolve(access, kit=...)``  auto -> none for kit="bare", embeddings otherwise.
  ``grant(access, ...)``        -> (extra_env, proxy, route). The caller merges ``extra_env`` into the agent's env,
                                stops the proxy at teardown, and archives ``route`` + ``proxy.stats``.
"""

from __future__ import annotations

from pathlib import Path

# What a run may ask for. "auto" never reaches the archive: resolve() turns it
# into one of the other two before the manifest is written.
MODES = ("auto", "embeddings", "none")

# What the AGENT holds. The real key exists only in the harness process,
# upstream-side of the proxy.
PLACEHOLDER_KEY = "sk-agenticdi-proxied-no-real-key"


def resolve(access, *, kit: str = "full") -> str:
    """Resolve ``access`` to a literal mode: "auto" derives from the kit
    (none for kit="bare", embeddings otherwise); booleans are accepted, True
    meaning "auto" and False "none"."""
    if access is True:
        access = "auto"
    elif access is False:
        access = "none"
    mode = (access or "auto").strip()
    if mode not in MODES:
        raise ValueError(
            f"unknown agent_openai {mode!r} (have: {', '.join(MODES)})")
    if mode == "auto":
        mode = "none" if kit == "bare" else "embeddings"
    return mode


def grant(access: str, *, real_key: str | None = None,
          isolation: str = "none", broker_available: bool = True,
          cache_dir: Path | str | None = None):
    """The env the agent gets for ``access``, as ``(env, proxy, route)``.

    ``route`` says HOW the access was delivered:

      * ``"none"``   nothing: no OPENAI_BASE_URL, no key, not even the
        placeholder, no proxy started (the agent's env is a whitelist, so an
        entry not passed IS an absence).
      * ``"proxy"``  a localhost TeacherProxy restricted to embeddings,
        holding the real key upstream-side; the agent gets its base URL and a
        worthless placeholder. Chat is refused with a message it can act on.
        The caller MUST stop() the proxy.

    A granted run gets the proxy whether or not the harness holds a key: with
    none, the agent's placeholder travels as-is and OpenAI answers 401.
    """
    if access == "none":
        return {}, None, "none"
    from agent.labeling.proxy import BROKER_HINT, TeacherProxy

    proxy = TeacherProxy(
        upstream="https://api.openai.com/v1",
        cache_dir=cache_dir,
        override_auth=real_key,
        # EMBEDDINGS ONLY. Unknown paths are refused too: "everything else
        # passes through" would leave /responses as an open chat route.
        allow=("embeddings",),
        refusal_hint=BROKER_HINT if broker_available else "",
    ).start()
    return ({"OPENAI_BASE_URL": proxy.base_url,
             "OPENAI_API_KEY": PLACEHOLDER_KEY},
            proxy, "proxy")


def record(access: str, route: str | None, stats: dict | None = None) -> dict:
    """The two archive blocks a run writes, as one call:
    ``{"agent_openai": {...}, "embeddings_proxy": {...} | None}``.

    ``stats`` is ``proxy.stats``, read at teardown.
    """
    return {"agent_openai": {"access": access, "route": route},
            "embeddings_proxy": (None if stats is None
                                 else {**stats, "route": route})}
