"""The app frame (build step 12): page config, ``.env``, the passcode gate, the no-key banner, the sidebar run
picker (session state + URL) and the navigation between the four pages. ``app.py`` calls :func:`main`."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from papertrail.ui import common, data, state, wording

PAGES_DIR = Path(__file__).resolve().parent / "pages"
PAGE_FILES = {
    "research": PAGES_DIR / "research.py",
    "draft": PAGES_DIR / "draft_revise.py",
    "evaluation": PAGES_DIR / "evaluation.py",
    "runs": PAGES_DIR / "runs_export.py",
}


def run_label(item: data.RunSummary) -> str:
    when = item.created_at.strftime("%Y-%m-%d %H:%M") if item.created_at else item.run_id[:15]
    what = item.task_id or (item.area or "run")[:32]
    parts = [what, when, item.status or "?"]
    if item.has_v0:
        parts.append("draft" + (f" + {len(item.chains)} chain(s)" if item.chains else ""))
    if item.origin == data.ORIGIN_EXAMPLES:
        parts.append("example")
    return " · ".join(parts)


def no_key_banner(missing: list[str]) -> None:
    st.warning(
        f"**No {', '.join(missing)} found.** Live runs and the audit of hand edits are switched off. "
        "Archived runs, replay and the GPTZero import still work. To enable them, add the key to `.env` "
        "(see `.env.example`) and restart the app; `uv run papertrail doctor` shows whether it is set.",
        icon=":material/key_off:",
    )


def sidebar() -> None:
    """The run picker: the run lives in ``st.session_state`` and in the URL (``?run=``)."""
    try:
        summaries = state.run_summaries()
    except Exception as exc:  # noqa: BLE001 - the app stays usable; the reason is shown
        summaries = []
        with st.sidebar:
            common.failure(
                "Listing the runs",
                f"{type(exc).__name__}: {exc}",
                "Check the runs/ and examples/runs/ folders.",
            )
    labels = {item.run_id: run_label(item) for item in summaries}
    unknown = state.init_run_from_url(list(labels))
    with st.sidebar:
        st.markdown("**PaperTrail**")
        st.caption(
            "Drafts a research paper from papers it really retrieved, then revises it so it reads less "
            "like LLM output, and keeps the evidence for every step."
        )
        st.selectbox(
            "Run",
            options=list(labels),
            key=state.RUN_KEY,
            index=None,
            format_func=lambda run_id: labels.get(run_id, run_id),
            placeholder="Pick a run",
            help="Every page shows this run. The run id is also in the page address, so a refresh keeps it.",
        )
        if unknown:
            st.warning(f"Run {unknown} (from the page address) was not found in runs/ or examples/runs/.")
        if not labels:
            st.info("No runs yet. Example runs go to examples/runs/; new runs appear in runs/.")
        ref = state.current_ref()
        if ref is not None:
            where = "examples/runs (read-only)" if ref.read_only else "runs"
            st.caption(f"`{ref.run_id}` in {where}")
    state.sync_url()


def main() -> None:
    st.set_page_config(page_title="PaperTrail", page_icon=":material/description:", layout="wide")
    state.load_environment()
    if not state.passcode_gate():
        st.stop()
    missing = state.missing_keys()
    if missing:
        no_key_banner(missing)
    sidebar()
    pages = [
        st.Page(
            PAGE_FILES["research"], title=wording.PAGE_START, icon=":material/play_circle:", default=True
        ),
        st.Page(PAGE_FILES["draft"], title=wording.PAGE_DRAFT, icon=":material/edit_note:", url_path="draft"),
        st.Page(
            PAGE_FILES["evaluation"],
            title=wording.PAGE_EVALUATION,
            icon=":material/fact_check:",
            url_path="evaluation",
        ),
        st.Page(PAGE_FILES["runs"], title=wording.PAGE_HISTORY, icon=":material/history:", url_path="runs"),
    ]
    st.navigation(pages).run()


__all__ = ["PAGE_FILES", "main", "no_key_banner", "run_label", "sidebar"]
