"""Where a paper stands (build step 12B, part B): the five steps of the progress strip, their states, and the
sentence that says what comes next. Everything is computed from the run archive, so a refresh, another
browser or a restart of the app shows the same strip. Nothing here imports Streamlit, writes, or calls a
model; :mod:`papertrail.ui.strip` draws what this module returns.

The five steps and what makes each one done:

1. **Brief**: the paper exists and its brief was checked (the intake stage is not running or failed).
2. **Papers & idea**: an idea is chosen (``idea.json``). Stages: scout, read, ideate, pick_idea.
3. **First draft**: the checked first draft exists (``versions/v0.json``). Stages: plan, draft, verify.
4. **Revision**: the paper's revision finished (its loop report says done). Stage: ``style_loop/<chain>``.
5. **Evaluation & export**: the paper is exported (``final.md``) and every text of the first draft and of
   the final version has a detector score. An example paper is read-only, so it is done once exported.

The first step that is not done is the current one; later steps are "not started". The current step is
"failed" when one of its stages failed (or the paper stopped with a problem), "waiting for you" when it needs
a person (ideas without a choice, a paused paper, texts to scan), "in progress" while the record says the
paper is running, and "not started" otherwise.

A paper made step by step with the command line has no ``pipeline.json``: its manifest status only describes
the last command, so the strip of such a paper is read from its files and stage records alone.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from papertrail import config, scans
from papertrail.graph import PIPELINE_FILE, read_pipeline
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import chain_stage
from papertrail.store import ArchiveError
from papertrail.ui import data, wording

PAGE_START = "research"
PAGE_DRAFT = "draft"
PAGE_EVALUATION = "evaluation"
PAGE_HISTORY = "runs"
#: The page a finished step opens.
STEP_PAGES = (PAGE_START, PAGE_START, PAGE_DRAFT, PAGE_DRAFT, PAGE_EVALUATION)
#: The stages behind each step (step 4's stage depends on the paper: :attr:`Facts.revision_stages`).
STEP_STAGES: dict[int, tuple[str, ...]] = {
    1: ("intake",),
    2: ("scout", "read", "ideate", "pick_idea"),
    3: ("plan", "draft", "verify"),
    5: ("finalize",),
}
#: What the paper is doing while a stage runs (after "Next: ").
STAGE_DOING: dict[str, str] = {
    "intake": "the brief is being checked",
    "scout": "papers are being found",
    "read": "the papers are being read for evidence",
    "ideate": "ideas are being proposed and checked for novelty",
    "pick_idea": "the idea is being chosen",
    "plan": "the paper is being planned",
    "draft": "the first draft is being written",
    "verify": "every cited sentence is being checked against its source",
    "finalize": "the paper is being finished",
}
REVISION_DOING = "the draft is being revised"
IDEAS_ANCHOR = "ideas"


# =========================================================================== facts from the archive
@dataclass(frozen=True)
class Facts:
    """What the archive says about a paper, as far as the strip needs it."""

    pipeline: bool = False  # made by the app or by `papertrail run` (it has a pipeline.json)
    status: str | None = None  # RunManifest.status
    stages: Mapping[str, str] = field(default_factory=dict)  # stage -> its latest state
    idea_count: int = 0
    idea_chosen: bool = False
    has_draft: bool = False
    revision_stages: tuple[str, ...] = ()
    revision_done: bool = False
    revision_failed: bool = False
    finalized: bool = False
    read_only: bool = False
    scans_total: int | None = None  # texts to scan (the same text counted once); None: not known
    scans_done: int | None = None
    scores_recorded: bool = False  # the paper carries its detector scores already (a person's edit)
    mode: str | None = None
    elapsed_s: float = 0.0  # time of the recorded stages so far
    running_since: datetime | None = None  # start of the stage that is running now

    @property
    def exportable(self) -> bool:
        """The paper can be read, scanned and downloaded: exported, or (a paper made step by step) revised."""
        return self.finalized or (not self.pipeline and self.revision_done)

    @property
    def scans_complete(self) -> bool:
        if self.scores_recorded:
            return True
        return self.scans_total is not None and self.scans_done == self.scans_total

    @property
    def live_status(self) -> str | None:
        """The manifest status when it describes the whole paper: a pipeline paper that is not finished."""
        return self.status if self.pipeline and not self.finalized else None


def _pipeline_chain(store_pipeline: Mapping[str, object]) -> str | None:
    settings = store_pipeline.get("settings")
    if not isinstance(settings, Mapping):
        return None
    chain = settings.get("chain") or settings.get("strategy")
    return str(chain) if chain else None


def scan_counts(ref: data.RunRef) -> tuple[int | None, int | None]:
    """(texts to scan, texts with a score of their current text) for the first draft and the final version; a
    text that repeats an earlier one counts once. (None, None) when the texts cannot be listed."""
    try:
        store = ref.store()
        selection = scans.select_units(store, scans.DEFAULT_VERSIONS)
        statuses = scans.unit_statuses(store, selection.units_to_scan)
    except (scans.ScanError, ArchiveError, OSError, ValueError):
        return None, None
    return len(statuses), sum(1 for status in statuses if status.state == "scanned")


def read_facts(ref: data.RunRef, summary: data.RunSummary | None = None) -> Facts:
    """The facts of a paper, read from its folder."""
    item = summary or data.run_summary(ref)
    store = ref.store()
    root = ref.root
    try:
        chain = _pipeline_chain(read_pipeline(store))
        pipeline = store.exists(PIPELINE_FILE)
    except (OSError, ValueError, ArchiveError):
        chain, pipeline = None, False
    stages = {row.stage: row.status for row in item.stages}
    reports, _problems = data.loop_reports(store)
    if pipeline and chain:
        names: tuple[str, ...] = (chain,)
    else:
        names = tuple(c for c in config.STYLE_STRATEGIES if c in reports or chain_stage(c) in stages)
    revision_stages = tuple(chain_stage(name) for name in names)
    done = any(name in reports and reports[name].status == "done" for name in names)
    failed = not done and any(
        (name in reports and reports[name].status == "failed") or stages.get(chain_stage(name)) == "failed"
        for name in names
    )
    idea_count = 0
    if (root / run_data.IDEAS_FILE).is_file():
        try:
            idea_count = len(run_data.run_ideas(store))
        except (OSError, ValueError, ArchiveError):
            idea_count = 0
    has_draft = item.has_v0
    total, scanned = scan_counts(ref) if has_draft else (None, None)
    running = [row for row in item.stages if row.status == "running" and row.started_at is not None]
    return Facts(
        pipeline=pipeline,
        status=item.status,
        stages=stages,
        idea_count=idea_count,
        idea_chosen=(root / run_data.IDEA_FILE).is_file(),
        has_draft=has_draft,
        revision_stages=revision_stages,
        revision_done=done,
        revision_failed=failed,
        finalized=item.has_final_md,
        read_only=ref.read_only,
        scans_total=total,
        scans_done=scanned,
        scores_recorded=(root / data.PERSON_EDIT_RECORD).is_file(),
        mode=item.mode,
        elapsed_s=sum(row.seconds or 0.0 for row in item.stages if row.status == "done"),
        running_since=max((row.started_at for row in running if row.started_at), default=None),
    )


# =========================================================================== the five steps
@dataclass(frozen=True)
class Step:
    number: int
    title: str
    state: str  # wording.STATE_*
    page: str  # the page key a finished step opens


@dataclass(frozen=True)
class Progress:
    """The strip of one paper: five steps, the number of the current one (None: all done) and the facts."""

    steps: tuple[Step, ...]
    current: int | None
    facts: Facts

    def step(self, number: int) -> Step:
        return self.steps[number - 1]

    @property
    def state(self) -> str:
        return wording.STATE_DONE if self.current is None else self.step(self.current).state

    def stage_now(self) -> str | None:
        """The stage of the current step that is running, else the first one that is not done."""
        if self.current is None:
            return None
        stages = self.facts.revision_stages if self.current == 4 else STEP_STAGES[self.current]
        running = [s for s in stages if self.facts.stages.get(s) == "running"]
        if running:
            return running[-1]
        return next((s for s in stages if self.facts.stages.get(s) != "done"), None)

    def failed_stage(self) -> str | None:
        if self.current is None:
            return None
        stages = self.facts.revision_stages if self.current == 4 else STEP_STAGES[self.current]
        return next((s for s in stages if self.facts.stages.get(s) == "failed"), None)


def stages_of(facts: Facts, number: int) -> tuple[str, ...]:
    return facts.revision_stages if number == 4 else STEP_STAGES[number]


def derive(facts: Facts) -> Progress:
    """The five steps of a paper with these facts (module docstring)."""
    done = {
        1: facts.stages.get("intake") not in ("running", "failed"),
        2: facts.idea_chosen,
        3: facts.has_draft,
        4: facts.revision_done,
        5: facts.exportable and (facts.read_only or facts.scans_complete),
    }
    for number in (4, 3, 2):  # a later result implies the earlier steps
        if done[number]:
            for earlier in range(1, number):
                done[earlier] = True
    current = next((number for number in range(1, 6) if not done[number]), None)
    for number in range(1, 6):  # nothing after the current step is "done" on the strip
        if current is not None and number > current:
            done[number] = False
    states: dict[int, str] = {}
    for number in range(1, 6):
        if done[number]:
            states[number] = wording.STATE_DONE
        elif number != current:
            states[number] = wording.STATE_TODO
        else:
            states[number] = _current_state(facts, number)
    steps = tuple(
        Step(number, wording.STEP_TITLES[number - 1], states[number], STEP_PAGES[number - 1])
        for number in range(1, 6)
    )
    return Progress(steps, current, facts)


def _current_state(facts: Facts, number: int) -> str:
    live = facts.live_status
    failed_here = any(facts.stages.get(stage) == "failed" for stage in stages_of(facts, number))
    if number == 4 and facts.revision_failed:
        failed_here = True
    if failed_here or live == "failed":
        return wording.STATE_FAILED
    if number == 5 and facts.exportable:
        return wording.STATE_WAITING  # texts to scan, the paper to download
    if number == 2 and facts.idea_count and not facts.idea_chosen and live != "running":
        return wording.STATE_WAITING  # the ideas are there: a person chooses
    if live in ("running", "created"):
        return wording.STATE_ACTIVE
    if live == "interrupted":
        return wording.STATE_WAITING
    return wording.STATE_TODO


def compute(ref: data.RunRef, summary: data.RunSummary | None = None) -> Progress:
    return derive(read_facts(ref, summary))


# =========================================================================== what comes next
@dataclass(frozen=True)
class Hint:
    """What only the running app knows (never cached, never read from the archive)."""

    running_here: bool = False  # this app runs the paper right now
    remaining: str | None = None  # "about 1 min left, based on 3 past papers"


@dataclass(frozen=True)
class Guide:
    """The line under the strip: the sentence, and at most one action (a button that opens ``page``, or a
    link to ``anchor`` on the page that is shown)."""

    text: str
    label: str | None = None
    page: str | None = None
    anchor: str | None = None


def _go(text: str, label: str, target: str, page: str, anchor: str | None = None) -> Guide:
    """A guide whose action opens ``target``; on that page itself it points to ``anchor`` or has no action."""
    if target != page:
        return Guide(text, label, target)
    return Guide(text, label, None, anchor) if anchor else Guide(text)


def _scan_text(facts: Facts) -> str:
    if facts.scans_total is None:
        return "its texts have not been listed for scanning"
    return f"{facts.scans_done} of {facts.scans_total} texts scanned"


def guide(progress: Progress, *, page: str, hint: Hint | None = None) -> Guide:
    """What comes next for the paper, as seen from ``page``."""
    hint = hint or Hint()
    facts = progress.facts
    number = progress.current
    if number is None:
        return _finished(facts, page)
    state = progress.step(number).state
    if state == wording.STATE_FAILED:
        stage = progress.failed_stage() or progress.stage_now()
        what = wording.stage_name(stage) if stage else wording.STEP_TITLES[number - 1]
        return _go(
            f"“{what}” stopped with a problem. The reason and the way on are on the "
            f"{wording.PAGE_START} page.",
            "See what happened",
            PAGE_START,
            page,
        )
    if state == wording.STATE_ACTIVE:
        stage = progress.stage_now()
        doing = REVISION_DOING if number == 4 else STAGE_DOING.get(stage or "", "the paper is being made")
        if not hint.running_here:
            return _go(
                f"The record says {doing}, but this app is not running the paper (the app was restarted, "
                "or another program runs it).",
                wording.RESUME_LABEL,
                PAGE_START,
                page,
            )
        left = f" ({hint.remaining})" if hint.remaining else ""
        text = f"Next: {doing}{left}. {wording.LEAVE_NOTE}"
        if number == 4 and facts.has_draft:
            return _go(text, "Read the draft", PAGE_DRAFT, page)
        return _go(text, "Watch the progress", PAGE_START, page)
    if state == wording.STATE_WAITING and number == 2 and facts.idea_count and not facts.idea_chosen:
        if facts.idea_count == 1:
            what = "look at the idea and confirm it"
        else:
            what = f"choose one of the {facts.idea_count} ideas"
        return _go(
            f"Next: {what}. The paper goes on as soon as you do.",
            "Choose an idea",
            PAGE_START,
            page,
            IDEAS_ANCHOR,
        )
    if state == wording.STATE_WAITING and number == 5:
        return _ready(facts, page)
    if state == wording.STATE_WAITING:
        return _go(
            "This paper was paused before it was finished. Resume it and it goes on from where it stopped; "
            "nothing that is done is paid for again.",
            wording.RESUME_LABEL,
            PAGE_START,
            page,
        )
    return _not_started(facts, number, page)


def _ready(facts: Facts, page: str) -> Guide:
    """Step 5 waits for a person: the paper is there; its texts are not all scanned."""
    scanned = _scan_text(facts)
    if page == PAGE_EVALUATION:
        return Guide(f"The paper is ready. Next: scan its texts below ({scanned}), then download it.")
    if page == PAGE_DRAFT:
        return Guide(
            f"The paper is ready. Next: scan its texts for the outside detector ({scanned}).",
            "Scan the texts",
            PAGE_EVALUATION,
        )
    if page == PAGE_HISTORY:  # the page's own Download button is the main action here
        return Guide(f"The paper is ready ({scanned}). Download it below.")
    return Guide(
        f"The paper is ready. Next: see what the revision changed, then scan its texts ({scanned}) and "
        "download it.",
        "See what changed",
        PAGE_DRAFT,
    )


def _finished(facts: Facts, page: str) -> Guide:
    what = "This example paper is finished" if facts.read_only else "This paper is finished"
    if page == PAGE_DRAFT:
        text = f"{what}. Next: see what an outside detector says."
        return Guide(text, "See the evaluation", PAGE_EVALUATION)
    if page == PAGE_EVALUATION:
        return Guide(f"{what}. Next: download it.", "Download the paper", PAGE_HISTORY)
    if page == PAGE_HISTORY:  # the page's own Download button is the main action here
        return Guide(f"{what}. Download it below.")
    text = f"{what}. Next: read it with its sources and see what the revision changed."
    return Guide(text, "Read the draft", PAGE_DRAFT)


def _not_started(facts: Facts, number: int, page: str) -> Guide:
    title = wording.STEP_TITLES[number - 1]
    if number >= 4 and facts.has_draft:
        return _go(
            f"The first draft is ready; “{title}” has not started. Read the draft with its sources.",
            "Read the draft",
            PAGE_DRAFT,
            page,
        )
    if facts.pipeline:
        return _go(
            f"“{title}” has not started and the paper is not running. Resume it on the {wording.PAGE_START} "
            "page.",
            wording.RESUME_LABEL,
            PAGE_START,
            page,
        )
    return Guide(f"“{title}” has not started. This paper was made step by step outside the app.")


# =========================================================================== estimates from past papers
@dataclass(frozen=True)
class Estimate:
    """What past papers of one depth took: the medians over ``papers`` finished papers (0: none yet)."""

    mode: str
    papers: int
    seconds: float | None
    cost_usd: float | None

    @property
    def known(self) -> bool:
        return self.papers > 0 and self.seconds is not None and self.cost_usd is not None

    @property
    def basis(self) -> str:
        return f"based on {wording.plural(self.papers, 'past run')}"


def estimate(summaries: Iterable[data.RunSummary], mode: str) -> Estimate:
    """Median time and cost of the finished papers of ``mode`` among ``summaries`` (papers the pipeline made
    from start to export: they have a ``final.md``, a recorded duration and a recorded cost). A paper made
    again from the cache took seconds and cost nothing. That is not what a new paper takes, so it is left
    out."""
    past = [
        item
        for item in summaries
        if item.mode == mode
        and not item.from_cache
        and item.status == "completed"
        and item.has_final_md
        and item.duration_s is not None
        and item.cost_usd is not None
    ]
    if not past:
        return Estimate(mode, 0, None, None)
    return Estimate(
        mode,
        len(past),
        statistics.median(item.duration_s for item in past if item.duration_s is not None),
        statistics.median(item.cost_usd for item in past if item.cost_usd is not None),
    )


def depth_text(est: Estimate) -> str:
    """One option of the depth choice on the Start page. With past papers: their medians and how many there
    were. Without: only the configured targets and the spending limit, never an invented figure."""
    params = config.mode_params(est.mode)
    name = wording.mode_name(est.mode)
    if est.known and est.seconds is not None and est.cost_usd is not None:
        return (
            f"{name}: usually {wording.minutes_text(est.seconds)} and {wording.money(est.cost_usd)} "
            f"({est.basis})"
        )
    return (
        f"{name}: target at most {params.target_minutes:g} min and ${params.target_cost_usd:.2f} (no past "
        f"runs to measure yet; spending stops at ${config.run_budget_usd():.2f} per paper)"
    )


def elapsed_seconds(facts: Facts, now: datetime | None = None) -> float:
    """Time the paper's stages took so far, the running stage included."""
    extra = 0.0
    if facts.running_since is not None:
        extra = max(0.0, ((now or datetime.now(UTC)) - facts.running_since).total_seconds())
    return facts.elapsed_s + extra


