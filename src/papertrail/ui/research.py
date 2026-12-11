"""Start page (build steps 12 and 12B; SPEC §12). The page has two states (step 12B, C1):

- **No paper is selected**: the form "Start a paper": three examples, the research area, an optional idea of
  one's own, more options folded away, the depth with what it usually takes (medians of past papers, or the
  configured targets when there are none), how the draft is revised, and "Check my brief" / "Start drafting".
- **A paper is selected**: that paper first (its head and progress strip, what stopped it and how to resume,
  the in-progress view with the stages under plain names and their times (C2), the idea cards (C3), the papers
  it rests on); the form is folded into "Start another paper".

Identifiers, the brief as stored, the stages under their internal names and the full activity log are under
Details. Papers are written through :mod:`papertrail.ui.live` and :mod:`papertrail.ui.live_view` (D-093,
D-094).
"""

from __future__ import annotations

import re

import streamlit as st

from papertrail import config
from papertrail.nodes.pick_idea import auto_pick
from papertrail.schemas import Brief, Idea
from papertrail.text import split_sentences
from papertrail.ui import common, data, live, live_view, progress, state, strip, theme, wording
from papertrail.ui.shell import example_to_replay

FIELDS = {
    "area": "brief_area",
    "given_idea": "brief_idea",
    "target_venue": "brief_venue",
    "year_from": "brief_year",
    "constraints": "brief_constraints",
    "mode": "brief_mode",
    "strategy": "brief_strategy",
    "auto": "brief_auto",
}
CHECK_KEY = "brief_check"
START_KEY = "brief_start"
BRIEF_OK = "Your brief is complete."
IDEAS_HEADING = "Ideas"
PAPERS_HEADING = "Papers this draft rests on"
NEW_LABEL = "**What is new:**"
#: The fold that holds the choice of revision: the recommended one is used unless another is picked here.
OTHER_REVISIONS_LABEL = "Advanced: other ways to revise"
CHOSEN_BADGE = "✓ Chosen"
DETAILS_LABEL = f"{wording.DETAILS}: the brief, internal names and the full activity log"
ORIGIN_BADGES = {"user_given": "Your idea", "user_refined": "Your idea, refined"}
_KEY_RE = re.compile(r"\bS\d{2,3}\b")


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
        FIELDS["auto"]: False,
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


def depth_option(text: str) -> str:
    """A depth option as a radio label: the dollar signs escaped, so that two amounts in one label are shown
    as they are and not read as a formula."""
    return text.replace("$", "\\$")


def mode_help() -> str:
    parts = []
    for name, params in config.MODE_PARAMS.items():
        parts.append(
            f"{wording.mode_name(name)}: reads {params.min_sources}-{params.max_sources} papers and revises "
            f"in up to {wording.rounds_text(params.max_revision_rounds)}"
        )
    return "; ".join(parts) + ". Times and costs are measured on past papers when there are any."


def more_options_label() -> str:
    """The folded options with their current values, so that nothing hidden is a surprise."""
    venue = str(st.session_state.get(FIELDS["target_venue"], "")).strip()
    year = str(st.session_state.get(FIELDS["year_from"], "")).strip()
    constraints = [
        line for line in str(st.session_state.get(FIELDS["constraints"], "")).splitlines() if line.strip()
    ]
    parts = [
        f"venue {venue}" if venue else "no venue",
        f"papers from {year}" if year else "papers of any year",
        wording.plural(len(constraints), "constraint"),
    ]
    return f"{wording.MORE_OPTIONS}: {' · '.join(parts)}"


