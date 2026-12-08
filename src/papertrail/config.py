"""Central configuration: paths, model roles, prices, spending caps.

Model names, prices and caps live here and nowhere else in the code. Prices are kept in
``config/prices.yaml`` (one entry per ``provider:model``) and are read only through this module.

Paths are derived from the repository root, never from the current working directory, so the CLI,
the tests and the UI find ``.env``, ``runs/``, ``cache/`` and ``ledger/`` wherever they are started.
Setting ``PAPERTRAIL_HOME`` points those run-time folders (and ``.env``) at another directory; the
test suite uses this to stay away from the real archives and keys.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
PRICES_FILE = REPO_ROOT / "config" / "prices.yaml"
# Task files are part of the repository (not run-time data), so they do not follow PAPERTRAIL_HOME.
TASKS_DIR = REPO_ROOT / "eval" / "tasks"
# Prompt files are code (versioned with the repository), so they do not follow PAPERTRAIL_HOME either.
PROMPTS_DIR = PACKAGE_DIR / "prompts"
# The human reference paragraphs are repository material too (step 09C, part B): strategy R shows two of
# the calib paragraphs to the writer, so a clean checkout must carry them. Tests pass their own folder.
HUMAN_REFS_DIR = REPO_ROOT / "eval" / "human_refs"

APP_NAME = "PaperTrail"
APP_VERSION = "0.1.0"


# --------------------------------------------------------------------------- paths
def project_root() -> Path:
    """Folder that holds ``.env``, ``runs/``, ``cache/`` and ``ledger/``."""
    override = os.environ.get("PAPERTRAIL_HOME")
    return Path(override).resolve() if override else REPO_ROOT


def env_file() -> Path:
    return project_root() / ".env"


def runs_dir() -> Path:
    return project_root() / "runs"


def cache_dir() -> Path:
    return project_root() / "cache"


def ledger_dir() -> Path:
    return project_root() / "ledger"


def capabilities_file() -> Path:
    return project_root() / "capabilities.json"


def llm_cache_dir() -> Path:
    """Disk cache of model answers (one JSON file per request hash)."""
    return cache_dir() / "llm"


def failures_file() -> Path:
    """``eval/failures.jsonl``: failures seen in real runs (eval/PROTOCOL.md section 7).

    Follows PAPERTRAIL_HOME so that tests never append to the repository's file.
    """
    return project_root() / "eval" / "failures.jsonl"


def examples_runs_dir() -> Path:
    """``examples/runs/``: curated runs committed to the repository, viewable and replayable without a key
    (step 12). Follows PAPERTRAIL_HOME so that tests never read the repository's copies."""
    return project_root() / "examples" / "runs"


RUNTIME_DIRS = ("runs", "cache", "ledger")


def load_env() -> bool:
    """Load ``.env`` from the project root. Real environment variables win. Returns True if found."""
    from dotenv import load_dotenv

    path = env_file()
    if path.is_file():
        load_dotenv(path, override=False, encoding="utf-8")
        return True
    return False


# --------------------------------------------------------------------------- packages
# Versions shared with the course example environment (D-011). `doctor` fails on any mismatch.
PINNED_PACKAGES: dict[str, str] = {
    "langchain": "1.3.18",
    "langchain-core": "1.6.1",
    "langchain-openai": "1.6.0",
    "langgraph": "1.2.11",
    "pydantic": "2.13.5",
    "python-dotenv": "1.2.3",
    "streamlit": "1.66.1",
}
REPORTED_PACKAGES = ("openai", "httpx", "langgraph-checkpoint", "pyyaml", "pypdf", "textstat")


# --------------------------------------------------------------------------- models
ROLES = ("writer", "agent", "judge")
# Roles of the detector probe (build step 09D) on top of the pipeline's three. They are not pipeline roles:
# `doctor`, the capability probe and the run manifest go over ROLES only, and no cache key of a pipeline call
# depends on them. "base" is a base (not instruction-tuned) model that continues a document; it runs locally.
PROBE_ROLES = ("base",)
ALL_ROLES = (*ROLES, *PROBE_ROLES)
MODEL_ENV_VARS: dict[str, str] = {
    "writer": "PAPERTRAIL_WRITER_MODEL",
    "agent": "PAPERTRAIL_AGENT_MODEL",
    "judge": "PAPERTRAIL_JUDGE_MODEL",
    "base": "PAPERTRAIL_BASE_MODEL",
}
# Course defaults (SPEC §6). Override per role with the environment variables above.
DEFAULT_MODELS: dict[str, str] = {
    "writer": "openai:gpt-5.4-mini",
    "agent": "openai:gpt-5.4-mini",
    "judge": "openai:gpt-5.4-nano",
    # Llama 3 8B, the base (text) build; not the default `llama3`, which is the instruct build.
    "base": "ollama:llama3:text",
}
# Providers that run on this machine: no API key, no capability probe, a price of zero.
LOCAL_PROVIDERS = ("ollama",)
OLLAMA_HOST_VAR = "OLLAMA_HOST"  # as the Ollama tools read it; default below
OLLAMA_DEFAULT_HOST = "http://127.0.0.1:11434"
# Environment variable holding the API key of each supported provider.
PROVIDER_KEY_VARS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
OPTIONAL_KEY_VARS: dict[str, str] = {
    "S2_API_KEY": "Semantic Scholar key; without it requests share a public pool and are often rate-limited",
    "GPTZERO_API_KEY": "GPTZero API key; without it GPTZero scores are imported from manual scans",
}
# Every variable whose value is a secret. Their values are scrubbed from error texts before anything
# is written to a ledger, cache or log.
SECRET_ENV_VARS: tuple[str, ...] = (*PROVIDER_KEY_VARS.values(), *OPTIONAL_KEY_VARS, "APP_PASSCODE")