def remaining_after(elapsed_s: float, est: Estimate) -> str | None:
    """ "about 1 min left, based on 3 past runs" for a paper that has taken ``elapsed_s`` seconds, or None
    when there is no past paper to go by."""
    if not est.known or est.seconds is None:
        return None
    left = est.seconds - elapsed_s
    if left <= 0:
        return f"taking longer than usual, which is {wording.minutes_text(est.seconds)}, {est.basis}"
    return f"{wording.minutes_text(left)} left, {est.basis}"


def remaining_text(facts: Facts, est: Estimate, now: datetime | None = None) -> str | None:
    return remaining_after(elapsed_seconds(facts, now), est)


def rows_elapsed(rows: Sequence[data.StageRow], now: datetime | None = None) -> float:
    """Time the stages took so far, the one that is running included (from the manifest's stage records)."""
    moment = now or datetime.now(UTC)
    total = 0.0
    for row in rows:
        if row.status == "done":
            total += row.seconds or 0.0
        elif row.status == "running" and row.started_at is not None:
            total += max(0.0, (moment - row.started_at).total_seconds())
    return total


def stage_order(facts: Facts) -> Sequence[str]:
    """The paper's stages in the order they run (the in-progress view lists them)."""
    return (*STEP_STAGES[1], *STEP_STAGES[2], *STEP_STAGES[3], *facts.revision_stages, *STEP_STAGES[5])


