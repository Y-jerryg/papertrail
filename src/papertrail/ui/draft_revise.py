"""Draft & Revise page (build steps 12 and 12B; SPEC §12).

Under the paper's head and progress strip: a summary card (the first draft, the revision behind the final
version, the checks on the edits that were kept; every number is read or counted from the archive), the
version picker, and four tabs:

- **Read & check sources**: the six sections of the chosen version. Citation markers are numbered links to the
  cited papers; every cited sentence has an "Evidence n" button that shows, on the right, the source's title
  and year, the quote the sentence rests on and whether the source supports it.
- **What changed**: the AI-style score of every revision round by round (the line chart, the values and why
  each revision stopped), then the chosen version against an earlier one, paragraph by paragraph, side by
  side or inline, with the words that changed marked; the edits that were kept and the ones that were
  rejected, each with its reason as a sentence; and a Markdown copy of any before/after pair for a report.
- **AI-style score**: the six symptom classes under the course's names, before and after, with flagged
  examples from the text.
- **Edit it yourself**: change one paragraph by hand; it goes through the same checks, and the result is told
  in sentences (:mod:`papertrail.nodes.human_edit`).

Identifiers (version ids, source keys, file names) are under "Details". A failed revision of the paper's
pipeline has a "Resume this paper" button; its progress is followed on the Start page (D-094).
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from papertrail.llm import LLMError
from papertrail.nodes import human_edit
from papertrail.nodes.humanizer import section_results
from papertrail.schemas import BODY_SECTION_NAMES, SECTION_NAMES, SECTION_TITLES, DraftVersion
from papertrail.ui import common, data, live_view, state, strip, theme, wording

VERSION_KEY = "version_pick"
PENDING_VERSION = "_pending_version"
SENTENCE_KEY = "_sentence_pick"
COMPARE_KEY = "compare_before"
VIEW_KEY = "compare_view"
FILTER_KEY = "compare_filter"
CHAIN_KEY = "diagnostics_chain"
EDIT_BLOCK_KEY = "edit_block"
EDIT_RESULT = "_edit_result"
SUPPORT_HEADING = "Does the source support the sentence?"
H_LEGEND = (
    f"Green and underlined: sentences the {wording.strategy_name('H')} added. Blue with a dotted underline: "
    "cited sentences it reworded."
)
READ_ONLY_EDIT = "This example paper is read-only. To edit a paragraph by hand, start a paper of your own."
EDIT_GUIDE_HEADING = "Where to edit"
EDIT_HINTS_HEADING = "What the checker flags in this paragraph"
#: At most this many flagged examples per symptom class and version on the AI-style score tab.
EXAMPLES_SHOWN = 3


# =========================================================================== summary card
def summary_versions(ref: data.RunRef, catalog: data.VersionCatalog) -> dict[str, DraftVersion]:
    final_id, _chain, _how = data.final_choice(ref.store(), catalog)
    wanted = [vid for vid in dict.fromkeys(("v0", final_id)) if vid and catalog.get(vid) is not None]
    return state.versions(ref, wanted)


def first_draft_line(summary: data.PaperSummary) -> str:
    line = f"**First draft:** {summary.draft_words:,} words"
    if summary.cited_sentences is None:
        return line + " · the check of its cited sentences left no record"
    counts = wording.support_counts(dict(summary.verdicts or {}))
    checked = wording.plural(summary.cited_sentences, "cited sentence")
    return f"{line} · {checked} checked against their sources" + (f" ({counts})" if counts else "")


def revision_line(summary: data.PaperSummary) -> str:
    if summary.chain is None or summary.strategy is None:
        return "**Revision:** none has finished yet; the first draft stands."
    head = f"**Revision ({wording.strategy_name(summary.strategy)}, {wording.rounds_text(summary.rounds)}):**"
    before, after = summary.score_before, summary.score_after
    if summary.final_id == "v0":
        score = f" · {wording.STYLE_SCORE_NAME} {before:.1f} (unchanged)" if before is not None else ""
        return f"{head} no edit was kept, so the first draft stands{score}"
    rewritten = f"{summary.sentences_rewritten} of {wording.plural(summary.sentences_total, 'sentence')}"
    score = ""
    if before is not None and after is not None:
        score = f" · {wording.STYLE_SCORE_NAME} {before:.1f} → {after:.1f}"
    return f"{head} {rewritten} rewritten{score}"


def checks_line(summary: data.PaperSummary) -> str:
    """Numbers and citations are compared between the first draft and the final version; the meaning check is
    read from the record of every edit that was kept."""
    if summary.chain is None:
        return ""
    if summary.numbers_dropped:
        parts = [f"✕ {wording.plural(summary.numbers_dropped, 'number')} of the first draft missing"]
    else:
        parts = ["numbers kept ✓"]
    if summary.citations_dropped:
        parts.append(f"✕ {wording.plural(summary.citations_dropped, 'citation')} of the first draft missing")
    else:
        parts.append("citations kept ✓")
    if summary.accepted_edits and summary.meaning_passed == summary.accepted_edits:
        parts.append("meaning check passed ✓")
    elif summary.accepted_edits:
        parts.append(
            f"meaning check on record as passed for {summary.meaning_passed} of "
            f"{wording.plural(summary.accepted_edits, 'kept edit')}"
        )
    line = "**Checks on accepted edits:** " + "  ".join(parts)
    if summary.rejected_edits:
        line += (
            f" · {wording.plural(summary.rejected_edits, 'edit')} rejected (see why under "
            f"“{wording.TAB_CHANGED}” → “{wording.FILTER_REJECTED}”)"
        )
    return line


def summary_card(ref: data.RunRef, catalog: data.VersionCatalog) -> None:
    summary = data.paper_summary(ref.store(), catalog, summary_versions(ref, catalog))
    if summary is None:
        return
    with st.container(border=True):
        st.markdown(first_draft_line(summary))
        st.markdown(revision_line(summary))
        checks = checks_line(summary)
        if checks:
            st.markdown(checks)


# =========================================================================== version picker
def show_version(version_id: str) -> None:
    """Button callback: show ``version_id`` in the picker on the next run."""
    st.session_state[PENDING_VERSION] = version_id


def version_picker(ref: data.RunRef, catalog: data.VersionCatalog) -> tuple[str, str | None, str]:
    """The picker; returns (chosen version id, the paper's final version id, how that one was decided)."""
    ids = catalog.ids()
    default, how = data.final_version_id(ref.store(), catalog)
    pending = st.session_state.pop(PENDING_VERSION, None)
    if pending in ids:
        st.session_state[VERSION_KEY] = pending
    elif st.session_state.get(VERSION_KEY) not in ids:
        st.session_state[VERSION_KEY] = default if default in ids else ids[0]
    chosen = st.selectbox(
        "Version",
        ids,
        key=VERSION_KEY,
        format_func=catalog.label,
        help="Every version is kept exactly as it was written. The first draft is the checked starting "
        "point; every round of a revision and every edit of yours is a version of its own.",
    )
    return str(chosen), default, how


def version_line(
    info: data.VersionInfo, version: DraftVersion, catalog: data.VersionCatalog, final_id: str | None
) -> None:
    words = f"{data.version_words(version):,} words"
    when = wording.local_time(info.created_at)
    if info.parent_id is None:
        parts = ["The checked starting point of every revision", when, words]
    else:
        kept = "Accepted" if info.accepted else "Not kept (it did not meet the improvement rule)"
        parts = [f"Based on: {catalog.short_label(info.parent_id)}", kept, when, words]
    if final_id == info.version_id:
        parts.append("this is the paper's final version")
    st.caption(" · ".join(parts))
    if not info.accepted:
        st.caption(
            "This version is kept for the record only: its AI-style score did not improve enough, so the "
            "revision went on from the version before it."
        )


def version_details(
    info: data.VersionInfo, catalog: data.VersionCatalog, final_id: str | None, how: str
) -> None:
    with st.expander(f"{wording.DETAILS}: identifiers of this version"):
        st.markdown(
            f"Version id `{info.version_id}` · made by `{info.strategy}` · based on "
            f"`{info.parent_id or 'nothing'}` · written {wording.utc_time(info.created_at)}"
        )
        if final_id:
            st.markdown(f"Final version of the paper: `{final_id}` ({common.md_escape(how)}).")
        st.dataframe(
            [
                {
                    "Version id": v.version_id,
                    "Shown as": v.label,
                    "Written (UTC)": wording.utc_time(v.created_at),
                }
                for v in catalog.versions
            ],
            hide_index=True,
            width="stretch",
        )


# =========================================================================== reading with sources
def pick_sentence(version_id: str, sid: str) -> None:
    st.session_state[SENTENCE_KEY] = (version_id, sid)


def h_highlights(ref: data.RunRef, info: data.VersionInfo) -> dict[str, tuple[str, str, str]]:
    """Versions of the humanizer agent: added sentences green and underlined, reworded cited sentences blue
    with a dotted underline (normalised text -> background, text decoration, tooltip)."""
    if info.strategy != "H" or info.chain is None:
        return {}
    name = wording.strategy_name("H")
    marks = {}
    for text, entry in data.new_sentences(ref.store(), info.chain, info.round).items():
        added = entry.kind == "added"
        tip = f"{'Added' if added else 'Reworded'} by the {name} in round {entry.round}"
        if entry.keys:
            tip += f"; source check: {wording.support_verdict(entry.verdict)}"
        color = common.ADDED_BG if added else common.REWORDED_BG
        marks[text] = (color, "underline" if added else "underline dotted", tip)
    return marks


def text_column(
    version: DraftVersion,
    paragraphs: dict[str, list[data.ParagraphView]],
    highlights: dict[str, tuple[str, str, str]],
    numbers: dict[str, int],
    urls: dict[str, str],
) -> None:
    picked = st.session_state.get(SENTENCE_KEY)
    selected = picked[1] if picked and picked[0] == version.version_id else None
    for name in SECTION_NAMES:
        if name not in paragraphs:
            continue
        st.markdown(f"##### {SECTION_TITLES[name]}")
        for paragraph in paragraphs[name]:
            st.html(
                common.paragraph_html(
                    paragraph.sentences, selected=selected, highlights=highlights, numbers=numbers, urls=urls
                )
            )
            cited = [s for s in paragraph.sentences if s.number]
            if not cited:
                continue
            with st.container(horizontal=True, gap="small"):
                for sentence in cited:
                    st.button(
                        f"Show evidence {sentence.number}",
                        key=f"cite_{version.version_id}_{sentence.sid}",
                        on_click=pick_sentence,
                        args=(version.version_id, sentence.sid),
                        icon=":material/visibility:" if sentence.sid == selected else None,
                        help=f"Show the evidence for sentence {sentence.number}",
                    )


def support_origin(support: data.SupportInfo) -> str:
    """Where a verdict of the source check comes from, in words."""
    if support.chain is None:
        text = "Checked with the first draft"
        return text + (" (the sentence was repaired during that check)." if support.repaired else ".")
    who = wording.strategy_name(support.chain) if support.chain in wording.STRATEGY_NAMES else "a revision"
    when = f" in round {support.round}" if support.round else ""
    return f"Checked when the {who} added or reworded it{when}."


def evidence_panel(
    ref: data.RunRef,
    catalog: data.VersionCatalog,
    version: DraftVersion,
    paragraphs: dict[str, list[data.ParagraphView]],
    numbers: dict[str, int],
    urls: dict[str, str],
) -> None:
    picked = st.session_state.get(SENTENCE_KEY)
    if not picked or picked[0] != version.version_id:
        st.info(
            "Press a **Show evidence** button under a paragraph to see the source of that sentence: the "
            "paper, the quote it rests on and whether the source supports it.",
            icon=":material/touch_app:",
        )
        return
    sentence = next(
        (s for items in paragraphs.values() for p in items for s in p.sentences if s.sid == picked[1]), None
    )
    if sentence is None:
        st.info("The sentence you picked is not in this version. Press a “Show evidence” button here.")
        return
    st.markdown(f"**Sentence {sentence.number}** · {SECTION_TITLES[sentence.section]}")
    st.html(common.sentence_span(sentence.text, background=common.SELECTED_BG, numbers=numbers, urls=urls))
    sources, evidence = state.literature(ref)
    cited_sources = data.cited_sources(sentence.keys, sources, evidence)
    for cited in cited_sources:
        if cited.title is None:
            st.error(f"The citation {cited.key} does not match any source of this paper.")
            continue
        meta = ", ".join(str(part) for part in (cited.year, cited.venue) if part)
        number = numbers.get(cited.key)
        st.markdown(
            (f"**[{number}]** " if number else "")
            + f"[{common.md_escape(cited.title)}]({cited.url})"
            + (f" ({common.md_escape(meta)})" if meta else "")
        )
        if not cited.evidence:
            st.caption("No quote was taken from this source (its abstract could not be read).")
        for item in cited.evidence:
            st.markdown(
                f"> “{common.md_escape(item.quote)}”\n>\n> *In short:* {common.md_escape(item.paraphrase)}"
            )
    support = state.support(ref).get(data.norm(sentence.text))
    info = catalog.get(version.version_id)
    if support is not None:
        spot = " · worth a second look by a person" if support.spot_check else ""
        st.markdown(f"**{SUPPORT_HEADING}** {common.verdict_badge(support.verdict)}{spot}")
        if support.reason:
            st.markdown(common.md_escape(support.reason))
        st.caption(support_origin(support))
    else:
        explain_unaudited(ref, catalog, version, sentence)
    added = None
    if info is not None and info.strategy == "H" and info.chain:
        added = data.new_sentences(ref.store(), info.chain, info.round).get(data.norm(sentence.text))
        if added is not None:
            st.caption(f"The {wording.strategy_name('H')} {added.kind} this sentence in round {added.round}.")
    with st.expander(f"{wording.DETAILS}: identifiers of this sentence"):
        st.markdown(f"Sentence id `{sentence.sid}` · cites {', '.join(f'`{k}`' for k in sentence.keys)}")
        for cited in cited_sources:
            for item in cited.evidence:
                st.markdown(f"- `{item.id}` ({item.kind}) from `{cited.key}`")
        if support is not None:
            st.markdown(f"Verdict from the {common.md_escape(support.where)}.")
        if added is not None and added.evidence:
            st.markdown(f"Most likely draws on {', '.join(f'`{e}`' for e in added.evidence)}.")


def explain_unaudited(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, sentence: data.SentenceView
) -> None:
    versions = state.versions(
        ref, [vid for vid in data.ancestry(catalog, version.version_id) if catalog.get(vid)]
    )
    origin = data.sentence_origin(versions, catalog, version.version_id, sentence)
    st.markdown(f"**{SUPPORT_HEADING}** :gray-badge[No verdict for this wording]")
    if origin is None or origin.version_id == "v0":
        st.caption("The source check left no record for this exact wording.")
        return
    text = (
        f"This wording comes from **{catalog.short_label(origin.version_id)}**. The source check judged the "
        "earlier wording; this one passed the re-check of its citation"
    )
    audit = (origin.decision.guard or {}).get("audit") if origin.decision is not None else None
    if isinstance(audit, dict) and audit.get("checks"):
        checks = ", ".join(
            f"{wording.audit_check_name(name)} {'✓' if ok else '✕'}" for name, ok in audit["checks"].items()
        )
        text += f" and the meaning check ({checks})"
    st.markdown(text + ".")


def read_tab(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, info: data.VersionInfo
) -> None:
    paragraphs = data.version_paragraphs(version)
    highlights = h_highlights(ref, info)
    sources, _evidence = state.literature(ref)
    numbers = data.citation_numbers(version)
    urls = {source.key: source.url for source in sources}
    cited = sum(1 for items in paragraphs.values() for p in items for s in p.sentences if s.number)
    caption = (
        f"{wording.plural(cited, 'cited sentence')}. A small raised number marks a cited sentence: press "
        "“Show evidence” with that number under its paragraph to see the source text. A number in brackets "
        "is a link to the cited paper."
    )
    if highlights:
        caption += " " + H_LEGEND
    st.caption(caption)
    left, right = st.columns([3, 2], gap="medium")
    with left, st.container(height=720, key=theme.MANUSCRIPT_KEY):
        text_column(version, paragraphs, highlights, numbers, urls)
    with right:
        evidence_panel(ref, catalog, version, paragraphs, numbers, urls)


# =========================================================================== what changed
def score_chart(catalog: data.VersionCatalog) -> None:
    """The AI-style score of every revision round by round: the line chart, then the values and the reason
    each revision stopped, in words."""
    chart, summaries = data.score_lines(catalog)
    st.markdown(f"**{wording.STYLE_SCORE_NAME} per round** (round 0 is the first draft)")
    if not summaries:
        st.info("No revision has run for this paper yet, so there is no score per round to show.")
        return
    st.line_chart(
        chart,
        x="Round",
        y=[item["name"] for item in summaries],
        x_label="Round",
        y_label="Flagged patterns per 1,000 words",
        height=260,
    )
    for item in summaries:
        values = " → ".join(
            f"{point['D']:.2f}" + ("" if point["Accepted"] else " (not kept)") for point in item["points"]
        )
        if item["status"] == "done":
            stop = wording.stop_text(item["stop_reason"], min_gain=item["min_gain"])
        elif item["status"] == "failed":
            stop = f"Stopped with a problem (see the “{wording.TAB_SCORE}” tab)."
        else:
            stop = "Not finished."
        st.markdown(f"**{item['name']}:** {values}. {stop}")
    st.caption(wording.STYLE_SCORE_NOTE)


def decision_where(decision: data.DecisionView) -> str:
    return f"{wording.target_label(decision.target)} · round {decision.round}"


def decision_line(decision: data.DecisionView) -> str:
    """One edit in a sentence: kept, or rejected with its reasons."""
    if decision.accepted:
        return f"✓ **Kept** · {decision_where(decision)}: {wording.ACCEPTED_TEXT}"
    return f"✕ **Rejected** · {decision_where(decision)}: {wording.reasons_line(decision.codes)}"


def rejected_edit(decision: data.DecisionView, numbers: dict[str, int]) -> None:
    """A rejected edit: the sentence with its reasons, and (to open) what each check found and the text that
    was turned down, compared with the text it would have replaced."""
    st.markdown(decision_line(decision))
    with st.expander(wording.rejected_expander_label(decision.target, decision.round)):
        for sentence, detail in wording.explained_reasons(decision.codes, decision.reasons):
            found = wording.finding_text(detail)
            st.markdown(f"- {sentence}" + (f" {common.md_escape(found)}" if found else ""))
        if decision.candidate is None:
            st.caption("The rejected text was not kept in the record.")
            return
        runs = data.word_diff(
            data.with_numbers(decision.original or "", numbers),
            data.with_numbers(decision.candidate, numbers),
        )
        st.caption("The rejected text against the text it would have replaced:")
        st.html(common.word_diff_html(runs, side="inline"))
        st.caption(f"{wording.DETAILS}: kept in the record as {decision.rejected_file}.")


def pair_block(
    pair: data.ParagraphPair,
    *,
    view: str,
    numbers: dict[str, int],
    before_label: str,
    after_label: str,
    key: str,
) -> None:
    """One paragraph before and after."""
    before = data.with_numbers(pair.before, numbers) if pair.before is not None else None
    after = data.with_numbers(pair.after, numbers) if pair.after is not None else None
    state_words = {
        "same": "unchanged",
        "changed": "changed",
        "removed": "only in the earlier version",
        "added": "new in this version",
    }[pair.kind]
    st.markdown(f"**{pair.title}** · {state_words}")
    if pair.kind == "same":
        st.html(common.plain_paragraph_html(after or "", muted=True))
        return
    runs = data.word_diff(before or "", after or "")
    if view == wording.VIEW_INLINE:
        st.html(common.word_diff_html(runs, side="inline"))
    else:
        left, right = st.columns(2)
        left.html(common.word_diff_html(runs, side="before") if before is not None else "<p>(not there)</p>")
        right.html(common.word_diff_html(runs, side="after") if after is not None else "<p>(not there)</p>")
    with st.popover(wording.COPY_PAIR_LABEL, key=f"copy_{key}"):
        st.caption("Use the copy button at the top right of the box.")
        st.code(
            data.pair_markdown(
                data.ParagraphPair(pair.section, pair.number, pair.kind, before, after),
                before_label,
                after_label,
            ),
            language="markdown",
            wrap_lines=True,
        )


def agent_details(ref: data.RunRef, version: DraftVersion, info: data.VersionInfo) -> None:
    """What the humanizer agent did (collapsed): the outcome per section, its tool calls and the sentences it
    added or reworded."""
    if info.chain is None:
        return
    store = ref.store()
    with st.expander(wording.AGENT_DETAILS_LABEL):
        st.markdown(
            "Every body section had its own agent session; the checks after it decided whether the "
            "rewrite of that section was kept."
        )
        rows = section_results(version.block_decisions)
        st.dataframe(
            [
                {
                    "Section": wording.section_title(row["target"].split(":", 1)[-1]),
                    "Kept": "yes" if row["accepted"] else "no, the first draft's text stays",
                    "Why": wording.ACCEPTED_TEXT
                    if row["accepted"]
                    else wording.reasons_line(row["reason_codes"]),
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
        for name in BODY_SECTION_NAMES:
            lines = data.agent_trace(store, info.chain, name)
            if not lines:
                continue
            calls = sum(1 for line in lines if line.get("type") == "tool")
            st.markdown(f"**{SECTION_TITLES[name]}**: {wording.plural(calls, 'tool call')}")
            st.dataframe(data.trace_rows(lines), hide_index=True, width="stretch")
        news = data.new_sentences(store, info.chain, info.round)
        if news:
            st.markdown(f"**Sentences added or reworded ({len(news)})**")
            for entry in news.values():
                st.markdown(
                    f"- **{entry.kind}** in round {entry.round}, cites "
                    f"{', '.join(entry.keys) or 'nothing'}, source check: "
                    f"{wording.support_verdict(entry.verdict)}: {common.md_escape(entry.text)}"
                )


def round_details(catalog: data.VersionCatalog, chain: str, *, key: str) -> None:
    report = catalog.reports.get(chain)
    if report is None:
        return
    with st.expander(f"{wording.DETAILS}: every round of this revision in numbers", key=key):
        rows = []
        for record in report.rounds:
            rows.append(
                {
                    "Round": record.round,
                    "Started from": catalog.short_label(record.parent_id),
                    "Result": wording.outcome_text(record.outcome),
                    "Score before": round(record.score_before.density, 2),
                    "Score after": round(record.score_after.density, 2) if record.score_after else None,
                    "Change": f"{-record.relative_drop:+.1%}" if record.relative_drop is not None else "",
                    "Edits tried": record.candidates,
                    "Kept": record.accepted,
                    "Rejected": record.rejected,
                    "Why rejected": "; ".join(
                        f"{wording.reason_text(code)} x{count}"
                        for code, count in record.rejection_reasons.items()
                    ),
                    "Version id": record.version_id or "",
                    "Cost (USD)": record.cost_usd,
                    "Model calls": record.model_calls,
                }
            )
        st.dataframe(rows, hide_index=True, width="stretch")
        if report.strategy in ("H", "R"):
            st.caption(str(report.settings.get("round_acceptance", "")))


def compare_controls(
    catalog: data.VersionCatalog, version_id: str, info: data.VersionInfo
) -> tuple[str, str, str]:
    others = [vid for vid in catalog.ids() if vid != version_id]
    if st.session_state.get(COMPARE_KEY) not in others:
        start = "v0" if "v0" in others else info.parent_id
        st.session_state[COMPARE_KEY] = start if start in others else others[0]
    st.session_state.setdefault(VIEW_KEY, wording.VIEW_SIDE_BY_SIDE)
    st.session_state.setdefault(FILTER_KEY, wording.FILTER_ALL)
    left, middle, right = st.columns([3, 2, 3])
    before_id = left.selectbox(
        "Compare with (the earlier version)",
        others,
        key=COMPARE_KEY,
        format_func=catalog.label,
        help="Starts at the first draft, so every round that led to this version is included.",
    )
    view = middle.radio(
        "View",
        [wording.VIEW_SIDE_BY_SIDE, wording.VIEW_INLINE],
        key=VIEW_KEY,
        horizontal=True,
        help="Side by side pairs each paragraph; on a narrow screen the two columns stack, and Inline "
        "shows both in one text.",
    )
    shown = right.radio(
        "Show",
        [wording.FILTER_ALL, wording.FILTER_CHANGED, wording.FILTER_REJECTED],
        key=FILTER_KEY,
        horizontal=True,
    )
    return str(before_id), str(view), str(shown)


def compare_tab(
    ref: data.RunRef, catalog: data.VersionCatalog, version: DraftVersion, info: data.VersionInfo
) -> None:
    score_chart(catalog)
    st.divider()
    if len(catalog.versions) < 2:
        st.info("This paper has only its first draft, so there is nothing to compare yet.")
        return
    if info.version_id == "v0":
        final_id, _how = data.final_version_id(ref.store(), catalog)
        st.info(
            "You are reading the first draft. Choose a later version in the “Version” box above to see what "
            "it changed."
        )
        if final_id and final_id != "v0":
            st.button(
                f"Show {catalog.label(final_id)}",
                key="compare_show_final",
                on_click=show_version,
                args=(final_id,),
            )
        return
    before_id, view, shown = compare_controls(catalog, version.version_id, info)
    before = state.version(ref, before_id)
    path = data.ancestry(catalog, version.version_id)
    versions = state.versions(ref, [vid for vid in path if catalog.get(vid)])
    decisions = data.edits_between(ref.store(), catalog, versions, before_id, version.version_id)
    numbers = data.citation_numbers(version, before)
    before_label, after_label = catalog.label(before_id), catalog.label(version.version_id)
    if before_id not in path:
        st.caption(
            f"{before_label} is not an earlier stage of {after_label}: the edits listed below are the ones "
            f"that made {after_label} from the first draft."
        )
    rejected = [d for d in decisions if not d.accepted]
    if shown == wording.FILTER_REJECTED:
        if not rejected:
            st.success("No edit was rejected on the way to this version.")
        for decision in rejected:
            rejected_edit(decision, numbers)
    else:
        st.caption(
            f"Before: {before_label}. After: {after_label}. Removed words have a red background and are "
            "struck through; added words have a green background and are underlined."
        )
        for name in SECTION_NAMES:
            pairs = data.paragraph_pairs(before, version, name)
            changed = [pair for pair in pairs if pair.kind != "same"]
            mine = [d for d in decisions if d.section == name]
            title = SECTION_TITLES[name]
            if not changed:
                if shown == wording.FILTER_ALL:
                    st.markdown(f"##### {title}: unchanged")
                    for decision in (d for d in mine if not d.accepted):
                        rejected_edit(decision, numbers)
                continue
            st.markdown(f"##### {title}: {len(changed)} of {wording.plural(len(pairs), 'paragraph')} changed")
            for pair in pairs if shown == wording.FILTER_ALL else changed:
                pair_block(
                    pair,
                    view=view,
                    numbers=numbers,
                    before_label=before_label,
                    after_label=after_label,
                    key=f"{name}_{pair.kind}_{pair.number}",
                )
            for decision in mine:
                if decision.accepted:
                    st.caption(decision_line(decision))
                elif shown == wording.FILTER_ALL:
                    rejected_edit(decision, numbers)
    if info.strategy == "H":
        agent_details(ref, version, info)
    if info.chain is not None:
        round_details(catalog, info.chain, key="rounds_changed")


# =========================================================================== AI-style score
def chain_label(catalog: data.VersionCatalog, chain: str) -> str:
    report = catalog.reports[chain]
    name = wording.strategy_name(report.strategy)
    return name if chain == report.strategy else f"{name} (experiment {chain})"


def examples_column(title: str, examples: list[data.StyleExample]) -> None:
    st.markdown(f"**{title}**")
    if not examples:
        st.caption("Nothing was flagged.")
        return
    by_category: dict[str, list[data.StyleExample]] = {}
    for example in examples:
        by_category.setdefault(example.category, []).append(example)
    order = [c for c in wording.CATEGORY_NAMES if c in by_category]
    order += [c for c in by_category if c not in order]
    for category in order:
        items = by_category[category]
        st.markdown(f"{wording.category_name(category)} ({len(items)})")
        for example in items[:EXAMPLES_SHOWN]:
            where = wording.section_title(example.section)
            hint = f" *{common.md_escape(example.hint)}*" if example.hint else ""
            st.markdown(f"- {where}: “{common.md_escape(example.match)}”{hint}")
        if len(items) > EXAMPLES_SHOWN:
            st.caption(f"and {len(items) - EXAMPLES_SHOWN} more of this kind")


def score_tab(ref: data.RunRef, catalog: data.VersionCatalog, info: data.VersionInfo) -> None:
    st.caption(wording.STYLE_SCORE_NOTE)
    chains = list(catalog.reports)
    if not chains:
        st.info(
            "No revision has run for this paper yet. The score is measured when a revision starts: it "
            "compares the first draft with every round."
        )
        return
    if st.session_state.get(CHAIN_KEY) not in chains:
        st.session_state[CHAIN_KEY] = info.chain if info.chain in chains else chains[0]
    chain = st.selectbox(
        "Revision", chains, key=CHAIN_KEY, format_func=lambda name: chain_label(catalog, name)
    )
    report = catalog.reports[chain]
    if report.status == "failed":
        stage = f"style_loop/{chain}"
        continuable = not ref.read_only and live_view.is_pipeline_stage(ref, stage)
        next_step = (
            live_view.continue_next_step(ref.run_id)
            if continuable
            else data.next_step_for(stage, report.run_id)
        )
        common.failure(
            f"The revision “{chain_label(catalog, chain)}”",
            report.error or "no error text was recorded",
            next_step,
        )
        if continuable:
            live_view.continue_button(
                ref,
                live_view.status(),
                key=f"continue_chain_{chain}",
                note=f" The progress is shown on the {wording.PAGE_START} page.",
            )
    before_label = catalog.short_label(report.start_version_id)
    after_label = catalog.short_label(report.final_version_id)
    same = report.final_version_id == report.start_version_id
    cols = st.columns(3)
    cols[0].metric(f"{wording.STYLE_SCORE_NAME}: {before_label}", f"{report.start.density:.2f}")
    if same:
        cols[1].metric(f"{wording.STYLE_SCORE_NAME}: after the revision", "unchanged")
    else:
        cols[1].metric(
            f"{wording.STYLE_SCORE_NAME}: {after_label}",
            f"{report.final.density:.2f}",
            delta=f"{report.final.density - report.start.density:+.2f}",
            delta_color="inverse",
        )
    stop = wording.stop_text(report.stop_reason, min_gain=report.min_gain) if report.status == "done" else ""
    cols[2].markdown(f"{wording.rounds_text(len(report.rounds)).capitalize()} so far. {stop}")
    before_rates, after_rates = data.category_rates(report.start), data.category_rates(report.final)
    categories = [c for c in wording.COURSE_CATEGORIES if c in before_rates or c in after_rates]
    categories += [
        c
        for c in {**before_rates, **after_rates}
        if c not in categories and (before_rates.get(c) or after_rates.get(c))
    ]
    st.markdown("**The six kinds of AI-style writing, per 1,000 words**")
    table = {
        "Kind": [wording.category_name(c) for c in categories],
        f"Before: {before_label}": [round(before_rates.get(c, 0.0), 2) for c in categories],
    }
    if not same:
        table[f"After: {after_label}"] = [round(after_rates.get(c, 0.0), 2) for c in categories]
    st.bar_chart(
        table,
        x="Kind",
        y=[column for column in table if column != "Kind"],
        stack=False,
        sort=False,
        y_label="Flagged patterns per 1,000 words",
        height=320,
    )
    st.markdown("**Flagged examples from the text**")
    store = ref.store()
    left, right = st.columns(2)
    with left:
        examples_column(f"Before: {before_label}", data.style_examples(store, chain, report.start_version_id))
    with right:
        if same:
            st.markdown("**After the revision**")
            st.caption("No round of this revision was kept, so the text is the first draft's.")
        else:
            examples_column(
                f"After: {after_label}", data.style_examples(store, chain, report.final_version_id)
            )
    round_details(catalog, chain, key="rounds_score")


# =========================================================================== hand edits
def cards_column(ref: data.RunRef, block_id: str) -> None:
    """The claims of the paragraph, when a full rewrite listed them: what an edit has to keep."""
    st.markdown("**What this paragraph claims** (keep every claim, its citation and its numbers)")
    for card in data.claim_cards(ref.store(), block_id):
        extras = [str(card.get("cite") or "").strip(), ", ".join(str(n) for n in card.get("numbers") or [])]
        tail = " · ".join(part for part in extras if part)
        st.markdown(
            f"{card.get('n', '?')}. {common.md_escape(str(card.get('claim', '')))}"
            + (f" ({common.md_escape(tail)})" if tail else "")
        )


def checker_flags(
    ref: data.RunRef, version: DraftVersion, catalog: data.VersionCatalog
) -> list[data.StyleExample]:
    """What the style checker flagged in this version, as its revision recorded it."""
    info = catalog.get(version.version_id)
    chain = info.chain if info is not None and info.chain else next(iter(catalog.reports), None)
    return data.style_examples(ref.store(), chain, version.version_id) if chain else []


def block_place(block_id: str) -> tuple[str, int]:
    """``introduction-p3`` -> ("introduction", 2): the section of a paragraph and its 0-based position."""
    section, _, number = block_id.rpartition("-p")
    return (section, int(number) - 1) if section and number.isdigit() else (block_id, -1)


def flag_text(flag: data.StyleExample) -> str:
    """One flag in plain words: the flagged words and their kind, or what is even in a whole section."""
    if flag.paragraph >= 0:
        return f"“{common.md_escape(flag.match)}” ({wording.category_name(flag.category)})"
    if flag.match.startswith("sentence-length"):
        return "its sentences are all about the same length"
    if flag.match.startswith("paragraph-length"):
        return "its paragraphs are all about the same length"
    return f"“{common.md_escape(flag.match)}” ({wording.category_name(flag.category)})"


def edit_overview(flags: list[data.StyleExample]) -> None:
    """Above the editor: where the checker asks a person to look. An edit by hand starts from these places."""
    with st.container(border=True):
        st.markdown(f"**{EDIT_GUIDE_HEADING}**")
        if not flags:
            st.markdown("The style checker flags nothing in this version. Edit any paragraph you like.")
            return
        lines = [
            f"- **{wording.target_label(f'{flag.section}-p{flag.paragraph + 1}')}**"
            + (f", sentence {flag.sentence + 1}" if flag.sentence >= 0 else "")
            + f": {flag_text(flag)}"
            for flag in flags
            if flag.paragraph >= 0
        ]
        lines += [
            f"- **{wording.section_title(flag.section)}** (the whole section): {flag_text(flag)}"
            for flag in flags
            if flag.paragraph < 0
        ]
        st.markdown(
            f"The style checker points to {wording.plural(len(flags), 'place')} in this version. Rewrite "
            "them in your own words; the rest of the paper can stay as it is.\n\n" + "\n".join(lines)
        )


def edit_hints(flags: list[data.StyleExample], block_id: str) -> None:
    """Next to the editor: what the checker flagged in the chosen paragraph and in its section, with its
    advice."""
    section, paragraph = block_place(block_id)
    here = [flag for flag in flags if flag.section == section and flag.paragraph == paragraph]
    around = [flag for flag in flags if flag.section == section and flag.paragraph < 0]
    st.markdown(f"**{EDIT_HINTS_HEADING}**")
    if not here and not around:
        st.caption("The style checker flags nothing in this paragraph or in its section.")
        return
    for flag in here:
        where = f"Sentence {flag.sentence + 1}: " if flag.sentence >= 0 else ""
        st.markdown(f"- {where}{flag_text(flag)}")
        if flag.hint:
            st.caption(flag.hint)
    for flag in around:
        st.markdown(f"- In {wording.section_title(section)} as a whole, {flag_text(flag)}.")
        if flag.hint:
            st.caption(flag.hint)
    st.caption("Keep every number, citation and term as it is.")


def first_flagged_block(flags: list[data.StyleExample], block_ids: list[str]) -> str:
    """The paragraph the editor opens on: the first one the checker points to, else the first paragraph of
    a section it flags as a whole, else the first paragraph of the paper."""
    for flag in flags:
        block = f"{flag.section}-p{flag.paragraph + 1}"
        if flag.paragraph >= 0 and block in block_ids:
            return block
    whole = {flag.section for flag in flags if flag.paragraph < 0}
    for block in block_ids:
        if block_place(block)[0] in whole:
            return block
    return block_ids[0]


def edit_tab(ref: data.RunRef, version: DraftVersion, catalog: data.VersionCatalog) -> None:
    st.markdown(
        "Change one paragraph by hand. Your text goes through the same checks as an automatic edit: numbers, "
        "citations, protected terms, length, grammar and reading level, then a check that the meaning is "
        "the same. If it passes, it is saved as a new version; if not, you see why."
    )
    flags = checker_flags(ref, version, catalog)
    edit_overview(flags)
    if ref.read_only:
        st.info(READ_ONLY_EDIT)
        return
    if state.missing_keys(("judge",)):
        st.warning(
            "No API key for the meaning check: the other checks still run, but an edit is only saved after "
            "the meaning check, so nothing can be saved without a key.",
            icon=":material/key_off:",
        )
    blocks = [(block.id, block.text) for section in version.sections for block in section.blocks]
    texts = dict(blocks)
    if st.session_state.get(EDIT_BLOCK_KEY) not in texts:
        st.session_state[EDIT_BLOCK_KEY] = first_flagged_block(flags, [b for b, _ in blocks])
    block_id = st.selectbox(
        "Paragraph",
        [b for b, _ in blocks],
        key=EDIT_BLOCK_KEY,
        format_func=lambda b: f"{wording.target_label(b)}: {texts[b][:70]}...",
    )
    has_cards = bool(data.claim_cards(ref.store(), block_id))
    left, right = st.columns([3, 2])
    with left:
        text = st.text_area(
            "New text of the paragraph",
            value=texts[block_id],
            key=f"edit_text_{version.version_id}_{block_id}",
            height=240,
        )
        clicked = st.button("Check and save my edit", key="edit_submit", type="primary")
    with right:
        edit_hints(flags, block_id)
        if has_cards:
            cards_column(ref, block_id)
    if clicked:
        with st.spinner("Checking your edit..."):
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
                    "The meaning check of your edit",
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
    history(ref, catalog)


def outcome_reasons(outcome: human_edit.HumanEditOutcome) -> str:
    """Why an edit was not saved: each reason as a sentence, with what exactly the check found."""
    lines = []
    for sentence, detail in wording.explained_reasons(outcome.reason_codes, outcome.reasons):
        found = wording.finding_text(detail)
        lines.append(f"- {sentence}" + (f" ({common.md_escape(found)})" if found else ""))
    return "\n".join(lines)


def show_outcome(outcome: human_edit.HumanEditOutcome) -> None:
    head = wording.edit_outcome(outcome.status)
    if outcome.status in ("accepted", "already_saved") and outcome.version is not None:
        name = wording.version_label(outcome.version.version_id, strategy=outcome.version.strategy)
        if outcome.status == "accepted":
            st.success(f"**{head} as {name}.** {wording.EDIT_ACCEPTED}")
        else:
            st.info(f"**{head} as {name}.** This exact edit was saved before; nothing new was written.")
        st.button(
            f"Show {name}",
            key=f"show_{outcome.version.version_id}",
            on_click=show_version,
            args=(outcome.version.version_id,),
        )
    elif outcome.status == "rejected":
        st.error(
            f"**{head}.** Your edit did not pass, so the paragraph stays as it was:\n\n"
            f"{outcome_reasons(outcome)}"
        )
    elif outcome.status == "audit_unavailable":
        st.warning(f"**{head}.** {wording.EDIT_NO_MODEL}")
    elif outcome.status == "unchanged":
        st.info(f"**{head}.** {wording.EDIT_UNCHANGED}")
    elif outcome.status == "empty":
        st.info(f"**{head}.** {wording.EDIT_EMPTY}")
    else:
        st.info("\n".join(f"- {common.md_escape(reason)}" for reason in outcome.reasons))


def history(ref: data.RunRef, catalog: data.VersionCatalog) -> None:
    attempts = human_edit.edit_attempts(ref.store())
    if not attempts:
        return
    rows: list[dict[str, Any]] = [
        {
            "Attempt": a.get("attempt"),
            "Edited version": catalog.short_label(str(a.get("base_version_id"))),
            "Paragraph": wording.target_label(str(a.get("target"))),
            "Result": wording.edit_outcome(str(a.get("outcome"))),
            "Saved as": catalog.short_label(str(a["version_id"])) if a.get("version_id") else "",
            "Why": wording.reasons_line(a.get("reason_codes") or [])
            if a.get("outcome") == "rejected"
            else "",
        }
        for a in reversed(attempts)
    ]
    with st.expander(f"{wording.DETAILS}: your earlier edits of this paper ({len(rows)})"):
        st.dataframe(rows, hide_index=True, width="stretch")


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/draft_revise.py`` calls this)."""
    st.title(wording.PAGE_DRAFT)
    st.caption(
        "The checked first draft and its revisions. Every claim keeps its source; every edit was kept or "
        "rejected for a reason you can read."
    )
    ref = state.current_ref()
    live_view.handle_request(ref, on_research_page=False)  # a Resume click starts it, then shows Start
    live_view.notice(ref)
    if ref is None:
        common.no_run_selected("a paper's draft with its sources, what the revision changed and why")
        return
    strip.header(ref, page="draft")
    catalog: data.VersionCatalog | None = None
    with common.guarded("Reading the paper's versions", "Check versions/ and chains/ of the paper's folder."):
        catalog = state.catalog(ref)
    if catalog is None:
        return
    for problem in catalog.problems:
        common.failure(
            "Reading a revision", problem, "That revision is left out below; the others are shown."
        )
    if not catalog.versions:
        st.info(
            "This paper has no draft yet. The first draft appears here once it is written and its cited "
            f"sentences are checked; the {wording.PAGE_START} page shows how far the paper is."
        )
        common.start_link("See how far the paper is")
        return
    with common.guarded("Summing up the paper", "Reload the page; the tabs below still work."):
        summary_card(ref, catalog)
    version_id, final_id, how = version_picker(ref, catalog)
    info = catalog.get(version_id)
    version: DraftVersion | None = None
    with common.guarded("Reading the chosen version", "Pick another version; this file may be damaged."):
        version = state.version(ref, version_id)
    if version is None or info is None:
        return
    version_line(info, version, catalog, final_id)
    tabs = st.tabs([wording.TAB_READ, wording.TAB_CHANGED, wording.TAB_SCORE, wording.TAB_EDIT])
    with tabs[0], common.guarded("Showing the text and its sources", "Pick another version or reload."):
        read_tab(ref, catalog, version, info)
    with tabs[1], common.guarded("Showing what changed", "Pick another pair of versions."):
        compare_tab(ref, catalog, version, info)
    with tabs[2], common.guarded("Showing the AI-style score", "Check the revision's record."):
        score_tab(ref, catalog, info)
    with tabs[3], common.guarded("Preparing the hand edit", "Reload the page."):
        edit_tab(ref, version, catalog)
    version_details(info, catalog, final_id, how)
