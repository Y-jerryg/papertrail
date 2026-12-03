"""The strategy-H rewrite agent (SPEC §9 "策略 H"; build step 09B): one tool-calling agent per section.

The agent rewrites one section of the frozen draft following the upstream humanizer skill under our wrapper.
Its system prompt is the wrapper (``prompts/rewrite_agent_h.md``) followed by the unmodified ``SKILL.md`` of
the pinned upstream commit (:func:`skill_text` checks the SHA-256 before every use). The system prompt is the
same for every section, so OpenAI's input cache can serve it; the user message names the section, the
sources it cites, the protected terms and the run's citable sources, then gives the section text
(:func:`user_message`).

Tools, built by factories bound to the section's :class:`RewriteSession` (the scout's pattern):

- ``lint_style(text)``: the style linter's density and strongest findings; every score goes into the trace;
- ``search_evidence(query)``, ``list_evidence(source_key)``: the run's verified evidence only;
- ``get_source_text(source_key)``: the text we hold for a source (its abstract);
- ``check_draft(text)``: the deterministic checks of the additive mode
  (:func:`papertrail.nodes.revision.additive_checks`), exactly what code runs after the submission;
- ``submit_section(text)``: hands in the text and ends the session.

Three gates bound the agent: at most ``max_tool_calls`` calls of the five working tools (after that every tool
answers "call submit_section now" without running), LangGraph's ``recursion_limit``, and code, not the agent,
decides about the submission (:mod:`papertrail.nodes.humanizer`). Every model turn is booked through the LLM
gateway (:class:`~papertrail.agents.booking.GatewayBookingMiddleware`, cached like the scout's turns), and the
loop ends right after the submission without another model call.

The session keeps the trace (one line per model turn and per tool call: tool, argument summary, result,
score) and writes one readable event per tool call; this module writes no files.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool

from papertrail import config
from papertrail.agents.booking import AgentTurn, GatewayBookingMiddleware
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes.checked import clip
from papertrail.nodes.revision import (
    AdditiveCheck,
    additive_checks,
    soft_flag_text,
    terms_in,
    weighted_findings,
    weighted_score,
)
from papertrail.schemas import SECTION_TITLES, Evidence, Source
from papertrail.store import RunStore
from papertrail.text import cite_keys, text_sha256, word_count
from papertrail.tools.arxiv import keywords as query_keywords
from papertrail.tools.citations import CitationContext
from papertrail.tools.paper_tools import as_tool
from papertrail.tools.style_lint import Finding, StyleReport, lint

PROMPT_ID = "rewrite_agent_h"
SKILL_FILE = "SKILL.md"
LICENSE_FILE = "LICENSE"
#: The tools whose calls count against the budget; submit_section never does.
WORKING_TOOLS = ("lint_style", "search_evidence", "list_evidence", "get_source_text", "check_draft")
#: What every tool says once the budget is spent (step 09B: tools answer "submit now").
SUBMIT_NOW = "call submit_section now"


class SkillFileError(RuntimeError):
    """The vendored humanizer files are missing or not the pinned upstream files."""


def vendored_file(name: str, expected_sha256: str) -> bytes:
    """The bytes of a vendored humanizer file, checked against its pinned SHA-256 (D-065)."""
    path = config.HUMANIZER_DIR / name
    origin = f"{config.HUMANIZER_REPO} at commit {config.HUMANIZER_COMMIT}"
    try:
        data = path.read_bytes()
    except FileNotFoundError as exc:
        raise SkillFileError(
            f"{path} is missing: strategy H needs the unmodified {name} of {origin} (DECISIONS D-065)"
        ) from exc
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha256:
        raise SkillFileError(
            f"{path} is not the pinned upstream file (SHA-256 {digest}, expected {expected_sha256}); it must "
            f"stay byte for byte as downloaded from {origin} (DECISIONS D-065)"
        )
    return data


def skill_text() -> str:
    """The upstream ``SKILL.md`` exactly as downloaded (its licence file is checked too: it travels with
    it)."""
    vendored_file(LICENSE_FILE, config.HUMANIZER_LICENSE_SHA256)
    return vendored_file(SKILL_FILE, config.HUMANIZER_SKILL_SHA256).decode("utf-8")


@dataclass(frozen=True)
class HumanizerSettings:
    """Parameters of strategy H (defaults: ``config.HUMANIZER_*``); part of the chain's input hash."""

    max_tool_calls: int = config.HUMANIZER_MAX_TOOL_CALLS
    recursion_limit: int = config.HUMANIZER_RECURSION_LIMIT
    max_new_sentences: int = config.HUMANIZER_MAX_NEW_SENTENCES
    length_ratio: tuple[float, float] = config.HUMANIZER_LENGTH_RATIO
    added_min_new_words: float = config.HUMANIZER_ADDED_MIN_NEW_WORDS
    lint_findings_shown: int = config.HUMANIZER_LINT_FINDINGS_SHOWN
    search_results: int = config.HUMANIZER_SEARCH_RESULTS

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_tool_calls": self.max_tool_calls,
            "recursion_limit": self.recursion_limit,
            "max_new_sentences": self.max_new_sentences,
            "length_ratio": list(self.length_ratio),
            "added_min_new_words": self.added_min_new_words,
            "lint_findings_shown": self.lint_findings_shown,
            "search_results": self.search_results,
        }