def model_for(role: str) -> str:
    """``provider:model`` string configured for a role."""
    if role not in MODEL_ENV_VARS:
        raise ValueError(f"unknown model role {role!r}; expected one of {ROLES}")
    return (os.environ.get(MODEL_ENV_VARS[role]) or DEFAULT_MODELS[role]).strip()


def split_model(spec: str) -> tuple[str, str]:
    """Split ``provider:model`` into its two parts; raises on a malformed value."""
    provider, sep, name = spec.partition(":")
    if not sep or not provider.strip() or not name.strip():
        raise ValueError(f"model {spec!r} must have the form 'provider:model', e.g. 'openai:gpt-5.4-mini'")
    return provider.strip().lower(), name.strip()


def configured_models() -> dict[str, str]:
    """``provider:model`` of every role, as configured right now."""
    return {role: model_for(role) for role in ROLES}


# --------------------------------------------------------------------------- prices
@lru_cache(maxsize=1)
def load_prices() -> dict[str, Any]:
    """Price table from ``config/prices.yaml`` (USD per million tokens, with the date it was checked)."""
    with PRICES_FILE.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data.get("models"), dict):
        raise ValueError(f"{PRICES_FILE} must contain a 'models' mapping")
    return data


def price_for(model_spec: str) -> dict[str, Any] | None:
    """Price entry for ``provider:model`` or None when the table has no entry."""
    return load_prices()["models"].get(model_spec)


PRICE_FIELDS = ("input", "cached_input", "output")


def price_problems(model_spec: str) -> list[str]:
    """What is wrong with the price entry of ``provider:model`` (empty list: usable for budgeting)."""
    entry = price_for(model_spec)
    if entry is None:
        return [f"no entry for {model_spec!r} in {PRICES_FILE.name}"]
    if not isinstance(entry, dict):
        return [f"the entry for {model_spec!r} in {PRICES_FILE.name} is not a mapping"]
    problems = []
    for field in PRICE_FIELDS:
        value = entry.get(field)
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or value < 0
            or not math.isfinite(value)
        ):
            problems.append(f"{model_spec}: '{field}' must be a non-negative number of USD per 1M tokens")
    if not entry.get("checked_on"):
        problems.append(f"{model_spec}: 'checked_on' (the date the price was read) is missing")
    return problems


def price_fix_hint(model_spec: str) -> str:
    """One sentence telling the user how to add a missing price."""
    return (
        f"add to {PRICES_FILE.relative_to(REPO_ROOT).as_posix()} under 'models:' an entry "
        f'"{model_spec}": {{input: <USD per 1M input tokens>, cached_input: <USD per 1M cached input '
        "tokens>, output: <USD per 1M output tokens>, checked_on: <YYYY-MM-DD>}, copied from the "
        "provider's official pricing page"
    )


# --------------------------------------------------------------------------- model call parameters
@dataclass(frozen=True)
class RoleParams:
    """Request settings of one model role, used by the LLM gateway (``papertrail.llm``).

    ``max_output_tokens`` caps visible plus reasoning tokens (``max_completion_tokens``) and is also the
    basis of the pre-call cost upper bound. ``reasoning_effort`` and ``temperature`` are sent only when
    ``capabilities.json`` (written by ``papertrail doctor --online --probe-llm``) says the model accepts
    them; without a probe result the gateway sends neither (SPEC section 6, conservative default).
    ``None`` means "do not send; use the provider's default".
    """

    max_output_tokens: int
    timeout_s: float
    reasoning_effort: str | None
    temperature: float | None


# Reasoning effort is "low" for every role to keep reasoning tokens (billed as output) small
# (DECISIONS D-028). The judge asks for temperature 0 for steadier verdicts, but only where the probe
# found that the model accepts a temperature at that reasoning effort. Probe of 2026-12-04: neither
# gpt-5.4-mini nor gpt-5.4-nano does ("Unsupported value: 'temperature' does not support 0.0 with this
# model. Only the default (1) value is supported."), so no temperature is sent to them.
# The agent role is the exception: its calls carry function tools, and on Chat Completions OpenAI rejects
# tools together with a reasoning effort (first real scout agent call, 2026-12-04: HTTP 400 "Function tools
# with reasoning_effort are not supported for gpt-5.4-mini in /v1/chat/completions. To use function tools,
# use /v1/responses or set reasoning_effort to 'none'."). So the agent sends "none" (DECISIONS D-049).
ROLE_PARAMS: dict[str, RoleParams] = {
    "writer": RoleParams(max_output_tokens=6000, timeout_s=180.0, reasoning_effort="low", temperature=None),
    "agent": RoleParams(max_output_tokens=4000, timeout_s=120.0, reasoning_effort="none", temperature=None),
    "judge": RoleParams(max_output_tokens=4000, timeout_s=120.0, reasoning_effort="low", temperature=0.0),
    # The base model's sampling settings are BASE_SAMPLING below (sent as Ollama options, not through
    # ModelParams); max_output_tokens here only feeds the pre-call cost bound, which is zero at a zero price.
    "base": RoleParams(max_output_tokens=512, timeout_s=300.0, reasoning_effort=None, temperature=None),
}

# Call style: Chat Completions, not the Responses API (DECISIONS D-029). Probe of 2026-12-04: on Chat
# Completions both gpt-5.4-mini and gpt-5.4-nano accept reasoning_effort="low" and report input,
# cached-input, output and reasoning tokens. The Responses API works too but adds nothing we need, and
# on that path langchain-openai 1.6.0 silently drops `temperature` for gpt-5 models.
USE_RESPONSES_API = False

