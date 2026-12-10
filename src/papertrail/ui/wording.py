"""The words of the interface (build step 12B, part A): the one place that turns a code-level term into what a
person reads.

Page names, button labels, the names of the revision methods, version labels, stage names, the reasons an edit
was rejected, the reasons a revision stopped, verdicts, the six symptom classes and local times all come from
here. The pages never put a raw code into a sentence themselves: they call :func:`reason_text`,
:func:`stop_text`, :func:`version_label` and the others. A code this module has no wording for is shown as it
is (never dropped, never replaced by a guess), so a new code in the pipeline shows up on the page instead of
disappearing; ``tests/test_ui_wording.py`` enumerates the codes the pipeline can produce and fails when one
has no wording.

Nothing here imports Streamlit, reads an archive or calls a model.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from papertrail import config
from papertrail.schemas import SECTION_TITLES

# =========================================================================== pages and fixed labels
PAGE_START = "Start"
PAGE_DRAFT = "Draft & Revise"
PAGE_EVALUATION = "Evaluation"
PAGE_HISTORY = "History & export"
#: Page key (as in ``shell.PAGE_FILES``) -> the name in the navigation and in the page title.
PAGE_TITLES = {
    "research": PAGE_START,
    "draft": PAGE_DRAFT,
    "evaluation": PAGE_EVALUATION,
    "runs": PAGE_HISTORY,
}

START_HEADING = "Start a paper"
START_ANOTHER = "Start another paper"
START_LABEL = "Start drafting"
CHECK_BRIEF_LABEL = "Check my brief"
AUTO_PICK_LABEL = "Let PaperTrail pick the idea for me"
REVISION_QUESTION = "How should the draft be revised?"
DEPTH_QUESTION = "Depth"
MORE_OPTIONS = "More options"
WHAT_HAPPENS_NEXT = (
    "What happens next: find papers → propose 3 ideas (you choose) → write a checked first draft → revise "
    "→ show the evidence"
)
RESUME_LABEL = "Resume this paper"
RESUME_PICK_LABEL = "Resume and let me choose the idea"
USE_IDEA_LABEL = "Use this idea"
SUGGESTED_BADGE = "Suggested"
LEAVE_NOTE = "You can leave this page. The paper keeps its place."
DETAILS = "Details"

TAB_READ = "Read & check sources"
TAB_CHANGED = "What changed"
TAB_SCORE = "AI-style score"
TAB_EDIT = "Edit it yourself"
VIEW_SIDE_BY_SIDE = "Side by side"
VIEW_INLINE = "Inline"
FILTER_ALL = "All"
FILTER_CHANGED = "Changed only"
FILTER_REJECTED = "Rejected edits"
COPY_PAIR_LABEL = "Copy this before/after as Markdown"
AGENT_DETAILS_LABEL = "Details: what the agent did, step by step"
STYLE_SCORE_NAME = "AI-style score"
STYLE_SCORE_NOTE = (
    "AI-style score: flagged patterns per 1,000 words. Lower is better. This is our own diagnostic, not an "
    "AI detector."
)

DETECTOR_HEADING = "What an outside detector says"
DETECTOR_CAUTION = "A detector score is one signal, not a verdict. Short sections give unstable scores."
MAIN_RESULT = "Main result: GPTZero's AI probability for the whole paper"
TEXTS_TO_SCAN = "Texts to scan"
SCAN_HEADING = "Scan the texts"
SCAN_CONTINUE = "Continue scanning"
SCAN_START = "Start scanning"
SCAN_SAVE_NEXT = "Save and next"
SCAN_SKIP = "Skip for now"
SCAN_STEPS = (
    "1. Paste it into GPTZero in your browser.   2. Type the three numbers.   3. Drop the screenshot here."
)
BASELINE_HEADING = "Compared with a plain model (baseline)"
READERS_HEADING = "What readers said"

NO_KEY_TEXT = "No API key found. You can still replay the example papers."
REPLAY_EXAMPLE_LABEL = "Replay an example paper"
REPLAY_NOTE = (
    "A replay shows a stored paper being made again, step by step, from its saved record. It calls no model "
    "and costs nothing."
)
OPEN_LABEL = "Open"
REPLAY_LABEL = "Replay"
DOWNLOAD_LABEL = "Download"
LAST_ACTION_PREFIX = "Details: the last action in this app."

# =========================================================================== revision methods
FIRST_DRAFT = "First draft"
FIRST_DRAFT_CHECKED = "First draft (checked)"
#: Strategy code (``DraftVersion.strategy`` / a chain's strategy) -> the name of the revision method.
STRATEGY_NAMES: dict[str, str] = {
    "O": "Targeted edits",
    "H": "Humanizer agent",
    "R": "Full rewrite",
    "G": "Generic rewrite (control)",
    "human_edit": "Your edit",
    "draft": FIRST_DRAFT,
    "repair": FIRST_DRAFT,
}
#: What each pipeline strategy does, for the choice on the Start page.
STRATEGY_OPTIONS: dict[str, str] = {
    "O": "Targeted edits: fix only the flagged phrases. Fast; changes little.",
    "H": "Humanizer agent: rewrites each section and may add cited details. Slower.",
    "R": "Full rewrite: rewrites every paragraph from its claims, guided by human-written examples.",
}
RECOMMENDED = "(recommended)"
HUMAN_CHAIN = "human"
V0_ID = "v0"
_VERSION_RE = re.compile(r"(?P<chain>.+)-v(?P<round>[1-9]\d*)")


def strategy_name(code: str | None) -> str:
    """The name of a revision method; an unknown code is shown as it is."""
    if not code:
        return "unknown method"
    return STRATEGY_NAMES.get(code, code)


def strategy_option(code: str, *, recommended: bool = False) -> str:
    """One option of the "How should the draft be revised?" choice. ``recommended`` marks the configured
    default (``config.DEFAULT_STYLE_STRATEGY``, decided at the freeze; never hard-coded here)."""
    text = STRATEGY_OPTIONS.get(code, strategy_name(code))
    if not recommended:
        return text
    name, _, rest = text.partition(":")
    return f"{name} {RECOMMENDED}:{rest}" if rest else f"{text} {RECOMMENDED}"


def recommended_strategy() -> str:
    return config.DEFAULT_STYLE_STRATEGY


def version_label(
    version_id: str,
    *,
    strategy: str | None = None,
    accepted: bool = True,
    final: bool = False,
) -> str:
    """What a version is called on the page.

    ``v0`` is "First draft (checked)"; ``<chain>-v<k>`` is "<method>, round k" (the method from ``strategy``
    when given, else from the chain's letter); ``human-v<n>`` is "Your edit n". ``final`` appends "(final)"
    for the last version its revision kept; a version that did not meet the improvement rule says so. An id of
    another shape is returned unchanged."""
    if version_id == V0_ID:
        return FIRST_DRAFT_CHECKED
    match = _VERSION_RE.fullmatch(version_id)
    if match is None:
        return version_id
    chain, number = match["chain"], int(match["round"])
    if chain == HUMAN_CHAIN or strategy == "human_edit":
        return f"{STRATEGY_NAMES['human_edit']} {number}"
    code = strategy if strategy in STRATEGY_NAMES else (chain if chain in STRATEGY_NAMES else None)
    if code is None:
        label = f"Experiment {chain}, round {number}"
    else:
        label = f"{STRATEGY_NAMES[code]}, round {number}"
        if chain != code:
            label += f" [experiment {chain}]"
    if not accepted:
        label += " (did not meet the improvement rule)"
    elif final:
        label += " (final)"
    return label


def short_version_label(version_id: str, *, strategy: str | None = None) -> str:
    """A version's name without flags, for table headers and chart legends ("First draft", "Targeted edits,
    round 1")."""
    if version_id == V0_ID:
        return FIRST_DRAFT
    return version_label(version_id, strategy=strategy)


def rounds_text(count: int) -> str:
    return f"{count} round" if count == 1 else f"{count} rounds"


# =========================================================================== places in the paper
def section_title(name: str) -> str:
    return SECTION_TITLES.get(name, name)


def target_label(target: str) -> str:
    """A revision target in words: ``introduction-p2`` -> "Introduction, paragraph 2"; ``section:abstract``
    -> "Abstract (whole section)". Anything else is shown as it is."""
    if target.startswith("section:"):
        name = target.split(":", 1)[1]
        return f"{section_title(name)} (whole section)" if name in SECTION_TITLES else target
    name, sep, number = target.rpartition("-p")
    if sep and name in SECTION_TITLES and number.isdigit():
        return f"{SECTION_TITLES[name]}, paragraph {int(number)}"
    return target


def rejected_expander_label(target: str, round_number: int) -> str:
    return f"Show the rejected text: {target_label(target)}, round {round_number}"


#: Scope of a text sent to a detector -> what it is called.
FULL_SCOPE = "full"
WHOLE_PAPER = "Whole paper"


def scope_label(scope: str) -> str:
    return WHOLE_PAPER if scope == FULL_SCOPE else section_title(scope)


def unit_label(version_text: str, scope: str) -> str:
    """One text to scan: "First draft · Introduction"."""
    return f"{version_text} · {scope_label(scope)}"


_IDEA_RE = re.compile(r"I(?P<number>[1-9]\d*)")


def idea_name(idea_id: str) -> str:
    """``I2`` -> "Idea 2"; anything else is shown as it is."""
    match = _IDEA_RE.fullmatch(idea_id)
    return f"Idea {int(match['number'])}" if match else idea_id


# =========================================================================== why an edit was rejected
_OVERLAP = config.REAUTHOR_OVERLAP_WORDS
#: Reason code of a rejected edit -> one sentence. The full set of codes is in the pipeline modules
#: (``tools/quality.py``, ``nodes/revision.py``, ``nodes/humanizer.py``, ``nodes/reauthor.py``,
#: ``agents/rewriter.py``); the test enumerates them from there.
REASON_TEXT: dict[str, str] = {
    # the guard (deterministic checks of numbers, citations, terms, length, grammar, readability)
    "guard:numbers": "A number or unit was changed or dropped.",
    "guard:citations": "A citation was moved, dropped or added.",
    "guard:unknown_citation": "A citation points to a paper that is not one of this paper's sources.",
    "guard:ungrounded_number": "A new number does not appear in the paper it cites.",
    "guard:terms": "A protected term was changed.",
    "guard:status_upgrade": "Planned work was described as done.",
    "guard:length": "The length changed too much.",
    "guard:unicode": "The text contains hidden or look-alike characters.",
    "guard:grammar": "Possible grammar slip.",
    "guard:readability": "The reading level shifted too much.",
    "guard:exemplar_overlap": (
        f"The rewrite copied {_OVERLAP} or more words in a row from a human-written example."
    ),
    # other deterministic checks
    "format": "The rewrite broke the paragraph format (a list, a heading or a line break).",
    "unchanged": "The rewrite was the same as the original.",
    "citation_check": "The citation check found a new problem in a cited sentence.",
    "unflagged_changed": "Sentences that were not flagged were rewritten too.",
    "no_gain": "The AI-style score did not improve.",
    "previously_rejected": "The same edit was rejected before, so it was not checked again.",
    "cards_mismatch": "The claims of this paragraph could not be listed reliably, so it was left as it was.",
    "support_audit": (
        "An added sentence was not supported by its source, and what was left after removing it failed the "
        "checks."
    ),
    # the meaning check (the audit of targeted edits, generic rewrites and hand edits)
    "audit:meaning": "The meaning changed.",
    "audit:citation_attachment": "A citation no longer supports its sentence.",
    "audit:fluency": "Awkward wording.",
    "audit:missing": "The meaning check gave no verdict, so the edit was not accepted.",
    # the meaning check of the humanizer agent
    "audit:claims_preserved": "A claim of the original changed or is missing.",
    "audit:citation_attachment_ok": "A citation no longer supports its sentence.",
    "audit:no_uncited_new_facts": "A new fact was added without a citation.",
    "audit:no_off_topic_additions": "An added sentence is off the point of its paragraph.",
    "audit:fluency_ok": "Awkward wording.",
    # the meaning check of the full rewrite
    "audit:claims": "A claim of the original is missing.",
    "audit:certainty": "The rewrite sounds more or less certain than the original.",
    "audit:new_content": "The rewrite added content that was not in the original.",
    # the agent itself
    "agent:recursion_limit": "The agent ran out of steps before it finished the section.",
    "agent:no_submission": "The agent stopped without handing in the section.",
}


def reason_text(code: str) -> str:
    """The sentence for a reason code; a code without wording is returned as it is."""
    return REASON_TEXT.get(code, code)


def reasons_text(codes: Iterable[str]) -> list[str]:
    """The sentences of several reason codes, in order, each once."""
    return list(dict.fromkeys(reason_text(code) for code in codes))


def reasons_line(codes: Iterable[str]) -> str:
    """Several reasons in one line; "no reason was recorded" when there is none."""
    return " ".join(reasons_text(codes)) or "No reason was recorded."


def split_reason(message: str, codes: Sequence[str]) -> tuple[str | None, str]:
    """An archived reason ("<code>: <what was found>") as (code, what was found). The code is only split off
    when it is one of ``codes`` (reason codes contain colons themselves)."""
    for code in sorted(codes, key=len, reverse=True):
        if message.startswith(code + ": "):
            return code, message[len(code) + 2 :]
        if message == code:
            return code, ""
    return None, message


def explained_reasons(codes: Sequence[str], messages: Sequence[str]) -> list[tuple[str, str]]:
    """(sentence, what exactly was found) for every archived reason of a rejected edit. A reason whose code is
    not among ``codes`` keeps its whole text as the detail of the sentence "Rejected."; a code without any
    archived reason gets its sentence with an empty detail."""
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for message in messages:
        code, detail = split_reason(message, codes)
        if code is None:
            rows.append(("Rejected.", detail))
        else:
            seen.add(code)
            rows.append((reason_text(code), detail))
    rows.extend((reason_text(code), "") for code in codes if code not in seen)
    return rows


#: What is said of an edit that was kept.
ACCEPTED_TEXT = "Passed every check."
_AUDIT_DETAIL_RE = re.compile(r"(?P<check>[a-z_]+) is false(?: \((?P<issues>.*)\))?", re.DOTALL)


def finding_text(detail: str) -> str:
    """What exactly a check found, without the name of the record's field: the meaning check's "<field> is
    false (<what it saw>)" becomes "<what it saw>"; anything else is kept as recorded."""
    match = _AUDIT_DETAIL_RE.fullmatch(detail.strip())
    if match is None:
        return detail.strip()
    return (match["issues"] or "").strip()


# =========================================================================== why a revision stopped
def _percent(value: float) -> str:
    return f"{100 * value:g}%"


def stop_text(reason: str | None, *, min_gain: float | None = None) -> str:
    """Why a revision stopped, as a sentence. ``min_gain`` is the improvement rule of that revision (from its
    record); without it the configured value is named. An unknown reason is shown as it is."""
    if not reason:
        return "Not finished."
    gain = min_gain if min_gain else config.REVISION_MIN_GAIN
    texts = {
        "plateau": f"Stopped: improvement fell below {_percent(gain)}.",
        "max_rounds": "Stopped: round limit reached.",
        "no_accepted_changes": "Stopped: no edit passed the checks.",
        "no_work_items": "Stopped: nothing left to fix.",
        "target_reached": "Stopped: the score reached its target.",
    }
    return texts.get(reason, reason)


#: How one round of a revision ended.
ROUND_OUTCOMES: dict[str, str] = {
    "accepted": "Kept",
    "plateau": "Too little improvement",
    "no_accepted_changes": "No edit passed the checks",
    "no_work_items": "Nothing left to fix",
}


def outcome_text(outcome: str) -> str:
    return ROUND_OUTCOMES.get(outcome, outcome)


# =========================================================================== stages, statuses, steps
#: Pipeline stage -> what the system is doing, in the words of the in-progress view.
STAGE_NAMES: dict[str, str] = {
    "intake": "Checking the brief",
    "scout": "Finding papers",
    "read": "Reading and extracting evidence",
    "ideate": "Proposing ideas",
    "pick_idea": "Choosing the idea",
    "plan": "Planning the paper",
    "draft": "Writing",
    "verify": "Checking every cited sentence",
    "finalize": "Finishing",
    "pipeline": "The whole paper",
    "human_edit": "Checking your edit",
}
WAITING_FOR_IDEA = "Waiting for you: choose an idea"
REVISING = "Revising"
_CHAIN_STAGE_RE = re.compile(r"style_loop[/_](?P<chain>.+)")


def stage_name(stage: str, *, waiting: bool = False, detailed: bool = False) -> str:
    """A stage (manifest stage ``style_loop/O`` or graph node ``style_loop_O`` alike) in words; an unknown
    stage is shown as it is. ``waiting``: the idea stage while the paper waits for a person. ``detailed``:
    name the revision method too ("Revising: Targeted edits"), for lists that hold several revisions."""
    if stage == "pick_idea" and waiting:
        return WAITING_FOR_IDEA
    if stage in STAGE_NAMES:
        return STAGE_NAMES[stage]
    match = _CHAIN_STAGE_RE.fullmatch(stage)
    if match is None:
        return stage
    chain = match["chain"]
    if chain == HUMAN_CHAIN:
        return STAGE_NAMES["human_edit"]
    if chain in config.STYLE_STRATEGIES:
        return f"{REVISING}: {STRATEGY_NAMES[chain]}" if detailed else REVISING
    if chain in STRATEGY_NAMES:
        return f"{REVISING} ({STRATEGY_NAMES[chain]})"
    return f"{REVISING} (experiment {chain})"


#: ``RunManifest.status`` -> the word shown for a paper.
RUN_STATUS: dict[str, str] = {
    "created": "Just started",
    "running": "In progress",
    "interrupted": "Waiting for you",
    "failed": "Stopped with a problem",
    "completed": "Finished",
}


def run_status(status: str | None) -> str:
    if not status:
        return "Unknown"
    return RUN_STATUS.get(status, status)


#: Run mode -> the name of the depth choice.
MODE_NAMES: dict[str, str] = {"quick": "Quick", "full": "Full"}


def mode_name(mode: str | None) -> str:
    if not mode:
        return "unknown depth"
    return MODE_NAMES.get(mode, mode)


#: The five steps of the progress strip.
STEP_TITLES = ("Brief", "Papers & idea", "First draft", "Revision", "Evaluation & export")
STATE_DONE = "done"
STATE_ACTIVE = "active"
STATE_WAITING = "waiting"
STATE_TODO = "todo"
STATE_FAILED = "failed"
#: State of a step -> (symbol, words). Never colour alone: every state has both.
STEP_STATES: dict[str, tuple[str, str]] = {
    STATE_DONE: ("✓", "done"),
    STATE_ACTIVE: ("●", "in progress"),
    STATE_WAITING: ("!", "waiting for you"),
    STATE_TODO: ("○", "not started"),
    STATE_FAILED: ("✕", "failed"),
}


def step_symbol(state: str) -> str:
    return STEP_STATES.get(state, ("?", state))[0]


def step_state_words(state: str) -> str:
    return STEP_STATES.get(state, ("?", state))[1]


# =========================================================================== verdicts and checks
#: Verdict of the source check on one cited sentence.
SUPPORT_VERDICTS: dict[str, str] = {
    "supported": "Supported",
    "partial": "Partly supported",
    "unsupported": "Not supported",
    "contradicted": "Contradicted",
}
#: The same verdicts inside a count ("11 supported, 2 partly").
SUPPORT_COUNT_WORDS: dict[str, str] = {
    "supported": "supported",
    "partial": "partly",
    "unsupported": "not supported",
    "contradicted": "contradicted",
}


def support_verdict(verdict: str | None) -> str:
    if not verdict:
        return "No verdict"
    return SUPPORT_VERDICTS.get(verdict, verdict)


def support_counts(verdicts: dict[str, int] | None) -> str:
    """ "11 supported, 2 partly": the verdicts that occur, in a fixed order."""
    if not verdicts:
        return ""
    known = [name for name in SUPPORT_COUNT_WORDS if verdicts.get(name)]
    other = [name for name in verdicts if name not in SUPPORT_COUNT_WORDS and verdicts.get(name)]
    return ", ".join(f"{verdicts[name]} {SUPPORT_COUNT_WORDS.get(name, name)}" for name in [*known, *other])


#: Result of the novelty check of an idea -> (words, colour of the badge). The words carry the meaning.
NOVELTY: dict[str, tuple[str, str]] = {
    "no_close_match_found": ("No close match found", "green"),
    "related_work_exists": ("Related work exists", "orange"),
    "likely_already_done": ("May already exist", "red"),
}


def novelty_label(status: str) -> tuple[str, str]:
    return NOVELTY.get(status, (status, "gray"))


#: The six symptom classes under the course's names, then the linter's two extra word-level classes.
CATEGORY_NAMES: dict[str, str] = {
    "scaffolding": "Empty scaffolding",
    "hedge_stack": "Hedge stacking",
    "triad": "Rule of three",
    "promo": "Promotional adjectives",
    "symmetry": "Symmetrical paragraphs",
    "transition": "Contentless transitions",
    "lexical": "Other: LLM-favoured words",
    "construction": "Other: stock constructions",
    # Style rule set v2 (the default): rules from Wikipedia's "Signs of AI writing" ...
    "significance": "Wikipedia: inflated significance",
    "superficial_ing": "Wikipedia: shallow -ing phrases",
    "vague_connection": "Wikipedia: vague connections",
    "ai_vocab": "Wikipedia: AI vocabulary",
    "copula_avoidance": "Wikipedia: avoiding is / are / has",
    "negative_parallelism": "Wikipedia: 'not X but Y' contrasts",
    "corrective_framing": "Wikipedia: corrective framing",
    "vague_attribution": "Wikipedia: vague attribution",
    "stiff_synonym": "Wikipedia: stiff synonyms",
    # ... and four extra rules that are not Wikipedia's.
    "about_the_document": "Extra: writing about the document",
    "staged_opener": "Extra: staged openers",
    "repeated_opening": "Extra: repeated sentence openings",
    "borrowed_authority": "Extra: borrowed authority",
}
COURSE_CATEGORIES = ("scaffolding", "hedge_stack", "triad", "promo", "symmetry", "transition")


def category_name(category: str) -> str:
    return CATEGORY_NAMES.get(category, category)


#: A check of the meaning check (the field of its record) -> what it asks.
AUDIT_CHECKS: dict[str, str] = {
    "meaning_preserved": "meaning kept",
    "citation_attachment_ok": "citations still on their sentences",
    "fluency_ok": "reads well",
    "claims_preserved": "claims kept",
    "no_uncited_new_facts": "no new fact without a citation",
    "no_off_topic_additions": "additions on topic",
    "claims_present": "claims kept",
    "certainty_preserved": "certainty kept",
    "no_new_content": "nothing new added",
}


def audit_check_name(check: str) -> str:
    return AUDIT_CHECKS.get(check, check)


#: Outcome of a hand edit -> headline.
EDIT_OUTCOMES: dict[str, str] = {
    "accepted": "Saved",
    "already_saved": "Already saved",
    "rejected": "Not saved",
    "audit_unavailable": "Not saved",
    "unchanged": "Nothing to check",
    "empty": "Nothing to check",
}
EDIT_ACCEPTED = "Your edit passed every check and was saved as a new version."
EDIT_NO_MODEL = (
    "Your edit passed the checks of numbers, citations, terms, length and grammar. The meaning check needs "
    "a model and no API key was found, so the edit was not saved. Add the key to .env, restart the app and "
    "submit again."
)
EDIT_UNCHANGED = "The text is the same as the paragraph it replaces (spacing aside)."
EDIT_EMPTY = "The new text is empty. Write the paragraph, or leave it as it is."


def edit_outcome(status: str) -> str:
    return EDIT_OUTCOMES.get(status, status)


#: How a detector score got into the archive.
SCAN_SOURCES: dict[str, str] = {"manual": "manual", "api": "official API"}


def scan_source(mode: str | None) -> str:
    if not mode:
        return "unknown"
    return SCAN_SOURCES.get(mode, mode)


#: GPTZero's three classes.
DETECTOR_CLASSES: dict[str, str] = {"ai": "AI", "mixed": "Mixed", "human": "Human"}


def detector_class(name: str | None) -> str:
    if not name:
        return "?"
    return DETECTOR_CLASSES.get(name, name)


#: Arm of the evaluation (``config.EVAL_ARMS``) -> what the draft is.
BASELINE_ARM = "B0"
BASELINE_NAME = "Plain model (baseline)"


def arm_name(arm: str) -> str:
    if arm == BASELINE_ARM:
        return BASELINE_NAME
    if arm == V0_ID:
        return FIRST_DRAFT
    return STRATEGY_NAMES.get(arm, arm)


#: Split of the evaluation -> what it is.
SPLIT_NAMES: dict[str, str] = {
    "dev": "Development set (used to build the system; not a held-out result)",
    "heldout": "Held-out set (tasks handed over after the freeze)",
}


def split_name(split: str) -> str:
    return SPLIT_NAMES.get(split, split)


# =========================================================================== what the paper is doing now
#: Search tool of the paper search -> the service it asks.
SEARCH_SOURCES: dict[str, str] = {"search_papers": "Semantic Scholar", "search_arxiv": "arXiv"}
FALLBACK_SOURCE = "arXiv"
_GAVE_UP_RE = re.compile(r"HTTP (?P<status>\d{3}).*?after (?P<attempts>\d+) attempts", re.DOTALL)


def service_note(reason: str) -> str:
    """Why Semantic Scholar is not used any more in this paper, and what is used instead."""
    match = _GAVE_UP_RE.search(reason)
    if match is None:
        return f"Semantic Scholar is not available. The search goes on with {FALLBACK_SOURCE} only."
    tries = f"after {match['attempts']} attempts"
    if match["status"] == "429":
        what = f"Semantic Scholar is limiting requests and did not answer {tries}"
    else:
        what = f"Semantic Scholar did not answer {tries} (HTTP {match['status']})"
    return f"{what}. The search goes on with {FALLBACK_SOURCE} only."


def retry_note() -> str:
    """What happens when Semantic Scholar limits requests (the numbers are the configured ones)."""
    retries = config.LITERATURE_MAX_RETRIES
    return (
        f"If Semantic Scholar limits requests, the search is tried again up to {retries} times; after that "
        f"{FALLBACK_SOURCE} is used instead."
    )


def _reason_codes(reasons: Iterable[Any]) -> list[str]:
    """The known reason codes at the head of archived reasons ("<code>: <what was found>")."""
    codes = []
    for reason in reasons:
        text = str(reason)
        code = next((c for c in sorted(REASON_TEXT, key=len, reverse=True) if text.startswith(c + ":")), None)
        if code:
            codes.append(code)
    return codes


def activity_text(data: Mapping[str, Any]) -> str | None:
    """One sentence for what a progress event of a running paper says, built from the event's data. None for
    an event this module has no sentence for: the page then keeps the sentence before it, and the event's own
    message stays in the activity log under Details."""
    if data.get("scope") == "node":
        return None
    if data.get("service") == "semantic_scholar":
        return service_note(str(data.get("reason", "")))
    calls = data.get("tool_calls")
    if isinstance(calls, list) and calls and isinstance(calls[0], Mapping):
        name = str(calls[0].get("name", ""))
        args = calls[0].get("args")
        query = args.get("query") if isinstance(args, Mapping) else None
        if name in SEARCH_SOURCES and query:
            note = f" {retry_note()}" if name == "search_papers" else ""
            return f"Searching {SEARCH_SOURCES[name]} for “{query}”.{note}"
        if name == "select_papers":
            return "Choosing which of the papers found to read."
        if name == "get_paper":
            return "Looking up one paper."
        return None
    tool = data.get("tool")
    if tool in SEARCH_SOURCES and data.get("query"):
        source = SEARCH_SOURCES[str(tool)]
        if data.get("error"):
            return f"{source} did not answer the search for “{data['query']}”."
        return f"{source}: {plural(int(data.get('returned') or 0), 'paper')} found for “{data['query']}”."
    if "key" in data and isinstance(data.get("kept"), list):
        return f"Read one paper: {plural(len(data['kept']), 'quote')} taken from it."
    if isinstance(data.get("ideas"), list) and "trimmed" in data:
        ideas = plural(len(data["ideas"]), "idea")
        return f"{ideas} proposed. Each one is now checked against existing work."
    if "idea" in data and isinstance(data.get("queries"), list):
        queries = ", ".join(f"“{query}”" for query in data["queries"])
        idea = idea_name(str(data["idea"])).lower()
        return f"Checking whether {idea} already exists: searching for {queries}."
    if "idea" in data and isinstance(data.get("verdict"), Mapping):
        label = novelty_label(str(data["verdict"].get("status", "")))[0]
        return f"{idea_name(str(data['idea']))} was checked against existing work: {label.lower()}."
    if "section" in data and "words" in data and "attempts" in data:
        return f"Wrote the {section_title(str(data['section']))}: {int(data['words']):,} words."
    if all(name in data for name in SUPPORT_COUNT_WORDS):
        counts = support_counts({name: int(data[name]) for name in SUPPORT_COUNT_WORDS})
        return f"Checked the cited sentences against their sources: {counts}."
    if "round" in data and "target" in data and isinstance(data.get("reasons"), list):
        where = target_label(str(data["target"]))
        codes = _reason_codes(data["reasons"])
        if codes:
            return f"Revision round {data['round']}: {where} was not changed. {reasons_line(codes)}"
        return f"Revision round {data['round']}: the edit of {where} was kept."
    if "round" in data and "section" in data and "tool" in data:
        return f"Revision round {data['round']}: working on the {section_title(str(data['section']))}."
    return None


# =========================================================================== numbers and times
def percent(value: float | None) -> str:
    """A 0-1 probability as a whole percentage ("99%"); "not scanned" when there is none."""
    if value is None:
        return "not scanned"
    return f"{100 * value:.0f}%"


def money(value: float | None) -> str:
    if value is None:
        return "cost unknown"
    return f"${value:.2f}" if value >= 0.1 else f"${value:.3f}"


def duration(seconds: float | None) -> str:
    """ "45 s", "2 min 05 s", "1 h 03 min"."""
    if seconds is None:
        return "time unknown"
    seconds = max(0.0, seconds)
    if seconds < 60:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return f"{minutes} min {rest:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def minutes_text(seconds: float) -> str:
    """A rough duration for an estimate: "about 40 s", "about 3 min"."""
    if seconds < 55:
        return f"about {max(5, 5 * round(seconds / 5)):.0f} s"
    return f"about {max(1, round(seconds / 60)):.0f} min"


def local_time(moment: datetime | None) -> str:
    """A moment in the local time of the machine that shows the page ("9 Dec 2026, 14:05"). The archive keeps
    UTC; UTC is shown under Details only."""
    if moment is None:
        return "time unknown"
    local = moment.astimezone()
    return f"{local.day} {local:%b %Y}, {local:%H:%M}"


def local_day(moment: datetime | None) -> str:
    if moment is None:
        return "date unknown"
    local = moment.astimezone()
    return f"{local.day} {local:%b %Y}"


def local_clock(moment: datetime) -> str:
    return f"{moment.astimezone():%H:%M:%S}"


def utc_time(moment: datetime | None) -> str:
    return "time unknown" if moment is None else f"{moment:%Y-%m-%d %H:%M:%S} UTC"


def distinct_labels(labels: Mapping[str, str]) -> dict[str, str]:
    """Labels of a picker, made distinct: two papers with the same title and start would otherwise be one
    choice, so a label that occurs twice gets the end of its paper's ID."""
    counts: dict[str, int] = {}
    for label in labels.values():
        counts[label] = counts.get(label, 0) + 1
    return {
        key: label if counts[label] == 1 else f"{label} · ID …{key[-4:]}" for key, label in labels.items()
    }


def plural(count: int, word: str, plural_word: str | None = None) -> str:
    """ "1 edit", "3 edits"."""
    return f"{count:,} {word if count == 1 else (plural_word or word + 's')}"


#: Options of the command-line import that an error text of the shared validation may name -> the field of the
#: form.
_FIELD_OPTIONS = (("--ai ", "AI "), ("--human ", "Human "), ("--mixed ", "Mixed "))


def form_error(text: str) -> str:
    """An error of the shared scan validation, with the names of the form's fields."""
    for option, label in _FIELD_OPTIONS:
        text = text.replace(option, label)
    return text
