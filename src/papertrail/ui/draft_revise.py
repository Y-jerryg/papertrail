"""Draft & Revise page (build step 12; SPEC §12): the six sections of any version with a citation button per
cited sentence (the evidence, source and support-audit verdict appear on the right), the side-by-side
comparison of two versions by sentence with the accepted and rejected edits and their reasons, the style
diagnostics of every revision chain, the strategy-H additions and agent traces, and the guarded hand edit of
one paragraph (:mod:`papertrail.nodes.human_edit`). A failed revision chain of the run's pipeline has a
"Continue from the breakpoint" button; its progress is followed on the Research page (D-094)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from papertrail.llm import LLMError
from papertrail.nodes import human_edit
from papertrail.nodes.humanizer import section_results
from papertrail.schemas import BODY_SECTION_NAMES, SECTION_NAMES, SECTION_TITLES, DraftVersion
from papertrail.ui import common, data, live_view, state, strip, wording

VERSION_KEY = "version_pick"
PENDING_VERSION = "_pending_version"
SENTENCE_KEY = "_sentence_pick"
COMPARE_KEY = "compare_before"
CHAIN_KEY = "diagnostics_chain"
EDIT_BLOCK_KEY = "edit_block"
EDIT_RESULT = "_edit_result"


# =========================================================================== version picker
def show_version(version_id: str) -> None:
    """Button callback: show ``version_id`` in the picker on the next run."""
    st.session_state[PENDING_VERSION] = version_id


def version_picker(ref: data.RunRef, catalog: data.VersionCatalog) -> str:
    ids = catalog.ids()
    store = ref.store()
    default, how = data.final_version_id(store, catalog)
    pending = st.session_state.pop(PENDING_VERSION, None)
    if pending in ids:
        st.session_state[VERSION_KEY] = pending
    elif st.session_state.get(VERSION_KEY) not in ids:
        st.session_state[VERSION_KEY] = default if default in ids else ids[0]
    labels = {v.version_id: v.label for v in catalog.versions}
    chosen = st.selectbox(
        "Version",
        ids,
        key=VERSION_KEY,
        format_func=lambda vid: labels.get(vid, vid),
        help="v0 is the fact-checked first draft; <chain>-v<k> is round k of a revision chain; human-v<k> "
        "is a hand edit. Versions are never changed once written.",
    )
    if default:
        st.caption(f"Final version of the run: **{default}** ({how}).")
    return str(chosen)


def version_summary(info: data.VersionInfo, version: DraftVersion) -> None:
    words = sum(len(section.text.split()) for section in version.sections)
    parts = [
        f"strategy `{info.strategy}`",
        f"parent `{info.parent_id}`" if info.parent_id else "no parent",
        "accepted" if info.accepted else ":red-badge[not accepted]",
        f"written {info.created_at:%Y-%m-%d %H:%M} UTC",
        f"about {words} words",
    ]
    st.markdown(" · ".join(parts))
    if not info.accepted:
        st.caption(
            "This version was archived for the record but not accepted (for example a round whose density "
            "did not fall by the required 3 %); the chain kept its parent."
        )


# =========================================================================== reading with citations
def pick_sentence(version_id: str, sid: str) -> None:
    st.session_state[SENTENCE_KEY] = (version_id, sid)


def h_highlights(ref: data.RunRef, info: data.VersionInfo) -> dict[str, tuple[str, str]]:
    """Strategy-H versions: added sentences green, reworded cited sentences blue (normalised text ->
    style)."""
    if info.strategy != "H" or info.chain is None:
        return {}
    marks = {}
    for text, entry in data.new_sentences(ref.store(), info.chain, info.round).items():
        color = common.ADDED_BG if entry.kind == "added" else common.REWORDED_BG
        tip = f"{entry.kind} by strategy H (chain {entry.chain}, round {entry.round})"
        if entry.keys:
            tip += f"; cites {', '.join(entry.keys)}; support audit: {entry.verdict}"
        marks[text] = (color, tip)
    return marks


def text_column(
    version: DraftVersion,
    paragraphs: dict[str, list[data.ParagraphView]],
    highlights: dict[str, tuple[str, str]],
) -> None:
    picked = st.session_state.get(SENTENCE_KEY)
    selected = picked[1] if picked and picked[0] == version.version_id else None
    for name in SECTION_NAMES:
        if name not in paragraphs:
            continue
        st.markdown(f"##### {SECTION_TITLES[name]}")
        for paragraph in paragraphs[name]:
            st.html(common.paragraph_html(paragraph.sentences, selected=selected, highlights=highlights))
            cited = [s for s in paragraph.sentences if s.number]
            if not cited:
                continue
            with st.container(horizontal=True, gap="small"):
                for sentence in cited:
                    st.button(
                        f"[{sentence.number}]",
                        key=f"cite_{version.version_id}_{sentence.sid}",
                        on_click=pick_sentence,
                        args=(version.version_id, sentence.sid),
                        type="primary" if sentence.sid == selected else "secondary",
                        help=f"Show the evidence for: {sentence.text[:140]}",
                    )


def evidence_panel(
    ref: data.RunRef,
    catalog: data.VersionCatalog,
    version: DraftVersion,
    paragraphs: dict[str, list[data.ParagraphView]],
) -> None:
    picked = st.session_state.get(SENTENCE_KEY)
    if not picked or picked[0] != version.version_id:
        st.info(
            "Click a citation number such as **[1]** under a paragraph to see the evidence quote, the "
            "source and the support-audit verdict of that sentence.",
            icon=":material/touch_app:",
        )
        return
    sentence = next(
        (s for items in paragraphs.values() for p in items for s in p.sentences if s.sid == picked[1]), None
    )
    if sentence is None:
        st.info("The selected sentence is not in this version; click a citation number.")
        return
    st.markdown(f"**Sentence [{sentence.number}]** ({SECTION_TITLES[sentence.section]}, `{sentence.sid}`)")
    st.html(common.sentence_span(sentence.text, background=common.SELECTED_BG))
    sources, evidence = state.literature(ref)
    st.markdown("**Cited sources and their evidence**")
    for cited in data.cited_sources(sentence.keys, sources, evidence):
        if cited.title is None:
            st.error(f"{cited.key} is not a source of this run.")
            continue
        meta = ", ".join(str(part) for part in (cited.year, cited.venue) if part)
        st.markdown(
            f"**{cited.key}** [{common.md_escape(cited.title)}]({cited.url})"
            + (f" ({common.md_escape(meta)})" if meta else "")
        )
        if not cited.evidence:
            st.caption("No verified evidence for this source (no abstract was read).")
        for item in cited.evidence:
            st.markdown(
                f"- `{item.id}` ({item.kind}): “{common.md_escape(item.quote)}”  \n  *Paraphrase:* "
                f"{common.md_escape(item.paraphrase)}"
            )
    support = state.support(ref).get(data.norm(sentence.text))
    info = catalog.get(version.version_id)
    if support is not None:
        spot = " · flagged for a spot check" if support.spot_check else ""
        st.markdown(f"**Support audit:** {common.verdict_badge(support.verdict)}{spot}")
        if support.reason:
            st.markdown(common.md_escape(support.reason))
        st.caption(f"From the {support.where}.")
    else:
        explain_unaudited(ref, catalog, version, sentence)
    if info is not None and info.strategy == "H" and info.chain:
        entry = data.new_sentences(ref.store(), info.chain, info.round).get(data.norm(sentence.text))
        if entry is not None:
            st.caption(
                f"Strategy H {entry.kind} this sentence in round {entry.round}"
                + (f"; it most likely draws on {', '.join(entry.evidence)}." if entry.evidence else ".")
            )


def explain_unaudited(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, sentence: data.SentenceView
) -> None:
    versions = state.versions(
        ref, [vid for vid in data.ancestry(catalog, version.version_id) if catalog.get(vid)]
    )
    origin = data.sentence_origin(versions, catalog, version.version_id, sentence)
    st.markdown("**Support audit:** :gray-badge[no verdict for this wording]")
    if origin is None or origin.version_id == "v0":
        st.caption("No support-audit record was found for this exact wording.")
        return
    text = (
        f"This wording was introduced by **{origin.version_id}** (strategy {origin.strategy}). The "
        "support audit judged the earlier wording; this one passed the guard's citation re-check"
    )
    audit = (origin.decision.guard or {}).get("audit") if origin.decision is not None else None
    if isinstance(audit, dict) and audit.get("checks"):
        checks = ", ".join(f"{name} {'yes' if ok else 'no'}" for name, ok in audit["checks"].items())
        text += f" and the revision audit ({checks})"
    st.markdown(text + ".")


def read_tab(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, info: data.VersionInfo
) -> None:
    paragraphs = data.version_paragraphs(version)
    highlights = h_highlights(ref, info)
    cited = sum(1 for items in paragraphs.values() for p in items for s in p.sentences if s.number)
    caption = f"{cited} cited sentences. Click a number under a paragraph to see its evidence on the right."
    if highlights:
        caption += " Green: sentences strategy H added; blue: cited sentences it reworded."
    st.caption(caption)
    left, right = st.columns([3, 2], gap="medium")
    with left, st.container(height=720):
        text_column(version, paragraphs, highlights)
    with right:
        evidence_panel(ref, catalog, version, paragraphs)


# =========================================================================== comparing two versions
def decision_line(decision: data.DecisionView) -> str:
    where = f"{decision.target} (chain {decision.chain}, round {decision.round})"
    if decision.accepted:
        return f":green-badge[accepted] **{where}**: {common.md_escape('; '.join(decision.reasons))}"
    return f":red-badge[rejected] **{where}**: {common.md_escape(', '.join(decision.codes) or 'see reasons')}"


def compare_tab(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, info: data.VersionInfo
) -> None:
    others = [vid for vid in catalog.ids() if vid != version.version_id]
    if not others:
        st.info("This run has only one version; there is nothing to compare yet.")
        return
    if st.session_state.get(COMPARE_KEY) not in others:
        start = "v0" if "v0" in others else info.parent_id
        st.session_state[COMPARE_KEY] = start if start in others else others[0]
    before_id = st.selectbox(
        "Compare with (before)",
        others,
        key=COMPARE_KEY,
        help="Defaults to v0, so every round that led to this version is listed.",
    )
    before = state.version(ref, before_id)
    path = data.ancestry(catalog, version.version_id)
    versions = state.versions(ref, [vid for vid in path if catalog.get(vid)])
    decisions = data.edits_between(ref.store(), catalog, versions, before_id, version.version_id)
    if before_id not in path:
        st.caption(
            f"{before_id} is not an ancestor of {version.version_id}: the decisions listed are those that "
            f"made {version.version_id} from v0."
        )
    st.caption(
        "By sentence: grey = unchanged, red = only in the earlier version, green = new in this version. "
        "Under each section: the edits the guard and the audits accepted or rejected, with their reasons."
    )
    for name in SECTION_NAMES:
        old, new = before.section(name), version.section(name)
        rows = data.sentence_diff(old.text if old else "", new.text if new else "")
        changed = sum(1 for row in rows if row.kind != "same")
        mine = [d for d in decisions if d.section == name]
        title = SECTION_TITLES[name]
        if changed:
            st.markdown(f"##### {title}: {changed} of {len(rows)} sentence(s) differ")
            st.html(common.diff_html(rows))
        else:
            with st.expander(f"{title}: unchanged ({len(rows)} sentences)"):
                st.html(common.diff_html(rows))
        for decision in mine:
            st.markdown(decision_line(decision))
            if not decision.accepted:
                with st.expander(
                    f"Rejected candidate for {decision.target} (round {decision.round}): reasons and text"
                ):
                    for reason in decision.reasons:
                        st.markdown(f"- {common.md_escape(reason)}")
                    if decision.candidate is not None:
                        st.html(
                            common.diff_html(data.sentence_diff(decision.original or "", decision.candidate))
                        )
                        st.caption(f"Archived in {decision.rejected_file}.")


# =========================================================================== style diagnostics
def diagnostics_tab(ref: data.RunRef, catalog: data.VersionCatalog, info: data.VersionInfo) -> None:
    chains = list(catalog.reports)
    if not chains:
        st.info("No revision chain has run for this run yet.")
        return
    if st.session_state.get(CHAIN_KEY) not in chains:
        st.session_state[CHAIN_KEY] = info.chain if info.chain in chains else chains[0]
    chain = st.selectbox("Revision chain", chains, key=CHAIN_KEY)
    report = catalog.reports[chain]
    if report.status == "failed":
        stage = f"style_loop/{chain}"
        continuable = not ref.read_only and live_view.is_pipeline_stage(ref, stage)
        next_step = (
            live_view.continue_next_step(ref.run_id)
            if continuable
            else data.next_step_for(stage, report.run_id)
        )
        common.failure(f"Revision chain {chain}", report.error or "no error text was recorded", next_step)
        if continuable:
            live_view.continue_button(
                ref,
                live_view.status(),
                key=f"continue_chain_{chain}",
                note=" The progress is shown on the Research page.",
            )
    st.markdown(
        f"**Chain {chain}** (strategy {report.strategy}): {report.status}, stop: "
        f"{report.stop_reason or '-'}, final version {report.final_version_id}"
    )
    st.markdown(f"#### {data.STYLE_LABEL.capitalize()}")
    st.caption(
        "D = 1,000 x (sum of the weights of the linter's findings) / words; lower means fewer flagged "
        "patterns. It is PaperTrail's own style linter, not an AI probability and not a GPTZero score."
    )
    series = data.chain_series(report)
    left, right = st.columns(2)
    with left:
        st.markdown("Density per round (round 0 = v0)")
        st.line_chart(
            {"Round": [p["Round"] for p in series], "D": [round(p["D"], 3) for p in series]},
            x="Round",
            y="D",
            x_label="Round",
            y_label="Density per 1,000 words",
        )
        not_accepted = [p["Version"] for p in series if not p["Accepted"]]
        if not_accepted:
            st.caption(f"Not accepted (kept for the record): {', '.join(not_accepted)}.")
    with right:
        table = data.category_table(report)
        st.markdown("Weighted findings by category")
        st.bar_chart(
            table,
            x="Category",
            y=[c for c in table if c != "Category"],
            stack=False,
            y_label="Weighted findings",
        )
    st.dataframe(data.round_rows(report), hide_index=True, width="stretch")
    if report.strategy == "H":
        st.caption(str(report.settings.get("round_acceptance", "")))


# =========================================================================== strategy H
def traces_tab(ref: data.RunRef, version: DraftVersion, info: data.VersionInfo) -> None:
    if info.chain is None:
        return
    rows = section_results(version.block_decisions)
    st.markdown(
        "Every body section had its own agent session; its checks decided whether the rewrite was kept."
    )
    st.dataframe(
        [
            {
                "Section": row["target"].split(":", 1)[-1],
                "Kept": "yes" if row["accepted"] else "rolled back",
                "Why": "; ".join(row["reasons"])[:300],
                "Added": row["added"],
                "Reworded": row["reworded"],
                "Deleted": row["deleted"],
                "Tool calls": row["tool_calls"],
                "Turns": row["model_turns"],
                "Cost (USD)": row["cost_usd"],
            }
            for row in rows
        ],
        hide_index=True,
        width="stretch",
    )
    store = ref.store()
    for name in BODY_SECTION_NAMES:
        lines = data.agent_trace(store, info.chain, name)
        if not lines:
            continue
        calls = sum(1 for line in lines if line.get("type") == "tool")
        with st.expander(f"Agent tool calls: {SECTION_TITLES[name]} ({calls} calls)"):
            st.dataframe(data.trace_rows(lines), hide_index=True, width="stretch")
    news = data.new_sentences(store, info.chain, info.round)
    if news:
        with st.expander(f"Sentences strategy H added or reworded ({len(news)})"):
            for entry in news.values():
                st.markdown(
                    f"- **{entry.kind}** (round {entry.round}, cites "
                    f"{', '.join(entry.keys) or 'nothing'}, support audit {entry.verdict or '-'}): "
                    f"{common.md_escape(entry.text)}"
                )


# =========================================================================== hand edits
def edit_tab(ref: data.RunRef, version: DraftVersion) -> None:
    st.markdown(
        "Change one paragraph by hand. The new text goes through the same deterministic guard as strategy "
        "O (numbers, citation keys, protected terms, length, readability, the citation re-check) and the "
        "same revision audit; if everything passes it is saved as a new version `human-v<k>`, otherwise "
        "you see why."
    )
    if ref.read_only:
        st.info(
            "This is an example run from examples/runs/: it is read-only. Hand edits work on runs in runs/."
        )
        return
    if state.missing_keys(("judge",)):
        st.warning(
            "No API key for the audit model: the deterministic checks still run, but the revision audit "
            "cannot, so an edit is never saved without a key.",
            icon=":material/key_off:",
        )
    blocks = [(block.id, block.text) for section in version.sections for block in section.blocks]
    texts = dict(blocks)
    if st.session_state.get(EDIT_BLOCK_KEY) not in texts:
        st.session_state[EDIT_BLOCK_KEY] = blocks[0][0]
    block_id = st.selectbox(
        "Paragraph",
        [b for b, _ in blocks],
        key=EDIT_BLOCK_KEY,
        format_func=lambda b: f"{b}: {texts[b][:80]}...",
    )
    text = st.text_area(
        "New text of the paragraph",
        value=texts[block_id],
        key=f"edit_text_{version.version_id}_{block_id}",
        height=220,
    )
    if st.button("Check and save as a new version", key="edit_submit", type="primary"):
        with st.spinner("Checking the edit..."):
            try:
                outcome = human_edit.submit_human_edit(
                    ref.store(),
                    base_version_id=version.version_id,
                    block_id=block_id,
                    text=text,
                    gateway=state.audit_gateway(),
                )
            except LLMError as exc:
                common.failure(
                    "The revision audit of your edit",
                    exc,
                    "Check the key and the connection (`uv run papertrail doctor --online`), then submit "
                    "again; nothing was saved.",
                )
                return
            except Exception as exc:  # noqa: BLE001 - shown with its type
                common.failure(
                    "Checking your edit",
                    f"{type(exc).__name__}: {exc}",
                    "Reload the page and try again; nothing was saved.",
                )
                return
            finally:
                state.invalidate(ref)  # the next read of this run sees what the check wrote
        st.session_state[EDIT_RESULT] = outcome
    outcome = st.session_state.get(EDIT_RESULT)
    if outcome is not None and outcome.base_version_id == version.version_id and outcome.block_id == block_id:
        show_outcome(outcome)
    history(ref)


def show_outcome(outcome: human_edit.HumanEditOutcome) -> None:
    reasons = "\n".join(f"- {common.md_escape(reason)}" for reason in outcome.reasons)
    if outcome.status == "accepted" and outcome.version is not None:
        st.success(
            f"**Accepted:** saved as **{outcome.version.version_id}** (attempt "
            f"{outcome.attempt}).\n\n{reasons}"
        )
        st.button(
            f"Show {outcome.version.version_id}",
            key=f"show_{outcome.version.version_id}",
            on_click=show_version,
            args=(outcome.version.version_id,),
        )
    elif outcome.status == "already_saved" and outcome.version is not None:
        st.info(reasons)
        st.button(
            f"Show {outcome.version.version_id}",
            key=f"show_saved_{outcome.version.version_id}",
            on_click=show_version,
            args=(outcome.version.version_id,),
        )
    elif outcome.status == "rejected":
        st.error(f"**Rejected** (attempt {outcome.attempt}; nothing was saved as a version):\n\n{reasons}")
    elif outcome.status == "audit_unavailable":
        st.warning(f"**Not saved:**\n\n{reasons}")
    else:
        st.info(reasons)


def history(ref: data.RunRef) -> None:
    attempts = human_edit.edit_attempts(ref.store())
    if not attempts:
        return
    rows: list[dict[str, Any]] = [
        {
            "Attempt": a.get("attempt"),
            "Edited version": a.get("base_version_id"),
            "Paragraph": a.get("target"),
            "Outcome": a.get("outcome"),
            "New version": a.get("version_id") or "",
            "Reasons": "; ".join(a.get("reasons", []))[:300],
        }
        for a in reversed(attempts)
    ]
    with st.expander(f"Earlier hand edits of this run ({len(rows)})"):
        st.dataframe(rows, hide_index=True, width="stretch")


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/draft_revise.py`` calls this)."""
    st.title(wording.PAGE_DRAFT)
    st.caption(
        "Second half: the fact-checked first draft (v0) and its revisions. Every claim keeps its "
        "evidence; every edit was accepted or rejected for a recorded reason."
    )
    ref = state.current_ref()
    live_view.handle_request(ref, on_research_page=False)  # a Continue click starts it, then shows Research
    live_view.notice(ref)
    if ref is None:
        common.no_run_selected("its draft and revisions")
        return
    strip.header(ref, page="draft")
    catalog: data.VersionCatalog | None = None
    with common.guarded("Reading the run's versions", "Check versions/ and chains/ of the run folder."):
        catalog = state.catalog(ref)
    if catalog is None:
        return
    for problem in catalog.problems:
        common.failure(
            "Reading a revision chain", problem, "That chain is left out below; the others are shown."
        )
    if not catalog.versions:
        st.info(f"Run {ref.run_id} has no draft yet: v0 is written by the draft step.")
        return
    version_id = version_picker(ref, catalog)
    info = catalog.get(version_id)
    version: DraftVersion | None = None
    with common.guarded(f"Reading version {version_id}", "Pick another version; this file may be damaged."):
        version = state.version(ref, version_id)
    if version is None or info is None:
        return
    version_summary(info, version)
    names = ["Read and check citations", "Compare versions", "Style diagnostics", "Edit a paragraph"]
    if info.strategy == "H":
        names.append("Strategy H: agent traces")
    tabs = st.tabs(names)
    with tabs[0], common.guarded("Showing the text and its citations", "Pick another version or reload."):
        read_tab(ref, catalog, version, info)
    with tabs[1], common.guarded("Comparing the versions", "Pick another pair of versions."):
        compare_tab(ref, catalog, version, info)
    with tabs[2], common.guarded("Showing the style diagnostics", "Check the chain's loop_report.json."):
        diagnostics_tab(ref, catalog, info)
    with tabs[3], common.guarded("Preparing the hand edit", "Reload the page."):
        edit_tab(ref, version)
    if info.strategy == "H":
        with tabs[4], common.guarded("Showing the agent traces", "Check the chain's agent_traces/ files."):
            traces_tab(ref, version, info)
