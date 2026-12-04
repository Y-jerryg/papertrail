"""Research page (build step 12; SPEC §12): the brief form with three examples, then for the selected run its
progress (the event log as a readable list), the sources it selected and the candidate ideas with their
novelty checks. Live runs (Start, Choose) go through :mod:`papertrail.ui.live`."""

from __future__ import annotations

from typing import Any

import streamlit as st

from papertrail import config
from papertrail.nodes.style_loop import STRATEGY_LABELS
from papertrail.schemas import Idea
from papertrail.ui import common, data, live, state

FIELDS = {
    "area": "brief_area",
    "given_idea": "brief_idea",
    "target_venue": "brief_venue",
    "year_from": "brief_year",
    "constraints": "brief_constraints",
    "mode": "brief_mode",
    "strategy": "brief_strategy",
}
NOVELTY_LABELS = {
    "no_close_match_found": ("no close match found", "green"),
    "related_work_exists": ("related work exists", "orange"),
    "likely_already_done": ("likely already done", "red"),
}


# =========================================================================== the brief
def _defaults() -> None:
    try:
        strategy = config.style_strategy()
    except ValueError:
        strategy = config.DEFAULT_STYLE_STRATEGY
    defaults = {
        FIELDS["area"]: "",
        FIELDS["given_idea"]: "",
        FIELDS["target_venue"]: "",
        FIELDS["year_from"]: "2018",
        FIELDS["constraints"]: "",
        FIELDS["mode"]: "quick",
        FIELDS["strategy"]: strategy,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def fill_example(example: data.ExampleBrief) -> None:
    """Button callback: put an example brief into the form."""
    brief = example.brief
    st.session_state[FIELDS["area"]] = brief.area
    st.session_state[FIELDS["given_idea"]] = brief.given_idea or ""
    st.session_state[FIELDS["target_venue"]] = brief.target_venue or ""
    st.session_state[FIELDS["year_from"]] = str(brief.year_from) if brief.year_from else ""
    st.session_state[FIELDS["constraints"]] = "\n".join(brief.constraints)
    st.session_state[FIELDS["mode"]] = "quick"


def mode_help() -> str:
    parts = []
    for name, params in config.MODE_PARAMS.items():
        parts.append(
            f"{name}: {params.min_sources}-{params.max_sources} sources, up to "
            f"{params.max_revision_rounds} revision round(s), target about {params.target_minutes:g} min "
            f"and ${params.target_cost_usd:.2f}"
        )
    return "; ".join(parts)


def brief_form(status: live.LiveStatus) -> None:
    _defaults()
    st.subheader("Brief")
    examples: list[data.ExampleBrief] = []
    with common.guarded("Loading the example briefs", "Check the task files in eval/tasks/dev/."):
        examples = data.example_briefs()
    if examples:
        st.caption("Fill the form with an example:")
        columns = st.columns(len(examples))
        for column, example in zip(columns, examples, strict=True):
            column.button(
                example.label,
                key=f"example_{example.meta.task_id}",
                on_click=fill_example,
                args=(example,),
                help=f"{example.meta.task_id}: {example.brief.area}",
                width="stretch",
            )
    with st.form("brief_form"):
        st.text_area(
            "Research area",
            key=FIELDS["area"],
            height=70,
            placeholder="e.g. Short-horizon Bitcoin return forecasting with machine learning",
        )
        st.text_area(
            "Your idea (optional)",
            key=FIELDS["given_idea"],
            height=70,
            help="With an idea, PaperTrail refines it and checks its novelty instead of generating new ones.",
        )
        left, middle, right = st.columns(3)
        left.text_input(
            "Target venue (optional)",
            key=FIELDS["target_venue"],
            help="A preference: the search relaxes it, and says so, when it finds too few papers.",
        )
        middle.text_input("Papers from year", key=FIELDS["year_from"])
        right.radio("Mode", ["quick", "full"], key=FIELDS["mode"], horizontal=True, help=mode_help())
        st.radio(
            "Second half: how the draft is revised",
            list(config.STYLE_STRATEGIES),
            key=FIELDS["strategy"],
            horizontal=True,
            format_func=lambda s: f"{s}: {STRATEGY_LABELS.get(s, s)}",
        )
        st.text_area("Constraints (optional, one per line)", key=FIELDS["constraints"], height=68)
        check_col, start_col = st.columns(2)
        checked = check_col.form_submit_button("Check the brief")
        started = start_col.form_submit_button(
            "Start run", type="primary", disabled=not status.available, help=status.reason or None
        )
    if not status.available:
        st.caption(f":material/info: {status.reason}")
    if checked or started:
        result = data.check_brief(
            area=st.session_state[FIELDS["area"]],
            given_idea=st.session_state[FIELDS["given_idea"]],
            target_venue=st.session_state[FIELDS["target_venue"]],
            year_from=st.session_state[FIELDS["year_from"]],
            constraints=st.session_state[FIELDS["constraints"]],
        )
        if not result.ok:
            st.error(
                "**The brief needs a fix before a run can start:**\n\n"
                + "\n".join(f"- {common.md_escape(problem)}" for problem in result.problems),
                icon=":material/edit:",
            )
        elif started and status.available and result.brief is not None:
            start_live_run(result.brief)
        else:
            note = "" if status.available else " Live runs are not connected yet (see the note above)."
            st.success("The brief is complete and valid." + note, icon=":material/check:")


def start_live_run(brief: Any) -> None:
    """Part B: start the run through :func:`papertrail.ui.live.start_run` and stream its events."""
    request = live.StartRequest(
        brief=brief,
        mode=st.session_state[FIELDS["mode"]],
        strategy=st.session_state[FIELDS["strategy"]],
    )
    with st.status("Running the pipeline...", expanded=True) as box:
        try:
            run_id = live.start_run(request, on_event=lambda event: box.html(common.event_line_html(event)))
        except Exception as exc:  # noqa: BLE001 - shown as a failure with its next step
            box.update(label="The run stopped", state="error")
            common.failure(
                "Starting the run", f"{type(exc).__name__}: {exc}", "Read the reason, fix it and start again."
            )
            return
        box.update(label=f"Run {run_id} is waiting or finished", state="complete")
    state.request_run(run_id)


# =========================================================================== the selected run
def run_header(ref: data.RunRef) -> data.RunSummary:
    item = state.summary(ref)
    st.subheader(f"Run {ref.run_id}")
    if item.problem:
        common.failure(
            "Reading the run's manifest",
            item.problem,
            "Check the run folder; the other pages may still work.",
        )
        return item
    cols = st.columns(4)
    cols[0].metric("Status", item.status or "?")
    cols[1].metric("Mode", item.mode or "?")
    cols[2].metric("Cost", f"${item.cost_usd:.4f}" if item.cost_usd is not None else "?")
    cols[3].metric("Task", item.task_id or "-")
    st.markdown(f"**Area:** {common.md_escape(item.topic)}")
    if item.given_idea:
        st.markdown(f"**Idea given by the user:** {common.md_escape(item.given_idea)}")
    if item.brief is not None:
        details = [
            f"target venue {item.brief.target_venue}" if item.brief.target_venue else "no target venue",
            f"papers from {item.brief.year_from}" if item.brief.year_from else "papers of any year",
        ]
        details.extend(item.brief.constraints)
        st.caption("Brief: " + "; ".join(details))
    if ref.read_only:
        st.caption("An example run from examples/runs/: read-only.")
    for row in item.failed_stages:
        common.failure(
            f"Stage {row.stage}",
            row.error or "no error text was recorded",
            data.next_step_for(row.stage, ref.run_id),
        )
    return item


def stage_table(item: data.RunSummary) -> None:
    if not item.stages:
        return
    rows = [
        {
            "Stage": row.stage,
            "Status": row.status,
            "Started (UTC)": row.started_at.strftime("%Y-%m-%d %H:%M:%S") if row.started_at else "",
            "Seconds": round(row.seconds, 1) if row.seconds is not None else None,
            "Error": row.error or "",
        }
        for row in item.stages
    ]
    with st.expander(f"Stages ({len(rows)})"):
        st.dataframe(rows, hide_index=True, width="stretch")


def progress(ref: data.RunRef) -> None:
    st.markdown("#### Progress")
    events = state.events(ref)
    if not events:
        st.info("This run has no events yet.")
        return
    compact = st.toggle("Only starts, ends and errors", key="events_compact")
    shown = [e for e in events if e.type != "progress"] if compact else events
    groups = data.group_events(shown)
    st.caption(
        f"{len(events)} events in {len(data.group_events(events))} steps, from "
        f"{events[0].ts:%Y-%m-%d %H:%M} to {events[-1].ts:%H:%M} UTC. Each block is one step; open it to "
        "read what happened."
    )
    with st.container(height=460):
        common.event_groups(groups)


def sources(ref: data.RunRef) -> None:
    st.markdown("#### Sources")
    if not (ref.root / "sources.json").is_file():
        st.info("The scout has not selected sources for this run yet.")
        return
    rows = state.source_rows(ref)
    table = [
        {
            "Key": row.key,
            "Title": row.title,
            "Link": row.url,
            "Year": row.year,
            "Venue": row.venue or "",
            "Kind": row.kind,
            "Why selected": row.reason or "",
            "Evidence": row.evidence,
            "Added by": row.added_by,
        }
        for row in rows
    ]
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        column_config={
            "Link": st.column_config.LinkColumn("Link", display_text="open"),
            "Why selected": st.column_config.TextColumn("Why selected", width="large"),
        },
    )
    sources_list, evidence = state.literature(ref)
    if not (ref.root / "evidence.json").is_file():
        st.caption("No evidence yet: the read step has not run for this run.")
        return
    grouped = data.verified_evidence_by_source(evidence)
    total = sum(len(items) for items in grouped.values())
    with st.expander(f"Evidence: {total} verified quotes from {len(grouped)} sources"):
        titles = {s.key: s.title for s in sources_list}
        for key, items in grouped.items():
            st.markdown(f"**{key}** {common.md_escape(titles.get(key, ''))}")
            for item in items:
                st.markdown(
                    f"- `{item.id}` ({item.kind}): “{common.md_escape(item.quote)}”  \n  "
                    f"{common.md_escape(item.paraphrase)}"
                )