def brief_form(status: live.LiveStatus) -> None:
    _defaults()
    examples: list[data.ExampleBrief] = []
    with common.guarded("Loading the example briefs", "Check the task files in eval/tasks/dev/."):
        examples = data.example_briefs()
    if examples:
        box = st.container(key=theme.EXAMPLES_KEY)
        box.caption("Try an example:")
        columns = box.columns(len(examples))
        for column, example in zip(columns, examples, strict=True):
            column.button(
                example.label,
                key=f"example_{example.meta.task_id}",
                on_click=fill_example,
                args=(example,),
                help=f"Fills the form with: {example.brief.area}",
                width="stretch",
            )
    recommended = wording.recommended_strategy()
    with st.form("brief_form"):
        st.text_area(
            "Research area *",
            key=FIELDS["area"],
            height=70,
            placeholder="e.g. Short-horizon Bitcoin return forecasting with machine learning",
        )
        st.text_area(
            "Your own idea (optional)",
            key=FIELDS["given_idea"],
            height=70,
            help="With an idea of your own, PaperTrail refines it and checks whether it already exists, "
            "instead of proposing new ones.",
        )
        with st.expander(more_options_label()):
            left, right = st.columns(2)
            left.text_input(
                "Target venue (optional)",
                key=FIELDS["target_venue"],
                help="A preference: the search relaxes it, and says so, when it finds too few papers.",
            )
            right.text_input("Papers from year", key=FIELDS["year_from"])
            st.text_area("Constraints (optional, one per line)", key=FIELDS["constraints"], height=68)
        st.radio(
            wording.DEPTH_QUESTION,
            list(config.MODE_PARAMS),
            key=FIELDS["mode"],
            format_func=lambda mode: depth_option(progress.depth_text(state.estimate(mode))),
            help=mode_help(),
        )
        current = st.session_state.get(FIELDS["strategy"], recommended)
        st.markdown(
            f"**{wording.REVISION_QUESTION}** "
            f"{wording.strategy_option(current, recommended=current == recommended)}"
        )
        with st.expander(OTHER_REVISIONS_LABEL, expanded=current != recommended):
            st.radio(
                wording.REVISION_QUESTION,
                list(config.STYLE_STRATEGIES),
                key=FIELDS["strategy"],
                format_func=lambda s: wording.strategy_option(s, recommended=s == recommended),
                label_visibility="collapsed",
            )
        st.checkbox(
            wording.AUTO_PICK_LABEL,
            key=FIELDS["auto"],
            help="PaperTrail then takes the idea with the highest defensibility score, and never one that "
            "may already exist. Without it the paper pauses after the ideas are checked and you choose.",
        )
        st.caption(wording.WHAT_HAPPENS_NEXT)
        check_col, start_col = st.columns(2)
        checked = check_col.form_submit_button(wording.CHECK_BRIEF_LABEL, key=CHECK_KEY)
        started = start_col.form_submit_button(
            wording.START_LABEL,
            key=START_KEY,
            type="primary",
            disabled=not status.available,
            help=status.reason or None,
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
                "**Your brief needs a fix before a paper can start:**\n\n"
                + "\n".join(f"- {common.md_escape(problem)}" for problem in result.problems),
                icon=":material/edit:",
            )
        elif started and status.available and result.brief is not None:
            start_live_run(result.brief)
        else:
            note = (
                f" Press “{wording.START_LABEL}” when you are ready."
                if status.available
                else " A paper cannot be started right now (see the note above)."
            )
            st.success(BRIEF_OK + note, icon=":material/check:")


def start_live_run(brief: Brief) -> None:
    """Create the run and start the pipeline in a worker thread (:meth:`papertrail.ui.live.LiveRunner.
    start_run`), then switch the page to the new paper (session state and URL): the page follows its progress
    there, and a refresh keeps the paper."""
    request = live.StartRequest(
        brief=brief,
        mode=st.session_state[FIELDS["mode"]],
        strategy=st.session_state[FIELDS["strategy"]],
        auto=bool(st.session_state[FIELDS["auto"]]),
    )
    try:
        job = live_view.runner().start_run(request)
    except Exception as exc:  # noqa: BLE001 - shown as a failure with its next step
        common.failure(
            "Starting the paper", f"{type(exc).__name__}: {exc}", "Read the reason, fix it and start again."
        )
        return
    state.request_run(job.run_id)