# The output token count already includes the reasoning tokens, so cost = output x output price and
# reasoning is never added on top. Probe of 2026-12-04 (both models, both APIs): a 16-character JSON
# reply was billed as output_tokens=54 with reasoning_tokens=35 (gpt-5.4-mini, Chat Completions); 54
# cannot be the visible text alone, while 54 - 35 = 19 fits it. `doctor` fails if a later probe finds
# the opposite.
OUTPUT_TOKENS_INCLUDE_REASONING = True

# Retries (SPEC section 6). The SDK's own retries are switched off (max_retries=0); the gateway retries
# rate limits, 5xx errors, timeouts and connection errors itself, at most this many times, waiting the
# given number of seconds before each retry. A reply that fails the schema is re-asked once.
MAX_TRANSIENT_RETRIES = 3
RETRY_BACKOFF_S: tuple[float, ...] = (2.0, 4.0, 8.0)
MAX_SCHEMA_REASKS = 1

# Pre-call cost upper bound: input tokens are estimated from the prompt length at this many characters
# per token. English text averages about 4; 3 keeps the input part of the bound on the high side.
ESTIMATE_CHARS_PER_TOKEN = 3.0

# Print a warning when cumulative spending crosses these shares of the total cap (SPEC section 6).
BUDGET_WARNING_LEVELS: tuple[float, ...] = (0.50, 0.75, 0.90)

# Capability probe (`papertrail doctor --online --probe-llm`): one tiny structured call per setting.
PROBE_MAX_OUTPUT_TOKENS = 2048
PROBE_TIMEOUT_S = 60.0
PROBE_TEMPERATURE = 0.0  # a non-default value: reasoning models that refuse temperature refuse it


# --------------------------------------------------------------------------- budgets
DEFAULT_RUN_BUDGET_USD = 0.60
DEFAULT_TOTAL_BUDGET_USD = 10.00


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name}={raw!r} is not a number") from exc


def run_budget_usd() -> float:
    return _float_env("PAPERTRAIL_RUN_BUDGET_USD", DEFAULT_RUN_BUDGET_USD)


def total_budget_usd() -> float:
    return _float_env("PAPERTRAIL_TOTAL_BUDGET_USD", DEFAULT_TOTAL_BUDGET_USD)


# --------------------------------------------------------------------------- run manifest
def snapshot() -> dict[str, Any]:
    """Non-secret settings recorded in every run manifest (``config_snapshot``).

    Only budgets, prices and the app version: key values must never be added here.
    """
    specs = sorted(set(configured_models().values()))
    return {
        "app_version": APP_VERSION,
        "run_budget_usd": run_budget_usd(),
        "total_budget_usd": total_budget_usd(),
        "prices_usd_per_million_tokens": {spec: price_for(spec) for spec in specs},
    }


# --------------------------------------------------------------------------- HTTP
def user_agent() -> str:
    """User-Agent for literature APIs. Contact details appear only if the user set PAPERTRAIL_CONTACT."""
    contact = os.environ.get("PAPERTRAIL_CONTACT", "").strip()
    base = f"{APP_NAME}/{APP_VERSION} (research-paper drafting assistant; course project)"
    return f"{base} contact: {contact}" if contact else base


# --------------------------------------------------------------------------- literature APIs (step 04)
# Endpoints and interface facts: SPEC section 7, checked against real responses by
# scripts/probe_literature_apis.py (raw responses in tests/fixtures/raw/).
S2_API_URL = "https://api.semanticscholar.org/graph/v1"
ARXIV_API_URL = "https://export.arxiv.org/api/query"
S2_KEY_VAR = "S2_API_KEY"  # sent as the x-api-key header; never printed, cached or logged
# Paper fields requested from Semantic Scholar (accepted by GET /paper/ARXIV:<id> in the probe of
# 2026-12-04). "tldr" is left out until a probe shows S2 accepts it: SPEC section 7 marks it unverified
# and the probe could not check it (every /paper/search attempt got HTTP 429 without a key).
S2_FIELDS: tuple[str, ...] = (
    "paperId",
    "externalIds",
    "title",
    "abstract",
    "year",
    "venue",
    "publicationVenue",
    "authors",
    "citationCount",
    "url",
    "openAccessPdf",
)
S2_REQUEST_TLDR = False

# Minimum pause between two requests to the same service, in seconds. Semantic Scholar: 1.1 with a key
# (the introductory key allows 1 request per second), 3 without one (shared, often rate-limited pool).
# arXiv's API terms ask for 3 seconds between consecutive calls.
S2_MIN_INTERVAL_WITH_KEY_S = 1.1
S2_MIN_INTERVAL_NO_KEY_S = 3.0
ARXIV_MIN_INTERVAL_S = 3.0

# HTTP 429, 5xx, timeouts and connection errors are retried at most this many times. The wait before a
# retry is the server's Retry-After when it sends one, otherwise the next backoff value. A Retry-After
# longer than the maximum is not slept through: the request fails at once and says how long to wait.
LITERATURE_MAX_RETRIES = 4
LITERATURE_BACKOFF_S: tuple[float, ...] = (3.0, 6.0, 12.0, 24.0)
LITERATURE_MAX_RETRY_AFTER_S = 120.0
LITERATURE_TIMEOUT_S = 30.0
# Successful responses are cached on disk (keyed by URL and parameters) for this long.
LITERATURE_CACHE_TTL_S = 7 * 24 * 3600

# The LangChain tools (search_papers, search_arxiv): default and largest number of results per call,
# and how much of each abstract the compact result text shows.
TOOL_DEFAULT_LIMIT = 10
TOOL_MAX_LIMIT = 20
ABSTRACT_PREVIEW_CHARS = 200


def literature_cache_dir() -> Path:
    """Disk cache of literature API responses (``cache/literature/<service>/``)."""
    return cache_dir() / "literature"