def idea_card(idea: Idea, view: data.IdeasView, status: live.LiveStatus, waiting: list[str] | None) -> None:
    chosen = view.choice is not None and view.choice.idea.id == idea.id
    with st.container(border=True):
        head = f"**{idea.id}. {common.md_escape(idea.title)}**"
        if chosen:
            head += " :green-badge[chosen]"
        if idea.origin != "generated":
            head += f" :blue-badge[{idea.origin.replace('_', ' ')}]"
        st.markdown(head)
        st.markdown(f"**Claim:** {common.md_escape(idea.one_line)}")
        st.markdown(f"**Gap:** {common.md_escape(idea.gap)}")
        with st.expander(f"Evidence for the gap: {', '.join(idea.gap_evidence_ids)}"):
            for evidence_id in idea.gap_evidence_ids:
                item = view.evidence.get(evidence_id)
                if item is None:
                    st.markdown(f"- `{evidence_id}`: not found in the run's evidence")
                else:
                    st.markdown(f"- `{evidence_id}` ({item.source_key}): “{common.md_escape(item.quote)}”")
        novelty = idea.novelty
        if novelty is None:
            st.caption("No novelty check recorded.")
        else:
            label, color = NOVELTY_LABELS.get(novelty.status, (novelty.status, "gray"))
            score = f" · defensibility {novelty.score}/5" if novelty.score is not None else ""
            st.markdown(f"**Novelty check:** :{color}-badge[{label}]{score}")
            st.markdown(common.md_escape(novelty.rationale))
            if novelty.closest_prior:
                st.markdown(
                    "**Closest prior work:**\n"
                    + "\n".join(
                        f"- {key}: {common.md_escape(view.titles.get(key, '(title not archived)'))}"
                        for key in novelty.closest_prior
                    )
                )
            st.caption("Searched: " + "; ".join(f"'{q}'" for q in novelty.queries))
        with st.expander("Method, planned evaluation and risks"):
            st.markdown(f"**Method sketch:** {common.md_escape(idea.method_sketch)}")
            st.markdown(f"**Planned evaluation:** {common.md_escape(idea.planned_evaluation)}")
            st.markdown("**Risks:**\n" + "\n".join(f"- {common.md_escape(r)}" for r in idea.risks))
        if chosen and view.choice is not None:
            st.caption(
                f"Chosen by {view.choice.chosen_by} ({view.choice.method.replace('_', ' ')}): "
                f"{view.choice.reason}"
            )
            for warning in view.choice.warnings:
                st.warning(warning)
        elif view.choice is None:
            can_choose = status.available and waiting is not None and idea.id in waiting
            st.button(
                "Choose this idea",
                key=f"choose_{idea.id}",
                disabled=not can_choose,
                help=None if can_choose else (status.reason or "This run is not waiting for a choice."),
                on_click=_choose if can_choose else None,
                args=(idea.id,) if can_choose else None,
            )