def stage_lines(
    rows: Sequence[data.StageRow],
    order: Sequence[str],
    *,
    waiting_idea: bool,
    running_here: bool,
    now_line: str | None = None,
    now: datetime | None = None,
) -> list[str]:
    """The in-progress view (step 12B, C2): one Markdown line per stage, under its plain name, with a symbol
    and words for its state and the time it took (or has taken so far). ``now_line``: what is being done
    right now, shown under the stage that runs. ``waiting_idea``: the paper waits for a person to choose an
    idea. ``running_here``: this app is writing the paper (a stage the record calls running is only counted
    up then)."""
    by_stage = {row.stage: row for row in rows}
    moment = now or datetime.now(UTC)
    lines: list[str] = []
    for stage in order:
        row = by_stage.get(stage)
        name = wording.stage_name(stage)
        if row is None:
            if stage == "pick_idea" and waiting_idea:
                lines.append(f"! **{wording.WAITING_FOR_IDEA}**")
            else:
                lines.append(f"○ {name}")
        elif row.status == "done":
            lines.append(f"✓ {name} · {wording.duration(row.seconds)}")
        elif row.status == "failed":
            lines.append(f"✕ **{name}** · stopped with a problem")
        elif running_here:
            spent = max(0.0, (moment - row.started_at).total_seconds()) if row.started_at else None
            lines.append(f"● **{name}** · {wording.duration(spent)} so far")
            if now_line:
                lines.append(f"&nbsp;&nbsp;&nbsp;↳ {now_line}")
        else:
            since = f"started at {wording.local_clock(row.started_at)}" if row.started_at else "started"
            lines.append(f"● {name} · {since}; not being written in this app now")
    return lines


__all__ = [
    "IDEAS_ANCHOR",
    "PAGE_DRAFT",
    "PAGE_EVALUATION",
    "PAGE_HISTORY",
    "PAGE_START",
    "STEP_PAGES",
    "STEP_STAGES",
    "Estimate",
    "Facts",
    "Guide",
    "Hint",
    "Progress",
    "Step",
    "compute",
    "depth_text",
    "derive",
    "elapsed_seconds",
    "estimate",
    "guide",
    "read_facts",
    "remaining_after",
    "remaining_text",
    "rows_elapsed",
    "scan_counts",
    "stage_lines",
    "stage_order",
    "stages_of",
]