# --------------------------------------------------------------------------- run modes (SPEC §13)
@dataclass(frozen=True)
class ModeParams:
    """Parameters of one run mode (SPEC §13; values D-048). Times and costs are targets, not limits: step 11
    measures them. ``min_sources`` / ``max_sources`` bound the scout's selection (SPEC §8: 6-12, quick mode
    at most 5); ``scout_tool_calls`` is the scout agent's budget of search and lookup calls (D-046)."""

    min_sources: int
    max_sources: int
    read_level: str
    max_revision_rounds: int
    target_minutes: float
    target_cost_usd: float
    scout_tool_calls: int


MODE_PARAMS: dict[str, ModeParams] = {
    # quick: at least 4 so that the composition rule (3 method papers + 1 survey/evaluation) can be met.
    "quick": ModeParams(
        min_sources=4,
        max_sources=5,
        read_level="abstract",
        max_revision_rounds=1,
        target_minutes=4.0,
        target_cost_usd=0.35,
        scout_tool_calls=6,
    ),
    "full": ModeParams(
        min_sources=6,
        max_sources=12,
        read_level="abstract",
        max_revision_rounds=2,
        target_minutes=10.0,
        target_cost_usd=0.60,
        scout_tool_calls=8,
    ),
}


def mode_params(mode: str) -> ModeParams:
    if mode not in MODE_PARAMS:
        raise ValueError(f"unknown run mode {mode!r}; expected one of {sorted(MODE_PARAMS)}")
    return MODE_PARAMS[mode]


# --------------------------------------------------------------------------- scout and read (step 05)
# Agent scout (D-046). LangGraph counts every node run: with one tool call per model turn (parallel tool
# calls are switched off for a reproducible trajectory), k tool turns take 2k + 1 steps, so a limit of 25
# allows at most 11 tool turns: the 8 budgeted searches, a selection, one re-selection and one call that
# the budget refuses. Hitting the limit is the second gate: the scripted scout takes over.
SCOUT_AGENT_RECURSION_LIMIT = 25
# Composition of a selection (SPEC §8; step 05 FAQ): at least this many method papers, at least one
# survey or critical evaluation where the candidates hold one, and work from the last few years.
SCOUT_MIN_METHOD_PAPERS = 3
SCOUT_RECENT_YEARS = 3
# Scripted scout: a venue-filtered Semantic Scholar search that gives fewer than this many relevant
# results is repeated without the venue, and the query log says so (SPEC §8). "Relevant" here means that
# the title and abstract contain every keyword of the query (D-044).
SCOUT_VENUE_MIN_RELEVANT = 5
# Scripted scout: arXiv returns only papers whose abstract contains every keyword (D-038), so a long query
# can find nothing. When an arXiv query of more than SCOUT_ARXIV_BROADEN_TO keywords returns fewer than
# SCOUT_ARXIV_BROADEN_BELOW papers, it is run once more with its first SCOUT_ARXIV_BROADEN_TO keywords
# (the prompt puts the core subject first) and the query log says so (D-044).
SCOUT_ARXIV_BROADEN_BELOW = 3
SCOUT_ARXIV_BROADEN_TO = 3
# How much of each abstract the scout_rank prompt shows per candidate.
SCOUT_RANK_ABSTRACT_CHARS = 400
# read: evidence items kept per source at most (SPEC §8: 2-5) and parallel evidence_extract calls.
EVIDENCE_MAX_ITEMS = 5
READ_MAX_WORKERS = 3

# --------------------------------------------------------------------------- ideate and pick_idea (step 06)
# ideate: candidate ideas kept at most (PROMPTS_V1 §5 asks for exactly 3, §6 for up to 3; a longer answer is
# trimmed and the report says so).
IDEATE_MAX_IDEAS = 3
# Novelty check of every candidate (SPEC §8; D-050): NOVELTY_QUERIES queries from novelty_queries, each run
# once like a scripted-scout query (Semantic Scholar first, arXiv when it is unavailable; no venue or year
# filter, prior work of any venue and year counts). The judge then compares the idea with at most
# NOVELTY_MAX_COMPARED papers: up to NOVELTY_GAP_SOURCES sources that the idea's gap cites, and the search
# results in the services' relevance order (the two queries interleaved). Fewer than NOVELTY_MIN_COMPARED
# papers is reported as a thin comparison. Each abstract is shown up to NOVELTY_ABSTRACT_CHARS characters
# (arXiv abstracts are at most 1,920). The judge names at most NOVELTY_MAX_CLOSEST closest papers.
NOVELTY_QUERIES = 2
# A novelty query must have this many keywords (counted as the arXiv search counts them, stop words left
# out); otherwise it is re-asked once (first real run: 10 to 14 keywords found nothing, DEVLOG step 06).
NOVELTY_QUERY_MIN_KEYWORDS = 2
NOVELTY_QUERY_MAX_KEYWORDS = 4
# A verdict "likely_already_done" with a defensibility score above this contradicts itself and is
# re-asked once (first real run: likely_already_done with 4/5, DEVLOG step 06).
NOVELTY_DONE_MAX_SCORE = 3
# An arXiv novelty query that finds fewer than NOVELTY_BROADEN_BELOW papers is run again without one keyword
# at a time (the last first, never the core subject in front), at most NOVELTY_MAX_BROADEN times, until a
# retry finds that many (D-050; DEVLOG step 06: 'bitcoin leakage embargo' found nothing, 'bitcoin leakage
# evaluation' found the leakage critiques).
NOVELTY_BROADEN_BELOW = 3
NOVELTY_MAX_BROADEN = 3
NOVELTY_MIN_COMPARED = 5
NOVELTY_MAX_COMPARED = 8
NOVELTY_GAP_SOURCES = 3
NOVELTY_ABSTRACT_CHARS = 2000
NOVELTY_MAX_CLOSEST = 3