def _choose(idea_id: str) -> None:
    st.session_state["_choose_idea"] = idea_id


def ideas(ref: data.RunRef, status: live.LiveStatus) -> None:
    st.markdown("#### Candidate ideas")
    view = state.ideas(ref)
    if view is None:
        st.info("No ideas yet: the ideate step has not run for this run.")
        return
    waiting: list[str] | None = None
    if view.choice is None and status.available:
        with common.guarded("Asking whether the run waits for a choice", "Reload the page."):
            waiting = live.pending_choice(ref.run_id)
    chosen = st.session_state.pop("_choose_idea", None)
    if chosen and status.available:
        with st.status(f"Continuing with idea {chosen}...", expanded=True) as box:
            try:
                live.choose_idea(ref.run_id, chosen, on_event=lambda e: box.html(common.event_line_html(e)))
            except Exception as exc:  # noqa: BLE001 - shown as a failure with its next step
                box.update(state="error")
                common.failure(
                    "Continuing with the chosen idea", f"{type(exc).__name__}: {exc}", "Choose again."
                )
            else:
                box.update(state="complete")
    if view.choice is None:
        st.info(
            "No idea has been chosen for this run yet."
            + ("" if status.available else " Choosing from the browser needs a live run; see the note above.")
        )
    for idea in view.ideas:
        idea_card(idea, view, status, waiting)


def render() -> None:
    """The page (``ui/pages/research.py`` calls this)."""
    st.title("Research")
    st.caption(
        "First half: from a brief to real papers, verbatim evidence and three ideas checked for novelty."
    )
    status = live.live_status(state.missing_keys())
    brief_form(status)
    st.divider()
    ref = state.current_ref()
    if ref is None:
        common.no_run_selected("its progress, sources and ideas")
        return
    item = run_header(ref)
    stage_table(item)
    with common.guarded("Reading the run's events", "Check events.jsonl of the run."):
        progress(ref)
    with common.guarded("Reading the run's sources", "Check sources.json and evidence.json of the run."):
        sources(ref)
    with common.guarded("Reading the run's ideas", "Check ideas.json and idea.json of the run."):
        ideas(ref, status)