def system_prompt(settings: HumanizerSettings) -> str:
    """The agent's system prompt: our wrapper, then the upstream SKILL.md verbatim (identical for every
    section of every run with these settings)."""
    return load_prompt(PROMPT_ID).render(
        {
            "max_tool_calls": settings.max_tool_calls,
            "max_new_sentences": settings.max_new_sentences,
            "skill_md": skill_text(),
        }
    )


# =========================================================================== what the tools work on
@dataclass(frozen=True)
class RewriteContext:
    """The run-level material every session of a round shares (read-only).

    ``sources`` are all sources of the run by key; ``evidence`` the verified evidence items in run order;
    ``source_texts`` the text held for every source (its abstract, "" without one), which the guard's additive
    mode checks new numbers against; ``citation`` the citation context of the additive mode
    (:func:`papertrail.nodes.revision.additive_citation_context`)."""

    sources: Mapping[str, Source]
    evidence: tuple[Evidence, ...]
    source_texts: Mapping[str, str]
    citation: CitationContext
    titles: Mapping[str, str]
    protected: tuple[str, ...]
    lint_config: Mapping[str, Any]
    max_grade_shift: float
    grade_band: tuple[float, float] | None
    settings: HumanizerSettings

    def evidence_of(self, key: str) -> list[Evidence]:
        return [item for item in self.evidence if item.source_key == key]

    def citable_keys(self) -> list[str]:
        """Keys of the sources that have verified evidence, in source order: the only ones a new sentence
        can cite (``verify_citations`` rejects a key without evidence)."""
        with_evidence = {item.source_key for item in self.evidence}
        return [key for key in self.sources if key in with_evidence]

    def check(self, original: str, text: str, section: str) -> AdditiveCheck:
        """The deterministic checks of the additive mode for one section (``check_draft`` and step 1 after the
        submission)."""
        return additive_checks(
            original,
            text,
            section=section,
            protected=self.protected,
            context=self.citation,
            source_texts=self.source_texts,
            length_ratio=self.settings.length_ratio,
            max_grade_shift=self.max_grade_shift,
            grade_band=self.grade_band,
            added_min_new_words=self.settings.added_min_new_words,
        )


