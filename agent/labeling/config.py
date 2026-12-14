"""Labeling broker configuration — all caps enforced harness-side."""

from __future__ import annotations

from dataclasses import dataclass

from agent import config


@dataclass
class LabelingConfig:
    # Teacher (pinned by the harness; the agent cannot choose it). The label
    # pool and validation reuse are keyed on this value.
    teacher_model: str = "openrouter/deepseek/deepseek-v4-flash-0731"
    api_base_url: str = ""
    api_key_env_var: str = ""
    # The broker interposes a localhost proxy for the semantic teacher
    # cache. Provider pinning is automatically disabled by the proxy for
    # non-OpenRouter upstreams.
    pin_provider_via_proxy: bool = True
    # Teacher cache: repeated teacher queries are not paid twice. Served by
    # the same proxy; entries keyed on the semantic request body. Cached
    # calls still count in ADL's token numbers, so a provider bill BELOW the
    # expected spend is the cache working.
    teacher_cache_enabled: bool = True
    teacher_cache_dir: str = str(config.RUNS_ROOT / "_teacher_cache")
    # Completed pair labels are reusable training data, not merely identical
    # HTTP responses.  The pool fulfills each class quota cumulatively and
    # only sends the positive/negative deficits back to ADL.
    label_pool_enabled: bool = True
    label_pool_dir: str = str(config.RUNS_ROOT / "_label_pool")
    # The task's entity definition (part of the task). The sentence reaches
    # ADL's teacher through the launcher shim (ADL itself is unchanged), and
    # the version keys the label pool: labels made under one definition are
    # never served under another. 0/"" = no definition (tests).
    entity_definition: str = ""
    entity_definition_version: int = 0
    # Teacher token prices (USD per 1M tokens); negative = set from the
    # teacher model in __post_init__. ADL does not know the model's
    # pricing, so the harness prices the subprocess-reported token counts
    # itself.
    prompt_usd_per_m: float = -1.0
    completion_usd_per_m: float = -1.0

    # Hard caps. Pair coverage is REQUIRED (every matched source pair needs
    # its own labels; a 4-source star topology needs 3 requests for
    # coverage alone) and re-requests after direction swaps / parameter
    # fixes need real headroom.
    max_invocations: int = 12         # per run (6-pair domains + retries)
    max_target_size: int = 2500      # ADL original
    max_positive_fraction: float = 0.25
    max_llm_concurrency: int = 4
    max_iterations: int = 20
    max_teacher_usd: float = 15.0     # labeling side-budget per run
    # ADL's original values: the datasets carry enough positives to reach
    # 30 seed positives, especially with the left-side prefilter (below)
    # concentrating the serial seed budget on plausibly-matchable queries.
    max_seed_calls: int = 4000
    seed_size: int = 100
    seed_positives: int = 30
    # Agent-tunable knobs (the agent chooses parameters, the harness only
    # clamps): request fields seed_size / seed_positives / faiss_k /
    # labels_per_iteration override the defaults within these bounds.
    # Model, concurrency, seed-call ceiling, and budgets stay pinned.
    max_seed_size: int = 150
    max_seed_positives: int = 40
    min_faiss_k: int = 5
    max_faiss_k: int = 50
    default_faiss_k: int = 20
    max_labels_per_iteration: int = 500
    adl_timeout_seconds: float = 7200.0
    # Query prioritization: ADL's seed loop assumes match-RICH corpora (its
    # benchmarks have 95-100% left-side coverage by construction; MaDI-Bench
    # source pairs sit near 20%), so most seed queries are unanswerable. The
    # broker pre-filters the LEFT table to entities whose top-1 embedding
    # cosine against the right side clears a threshold — concentrating the
    # seed budget on plausibly-matchable queries. Right side stays full.
    prefilter_queries: bool = True
    prefilter_min_cosine: float = 0.70
    prefilter_min_keep: int = 200   # never filter below this many left rows
    # Parallel request servicing: different source pairs are independent.
    # Quota admission is lock-serialized; the teacher BUDGET check sees only
    # ledgered spend, so concurrent runs can jointly overshoot
    # max_teacher_usd by at most the in-flight runs' bounded cost (each run
    # is capped by seed-max-calls + max-iterations). 3: a 4-source star
    # topology needs 3 label requests at blocking time, so they run in one
    # parallel wave (12 concurrent teacher calls at llm_concurrency 4).
    max_parallel_requests: int = 3

    # Execution.
    adl_python: str = str(config.ADL_PYTHON)
    adl_script: str = str(config.ADL_SCRIPT)
    # PYTHONPATH of the labeling subprocess: the script's folder (the script imports no module of its own).
    adl_repo: str = str(config.ADL_SCRIPT.parent)

    def __post_init__(self) -> None:
        """Resolve transport and pricing from the pinned model by default.

        Explicit field overrides remain available for tests.
        """
        openrouter = self.teacher_model.startswith("openrouter/")
        if not self.api_base_url:
            self.api_base_url = (
                "https://openrouter.ai/api/v1"
                if openrouter
                else "https://api.openai.com/v1"
            )
        if not self.api_key_env_var:
            self.api_key_env_var = (
                "OPEN_ROUTER_API_KEY" if openrouter else "OPENAI_API_KEY"
            )
        if self.prompt_usd_per_m < 0:
            # list prices (estimation only; the provider's bill is the
            # truth): the pinned teacher / an OpenAI model
            self.prompt_usd_per_m = 0.14 if openrouter else 2.50
        if self.completion_usd_per_m < 0:
            self.completion_usd_per_m = 0.28 if openrouter else 15.00

    def teacher_model_arg(self) -> str:
        """ADL's --model takes the bare model id (it prepends nothing); strip
        our 'openrouter/' routing prefix — routing is via --api-base-url."""
        return self.teacher_model.split("openrouter/", 1)[-1]
