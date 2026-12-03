"""`papertrail doctor`: can this machine run PaperTrail, and what is missing?

Every check prints one line: a status (PASS / WARN / FAIL / INFO) and one sentence. Any FAIL makes the
command exit with code 1. Key values are never printed, only whether each key is set.
"""

from __future__ import annotations

import os
import sys
import uuid
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from papertrail import config

PASS, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
SYNC_FOLDER_MARKERS = ("onedrive", "dropbox", "icloud", "google drive", "googledrive", "box sync")


@dataclass
class Check:
    status: str
    name: str
    message: str


def check_python() -> Check:
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] == (3, 12):
        return Check(PASS, "python", f"Python {version}")
    return Check(FAIL, "python", f"Python {version}; PaperTrail needs 3.12.x (run `uv python install 3.12`)")


def check_packages() -> list[Check]:
    checks: list[Check] = []
    for name, pinned in config.PINNED_PACKAGES.items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            checks.append(Check(FAIL, f"package {name}", f"not installed (expected {pinned}); run `uv sync`"))
            continue
        if installed == pinned:
            checks.append(Check(PASS, f"package {name}", f"{installed} (pinned)"))
        else:
            checks.append(
                Check(FAIL, f"package {name}", f"{installed} installed but {pinned} is pinned; run `uv sync`")
            )
    others = []
    for name in config.REPORTED_PACKAGES:
        try:
            others.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            others.append(f"{name} missing")
    checks.append(Check(INFO, "other packages", ", ".join(others)))
    return checks


def check_location() -> Check:
    root = config.project_root()
    lowered = str(root).lower()
    marker = next((m for m in SYNC_FOLDER_MARKERS if m in lowered), None)
    if marker:
        return Check(
            WARN,
            "location",
            f"{root} looks like a synced folder ({marker}); move the repo out of it to avoid locked files",
        )
    return Check(PASS, "location", f"{root}")


def check_writable() -> list[Check]:
    checks: list[Check] = []
    root = config.project_root()
    for name in config.RUNTIME_DIRS:
        folder = root / name
        probe = folder / f".doctor-{uuid.uuid4().hex}.tmp"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            checks.append(Check(PASS, f"{name}/ writable", str(folder)))
        except OSError as exc:
            checks.append(Check(FAIL, f"{name}/ writable", f"cannot write to {folder}: {exc}"))
    return checks


def _provider_of(role: str) -> tuple[str | None, Check | None]:
    spec = config.model_for(role)
    try:
        provider, _ = config.split_model(spec)
    except ValueError as exc:
        return None, Check(FAIL, f"model {role}", str(exc))
    return provider, None


def check_models() -> list[Check]:
    checks: list[Check] = []
    for role in config.ROLES:
        provider, problem = _provider_of(role)
        if problem:
            checks.append(problem)
            continue
        source = "env" if os.environ.get(config.MODEL_ENV_VARS[role]) else "default"
        checks.append(Check(INFO, f"model {role}", f"{config.model_for(role)} ({source})"))
        if provider not in config.PROVIDER_KEY_VARS:
            checks.append(
                Check(FAIL, f"model {role}", f"provider {provider!r} is not supported by this build")
            )
    return checks


def check_prices() -> list[Check]:
    """Every configured model needs a price: without one the gateway cannot enforce the budget caps."""
    checks: list[Check] = []
    seen: set[str] = set()
    for role in config.ROLES:
        spec = config.model_for(role)
        if spec in seen or _provider_of(role)[1] is not None:
            continue
        seen.add(spec)
        try:
            problems = config.price_problems(spec)
        except (OSError, ValueError) as exc:
            checks.append(Check(FAIL, f"price {spec}", f"cannot read {config.PRICES_FILE.name}: {exc}"))
            continue
        if problems:
            message = f"{'; '.join(problems)}. To fix: {config.price_fix_hint(spec)}"
            checks.append(Check(FAIL, f"price {spec}", message))
            continue
        price = config.price_for(spec) or {}
        checks.append(
            Check(
                PASS,
                f"price {spec}",
                f"USD per 1M tokens: input {price['input']}, cached input {price['cached_input']}, "
                f"output {price['output']} (checked {price['checked_on']})",
            )
        )
    return checks


def check_capabilities(probe: bool) -> list[Check]:
    """With ``probe``: call the models (tiny, cached) and write capabilities.json. Always: summarise it."""
    from papertrail import llm, llm_probe

    checks: list[Check] = []
    data = None
    if probe:
        try:
            data = llm_probe.run_probe()
        except (llm.LLMError, ValueError, OSError) as exc:
            checks.append(Check(FAIL, "probe", f"capability probe stopped: {llm.redact(str(exc))}"))
        else:
            checks += [Check(*line) for line in llm_probe.probe_summary_lines(data)]
            checks.append(Check(INFO, "capabilities", f"written to {config.capabilities_file()}"))
    if data is None:
        try:
            data = llm_probe.load_capabilities()
        except llm.LLMConfigError as exc:
            return [*checks, Check(FAIL, "capabilities", str(exc))]
    checks += [Check(*line) for line in llm_probe.capability_lines(data)]
    return checks