def user_message(context: RewriteContext, section: str, text: str) -> str:
    """The first user message of a session. The run-level part (the citable sources) comes first and is the
    same for every section, so the cached prefix reaches past the system prompt."""
    lines = ["Sources of this draft that you may cite (key | year | title | verified evidence items):"]
    for key in context.citable_keys():
        source = context.sources[key]
        year = source.year if source.year is not None else "unknown"
        lines.append(f"{key} | {year} | {source.title} | {len(context.evidence_of(key))}")
    cited = list(dict.fromkeys(cite_keys(text)))
    terms = terms_in(text, context.protected)
    lines += [
        "",
        f"Section: {SECTION_TITLES[section]}",
        f"Sources this section already cites: {', '.join(cited) or 'none'}",
        f"Terms that must stay exactly as written: {', '.join(terms) or 'none'}",
        "",
        "Section text:",
        "",
        text,
    ]
    return "\n".join(lines)


# =========================================================================== tool answers
def _position(finding: Finding) -> str:
    if finding.paragraph < 0:
        return "whole section"
    sentence = f" s{finding.sentence + 1}" if finding.sentence >= 0 else ""
    return f"p{finding.paragraph + 1}{sentence}"


def style_score(report: StyleReport) -> dict[str, Any]:
    """Density (weighted issues per 1,000 words, unrounded), weighted issues, words, findings."""
    weighted = weighted_score(report)
    density = 1000 * weighted / report.words if report.words else 0.0
    return {
        "density": round(density, 4),
        "weighted_total": weighted,
        "words": report.words,
        "findings": len(weighted_findings(report)),
    }


def lint_answer(report: StyleReport, shown: int) -> str:
    score = style_score(report)
    if not report.words:
        return "The text has no words to score."
    head = (
        f"Style density {score['density']:.2f} per 1,000 words ({score['weighted_total']:g} weighted "
        f"issue(s) in {score['words']} words; lower is better)."
    )
    findings = sorted(weighted_findings(report), key=lambda f: -f.weight)
    if not findings:
        return head + " No findings."
    lines = [
        head,
        f"Findings ({min(shown, len(findings))} of {len(findings)}, strongest first; p = paragraph, "
        "s = sentence):",
    ]
    for number, finding in enumerate(findings[:shown], start=1):
        lines.append(
            f"{number}. {finding.category}/{finding.rule} at {_position(finding)} "
            f"(weight {finding.weight:g}): "
            f'"{clip(finding.match, 120)}" -> {finding.hint}'
        )
    return "\n".join(lines)


def evidence_line(item: Evidence, source: Source | None) -> str:
    year = source.year if source is not None and source.year is not None else "unknown"
    return (
        f'- {item.source_key} ({year}), evidence {item.id} [{item.kind}]: quote "{item.quote}" | '
        f"paraphrase: {item.paraphrase}"
    )


def check_answer(
    check: AdditiveCheck, *, words_before: int, words_after: int, density: float, max_new: int
) -> str:
    if check.unchanged and check.codes == ["unchanged"]:
        # Not a failure of the section: the agent checked the original (first real session, DEVLOG 09B).
        return (
            "UNCHANGED: this is the original section, not a revision, so there is nothing to check. Rewrite "
            "it following the SKILL document, then call check_draft with your full revised draft."
            f"\nStyle density: {density:.2f} per 1,000 words."
        )
    if check.passed:
        lines = ["PASS: the automatic checks found no problem."]
    else:
        lines = [
            f"FAIL: {len(check.problems)} problem(s); submitted like this, the original section would be "
            "kept:"
        ]
        lines += [f"- {code}: {clip(message, 500)}" for code, message in check.problems]
    if check.soft_flags:
        lines.append(
            "Flags for the independent review (not failures by themselves): "
            + "; ".join(soft_flag_text(flag) for flag in check.soft_flags)
        )
    lines.append(f"Sentences that look newly added: {len(check.added)} (rule 3 allows at most {max_new}).")
    lines.append(
        f"Cited sentences that are new or reworded: {len(check.changed_cited)}. After you submit, an "
        "independent audit checks each of them against the text of the paper it cites."
    )
    ratio = words_after / words_before if words_before else 1.0
    lines.append(f"Length: {words_after} words, {ratio:.0%} of the original (allowed: 75% to 150%).")
    lines.append(f"Style density: {density:.2f} per 1,000 words.")
    return "\n".join(lines)


