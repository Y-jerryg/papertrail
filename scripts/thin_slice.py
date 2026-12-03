"""End-to-end thin slice (build step 04, part C). Throwaway script: delete after step 11.

search_arxiv (5 papers with abstracts for eval/tasks/dev/DEV-01.yaml) -> one ``writer`` call writing a
250-300-word Related Work paragraph that cites [@S01] ... [@S05] -> style score -> one ``writer`` call
with ``revise_targeted_block`` -> quality guard -> print the text before and after, both scores, the
guard result and the total cost.

Crude on purpose, but never faked: the citation keys are the five papers really retrieved, every model
call goes through the LLM gateway (ledger, cache, budget), and every problem the script can detect
(invented key, number not found in the cited abstracts, guard rejection, no score gain, edits outside the
flagged sentences ...) is appended to eval/failures.jsonl. The linter and guard are the ported copies
``papertrail.tools.style_lint`` and ``papertrail.tools.quality``, which give the same results as
``reference/style_lint.py`` and ``reference/quality_guard.py`` on the default configuration (DEVLOG, step
08 entry). Semantic Scholar is not used: it answered HTTP 429 without a key (BLOCKERS B-001).

Everything is saved in a run folder: runs/<run_id>/sources.json and runs/<run_id>/thin_slice/*.

Run: ``uv run python scripts/thin_slice.py``. Two writer calls, about $0.01-0.05; a repeat run is served
from the LLM cache ($0); a finding already in eval/failures.jsonl is not appended again.
"""

from __future__ import annotations

import re
import sys
from typing import Any

from papertrail import config
from papertrail.llm import LLMError, LLMGateway
from papertrail.schemas import Source, load_task, make_source_key
from papertrail.store import RunStore, append_failure, read_jsonl
from papertrail.text import (
    cite_keys,
    normalize_text,
    split_paragraphs,
    split_sentences,
    strip_citations,
    word_count,
)
from papertrail.tools.paper_tools import LiteratureSession, make_search_arxiv_tool
from papertrail.tools.quality import ACRONYM_RE, NUMBER_RE, check_revision
from papertrail.tools.style_lint import StyleReport, lint

TASK_FILE = config.TASKS_DIR / "dev" / "DEV-01.yaml"
QUERY = "bitcoin price prediction machine learning"
N_SOURCES = 5
WORDS = (250, 300)
SECTION = "related_work"
NODE = "thin_slice"
CITE_MARKER_RE = re.compile(r"\[@S\d{2,3}(?:;\s*@S\d{2,3})*\]")


def rule(title: str) -> None:
    print(f"\n{'=' * 20} {title} {'=' * max(0, 60 - len(title))}")


def sentences(text: str) -> list[str]:
    return [s for p in split_paragraphs(text) for s in split_sentences(p)]


def numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in NUMBER_RE.findall(strip_citations(text))]


def score_lines(report: StyleReport, text: str) -> list[str]:
    lines = [
        f"density {report.density} per 1,000 words "
        f"({float(report.weighted_total)} weighted issues in {report.words} words)"
    ]
    categories = {name: value for name, value in report.by_category().items() if value}
    lines.append(f"by category: {categories or 'none'}")
    for f in report.findings:
        where = "paragraph-level" if f.sentence < 0 else f"sentence {sentence_number(text, f) + 1}"
        lines.append(f'  - {where}: {f.category}/{f.rule} (weight {f.weight}) "{f.match}"')
    return lines


def block_findings(report: StyleReport) -> list[Any]:
    """Sentence-level findings with weight: what revise_targeted_block is asked to fix."""
    return [f for f in report.findings if f.sentence >= 0 and f.weight > 0]


def sentence_number(text: str, finding: Any) -> int:
    """0-based position of a finding's sentence in the whole text. The linter counts sentences within a
    paragraph; the prompt numbers them through the text (the same thing for a single paragraph)."""
    counts = [len(split_sentences(p)) for p in split_paragraphs(text)]
    return sum(counts[: finding.paragraph]) + finding.sentence