# =========================================================================== the selected paper
def paper_problems(ref: data.RunRef, item: data.RunSummary, status: live.LiveStatus) -> None:
    """What stopped the paper, why, and how to go on: one box per failed stage with its Resume button, or the
    notice of a paper that stopped without a failed stage."""
    live_now = live_view.running(ref)
    for row in item.failed_stages:
        name = wording.stage_name(row.stage)
        if live_now:  # the action running now is going on after this failure
            st.caption(f":material/history: “{name}” failed in an earlier attempt; the paper goes on.")
            continue
        continuable = not ref.read_only and live_view.is_pipeline_stage(ref, row.stage)
        next_step = (
            live_view.continue_next_step(ref.run_id)
            if continuable
            else data.next_step_for(row.stage, ref.run_id)
        )
        common.failure(name, row.error or "no reason was recorded", next_step)
        if continuable:
            live_view.continue_button(ref, status, key=f"continue_{row.stage}")
    live_view.stopped_run_notice(ref, item, status)


def brief_lines(item: data.RunSummary) -> list[str]:
    lines = [f"**Research area:** {common.md_escape(item.topic)}"]
    if item.given_idea:
        lines.append(f"**Idea given with the brief:** {common.md_escape(item.given_idea)}")
    if item.brief is not None:
        extra = [
            f"target venue {item.brief.target_venue}" if item.brief.target_venue else "no target venue",
            f"papers from {item.brief.year_from}" if item.brief.year_from else "papers of any year",
            *item.brief.constraints,
        ]
        lines.append("**Options:** " + common.md_escape("; ".join(extra)))
    return lines


def details(ref: data.RunRef, item: data.RunSummary) -> None:
    """Under Details: the brief as stored, where the paper is kept, the stages under their internal names
    and the full activity log (the events' own messages, written for the command line)."""
    with st.expander(DETAILS_LABEL):
        for line in brief_lines(item):
            st.markdown(line)
        where = "examples/runs (read-only)" if ref.read_only else "runs"
        st.markdown(
            f"Stored in `{where}/{ref.run_id}` · internal status `{item.status or 'unknown'}` · started "
            f"{wording.utc_time(item.created_at)}" + (f" · task `{item.task_id}`" if item.task_id else "")
        )
        if item.stages:
            st.dataframe(
                [
                    {
                        "Stage": row.stage,
                        "Shown as": wording.stage_name(row.stage),
                        "Status": row.status,
                        "Started (UTC)": row.started_at.strftime("%Y-%m-%d %H:%M:%S")
                        if row.started_at
                        else "",
                        "Seconds": round(row.seconds, 1) if row.seconds is not None else None,
                        "Error": row.error or "",
                    }
                    for row in item.stages
                ],
                hide_index=True,
                width="stretch",
            )
        with common.guarded("Reading the paper's activity log", "Check events.jsonl of the paper's folder."):
            activity_log(ref)


def activity_log(ref: data.RunRef) -> None:
    if live_view.running(ref):
        st.caption("The paper is being written: the log is listed here when it pauses or ends.")
        return
    events = state.events(ref)
    if not events:
        st.caption("The activity log of this paper is empty.")
        return
    compact = st.toggle("Only starts, ends and problems", key="events_compact")
    shown = [e for e in events if e.type != "progress"] if compact else events
    st.caption(
        f"Activity log: {len(events)} entries from {wording.local_time(events[0].ts)} to "
        f"{wording.local_clock(events[-1].ts)} (local time), in the words of the command line."
    )
    blocks = []
    for group in data.group_events(shown):
        head = f"<div style='margin:.5rem 0 .1rem 0;font-weight:700'>{common.esc(group.node)}</div>"
        blocks.append(head + "".join(common.event_line_html(event) for event in group.events))
    with st.container(height=420):
        st.html("".join(blocks))