def _stem(word: str) -> str:
    """Crude stem for keyword matching ("prediction" -> "predict"), as the scout's venue rule uses it."""
    return word[: max(4, len(word) - 3)]


# =========================================================================== the session
def _text_summary(text: str) -> dict[str, Any]:
    return {
        "words": word_count(text),
        "sha256": text_sha256(text)[:16],
        "start": clip(" ".join(text.split()), 80),
    }


class RewriteSession:
    """One agent session: one section in one round. Holds the tool budget, the trace and the submission.

    Thread-safe: LangGraph may run a tool call in a worker thread, and sessions of different sections run
    at the same time (each has its own lock and state)."""

    def __init__(
        self,
        *,
        context: RewriteContext,
        section: str,
        original: str,
        round_number: int = 1,
        store: RunStore | None = None,
        stage: str = "style_loop/H",
    ) -> None:
        self.context = context
        self.settings = context.settings
        self.section = section
        self.original = original
        self.round = round_number
        self.store = store
        self.stage = stage
        self.lock = threading.RLock()
        self.counted_calls = 0
        self.refused_calls = 0
        self.lines: list[dict[str, Any]] = []
        self.submission: str | None = None
        self.evidence_returned: Counter[str] = Counter()

    # ------------------------------------------------------------------ state
    @property
    def submitted(self) -> bool:
        with self.lock:
            return self.submission is not None

    @property
    def tool_calls(self) -> int:
        with self.lock:
            return sum(1 for line in self.lines if line["type"] == "tool")

    def tool_counts(self) -> dict[str, int]:
        with self.lock:
            return dict(Counter(line["tool"] for line in self.lines if line["type"] == "tool"))

    def user_message(self) -> str:
        return user_message(self.context, self.section, self.original)

    def _event(self, message: str, data: dict[str, Any]) -> None:
        if self.store is not None:
            self.store.log_event(self.stage, "progress", clip(message, 1500), data)

    def record_turn(self, turn: AgentTurn) -> None:
        """Trace line and event for one booked model turn."""
        record = turn.record
        line = {
            "type": "turn",
            "round": self.round,
            "section": self.section,
            "turn": turn.number,
            "tool_calls": [call["name"] for call in turn.tool_calls],
            "text": clip(turn.text, 300),
            "cost_usd": record.cost_usd,
            "cache_hit": record.cache_hit,
            "input_tokens": record.input_tokens,
            "cached_input_tokens": record.cached_input_tokens,
            "output_tokens": record.output_tokens,
            "status": record.status,
        }
        with self.lock:
            self.lines.append(line)
        cost = "cache hit, $0" if record.cache_hit else f"${record.cost_usd:.4f}"
        calls = ", ".join(line["tool_calls"]) or "no tool call"
        self._event(f"H {self.section} turn {turn.number} ({cost}): {calls}", line)

    # ------------------------------------------------------------------ one tool call
    def _run(
        self,
        tool: str,
        args: dict[str, Any],
        action: Any,
    ) -> str:
        """Budget, action, trace line, event. ``action()`` returns (answer text, result summary, score)."""
        counted = tool in WORKING_TOOLS
        started = time.monotonic()
        with self.lock:
            refused = counted and self.counted_calls >= self.settings.max_tool_calls
            if refused:
                self.refused_calls += 1
            elif counted:
                self.counted_calls += 1
            used = self.counted_calls
        if refused:
            text = (
                f"ERROR: tool budget used up ({self.settings.max_tool_calls} of "
                f"{self.settings.max_tool_calls} calls): {SUBMIT_NOW} with your final section text. This "
                "call was not run."
            )
            result: dict[str, Any] = {"refused": True}
            score = None
        else:
            text, result, score = action()
            if counted:
                left = max(self.settings.max_tool_calls - used, 0)
                note = f" {SUBMIT_NOW}." if left == 0 else ""
                text += f"\n\n[Tool calls left: {left} of {self.settings.max_tool_calls}.{note}]"
        line = {
            "type": "tool",
            "round": self.round,
            "section": self.section,
            "call": None,
            "tool": tool,
            "counted": counted and not refused,
            "refused": refused,
            "args": args,
            "result": result,
            "score": score,
            "elapsed_s": round(time.monotonic() - started, 3),
        }
        with self.lock:
            line["call"] = sum(1 for item in self.lines if item["type"] == "tool") + 1
            self.lines.append(line)
        shown = ", ".join(f"{k}={v}" for k, v in args.items() if k in ("words", "query", "source_key"))
        outcome = "not run, the tool budget is used up" if refused else _result_text(tool, result, score)
        self._event(f"H {self.section} call {line['call']}: {tool}({shown}) -> {outcome}", line)
        return text

    # ------------------------------------------------------------------ the tools
    def lint_style(self, text: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            report = lint(text, self.context.lint_config)
            score = style_score(report)
            return lint_answer(report, self.settings.lint_findings_shown), score, score["density"]

        return self._run("lint_style", _text_summary(text), action)

    def search_evidence(self, query: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            found = self.search(query)
            with self.lock:
                self.evidence_returned.update(item.id for item in found)
            if not found:
                answer = (
                    f'No verified evidence matches "{query}". Do not add a detail for it; try other '
                    "keywords or keep the sentence as it is."
                )
            else:
                answer = "\n".join(
                    [
                        f'{len(found)} verified evidence item(s) match "{query}", best match first. Cite a '
                        "detail with its source key, e.g. [@S03]; evidence ids are not citation keys:",
                        *(evidence_line(item, self.context.sources.get(item.source_key)) for item in found),
                    ]
                )
            return answer, {"evidence_ids": [item.id for item in found]}, None

        return self._run("search_evidence", {"query": query}, action)

    def search(self, query: str) -> list[Evidence]:
        """Evidence items ranked by how many of the query's keywords they contain (quote, paraphrase and the
        source's title; a keyword matches a word that starts with its stem); ties keep the run's order."""
        keys = query_keywords(query)
        scored: list[tuple[int, int, Evidence]] = []
        for index, item in enumerate(self.context.evidence):
            title = self.context.titles.get(item.source_key, "")
            text_words = re.findall(r"[0-9a-z]+", f"{item.quote} {item.paraphrase} {title}".lower())
            score = sum(1 for key in keys if any(word.startswith(_stem(key)) for word in text_words))
            if score:
                scored.append((-score, index, item))
        return [item for _, _, item in sorted(scored, key=lambda entry: (entry[0], entry[1]))][
            : self.settings.search_results
        ]

    def _unknown_source(self, source_key: str) -> str:
        return (
            f"ERROR: {source_key!r} is not a source of this draft. Sources you may cite: "
            f"{', '.join(self.context.citable_keys()) or 'none'}."
        )

    def list_evidence(self, source_key: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            key = source_key.strip()
            source = self.context.sources.get(key)
            if source is None:
                return self._unknown_source(key), {"found": False}, None
            items = self.context.evidence_of(key)
            with self.lock:
                self.evidence_returned.update(item.id for item in items)
            year = source.year if source.year is not None else "unknown"
            if not items:
                answer = (
                    f"{key}: {source.title} ({year}). It has no verified evidence (we hold no abstract for "
                    "it), so nothing from it can be cited."
                )
            else:
                answer = "\n".join(
                    [
                        f"{key}: {source.title} ({year}). {len(items)} verified evidence item(s); "
                        f"cite as [@{key}]:",
                        *(evidence_line(item, source) for item in items),
                    ]
                )
            return answer, {"found": True, "evidence_ids": [item.id for item in items]}, None

        return self._run("list_evidence", {"source_key": source_key}, action)

    def get_source_text(self, source_key: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            key = source_key.strip()
            source = self.context.sources.get(key)
            if source is None:
                return self._unknown_source(key), {"found": False}, None
            year = source.year if source.year is not None else "unknown"
            if not source.abstract:
                answer = (
                    f"{key}: {source.title} ({year}). We hold no abstract for this source, so nothing from "
                    "it can be cited."
                )
                return answer, {"found": True, "chars": 0}, None
            answer = (
                f"{key}: {source.title} ({year}). Abstract, the only text we hold for it:\n{source.abstract}"
            )
            return answer, {"found": True, "chars": len(source.abstract)}, None

        return self._run("get_source_text", {"source_key": source_key}, action)

    def check_draft(self, text: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            check = self.context.check(self.original, text, self.section)
            score = style_score(lint(text, self.context.lint_config))
            answer = check_answer(
                check,
                words_before=word_count(self.original),
                words_after=word_count(text),
                density=score["density"],
                max_new=self.settings.max_new_sentences,
            )
            result = {
                "passed": check.passed,
                "reason_codes": check.codes,
                "soft_flags": [flag.get("check") for flag in check.soft_flags],
                "added_sentences": len(check.added),
                "changed_cited_sentences": len(check.changed_cited),
                "density": score["density"],
            }
            return answer, result, score["density"]

        return self._run("check_draft", _text_summary(text), action)

    def submit_section(self, text: str) -> str:
        def action() -> tuple[str, dict[str, Any], float | None]:
            with self.lock:
                if self.submission is not None:
                    return (
                        "The section was already submitted. Nothing else to do: stop.",
                        {"again": True},
                        None,
                    )
                self.submission = text
            return (
                "Submitted. Code now runs the checks and an independent audit reviews the new content; "
                "nothing else to do: stop.",
                {"submitted": True},
                None,
            )

        return self._run("submit_section", _text_summary(text), action)


def _result_text(tool: str, result: Mapping[str, Any], score: float | None) -> str:
    if tool == "lint_style":
        return f"density {score:.2f}, {result.get('findings')} finding(s)"
    if tool == "check_draft":
        verdict = (
            "PASS" if result.get("passed") else "FAIL (" + ", ".join(result.get("reason_codes", [])) + ")"
        )
        return f"{verdict}, {result.get('added_sentences')} added sentence(s), density {score:.2f}"
    if tool in ("search_evidence", "list_evidence"):
        if result.get("found") is False:
            return "unknown source"
        ids = result.get("evidence_ids", [])
        return f"{len(ids)} evidence item(s)" + (f": {', '.join(ids)}" if ids else "")
    if tool == "get_source_text":
        if result.get("found") is False:
            return "unknown source"
        return f"{result.get('chars')} characters of abstract"
    if tool == "submit_section":
        return "submitted" if result.get("submitted") else "already submitted"
    return str(result)


# =========================================================================== tool factories
def make_rewrite_tools(session: RewriteSession) -> list[BaseTool]:
    """The six tools of the rewrite agent, bound to ``session``."""

    def lint_style(text: str) -> str:
        """Score a version of the section with the style linter: weighted style issues per 1,000 words (lower
        is better) and the flagged spots.

        When to use: on the original section to see what the linter flags, and on a revised draft to see
        whether an edit helped. It is not an AI detector.

        What you get back: the density, the number of weighted issues and words, and the strongest findings
        (rule, position, flagged text, what to do). Every score is recorded.

        Args:
            text: the full section text, paragraphs separated by a blank line.
        """
        return session.lint_style(text)

    def search_evidence(query: str) -> str:
        """Search the verified evidence of this draft's sources by keywords.

        When to use: to find a specific, citable detail (a dataset, a period, a method, a number) that can
        replace a vague statement.

        What you get back: the best-matching evidence items, each with its source key, the verbatim quote
        from the paper's abstract and a paraphrase. No match means there is no verified detail: then do not
        add one.

        What it does not do: it does not search the web or any paper outside this draft, and it never returns
        unverified text.

        Args:
            query: 1 to 6 plain keywords, for example "on-chain data deep learning".
        """
        return session.search_evidence(query)

    def list_evidence(source_key: str) -> str:
        """List every verified evidence item of one source of this draft.

        When to use: when you know which paper you want to take a detail from.

        What you get back: the paper's title and year, then each evidence item with its verbatim quote and a
        paraphrase. An unknown key, or a source without evidence, is reported as such.

        Args:
            source_key: a source key such as "S03".
        """
        return session.list_evidence(source_key)

    def get_source_text(source_key: str) -> str:
        """Get the text we hold for one source of this draft: its title, year and abstract.

        When to use: to check the exact wording and numbers of a detail before you use it. A number you add
        must appear in this text.

        What it does not do: it does not fetch the full paper; the abstract is all we hold.

        Args:
            source_key: a source key such as "S03".
        """
        return session.get_source_text(source_key)

    def check_draft(text: str) -> str:
        """Run the automatic checks that your submission must pass on a full draft of the section.

        When to use: before submitting, and again after fixing what it reported.

        What you get back: PASS, or FAIL with every problem (a lost or changed number, citation marker or
        protected term; a new number that the cited paper's text does not contain; a citation of a source
        that is not in this draft; a result claim about our own planned work; a length outside 75% to 150%
        of the original; a malformed or misplaced citation marker; unusual characters), flags for the
        independent review, how many sentences look newly added, the length and the style density. PASS does
        not guarantee acceptance: after the submission an independent audit checks every new or reworded
        cited sentence against the paper it cites and checks that no existing claim was changed or dropped.

        Args:
            text: the full section text, paragraphs separated by a blank line.
        """
        return session.check_draft(text)

    def submit_section(text: str) -> str:
        """Hand in your final version of the section; this ends your work on it.

        When to use: once, at the end, after check_draft passes on your draft, or with the section as it is if
        you conclude that nothing should change. It is the only way to hand in: the text of a reply is never
        read. Submit only the section text: no notes, no list of changes, no heading.

        What happens next: code runs the checks again and an independent audit reviews the new content; if
        anything fails, the original section is kept.

        Args:
            text: the final section text, paragraphs separated by a blank line.
        """
        return session.submit_section(text)

    return [
        as_tool(lint_style),
        as_tool(search_evidence),
        as_tool(list_evidence),
        as_tool(get_source_text),
        as_tool(check_draft),
        as_tool(submit_section),
    ]


# =========================================================================== the agent
FailureKind = Literal["recursion_limit", "no_submission"]


@dataclass
class AgentRun:
    """What one agent session produced. ``submission`` is None when the agent did not submit; ``failure`` and
    ``failure_kind`` say why. ``trace`` holds the session's trace lines (model turns and tool calls, in
    order); ``transcript`` the conversation without the system prompt (that is stored once per chain)."""

    section: str
    submission: str | None
    failure: str | None
    failure_kind: FailureKind | None
    turns: list[AgentTurn]
    trace: list[dict[str, Any]]
    transcript: list[dict[str, Any]]
    tool_counts: dict[str, int]
    counted_calls: int
    refused_calls: int
    stopped_by_code: bool
    evidence_returned: dict[str, int]
    elapsed_s: float
    records: list[Any] = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return round(sum(turn.record.cost_usd for turn in self.turns), 6)

    @property
    def cache_hits(self) -> int:
        return sum(turn.record.cache_hit for turn in self.turns)

    @property
    def tool_calls(self) -> int:
        return sum(self.tool_counts.values())

    def summary(self) -> dict[str, Any]:
        return {
            "submitted": self.submission is not None,
            "failure": self.failure,
            "failure_kind": self.failure_kind,
            "model_turns": len(self.turns),
            "tool_calls": self.tool_calls,
            "tool_counts": self.tool_counts,
            "counted_tool_calls": self.counted_calls,
            "refused_tool_calls": self.refused_calls,
            "stopped_by_code_after_submission": self.stopped_by_code,
            "evidence_returned": self.evidence_returned,
            "cost_usd": self.cost_usd,
            "cache_hits": self.cache_hits,
            "elapsed_s": self.elapsed_s,
        }


def run_rewrite_agent(
    session: RewriteSession,
    gateway: LLMGateway,
    *,
    chat_model: Any,
    system: str,
    node: str,
) -> AgentRun:
    """Run the rewrite agent on ``session``'s section (module docstring). The agent's own failures (step
    limit, no submission) come back in the result; a model call that fails after the gateway's retries raises
    (:class:`~papertrail.llm.LLMCallError`), as do :class:`~papertrail.llm.BudgetExceeded` and configuration
    errors: the round then fails as a whole and resumes from the cache (D-062 #5)."""
    from langchain.agents import create_agent
    from langgraph.errors import GraphRecursionError

    booking = GatewayBookingMiddleware(
        gateway,
        prompt_id=PROMPT_ID,
        role="agent",
        node=node,
        stop_when=lambda: session.submitted,
        on_turn=session.record_turn,
        # A tool call in every turn: a plain reply cannot end the session, only submit_section, the tool
        # budget or the step limit can (D-066; the first real sessions replied with text, handing nothing in).
        tool_choice="required",
    )
    agent = create_agent(
        chat_model, tools=make_rewrite_tools(session), system_prompt=system, middleware=[booking]
    )
    limit = session.settings.recursion_limit
    started = time.monotonic()
    final_messages = None
    failure: str | None = None
    failure_kind: FailureKind | None = None
    try:
        result = agent.invoke(
            {"messages": [HumanMessage(content=session.user_message())]}, config={"recursion_limit": limit}
        )
        final_messages = result["messages"]
    except GraphRecursionError:
        failure_kind = "recursion_limit"
        failure = (
            f"the agent hit the step limit (recursion_limit={limit}) after {len(booking.turns)} model turns "
            f"and {session.tool_calls} tool calls without submitting the section"
        )
    if session.submission is None and failure is None:
        failure_kind = "no_submission"
        failure = (
            f"the agent stopped after {len(booking.turns)} model turns and {session.tool_calls} tool calls "
            "without calling submit_section"
        )
    if session.submission is not None:
        failure, failure_kind = None, None
    transcript = [m for m in booking.transcript(final_messages) if m.get("type") != "system"]
    with session.lock:
        trace = [dict(line) for line in session.lines]
        evidence_returned = dict(sorted(session.evidence_returned.items()))
    return AgentRun(
        section=session.section,
        submission=session.submission,
        failure=failure,
        failure_kind=failure_kind,
        turns=list(booking.turns),
        trace=trace,
        transcript=transcript,
        tool_counts=session.tool_counts(),
        counted_calls=session.counted_calls,
        refused_calls=session.refused_calls,
        stopped_by_code=booking.stopped,
        evidence_returned=evidence_returned,
        elapsed_s=round(time.monotonic() - started, 3),
        records=[turn.record for turn in booking.turns],
    )


__all__ = [
    "LICENSE_FILE",
    "PROMPT_ID",
    "SKILL_FILE",
    "SUBMIT_NOW",
    "WORKING_TOOLS",
    "AgentRun",
    "HumanizerSettings",
    "RewriteContext",
    "RewriteSession",
    "SkillFileError",
    "make_rewrite_tools",
    "run_rewrite_agent",
    "skill_text",
    "style_score",
    "system_prompt",
    "user_message",
    "vendored_file",
]
