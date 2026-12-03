"""Central configuration: paths, model roles, prices, spending caps.

Model names, prices and caps live here and nowhere else in the code. Prices are kept in
``config/prices.yaml`` (one entry per ``provider:model``) and are read only through this module.

Paths are derived from the repository root, never from the current working directory, so the CLI,
the tests and the UI find ``.env``, ``runs/``, ``cache/`` and ``ledger/`` wherever they are started.
Setting ``PAPERTRAIL_HOME`` points those run-time folders (and ``.env``) at another directory; the
test suite uses this to stay away from the real archives and keys.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
PRICES_FILE = REPO_ROOT / "config" / "prices.yaml"
# Task files are part of the repository (not run-time data), so they do not follow PAPERTRAIL_HOME.
TASKS_DIR = REPO_ROOT / "eval" / "tasks"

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
MODEL_ENV_VARS: dict[str, str] = {
    "writer": "PAPERTRAIL_WRITER_MODEL",
    "agent": "PAPERTRAIL_AGENT_MODEL",
    "judge": "PAPERTRAIL_JUDGE_MODEL",
}
# Course defaults (SPEC §6). Override per role with the environment variables above.
DEFAULT_MODELS: dict[str, str] = {
    "writer": "openai:gpt-5.4-mini",
    "agent": "openai:gpt-5.4-mini",
    "judge": "openai:gpt-5.4-nano",
}
# Environment variable holding the API key of each supported provider.
PROVIDER_KEY_VARS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
OPTIONAL_KEY_VARS: dict[str, str] = {
    "S2_API_KEY": "Semantic Scholar key; without it requests share a public pool and are often rate-limited",
    "GPTZERO_API_KEY": "GPTZero API key; without it GPTZero scores are imported from manual scans",
}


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