# =========================================================================== papers
def sources(ref: data.RunRef) -> None:
    if not (ref.root / "sources.json").is_file():
        st.markdown(f"#### {PAPERS_HEADING}")
        st.info("No papers yet. They appear here as soon as the search has chosen them.")
        return
    rows = state.source_rows(ref)
    st.markdown(f"#### {PAPERS_HEADING} ({len(rows)})")
    table = [
        {
            "Title": row.title,
            "Link": row.url,
            "Year": row.year,
            "Venue": row.venue or "",
            "Kind": row.kind,
            "Why it was chosen": row.reason or "",
            "Quotes taken": row.evidence,
            "Found by": "the paper search" if row.added_by == "scout" else "the check of the ideas",
        }
        for row in rows
    ]
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        column_config={
            "Link": st.column_config.LinkColumn("Link", display_text="open"),
            "Why it was chosen": st.column_config.TextColumn("Why it was chosen", width="large"),
        },
    )
    sources_list, evidence = state.literature(ref)
    if not (ref.root / "evidence.json").is_file():
        st.caption("No quotes yet: the papers have not been read.")
        return
    grouped = data.verified_evidence_by_source(evidence)
    total = sum(len(items) for items in grouped.values())
    with st.expander(f"The quotes taken from these papers ({total} quotes from {len(grouped)} papers)"):
        titles = {s.key: s.title for s in sources_list}
        for key, items in grouped.items():
            st.markdown(f"**{common.md_escape(titles.get(key, 'Untitled paper'))}**")
            for item in items:
                st.markdown(
                    f"- “{common.md_escape(item.quote)}”  \n  *In short:* {common.md_escape(item.paraphrase)}"
                )


# =========================================================================== ideas
def choose_blocker(ref: data.RunRef, status: live.LiveStatus, waiting: list[str] | None) -> str | None:
    """Why the "Use this idea" buttons of this paper are off, or None when they work."""
    if ref.read_only:
        return "Example papers are read-only, so their idea cannot be changed."
    if live_view.running(ref):
        return "The paper is being written; it pauses here when it is time to choose."
    if not status.available:
        return status.reason
    if waiting is None:
        return (
            "This paper is not waiting for a choice in this app. If it stopped before the choice, press "
            f"“{live_view.CONTINUE_LABEL}” above to bring the question back."
        )
    return None


def suggestion(view: data.IdeasView) -> tuple[str | None, str]:
    """(the idea the automatic choice would take, why in words). The rule is the pipeline's own
    (:func:`papertrail.nodes.pick_idea.auto_pick`); only the sentence is written here."""
    pick = auto_pick(list(view.ideas))
    if pick.idea_id is None:
        return None, (
            "No idea is suggested: each one may already exist. You can still use one; the paper will then "
            "not claim that the idea is new."
        )
    chosen = next(idea for idea in view.ideas if idea.id == pick.idea_id)
    score = chosen.novelty.score if chosen.novelty is not None else None
    eligible = len(view.ideas) - len(pick.excluded)
    scored = f"the highest defensibility score ({score}/5)" if score else "no lower score than the others"
    among = (
        "of the ideas that do not seem to exist already"
        if pick.excluded and eligible > 1
        else "and is the only idea that does not seem to exist already"
        if pick.excluded
        else "of the ideas"
    )
    return pick.idea_id, f"Suggested because it has {scored} {among}."


def closest_work(idea: Idea, view: data.IdeasView) -> tuple[list[str], dict[str, str]]:
    """(the closest existing work as Markdown links, source key -> how the card refers to it)."""
    links, names = [], {}
    for number, key in enumerate(idea.novelty.closest_prior if idea.novelty else [], start=1):
        title = view.titles.get(key)
        names[key] = f"paper {number}"
        if title is None:
            links.append(f"{number}. a paper whose title was not kept")
            continue
        url = view.urls.get(key)
        shown = common.md_escape(title)
        links.append(f"{number}. [{shown}]({url})" if url else f"{number}. {shown}")
    return links, names


def with_paper_names(text: str, names: dict[str, str], view: data.IdeasView) -> str:
    """A rationale with its source keys replaced by "paper n" (the card's own list) or the paper's title."""

    def name(match: re.Match[str]) -> str:
        key = match.group(0)
        if key in names:
            return names[key]
        title = view.titles.get(key)
        return f"“{title}”" if title else key

    return _KEY_RE.sub(name, text)