# --------------------------------------------------------------------------- plan, draft, verify (step 07)
# Word budget (min, max) of every section (SPEC §8). The draft stage asks for a rewrite once when a section is
# more than WORD_BUDGET_TOLERANCE outside its budget: fewer than min x (1 - tolerance) or more than
# max x (1 + tolerance) words (step 07: "超出 15% 以上则重写一次").
SECTION_WORD_BUDGETS: dict[str, tuple[int, int]] = {
    "abstract": (150, 200),
    "introduction": (350, 450),
    "related_work": (350, 450),
    "methodology": (350, 450),
    "experiments": (300, 400),
    "conclusion": (120, 180),
}
WORD_BUDGET_TOLERANCE = 0.15
# plan: claims per body section asked for (PROMPTS_V1 §8: 4 to 8). A count outside the range is re-asked once
# and then only reported.
PLAN_MIN_CLAIMS = 4
PLAN_MAX_CLAIMS = 8
# draft: body sections written at the same time (SPEC §8: at most 3).
DRAFT_MAX_WORKERS = 3
# verify: cited sentences per support_audit call (SPEC §8 / PROMPTS_V1 §11: at most 8) and audit or repair
# calls in flight at the same time.
SUPPORT_AUDIT_BATCH = 8
VERIFY_MAX_WORKERS = 3

# --------------------------------------------------------------------------- revision loop (step 09)
# Acceptance rule of a round (SPEC §9 step 6): the new version is accepted when its draft density D falls
# to at most D_previous x (1 - REVISION_MIN_GAIN); otherwise it is archived with accepted=false and the
# chain stops at a plateau (D-062).
REVISION_MIN_GAIN = 0.03
# Quality guard (check_quality / tools.quality.check_revision, strict mode) parameters for strategies O and
# G (D-063): the reference implementation's defaults. The length ratio bounds the words of a candidate
# relative to the text it replaces; the prompts ask for 20 %, the guard's hard limit is wider (it catches
# silent deletion and padding; whether content was dropped is the revision audit's question). No
# readability band yet: it is measured on human reference paragraphs, and that calibration is deferred
# (D-018, D-022); the grade shift limit applies.
REVISION_LENGTH_RATIO: tuple[float, float] = (0.75, 1.30)
REVISION_MAX_GRADE_SHIFT = 3.0
REVISION_GRADE_BAND: tuple[float, float] | None = None
# Strategy O, paragraph work items: at least this share of the paragraph's sentences that the linter did not
# flag must come back word for word (step 09 FAQ: "the model rewrote the whole paragraph"; D-063).
REVISION_MIN_UNFLAGGED_KEPT = 0.5
# Writer calls in flight at the same time (step 09: at most 3).
REVISION_MAX_WORKERS = 3
# `papertrail revise --rounds N`: at most this many rounds (SPEC §9: the main flow uses 2, experiments up
# to 5).
REVISION_MAX_ROUNDS_LIMIT = 5

# --------------------------------------------------------------------------- strategy H (step 09B)
# The humanizer rewrite agent (SPEC §9 "策略 H"; D-065 ... D-072). Its system prompt is our wrapper
# (prompts/rewrite_agent_h.md) followed by the upstream humanizer SKILL.md, kept unmodified in
# prompts/third_party/humanizer/ with its MIT licence. The files are pinned to one upstream commit; their
# SHA-256 is checked before every use, so an edited or re-downloaded file stops strategy H instead of
# silently changing the prompt (D-065).
HUMANIZER_REPO = "https://github.com/blader/humanizer"
HUMANIZER_COMMIT = "a32f24407364c74c812b43c15926d638bee1e072"  # main on 2026-11-19 (merge of PR #344)
HUMANIZER_DOWNLOADED_ON = "2026-12-04"
HUMANIZER_DIR = PROMPTS_DIR / "third_party" / "humanizer"
HUMANIZER_SKILL_SHA256 = "3013910ef5433dab12f0d2b86d9cf9e3421a253ef986518a68ef07aa29629bdc"
HUMANIZER_LICENSE_SHA256 = "4ac4810254ab36d45419141aeb8e69bf50652cfafe5b2dab947d06d44e5cbf96"
# Gates of one agent session (one section, one round; step 09B): calls of the five working tools
# (submit_section does not count); once they are spent every tool answers "call submit_section now".
HUMANIZER_MAX_TOOL_CALLS = 10
# LangGraph steps per session: with one tool call per turn, k tool turns take 2k + 1 steps, so 25 allows the
# 10 budgeted calls, the submission and one refused call (the same arithmetic as the scout, D-046).
HUMANIZER_RECURSION_LIMIT = 25
# The wrapper asks for at most this many new sentences per section. Code reports the count (check_draft and
# the records) but does not reject on it: the hard limit on additions is the length ratio below (D-067).
HUMANIZER_MAX_NEW_SENTENCES = 3
# The additive guard's length range for a rewritten section (step 09B: 75 % to 150 % of the original).
HUMANIZER_LENGTH_RATIO: tuple[float, float] = (0.75, 1.5)
# Agent sessions (sections) in flight at the same time (step 09B: at most 3).
HUMANIZER_MAX_WORKERS = 3
# `papertrail revise --strategy H --rounds N`: SPEC §9 "策略 H" allows 1 (default) or 2 rounds.
HUMANIZER_DEFAULT_ROUNDS = 1
HUMANIZER_MAX_ROUNDS = 2
# Tool answers stay compact (step 09B FAQ: every turn resends the whole conversation): lint_style shows at
# most this many findings and search_evidence at most this many evidence items.
HUMANIZER_LINT_FINDINGS_SHOWN = 8
HUMANIZER_SEARCH_RESULTS = 5
# A sentence that is not in the original word for word counts as "added" (new content, highlighted in the UI)
# when at least this share of its content words do not occur anywhere in the original section; otherwise it
# is "reworded". A heuristic for counting and display only: every changed cited sentence is audited (D-067).
HUMANIZER_ADDED_MIN_NEW_WORDS = 0.5

