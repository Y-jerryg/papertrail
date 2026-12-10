"""The app frame (build steps 12 and 12B): page config, ``.env``, the passcode gate, the sidebar paper picker
(session state + URL), the navigation between the four pages and, above every page, the no-key banner with
its "Replay an example paper" button (step 12B, C7). ``app.py`` calls :func:`main`."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from papertrail.ui import common, data, state, theme, wording

PAGES_DIR = Path(__file__).resolve().parent / "pages"
PAGE_FILES = {
    "research": PAGES_DIR / "research.py",
    "draft": PAGES_DIR / "draft_revise.py",
    "evaluation": PAGES_DIR / "evaluation.py",
    "runs": PAGES_DIR / "runs_export.py",
}
#: Set by the banner's button: the paper the History & export page replays as soon as it is drawn.
REPLAY_REQUEST = "_replay_request"
BANNER_REPLAY_KEY = "banner_replay"


def run_label(item: data.RunSummary) -> str:
    """A paper in the sidebar picker: its title (or research area), when it was started (local time), how far
    it is, and whether it is an example."""
    when = wording.local_time(item.created_at) if item.created_at else "start unknown"
    parts = [item.name[:60], when, wording.run_status(item.status) if item.status else "record unreadable"]
    if item.origin == data.ORIGIN_EXAMPLES:
        parts.append("example")
    return " · ".join(parts)


def example_to_replay() -> str | None:
    """The example paper the banner's button replays: the newest finished one, else the newest."""
    examples = [item for item in state.run_summaries() if item.origin == data.ORIGIN_EXAMPLES]
    finished = [item for item in examples if item.status == "completed"]
    chosen = (finished or examples)[:1]
    return chosen[0].run_id if chosen else None


def no_key_banner(missing: list[str]) -> None:
    """No key for the configured models: say what still works, and offer the replay of an example."""
    example = None
    try:
        example = example_to_replay()
    except Exception:  # noqa: BLE001 - the banner still says what is missing; the sidebar reports the reason
        example = None
    left, right = st.columns([5, 2], vertical_alignment="center")
    left.warning(
        f"**{wording.NO_KEY_TEXT}** New papers and the meaning check of hand edits need "
        f"{', '.join(missing)}: add it to `.env` (see `.env.example`) and restart the app. Stored papers, "
        "the replay and the scan wizard work without it.",
        icon=":material/key_off:",
    )
    clicked = right.button(
        wording.REPLAY_EXAMPLE_LABEL,
        key=BANNER_REPLAY_KEY,
        disabled=example is None,
        help=wording.REPLAY_NOTE if example else "No example paper is installed in examples/runs/.",
        width="stretch",
    )
    if clicked and example is not None:
        st.session_state[REPLAY_REQUEST] = example
        st.switch_page(PAGE_FILES["runs"])


def sidebar() -> None:
    """The paper picker: the paper lives in ``st.session_state`` and in the URL (``?run=``)."""
    try:
        summaries = state.run_summaries()
    except Exception as exc:  # noqa: BLE001 - the app stays usable; the reason is shown
        summaries = []
        with st.sidebar:
            common.failure(
                "Listing the papers",
                f"{type(exc).__name__}: {exc}",
                "Check the runs/ and examples/runs/ folders.",
            )
    labels = wording.distinct_labels({item.run_id: run_label(item) for item in summaries})
    unknown = state.init_run_from_url(list(labels))
    with st.sidebar:
        theme.brand()
        st.caption(
            "Drafts a research paper from papers it really retrieved, then revises it so it reads less "
            "like machine writing, and keeps the evidence for every step."
        )
        st.selectbox(
            "Paper",
            options=list(labels),
            key=state.RUN_KEY,
            index=None,
            format_func=lambda run_id: labels.get(run_id, run_id),
            placeholder="Choose a paper",
            help="Every page shows this paper. Its ID is also in the page address, so a refresh keeps it.",
        )
        if unknown:
            st.warning(f"Paper {unknown} (from the page address) was not found among the stored papers.")
        if not labels:
            st.info(f"No papers yet. Start one on the {wording.PAGE_START} page.")
        ref = state.current_ref()
        if ref is not None:
            st.caption(f"Paper ID `{ref.run_id}`" + (" · example, read-only" if ref.read_only else ""))
    state.sync_url()


def main() -> None:
    st.set_page_config(page_title="PaperTrail", page_icon=":material/description:", layout="wide")
    theme.inject()
    state.load_environment()
    if not state.passcode_gate():
        st.stop()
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
    navigation = st.navigation(pages)
    missing = state.missing_keys()
    if missing:  # drawn after the navigation exists (its button opens a page), above the page itself
        no_key_banner(missing)
    navigation.run()


__all__ = [
    "BANNER_REPLAY_KEY",
    "PAGE_FILES",
    "REPLAY_REQUEST",
    "main",
    "no_key_banner",
    "run_label",
    "sidebar",
]