def idea_card(
    idea: Idea,
    view: data.IdeasView,
    ref: data.RunRef,
    blocker: str | None,
    waiting: list[str] | None,
    suggested: tuple[str | None, str],
) -> None:
    chosen = view.choice is not None and view.choice.idea.id == idea.id
    is_suggested = suggested[0] == idea.id
    with st.container(border=True):
        head = f"**{wording.idea_name(idea.id)}: {common.md_escape(idea.title)}**"
        if chosen:
            head += f" :green-badge[{CHOSEN_BADGE}]"
        if is_suggested:
            head += f" :blue-badge[★ {wording.SUGGESTED_BADGE}]"
        if idea.origin in ORIGIN_BADGES:
            head += f" :gray-badge[{ORIGIN_BADGES[idea.origin]}]"
        st.markdown(head)
        st.markdown(common.md_escape(idea.one_line))
        st.markdown(f"{NEW_LABEL} {common.md_escape(data.without_evidence_ids(idea.gap))}")
        novelty = idea.novelty
        links, names = closest_work(idea, view)
        if links:
            st.markdown("**Closest existing work:**\n" + "\n".join(links))
        rationale = ""
        if novelty is None:
            st.caption("This idea was not checked against existing work.")
        else:
            label, color = wording.novelty_label(novelty.status)
            score = f" {novelty.score}/5" if novelty.score is not None else " no score"
            rationale = with_paper_names(novelty.rationale, names, view)
            rationale = rationale[:1].upper() + rationale[1:]
            first = (split_sentences(rationale) or [rationale])[0]
            st.markdown(f"**How defensible is it?{score}** :{color}-badge[{label}] {common.md_escape(first)}")
        if is_suggested:
            st.caption(suggested[1])
        if chosen and view.choice is not None:
            who = (
                "PaperTrail picked this idea for you."
                if view.choice.chosen_by == "auto"
                else "You chose this idea."
            )
            st.caption(f"{who} The paper is written about it.")
            if view.choice.novelty_claim_forbidden:
                st.warning(
                    "This idea may already exist, so the paper does not claim that it is new.",
                    icon=":material/warning:",
                )
        elif view.choice is None:
            can_choose = blocker is None and waiting is not None and idea.id in waiting
            why_not = blocker or "This idea is not one of those the paper is waiting for."
            st.button(
                wording.USE_IDEA_LABEL,
                key=f"choose_{idea.id}",
                type="primary" if can_choose and (is_suggested or suggested[0] is None) else "secondary",
                disabled=not can_choose,
                help="The paper goes on with this idea: plan, first draft, source check, revision."
                if can_choose
                else why_not,
                on_click=live_view.ask if can_choose else None,
                args=("choose", ref.run_id, idea.id) if can_choose else None,
            )
            if not can_choose:
                st.caption(f"Cannot be used now: {why_not}")
        with st.expander(
            f"{wording.idea_name(idea.id)}: method, planned evaluation, risks and the full check"
        ):
            st.markdown(f"**Method:** {common.md_escape(idea.method_sketch)}")
            st.markdown(f"**Planned evaluation:** {common.md_escape(idea.planned_evaluation)}")
            st.markdown("**Risks:**\n" + "\n".join(f"- {common.md_escape(r)}" for r in idea.risks))
            if novelty is not None:
                st.markdown(f"**The check against existing work, in full:** {common.md_escape(rationale)}")
                st.caption("Searched for: " + "; ".join(f"“{q}”" for q in novelty.queries))
            st.markdown("**Quotes behind “what is new”:**")
            for evidence_id in idea.gap_evidence_ids:
                item = view.evidence.get(evidence_id)
                if item is None:
                    st.markdown(f"- `{evidence_id}`: not found among this paper's quotes")
                else:
                    st.markdown(f"- “{common.md_escape(item.quote)}” (`{evidence_id}`, `{item.source_key}`)")
            if chosen and view.choice is not None:
                st.caption(
                    f"Recorded choice: by {view.choice.chosen_by} ({view.choice.method}); "
                    f"{view.choice.reason}"
                )
                for warning in view.choice.warnings:
                    st.caption(f"Recorded warning: {warning}")