# --------------------------------------------------------------------------- strategy R (step 09C)
# Rewriting every paragraph from its claim cards (docs/build/STEP_09C_rewrite_arm.md, part C). One writer call
# per paragraph returns this many candidates; after the deterministic checks and the ranking, at most this
# many candidates of a paragraph are sent to the audit (the best-ranked first).
REAUTHOR_CANDIDATES = 3
REAUTHOR_MAX_AUDITS_PER_PARAGRAPH = 2
# `papertrail revise --strategy R --rounds N`: default 2, experiments up to REVISION_MAX_ROUNDS_LIMIT.
REAUTHOR_DEFAULT_ROUNDS = 2
# Human-written example paragraphs shown to the writer per call, and the length of a run of consecutive words
# (lower case, punctuation removed) a candidate may not share with either of them.
REAUTHOR_EXEMPLARS = 2
REAUTHOR_OVERLAP_WORDS = 6
# The word range the writer is asked for, as shares of the v0 paragraph. Narrower than the guard's 0.75-1.30
# on purpose: in the first real runs the candidates came out at 58-74% of the paragraph when the prompt
# gave the guard's own range, because claim cards are terse (DEVLOG step 09C). The guard is unchanged; the
# asked range is clipped to it.
REAUTHOR_PROMPT_LENGTH_RATIO: tuple[float, float] = (0.95, 1.20)
# Minimum of the exemplar pool (eval/human_refs/calib/, licence filled in): R refuses to run below it.
REAUTHOR_MIN_EXEMPLARS_PER_TYPE = 2
REAUTHOR_MIN_EXEMPLAR_PAPERS = 3
# Which type of human paragraph a section of the paper is shown (the pool has three section types).
REAUTHOR_EXEMPLAR_TYPE: dict[str, str] = {
    "abstract": "introduction",
    "introduction": "introduction",
    "conclusion": "introduction",
    "related_work": "related_work",
    "methodology": "methodology",
    "experiments": "methodology",
}
# Rules of eval/human_refs/README.md that `papertrail refs check` verifies: words per paragraph (counted
# with text.word_count) and "published before November 2022" (before ChatGPT, so the text is human).
HUMAN_REFS_WORDS: tuple[int, int] = (80, 200)
HUMAN_REFS_PUBLISHED_BEFORE = date(2022, 11, 1)


def s2_api_key() -> str | None:
    """The Semantic Scholar key from the environment, or None when it is not set."""
    return os.environ.get(S2_KEY_VAR, "").strip() or None


# --------------------------------------------------------------------------- second-half strategy (SPEC §13)
STYLE_STRATEGY_VAR = "PAPERTRAIL_STYLE_STRATEGY"
# The second-half flows (R since step 09C); G is a control arm, not a pipeline strategy.
STYLE_STRATEGIES = ("O", "H", "R")
DEFAULT_STYLE_STRATEGY = "O"


def style_strategy() -> str:
    """The configured second-half strategy (``PAPERTRAIL_STYLE_STRATEGY``, default O). Any other value is an
    error, never silently replaced by the default."""
    raw = os.environ.get(STYLE_STRATEGY_VAR, "").strip()
    if not raw:
        return DEFAULT_STYLE_STRATEGY
    if raw.upper() not in STYLE_STRATEGIES:
        raise ValueError(f"{STYLE_STRATEGY_VAR}={raw!r} must be one of {', '.join(STYLE_STRATEGIES)}")
    return raw.upper()


def pipeline_revision_rounds(mode: str, strategy: str) -> int:
    """Rounds of the pipeline's style loop when ``papertrail run`` gets no ``--max-rounds`` (step 11, D-081):
    strategy O runs the mode's limit (SPEC §13: quick 1, full 2); strategy H runs its default of SPEC §9
    "策略 H" (1 round), never more than the mode's limit."""
    limit = mode_params(mode).max_revision_rounds
    if strategy == "H":
        return min(HUMANIZER_DEFAULT_ROUNDS, limit)
    if strategy == "R":  # step 09C: 2 rounds by default, never more than the mode's limit
        return min(REAUTHOR_DEFAULT_ROUNDS, limit)
    return limit


# --------------------------------------------------------------------------- export (finalize, SPEC §8)
# The AI use statement at the end of an exported draft (docs/PROMPTS_V1.md §18, prompts/ai_statement.md) is a
# setting that is off by default in the MVP (D-015): 1 appends it to final.md and final_numbered.md, 0 or
# unset does not. Any other value is an error, never silently read as "off".
AI_STATEMENT_VAR = "PAPERTRAIL_AI_STATEMENT"


def ai_statement_enabled() -> bool:
    raw = os.environ.get(AI_STATEMENT_VAR, "").strip()
    if raw in ("", "0"):
        return False
    if raw == "1":
        return True
    raise ValueError(f"{AI_STATEMENT_VAR}={raw!r} must be 0 or 1")


# --------------------------------------------------------------------------- GPTZero (step 10, SPEC §10)
# Official API (SPEC §10): POST with the key in the x-api-key header and the text in "document". Used only by
# `papertrail scan api` when GPTZERO_API_KEY is set; the website is never automated (CLAUDE.md red line 6).
GPTZERO_API_URL = "https://api.gptzero.me/v2/predict/text"
GPTZERO_KEY_VAR = "GPTZERO_API_KEY"  # sent as the x-api-key header; never printed, cached or logged
GPTZERO_TIMEOUT_S = 60.0
# `scan api` refuses to send more words than this in one command unless --max-words says otherwise: API scans
# are billed per word and one paper before and after is about 7,500 words (step 10).
GPTZERO_API_MAX_WORDS = 5000