def utf8_output() -> None:
    """Print UTF-8 whatever the console code page (curly quotes in abstracts break GBK consoles)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def logged_before(stage: str, type_: str, summary: str) -> bool:
    """True if eval/failures.jsonl already holds this finding (same stage, type and summary). A repeat run
    answered from the LLM cache produces the same texts, so its findings are not appended twice."""
    path = config.failures_file()
    if not path.exists():
        return False
    return any(
        (item.get("stage"), item.get("type"), item.get("summary")) == (stage, type_, summary)
        for item in read_jsonl(path)
    )


def main() -> int:
    utf8_output()
    config.load_env()
    brief, _meta = load_task(TASK_FILE)
    store = RunStore.create(brief, mode="quick")
    store.update_manifest(status="running")
    evidence = f"runs/{store.run_id}/thin_slice/summary.json"
    findings_log: list[dict[str, Any]] = []

    def finding(type_: str, summary: str, *, detected_by: str = "runtime", severity: int = 2) -> None:
        findings_log.append(
            {"type": type_, "summary": summary, "detected_by": detected_by, "severity": severity}
        )
        print(f"  FINDING [{type_}] {summary}")

    print(f"Run {store.run_id} (task {brief.task_id}: {brief.area})")

    # ------------------------------------------------------------------ 1. retrieval
    rule("1. search_arxiv")
    session = LiteratureSession.from_config(use_s2=False, store=store, task_id=brief.task_id)
    search_arxiv = make_search_arxiv_tool(session)
    args = {"query": QUERY, "date_from": str(brief.year_from), "limit": 10}
    tool_text = search_arxiv.invoke(args)
    outcome = session.outcomes[-1]
    session.close()
    print(f"search_arxiv({args}) -> {len(outcome.papers)} papers, from cache: {outcome.from_cache}")
    if outcome.error:
        print(f"error: the search failed: {outcome.error}", file=sys.stderr)
        store.update_manifest(status="failed")
        return 1
    chosen = [p for p in outcome.papers if p.abstract][:N_SOURCES]
    if len(chosen) < N_SOURCES:
        print(f"error: only {len(chosen)} results with an abstract; need {N_SOURCES}", file=sys.stderr)
        store.update_manifest(status="failed")
        return 1
    reason = f"thin slice: one of the first {N_SOURCES} arXiv results with an abstract for {QUERY!r}"
    sources = [p.to_source(make_source_key(i), selected_reason=reason) for i, p in enumerate(chosen, start=1)]
    store.write_json("sources.json", sources, schema=list[Source])
    store.write_text("thin_slice/search_arxiv_tool_output.txt", tool_text)
    for s in sources:
        about = f"{s.title} {s.abstract}"
        on_topic = bool(re.search(r"bitcoin|btc|crypto", about, re.I)) and bool(
            re.search(r"predict|forecast", about, re.I)
        )
        print(f"  {s.key} {s.external_id} ({s.year}) {s.title} | mentions bitcoin and prediction: {on_topic}")
        if not on_topic:
            finding(
                "retrieval_irrelevant",
                f"thin slice: {s.key} ARXIV:{s.external_id} {s.title!r} does not mention both Bitcoin and "
                "prediction/forecasting (keyword check)",
            )

    # ------------------------------------------------------------------ 2. write
    rule("2. writer: Related Work paragraph")
    gateway = LLMGateway(store=store, node=NODE)
    listing = "\n\n".join(f"{s.key} | {s.year} | {s.title} | {s.abstract}" for s in sources)
    try:
        before, call_write = gateway.call_text(
            "writer", "thin_slice_related_work", {"area": brief.area, "sources": listing}
        )
    except LLMError as exc:
        print(f"error: the writer call failed: {exc}", file=sys.stderr)
        store.update_manifest(status="failed")
        return 1
    store.write_text("thin_slice/before.md", before + "\n")
    print(before)
    keys = {s.key for s in sources}
    used = cite_keys(before)
    words_before = word_count(before)
    print(
        f"\nwords: {words_before} (asked for {WORDS[0]}-{WORDS[1]}); citation keys used: {sorted(set(used))}"
    )
    invented = sorted(set(used) - keys)
    if invented:
        finding(
            "claim_unsupported", f"thin slice: the writer cited keys that were never retrieved: {invented}"
        )
    uncited = sorted(keys - set(used))
    if uncited:
        print(f"  note: sources never cited: {uncited}")
    no_marker = [f"{i}: {s[:120]}" for i, s in enumerate(sentences(before), start=1) if not cite_keys(s)]
    print(f"  sentences without a citation marker: {no_marker or 'none'}")
    print("  (printed for review: an uncited sentence is wrong only if it states something about prior work)")
    stray = re.findall(r"(?<!@)\bS0\d\b", CITE_MARKER_RE.sub("", before))
    if stray:
        finding("other", f"thin slice: source keys outside [@Sxx] markers: {stray}", severity=1)
    if len(split_paragraphs(before)) != 1:
        finding(
            "other", f"thin slice: asked for one paragraph, got {len(split_paragraphs(before))}", severity=1
        )
    if not WORDS[0] <= words_before <= WORDS[1]:
        finding(
            "other",
            f"thin slice: paragraph has {words_before} words, asked for {WORDS[0]}-{WORDS[1]}",
            severity=1,
        )
    abstracts = {s.key: s.abstract or "" for s in sources}
    for sentence in sentences(before):
        cited_text = " ".join(abstracts.get(k, "") for k in cite_keys(sentence))
        missing = [n for n in numbers(sentence) if n not in numbers(cited_text)]
        if missing:
            finding(
                "number_mismatch",
                f"thin slice: numbers {missing} are not in the abstracts cited by: {sentence[:160]!r}",
            )

    # ------------------------------------------------------------------ 3. score
    rule("3. style score before (rule-based style issues; not an AI detector)")
    report_before = lint(before)
    store.write_json("thin_slice/style_before.json", report_before.to_dict())
    print("\n".join(score_lines(report_before, before)))

    # ------------------------------------------------------------------ 4. revise
    rule("4. writer: revise_targeted_block")
    targets = block_findings(report_before)
    paragraph_level = [f for f in report_before.findings if f.sentence < 0]
    if paragraph_level:
        print(
            "not sent (paragraph-level, step 09's revise_targeted_section handles them): "
            + ", ".join(f"{f.category}/{f.rule}" for f in paragraph_level)
        )
    if not targets:
        print("no sentence-level findings: nothing for revise_targeted_block to fix; no revision call made")
        store.update_manifest(status="completed")
        return 0
    finding_lines = "\n".join(
        f'{sentence_number(before, f) + 1} | {f.category}/{f.rule} | "{f.match}" | {f.hint}' for f in targets
    )
    markers = CITE_MARKER_RE.findall(before)
    acronyms = sorted(set(ACRONYM_RE.findall(strip_citations(before))))
    variables = {
        "section": "Related Work",
        "text": before,
        "findings": finding_lines,
        "numbers": ", ".join(numbers(before)) or "none",
        "cite_markers": ", ".join(markers) or "none",
        "protected_terms": ", ".join(acronyms) or "none",
    }
    print(f"findings sent:\n{finding_lines}")
    try:
        after, call_revise = gateway.call_text("writer", "revise_targeted_block", variables)
    except LLMError as exc:
        print(f"error: the revision call failed: {exc}", file=sys.stderr)
        store.update_manifest(status="failed")
        return 1
    store.write_text("thin_slice/after.md", after + "\n")
    print(f"\n{after}")

    # ------------------------------------------------------------------ 5. score again and guard
    rule("5. style score after")
    report_after = lint(after)
    store.write_json("thin_slice/style_after.json", report_after.to_dict())
    print("\n".join(score_lines(report_after, after)))

    rule("6. quality guard (strict mode)")
    guard = check_revision(before, after, section=SECTION, protected_terms=acronyms)
    store.write_json("thin_slice/guard.json", guard.to_dict())
    print(f"passed: {guard.passed}")
    print(f"hard failures: {guard.hard or 'none'}")
    print(f"soft flags: {guard.soft or 'none'}")
    print(f"metrics: {guard.metrics}")

    # ------------------------------------------------------------------ 6. what changed
    rule("7. checks on the revision")
    flagged = {sentence_number(before, f) for f in targets}
    before_sentences = sentences(before)
    after_set = {normalize_text(s) for s in sentences(after)}
    changed_unflagged = [
        f"{i + 1}: {s[:100]}"
        for i, s in enumerate(before_sentences)
        if i not in flagged and normalize_text(s) not in after_set
    ]
    same_shape = len(before_sentences) == len(sentences(after))
    after_rules = {(sentence_number(after, f), f.rule) for f in report_after.findings if f.sentence >= 0}
    still_flagged = [
        f"sentence {sentence_number(before, f) + 1}: {f.rule}"
        for f in targets
        if (sentence_number(before, f), f.rule) in after_rules
    ]
    print(f"sentences before/after: {len(before_sentences)}/{len(sentences(after))}")
    print(f"unflagged sentences that changed: {len(changed_unflagged)}")
    for line in changed_unflagged:
        print(f"  - {line}")
    if same_shape:
        print(f"flagged rules that still fire in the same sentence: {still_flagged or 'none'}")
    keys_after = cite_keys(after)
    print(f"citation keys before/after: {sorted(used)} / {sorted(keys_after)}")
    print(f"numbers before/after: {numbers(before)} / {numbers(after)}")
    issues_before, issues_after = float(report_before.weighted_total), float(report_after.weighted_total)
    delta = round(report_after.density - report_before.density, 2)
    print(f"weighted style issues: {issues_before} -> {issues_after}")
    print(
        f"style density: {report_before.density} -> {report_after.density} (change {delta:+}; words "
        f"{report_before.words} -> {report_after.words})"
    )
    if not guard.passed:
        finding(
            "revision_rejected_hard",
            f"thin slice: the guard rejected the revision: {guard.hard}",
            detected_by="guard",
        )
    # A gain means fewer weighted issues. The density alone also falls when the text merely gets longer.
    if issues_after > issues_before:
        finding(
            "score_regression", f"thin slice: weighted style issues rose {issues_before} -> {issues_after}"
        )
    elif issues_after == issues_before:
        finding(
            "no_gain",
            f"thin slice: weighted style issues unchanged at {issues_before}; the density moved "
            f"{report_before.density} -> {report_after.density} only through the word count "
            f"({report_before.words} -> {report_after.words}); still flagged: {still_flagged or 'none'}",
        )
    if changed_unflagged:
        finding(
            "other",
            f"thin slice: revise_targeted_block changed {len(changed_unflagged)} sentence(s) that had no "
            f"finding (asked to leave them word for word): {changed_unflagged[:3]}",
            severity=1,
        )
    invented_after = sorted(set(keys_after) - keys)
    if invented_after:
        finding("claim_unsupported", f"thin slice: the revision cites keys never retrieved: {invented_after}")

    # ------------------------------------------------------------------ 7. totals and the failure log
    rule("8. cost")
    calls = [call_write, call_revise]
    total = sum(c.cost_usd for c in calls)
    for c in calls:
        tokens = f"input {c.input_tokens}, output {c.output_tokens} (reasoning {c.reasoning_tokens})"
        print(f"  {c.prompt_id}: ${c.cost_usd:.6f}, {tokens}, cache hit: {c.cache_hit}, {c.latency_s:.1f} s")
    print(f"total cost of this run: ${total:.6f}")
    replay = all(c.cache_hit for c in calls)
    if replay:
        print("(both model calls were answered from the LLM cache: same texts as the run that made them)")
    summary = {
        "run_id": store.run_id,
        "task_id": brief.task_id,
        "query": QUERY,
        "search_args": args,
        "sources": [
            {"key": s.key, "arxiv_id": s.external_id, "year": s.year, "title": s.title} for s in sources
        ],
        "prompts": [c.prompt_id for c in calls],
        "calls": [c.model_dump(mode="json") for c in calls],
        "words_before": words_before,
        "words_after": word_count(after),
        "style_before": report_before.density,
        "style_after": report_after.density,
        "findings_sent": finding_lines,
        "guard": guard.to_dict(),
        "changed_unflagged_sentences": changed_unflagged,
        "flagged_rules_still_firing": still_flagged,
        "sentences_without_citation_marker": no_marker,
        "weighted_issues_before": issues_before,
        "weighted_issues_after": issues_after,
        "findings": findings_log,
        "replayed_from_cache": replay,
        "total_cost_usd": total,
    }
    store.write_json("thin_slice/summary.json", summary)
    appended = 0
    for item in findings_log:
        if logged_before(NODE, item["type"], item["summary"]):
            print(
                f"  already in the failure log, not appended again: [{item['type']}] {item['summary'][:80]}"
            )
            continue
        append_failure(
            stage=NODE,
            run_id=store.run_id,
            task_id=brief.task_id,
            evidence_path=evidence,
            **{key: item[key] for key in ("type", "summary", "detected_by", "severity")},
        )
        appended += 1
    print(f"{appended} finding(s) appended to {config.failures_file()}")
    store.update_manifest(status="completed")
    print(f"artefacts: {store.root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
