"""Session state, URL, cached archive reads, keys and the passcode (build step 12).

- **The current run** lives in ``st.session_state["run_id"]`` (the sidebar picker's key) and in the URL
  (``?run=<run_id>``): a browser refresh starts a new session, which takes the run from the URL again.
- **Archive reads are cached** with ``st.cache_data``. Every cached function takes the run folder and its
  :func:`~papertrail.ui.data.folder_stamp` (file count, newest modification time, size) as ``stamp_key`` (a
  hashed argument: Streamlit leaves arguments whose name starts with "_" out of the key), so a new or changed
  file (a human edit, an imported scan) makes the next read fresh, and an unchanged archive is parsed once.
- **Keys** are only checked for presence, never shown (CLAUDE.md red line 1). ``APP_PASSCODE`` gates the app.
- **The model gateway** for the human edit's revision audit is one shared ``LLMGateway``
  (``st.cache_resource``).
- **Live runs** (part B, D-093) go through one :class:`~papertrail.ui.live.LiveRunner` per app process
  (``st.cache_resource``): the compiled pipeline graph, its checkpointer and the worker threads.
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from pathlib import Path
from typing import Any

import streamlit as st

from papertrail import config
from papertrail.llm import LLMGateway
from papertrail.schemas import DraftVersion, Event, Evidence, Source
from papertrail.ui import data, live, progress

RUN_KEY = "run_id"
RUN_PARAM = "run"
PASSCODE_VAR = "APP_PASSCODE"
PASSCODE_OK = "_passcode_ok"
PENDING_RUN = "_pending_run"
#: A run folder's stamp is reused for this long (seconds), see :func:`stamp`.
STAMP_TTL_S = 1.0
_STAMPS: dict[str, tuple[float, tuple[int, int, int]]] = {}
_STAMP_LOCK = threading.Lock()


# =========================================================================== environment
def load_environment() -> bool:
    """Load ``.env`` (real environment variables win); True when the file exists. Values are never shown."""
    return config.load_env()


def missing_keys(roles: tuple[str, ...] = config.ROLES) -> list[str]:
    """Names of the provider key variables the configured models of ``roles`` need and that are not set."""
    missing: list[str] = []
    for role in roles:
        try:
            provider, _ = config.split_model(config.model_for(role))
        except ValueError:
            continue
        var = config.PROVIDER_KEY_VARS.get(provider)
        if var and not os.environ.get(var, "").strip() and var not in missing:
            missing.append(var)
    return missing


def passcode_gate() -> bool:
    """True when the app may be shown: no ``APP_PASSCODE`` is set, or this session entered it."""
    expected = os.environ.get(PASSCODE_VAR, "")
    if not expected or st.session_state.get(PASSCODE_OK):
        return True
    st.title("PaperTrail")
    st.write("This app is protected by a passcode.")
    with st.form("passcode_form"):
        entered = st.text_input("Passcode", type="password", key="passcode_input")
        submitted = st.form_submit_button("Enter")
    if submitted:
        if hmac.compare_digest(entered.encode("utf-8"), expected.encode("utf-8")):
            st.session_state[PASSCODE_OK] = True
            st.rerun()
        st.error("That passcode is not right. Ask the person who runs this app for it.")
    return False


@st.cache_resource(show_spinner=False)
def shared_gateway() -> LLMGateway:
    """The model gateway of the UI (only the human edit's revision audit calls a model in part A)."""
    return LLMGateway(warn=lambda _message: None)


@st.cache_resource(show_spinner=False)
def live_runner() -> live.LiveRunner:
    """The app's live runner (D-093): one compiled graph and checkpointer for every session, and the worker
    threads of live runs. Its dependencies (the real gateway and literature clients) are built on the first
    live action, after ``.env`` was loaded."""
    return live.LiveRunner()


def audit_gateway() -> LLMGateway | None:
    """The gateway for a revision audit, or None when the judge's provider key is missing (the audit cannot
    run then, and the edit is not accepted)."""
    if missing_keys(("judge",)):
        return None
    return shared_gateway()


# =========================================================================== the current run
def request_run(run_id: str) -> None:
    """Switch to ``run_id`` from the page body (after the picker was drawn): remember it and rerun; the
    picker takes it before it is drawn again."""
    st.session_state[PENDING_RUN] = run_id
    st.rerun()


def init_run_from_url(valid_ids: list[str]) -> str | None:
    """On a new session, take the run from the URL; drop a run id that does not exist. Returns the run id the
    URL asked for when it does not exist (for a message), else None."""
    unknown = None
    pending = st.session_state.pop(PENDING_RUN, None)
    if pending:
        st.session_state[RUN_KEY] = pending if pending in valid_ids else None
        return None if pending in valid_ids else pending
    if RUN_KEY not in st.session_state:
        wanted = st.query_params.get(RUN_PARAM)
        if wanted and wanted in valid_ids:
            st.session_state[RUN_KEY] = wanted
        else:
            st.session_state[RUN_KEY] = None
            unknown = wanted or None
    elif st.session_state[RUN_KEY] is not None and st.session_state[RUN_KEY] not in valid_ids:
        unknown = st.session_state[RUN_KEY]
        st.session_state[RUN_KEY] = None
    return unknown


def sync_url() -> None:
    """Write the current run into the URL (or remove it), so that a refresh shows the same run."""
    run_id = st.session_state.get(RUN_KEY)
    if run_id:
        if st.query_params.get(RUN_PARAM) != run_id:
            st.query_params[RUN_PARAM] = run_id
    elif RUN_PARAM in st.query_params:
        del st.query_params[RUN_PARAM]


def select_run(run_id: str | None) -> None:
    """Make ``run_id`` the current run (call from a widget callback, before the picker is drawn)."""
    st.session_state[RUN_KEY] = run_id


def current_ref() -> data.RunRef | None:
    return data.find_run(st.session_state.get(RUN_KEY))


# =========================================================================== cached archive reads
def stamp(ref: data.RunRef) -> tuple[int, int, int]:
    """The run folder's stamp, computed at most once per ``STAMP_TTL_S`` (one page run reads many cached
    parts of the same run). Code of the UI that writes into a run calls :func:`invalidate` afterwards, so its
    own changes show at once; changes made outside the app show on the next interaction."""
    key = str(ref.root)
    now = time.monotonic()
    with _STAMP_LOCK:
        hit = _STAMPS.get(key)
        if hit is not None and now - hit[0] < STAMP_TTL_S:
            return hit[1]
    value = data.folder_stamp(ref.root)
    with _STAMP_LOCK:
        _STAMPS[key] = (now, value)
    return value


def invalidate(ref: data.RunRef) -> None:
    """Forget the run's stamp after the UI wrote into the run (a hand edit, an export, an imported score)."""
    with _STAMP_LOCK:
        _STAMPS.pop(str(ref.root), None)


def _ref(root: str, origin: str) -> data.RunRef:
    path = Path(root)
    return data.RunRef(path.name, path, origin)


@st.cache_data(show_spinner=False, max_entries=64)
def _run_summaries(stamp_key: tuple[Any, ...]) -> list[data.RunSummary]:
    return [data.run_summary(ref) for ref in data.run_folders()]


def run_summaries() -> list[data.RunSummary]:
    return _run_summaries(data.runs_stamp())


@st.cache_data(show_spinner=False, max_entries=64)
def _summary(root: str, origin: str, stamp_key: tuple[int, int, int]) -> data.RunSummary:
    return data.run_summary(_ref(root, origin))


def summary(ref: data.RunRef) -> data.RunSummary:
    return _summary(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _paper_progress(root: str, origin: str, stamp_key: tuple[int, int, int]) -> progress.Progress:
    ref = _ref(root, origin)
    return progress.compute(ref, data.run_summary(ref))


def paper_progress(ref: data.RunRef) -> progress.Progress:
    """The five steps of the paper (build step 12B, part B), computed from its archive and cached by the
    folder's stamp (file count, newest modification time, size): an unchanged paper is computed once, and a
    refresh shows the same strip."""
    return _paper_progress(str(ref.root), ref.origin, stamp(ref))


def estimate(mode: str) -> progress.Estimate:
    """What past finished papers of this depth took (medians; none: only the configured targets are shown)."""
    return progress.estimate(run_summaries(), mode)


@st.cache_data(show_spinner=False, max_entries=64)
def _title(root: str, origin: str, stamp_key: tuple[int, int, int]) -> str | None:
    return data.plan_title(_ref(root, origin).store())


def title(ref: data.RunRef) -> str | None:
    """The paper's title from its plan, or None before the plan exists."""
    return _title(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _events(root: str, origin: str, stamp_key: tuple[int, int, int]) -> list[Event]:
    return data.read_events(_ref(root, origin).store())


def events(ref: data.RunRef) -> list[Event]:
    return _events(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _literature(
    root: str, origin: str, stamp_key: tuple[int, int, int]
) -> tuple[list[Source], list[Evidence]]:
    return data.sources_and_evidence(_ref(root, origin).store())


def literature(ref: data.RunRef) -> tuple[list[Source], list[Evidence]]:
    return _literature(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _source_rows(root: str, origin: str, stamp_key: tuple[int, int, int]) -> list[data.SourceRow]:
    return data.source_rows(_ref(root, origin).store())


def source_rows(ref: data.RunRef) -> list[data.SourceRow]:
    return _source_rows(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _ideas(root: str, origin: str, stamp_key: tuple[int, int, int]) -> data.IdeasView | None:
    return data.ideas_view(_ref(root, origin).store())


def ideas(ref: data.RunRef) -> data.IdeasView | None:
    return _ideas(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _catalog(root: str, origin: str, stamp_key: tuple[int, int, int]) -> data.VersionCatalog:
    return data.version_catalog(_ref(root, origin).store())


def catalog(ref: data.RunRef) -> data.VersionCatalog:
    return _catalog(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=256)
def _version(root: str, origin: str, version_id: str, stamp_key: tuple[int, int, int]) -> DraftVersion:
    return data.read_version(_ref(root, origin).store(), version_id)


def version(ref: data.RunRef, version_id: str) -> DraftVersion:
    return _version(str(ref.root), ref.origin, version_id, stamp(ref))


def versions(ref: data.RunRef, version_ids: list[str]) -> dict[str, DraftVersion]:
    return {vid: version(ref, vid) for vid in version_ids}


@st.cache_data(show_spinner=False, max_entries=64)
def _support(root: str, origin: str, stamp_key: tuple[int, int, int]) -> dict[str, data.SupportInfo]:
    return data.support_index(_ref(root, origin).store())


def support(ref: data.RunRef) -> dict[str, data.SupportInfo]:
    return _support(str(ref.root), ref.origin, stamp(ref))


@st.cache_data(show_spinner=False, max_entries=64)
def _calls(root: str, origin: str, stamp_key: tuple[int, int, int]) -> list[Any]:
    return data.read_calls(_ref(root, origin).store())


def calls(ref: data.RunRef) -> list[Any]:
    return _calls(str(ref.root), ref.origin, stamp(ref))


__all__ = [
    "PASSCODE_VAR",
    "RUN_KEY",
    "RUN_PARAM",
    "audit_gateway",
    "calls",
    "catalog",
    "current_ref",
    "estimate",
    "events",
    "ideas",
    "init_run_from_url",
    "invalidate",
    "live_runner",
    "request_run",
    "literature",
    "load_environment",
    "missing_keys",
    "paper_progress",
    "passcode_gate",
    "run_summaries",
    "select_run",
    "shared_gateway",
    "source_rows",
    "summary",
    "support",
    "sync_url",
    "title",
    "version",
    "versions",
]