def gptzero_api_key() -> str | None:
    """The GPTZero API key from the environment, or None when it is not set (manual route)."""
    return os.environ.get(GPTZERO_KEY_VAR, "").strip() or None


def gptzero_evidence_dir() -> Path:
    """``eval/gptzero/``: screenshots of manual GPTZero scans, ``<run_id>/<unit file name>.png`` (step 10).
    Follows PAPERTRAIL_HOME so that tests never write into the repository."""
    return project_root() / "eval" / "gptzero"


# =========================================================================== evaluation tooling (step 13)
# Everything below belongs to `papertrail baseline | eval | study | failures` (docs/build/STEP_13,
# eval/PROTOCOL.md v1.1, eval/EXPERIMENTS.md). Nothing here changes what the drafting pipeline does.
EVAL_RUN_MODE = "full"  # every evaluation run (B0 and the system run to v0) uses the full mode
# The arms of eval/PROTOCOL.md section 3. B0 and v0 are runs, the others revision chains from the same v0.
EVAL_ARMS: tuple[str, ...] = ("B0", "v0", "G", "O", "H", "R")
EVAL_CHAIN_ARMS: tuple[str, ...] = ("G", "O", "H", "R")
# The automatic arms a freeze can select (G is a control, not a candidate).
EVAL_CANDIDATE_ARMS: tuple[str, ...] = ("O", "H", "R")
EVAL_ARM_ROUNDS: dict[str, int] = {"G": 2, "O": 2, "H": 1, "R": 2}  # eval/EXPERIMENTS.md E3
EVAL_SPLITS: tuple[str, ...] = ("dev", "heldout")

# B0 (PROTOCOL section 3): one writer call with the baseline_plain prompt (docs/PROMPTS_V1.md section 17).
BASELINE_PROMPT_ID = "baseline_plain"
# One call writes the six sections and the reference list, so it gets more room than a section writer.
BASELINE_MAX_OUTPUT_TOKENS = 8000
BASELINE_WORDS_ROUND_TO = 100  # "about N words": the midpoints of SECTION_WORD_BUDGETS, rounded
# Citation-existence screen of the baseline's reference list (M2, baseline side). Similarity is between the
# normalised titles (0-1). At or above FOUND with no contradiction from year or first author: found; a
# contradiction, or a similarity in [SUSPECTED, FOUND): suspected; below: not found. A screen, not a verdict:
# the report shows the human-reviewed counts next to these.
BASELINE_TITLE_FOUND = 0.90
BASELINE_TITLE_SUSPECTED = 0.75
BASELINE_SEARCH_LIMIT = 5
BASELINE_YEAR_TOLERANCE = 1

# Human spot checks (PROTOCOL section 4, M3 and M7b). Fixed seeds: sample first, look afterwards.
EVAL_SAMPLE_SEED = 20261207
AUDIT_SAMPLE_MAX = 10  # cited sentences per system final draft
AUDIT_SAMPLE_MIN = 6  # fewer cited sentences than this is reported next to the sample
AUDIT_SAMPLE_BASELINE = 3  # cited sentences per baseline draft
EDIT_SAMPLE_SIZE = 5  # accepted edits per paper for M7(b)
HUMAN_SUPPORT_VERDICTS: tuple[str, ...] = ("supported", "partial", "unsupported")
HUMAN_EDIT_VERDICTS: tuple[str, ...] = ("same", "changed", "unsure")

# Reader study (PROTOCOL section 6).
STUDY_SEED = 20261207
STUDY_READERS = 3
STUDY_UNITS = 16  # generated content units (each has an A0 and an A1 version)
STUDY_HUMAN_PARAGRAPHS = 8
STUDY_WORD_RANGE: tuple[int, int] = (80, 200)
STUDY_SECTIONS: tuple[str, ...] = ("introduction", "related_work", "methodology")
STUDY_RECENT_YEAR = 2022  # a paragraph that mentions this year or a later one is flagged (possible cue)
HUMAN_REF_SECTION_TYPES: tuple[str, ...] = ("introduction", "related_work", "methodology")

# E6 (eval/EXPERIMENTS.md): below this many scanned units, or with ai probabilities this close together, the
# rank correlation says nothing and the report prints "cannot be judged" instead of a coefficient.
E6_MIN_SCANNED_UNITS = 5
E6_MIN_AI_RANGE = 0.05


def eval_dir() -> Path:
    """``eval/`` for evaluation data that tools write (results, study sheets). Follows PAPERTRAIL_HOME so
    that tests never write into the repository."""
    return project_root() / "eval"


def eval_results_dir(split: str | None = None) -> Path:
    """``eval/results/`` or ``eval/results/<split>/``."""
    base = eval_dir() / "results"
    return base / split if split else base


def human_refs_dir() -> Path:
    """``eval/human_refs/``: MANIFEST.csv and the calib/ and study/ paragraphs (eval/human_refs/README.md)."""
    return eval_dir() / "human_refs"


def study_dir() -> Path:
    """``eval/study/``: reader sheets, the private answer key, returned answers, scores."""
    return eval_dir() / "study"


def preregistration_file() -> Path:
    """``eval/PREREGISTRATION.md``: written before the freeze tag; names the held-out arms."""
    return eval_dir() / "PREREGISTRATION.md"