def ideas(ref: data.RunRef, status: live.LiveStatus) -> None:
    st.subheader(IDEAS_HEADING, anchor=progress.IDEAS_ANCHOR)
    view = state.ideas(ref)
    if view is None:
        st.info("No ideas yet. They appear here once the papers are read and the ideas are proposed.")
        return
    waiting = live_view.runner().pending_choice(ref.run_id) if view.choice is None else None
    blocker = choose_blocker(ref, status, waiting)
    suggested = suggestion(view)
    if view.choice is None and waiting is not None:
        st.info(
            "**The paper is waiting for you.** Read the ideas below (what is new, the closest existing "
            f"work, how defensible each one is) and press **{wording.USE_IDEA_LABEL}** on one of them; "
            "the paper is then written about it.",
            icon=":material/pause_circle:",
        )
    elif view.choice is None:
        st.info("No idea has been chosen for this paper yet." + (f" {blocker}" if blocker else ""))
    if suggested[0] is None and view.choice is None:
        st.caption(suggested[1])
    for idea in view.ideas:
        idea_card(idea, view, ref, blocker, waiting, suggested)


# =========================================================================== the page
OPEN_EXAMPLE_KEY = "open_example"
OPEN_EXAMPLE_LABEL = "Open an example paper"


def open_example() -> None:
    """A first visit's shortest way in: one button that opens a finished example paper (nothing is written
    and nothing is paid). Not drawn when no example paper is installed."""
    try:
        example = example_to_replay()
    except Exception:  # noqa: BLE001 - the form below still works; the sidebar reports why the list failed
        example = None
    if example is None:
        return
    left, right = st.container(key=theme.WELCOME_KEY).columns([5, 2], vertical_alignment="center")
    left.markdown(
        "**First visit?** Open a finished example to see what you get: the draft, the source behind each "
        "cited sentence, and every edit of the revision with the reason it was kept or rejected."
    )
    right.button(
        OPEN_EXAMPLE_LABEL,
        key=OPEN_EXAMPLE_KEY,
        on_click=state.select_run,
        args=(example,),
        help="Shows an example paper that comes with PaperTrail on every page. It is read-only.",
        width="stretch",
    )


def start_state(status: live.LiveStatus) -> None:
    """No paper is selected: the five steps, a finished example to open, and the form."""
    st.subheader(wording.START_HEADING)
    st.caption(
        "Give a research area. PaperTrail finds real papers, proposes ideas, writes a first draft in "
        "which every cited sentence is checked against its source, revises it and shows you the evidence."
    )
    theme.trail()
    open_example()
    brief_form(status)


def paper_state(ref: data.RunRef, status: live.LiveStatus) -> None:
    """A paper is selected: the paper first, the form folded away."""
    item = strip.header(ref, page="research")
    if item.problem:
        return
    if ref.read_only:
        st.caption("This is an example paper that comes with PaperTrail: you can read it, not change it.")
    live_slot = st.container()  # the in-progress view goes here, under the head (live_view.panel)
    live_now = live_view.running(ref)
    paper_problems(ref, item, status)
    if not live_now:
        with common.guarded("Listing the paper's steps", "Reload the page."):
            live_view.stages(ref, item, state.paper_progress(ref))
    with common.guarded("Reading the paper's ideas", "Check ideas.json and idea.json of the paper's folder."):
        ideas(ref, status)
    with common.guarded("Reading the paper's sources", "Check sources.json and evidence.json of the paper."):
        sources(ref)
    with st.expander(wording.START_ANOTHER):
        brief_form(status)
    with common.guarded("Reading the paper's record", "Check manifest.json of the paper's folder."):
        details(ref, item)
    live_view.panel(ref, live_slot, drawn_live=live_now)  # last: follows a running action, then reruns


def render() -> None:
    """The page (``ui/pages/research.py`` calls this)."""
    st.title(wording.PAGE_START)
    ref = state.current_ref()
    live_view.handle_request(ref, on_research_page=True)  # a "Use this idea" or Resume click starts here
    status = live_view.status()
    if ref is None:
        start_state(status)
    else:
        paper_state(ref, status)