def check_keys(env_found: bool) -> list[Check]:
    checks: list[Check] = []
    if env_found:
        checks.append(Check(PASS, ".env", f"found at {config.env_file()}"))
    else:
        checks.append(
            Check(
                WARN,
                ".env",
                "not found; copy .env.example to .env and add your key (replay mode works without it)",
            )
        )
    providers = []
    for role in config.ROLES:
        provider, problem = _provider_of(role)
        if provider and not problem and provider in config.PROVIDER_KEY_VARS and provider not in providers:
            providers.append(provider)
    for provider in providers:
        var = config.PROVIDER_KEY_VARS[provider]
        if os.environ.get(var, "").strip():
            checks.append(Check(PASS, var, "set"))
        else:
            checks.append(
                Check(WARN, var, "not set; live runs are disabled, replay of archived runs still works")
            )
    for var, why in config.OPTIONAL_KEY_VARS.items():
        state = "set" if os.environ.get(var, "").strip() else "not set"
        checks.append(Check(INFO, var, f"{state} ({why})"))
    return checks


# --------------------------------------------------------------------------- online checks
def _http_status(method: str, url: str, headers: dict[str, str] | None = None) -> tuple[int | None, str]:
    import httpx

    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            response = client.request(method, url, headers=headers or {})
        return response.status_code, ""
    except httpx.HTTPError as exc:
        return None, f"{type(exc).__name__}: {exc}"


def check_online() -> list[Check]:
    checks: list[Check] = []
    ua = {"User-Agent": config.user_agent()}

    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    headers = dict(ua)
    if openai_key:
        headers["Authorization"] = f"Bearer {openai_key}"
    status, error = _http_status("GET", "https://api.openai.com/v1/models", headers)
    if status is None:
        checks.append(Check(FAIL, "online OpenAI", f"unreachable: {error}"))
    elif status == 200:
        checks.append(Check(PASS, "online OpenAI", "HTTP 200 (key accepted; listing models costs nothing)"))
    elif status == 401 and not openai_key:
        checks.append(Check(WARN, "online OpenAI", "HTTP 401 (reachable; no key set)"))
    else:
        checks.append(Check(FAIL, "online OpenAI", f"HTTP {status} (reachable but the key was not accepted)"))

    s2_headers = dict(ua)
    if os.environ.get("S2_API_KEY", "").strip():
        s2_headers["x-api-key"] = os.environ["S2_API_KEY"].strip()
    s2_url = "https://api.semanticscholar.org/graph/v1/paper/search?query=bitcoin&limit=1&fields=title"
    status, error = _http_status("GET", s2_url, s2_headers)
    if status is None:
        checks.append(Check(FAIL, "online Semantic Scholar", f"unreachable: {error}"))
    elif status == 200:
        checks.append(Check(PASS, "online Semantic Scholar", "HTTP 200"))
    elif status == 429:
        why = "HTTP 429 (rate-limited shared pool; expected without a key)"
        checks.append(Check(WARN, "online Semantic Scholar", why))
    else:
        checks.append(Check(WARN, "online Semantic Scholar", f"HTTP {status}"))

    arxiv_url = "https://export.arxiv.org/api/query?search_query=all:bitcoin&max_results=1"
    status, error = _http_status("GET", arxiv_url, ua)
    if status is None:
        checks.append(Check(FAIL, "online arXiv", f"unreachable: {error}"))
    elif status == 200:
        checks.append(Check(PASS, "online arXiv", "HTTP 200"))
    else:
        checks.append(Check(WARN, "online arXiv", f"HTTP {status}"))

    gptzero_key = os.environ.get("GPTZERO_API_KEY", "").strip()
    if gptzero_key:
        # Reachability of the official API host only; no text is sent and no scan is made.
        status, error = _http_status("GET", "https://api.gptzero.me/", {**ua, "x-api-key": gptzero_key})
        if status is None:
            checks.append(Check(WARN, "online GPTZero API", f"unreachable: {error}"))
        else:
            checks.append(Check(INFO, "online GPTZero API", f"HTTP {status} (host reachable; no scan made)"))
    else:
        checks.append(Check(INFO, "online GPTZero API", "skipped (no GPTZERO_API_KEY)"))
    return checks


# --------------------------------------------------------------------------- entry point
def run_doctor(online: bool = False, out=None, *, probe_llm: bool = False) -> int:
    """Print every check; ``probe_llm`` also runs the (cached, budgeted) model capability probe."""
    out = out or sys.stdout
    env_found = config.load_env()
    checks: list[Check] = [check_python()]
    checks += check_packages()
    checks.append(check_location())
    checks += check_writable()
    checks += check_models()
    checks += check_prices()
    checks += check_keys(env_found)
    if online:
        checks += check_online()
    checks += check_capabilities(probe=probe_llm)

    width = max(len(c.name) for c in checks)
    print(f"PaperTrail doctor (project root: {Path(config.project_root())})", file=out)
    for c in checks:
        print(f"[{c.status}] {c.name.ljust(width)}  {c.message}", file=out)
    counts = {s: sum(1 for c in checks if c.status == s) for s in (PASS, WARN, FAIL, INFO)}
    print(
        f"\n{counts[PASS]} pass, {counts[WARN]} warn, {counts[FAIL]} fail, {counts[INFO]} info",
        file=out,
    )
    return 1 if counts[FAIL] else 0