# --------------------------------------------------------------------------- detector probe (step 09D)
# Paragraph-level probes of what moves GPTZero: `papertrail probe ...`
# (docs/build/STEP_09D_detector_probe.md).
PROBE_PARAGRAPH_WORDS: tuple[int, int] = (120, 200)  # a probe paragraph, counted on its scan text
# Stop line of the probes: `probe scan` refuses to pass this many words in total. 8,000 for stage A,
# raised to 10,000 by the user on 2026-12-08 for the chat-interface rewrites and their API
# reproduction (R7).
PROBE_GPTZERO_WORD_LIMIT = 10000
PROBE_MOVED_AI_MAX = 0.50  # "moved": GPTZero ai at most this, or a predicted class other than ai
PROBE_MAX_GRADE_DIFFERENCE = 2.0  # ... and a Flesch-Kincaid grade within this of the source paragraph
# How that readability condition is read. Probes registered up to the morning of 2026-12-08 carry no
# rule and are judged two-sided (the grade may differ by at most 2 either way). On 2026-12-08, after
# the result of probe R5-PA-01 was seen, the user changed the condition for probes registered from then
# on: "the grade must not be more than 2 above the source paragraph; a lower grade is not worse"
# (DECISIONS D-113). The rule is stored in each probe when it is registered, so earlier verdicts stand.
READABILITY_TWO_SIDED = "two_sided"
READABILITY_NOT_HARDER = "not_harder"
PROBE_READABILITY_RULE = READABILITY_NOT_HARDER
# Base-model sampling (Ollama options). Temperature 1.0 and top_p 0.95 are the step file's values. Ollama's
# own defaults would also cut the distribution to the 40 most likely tokens and penalise repeats; both are
# switched off (top_k 0, repeat_penalty 1.0) so that the text is sampled from the model as it is.
BASE_SAMPLING: dict[str, float | int] = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 0,
    "repeat_penalty": 1.0,
    "num_ctx": 4096,
}
BASE_FRAME_PROMPT_ID = "base_frame"
PROBE_LEAD_WORDS = 10  # B1: the first words of the source paragraph given to the base model (8 to 12)
PROBE_B1_SAMPLES = 8  # usable continuations per paragraph
PROBE_B1_MAX_ATTEMPTS = 40  # seeds tried per paragraph before giving up
PROBE_B1_SCANS = 3  # the two with the lowest local score and one drawn at random
PROBE_SAMPLE_LENGTH_RATIO: tuple[float, float] = (0.75, 1.30)  # of the source paragraph's words
PROBE_B1_MAX_TOKENS = 420  # room for 1.3 x 200 words
# B2: a paragraph from the author's notes. Samples that pass the checks are audited in seed order until
# PROBE_B2_SCANS have passed.
PROBE_B2_SAMPLES = 12
PROBE_B2_MAX_ATTEMPTS = 60
PROBE_B2_SCANS = 3
# B3: sentence by sentence. One-sentence continuations sampled per sentence, and their token limit.
PROBE_B3_CANDIDATES = 8
PROBE_B3_MAX_TOKENS = 110
# B4 (added after B3, outside the step file's decision table): at most this many candidates per
# sentence, sampled one at a time until the judge passes one.
PROBE_B4_CANDIDATES = 16
# R3: an instruction model that accepts a temperature, named by this variable only (no default).
SAMPLER_MODEL_VAR = "PAPERTRAIL_SAMPLER_MODEL"
PROBE_SAMPLER_TEMPERATURE = 1.3
PROBE_SAMPLER_CANDIDATES = 4
PROBE_SAMPLER_MAX_TOKENS = 3000
# R7 (added after the chat-interface rewrite was seen): the same rewrite request through the API. The
# models are given on the command line as provider:model[@reasoning effort]; nothing is named here.
# Output token limit per call by reasoning effort (reasoning tokens count as output; none: the
# provider's default effort is used and no effort is sent).
PROBE_R7_MAX_TOKENS: dict[str | None, int] = {None: 1500, "low": 2000, "medium": 3000, "high": 4000}
# The user's limit for the whole step (all R7 commands and the audits of the chat-interface samples
# together). The command reads what the step has spent from the ledger and stops before a sample whose
# worst case would pass it.
PROBE_R7_STEP_BUDGET_USD = 0.50
# The user's order: the four further chat-interface samples are scanned first. If GPTZero's ai is 1.000
# on all four (to three decimals, i.e. at least this), R7 runs only the user's prompt with the closest
# model on the three paragraphs and stops; otherwise all combinations and then the second step.
PROBE_R7_CHAT_SAMPLES_FIRST = 4
PROBE_R7_ALL_AI_FROM = 0.9995
# Open detectors that run on this machine (Hugging Face, MIT licence, DeBERTa-v3-large, safetensors weights).
# The revision pins the exact files; the weights are downloaded into HF_HOME, which must be set and must
# lie outside the repository (the path is read from the environment only).
LOCAL_DETECTORS: dict[str, tuple[str, str]] = {
    "desklib-academic": (
        "desklib/ai-text-detector-academic-v1.01",
        "fe9b4da50ee2cca5c877d607640681609170e363",
    ),
    "desklib-general": ("desklib/ai-text-detector-v1.01", "5fdea974cd4287c61674951ec78803aa274e2fb7"),
}
LOCAL_DETECTOR_MAX_TOKENS = 768  # the model card's max_len
LOCAL_DETECTOR_MIN_AUC = 0.85  # R1: below it the local score is not used to rank candidates
HF_HOME_VAR = "HF_HOME"


def ollama_host() -> str:
    """Base URL of the local Ollama server (``OLLAMA_HOST`` or the default port on this machine)."""
    raw = os.environ.get(OLLAMA_HOST_VAR, "").strip() or OLLAMA_DEFAULT_HOST
    return (raw if "://" in raw else f"http://{raw}").rstrip("/")


def probe_results_dir() -> Path:
    """``eval/results/probe/``: the fixed paragraphs, every probe text, the generation records, the table."""
    return eval_results_dir() / "probe"


def probe_gptzero_dir() -> Path:
    """``eval/gptzero/probe/``: the raw GPTZero answers of the probes and the parsed scores."""
    return gptzero_evidence_dir() / "probe"
