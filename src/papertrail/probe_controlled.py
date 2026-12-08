"""Base-model text that has to keep the content: levels B2 and B3 of the detector probes (build step 09D).

Level B1 showed what the base model writes when it is told nothing (``probe_generate``). Here it is shown the
author's notes of the paragraph. The notes are made from the paragraph's sentences by prompt ``probe_notes``
(judge model) and checked by code: terse fragments that keep every number and protected term and share no run
of eight words with the sentence. Strategy R's archived claim cards are not used as notes, because most of
them repeat the sentence word for word (BLOCKERS B-021) and a model that is shown the sentence copies it; the
cards still give each sentence its status (planned work or not) and its citation markers, and the audit
compares the result with them. The two human example paragraphs of the frame get notes the same way, so the
frame shows twice what a note and the text written from it look like (prompt ``base_draft_frame``).

**B2, a paragraph from its notes** (:func:`generate_b2`): each example paragraph is preceded by its notes as
a list, then come the notes of the target paragraph and its first words; the model writes on to the first
blank line. ``config.PROBE_B2_SAMPLES`` usable samples (length as in B1) go through the probe's deterministic
checks and a check for references the model made up; the ones that pass are audited
(``reauthor_audit``, as strategy R's candidates are) in seed order until ``config.PROBE_B2_SCANS`` have
passed. Those are registered for scanning. When no sample passes the checks, the one that fails the fewest is
registered "for reference only": it can never count as moved.

**B3, sentence by sentence** (:func:`generate_b3`): the frame shows every note followed by its sentence. For
sentence *i* of the target it ends after note *i*; ``candidates`` one-sentence continuations are sampled and
checked against that sentence (:func:`sentence_problems`): one sentence, exactly the numbers of the source
sentence, every protected term of it, planned work written as planned, no reference of its own, nothing
copied from the examples. The first candidate that passes is taken (the local detectors did not qualify as a
ranker, level R1). The source sentence's citation markers are then attached by code, before the final
punctuation. When no candidate passes, the writer model writes the sentence from the note (prompt
``probe_sentence``) and the sentence is marked as a fallback. The finished paragraph goes through the
checks and the audit like any probe; the share of sentences the base model wrote is recorded.

Nothing is loosened for the base model: the checks and the audit are the revision loop's own, plus the
made-up-reference check.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from papertrail import calibration_scan, config, probe, probe_generate
from papertrail import human_refs as refs
from papertrail.llm import LLMGateway, load_prompt
from papertrail.schemas import SECTION_TITLES
from papertrail.text import CITE_RE, split_sentences, strip_citations, word_count
from papertrail.tools import base_model

NOTES_PROMPT_ID = "probe_notes"
DRAFT_FRAME_PROMPT_ID = "base_draft_frame"
SENTENCE_PROMPT_ID = "probe_sentence"
NOTES_DIR = "notes"
B2_NOTES_HEADER = "Notes for the next paragraph:"
B3_INTRO = "Working draft. Each note is followed by the sentence written from it."
NOTE_LABEL = "Note:"
TEXT_LABEL = "Text:"
#: A note may not share a run of this many words with its sentence. Eight, not the six of the copy check
#: against the examples: a note has to keep the sentence's numbers, terms and hedges, and those alone make
#: runs of six (first real call: 'approximately 65.23% in under a year' counts as six words).
NOTE_OVERLAP_WORDS = 8
INVENTED_REFERENCE = "invented_reference"
SELECT_FIRST = "first"
SELECT_COVERAGE = "coverage"
_FUNCTION_WORDS = frozenset(
    "that this these those with from into over under than then when where which while have been being were "
    "will would could should their there them they what also such each only more most some very about".split()
)
#: A reference the model made up: "[12]", "[7-11]", "(Smith 2019)", "(Lee et al., 2021)", "et al."
INVENTED_REFERENCE_RE = re.compile(
    r"\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]|\([^()]*\b(?:19|20)\d{2}[a-z]?\s*\)|\bet al\b", re.I
)
PLAN_RE = re.compile(
    r"\b(?:will|shall|would|plan(?:s|ned)? to|propose(?:s|d)? to|aims? to|intends? to|going to"
    r"|is to be|are to be)\b",
    re.I,
)
_SENTENCE_END_RE = re.compile(r"([.!?][\"')\]]*)$")
_MARKER_SPACE_RE = re.compile(r"\s+([.,;:])")


class NoteDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int
    note: str


class NotesDraft(BaseModel):
    """Output of prompt ``probe_notes``: one note per sentence."""

    model_config = ConfigDict(extra="forbid")
    notes: list[NoteDraft]


class _NoEvents:
    """Stands in for a run store in ``ask_checked``: the probes belong to no run, so no event is logged."""

    def log_event(self, *_args: Any, **_kwargs: Any) -> None:
        return None


# =========================================================================== notes
def numbers_of(text: str) -> Counter:
    from papertrail.nodes.reauthor import number_counts

    return number_counts(text)


def note_limit(sentence: str) -> int:
    """The word limit of the note of ``sentence``: 60% of its words, at least 12."""
    return max(12, math.ceil(0.6 * word_count(sentence)))


def note_problems(
    sentences: Sequence[str],
    notes: Sequence[NoteDraft],
    protected: Sequence[str],
    *,
    references_allowed: bool = False,
) -> list[str]:
    """Why the notes do not fit the sentences (empty: they fit). ``references_allowed``: the sentences are a
    human example paragraph, which may name the authors it discusses ("Shah et al."); the notes of a probe
    paragraph may not carry a reference, because the run's markers are attached by code."""
    from papertrail.nodes.revision import terms_in

    if [note.n for note in notes] != list(range(1, len(sentences) + 1)):
        return [
            f"{len(notes)} note(s) numbered {[note.n for note in notes]} for {len(sentences)} sentence(s); "
            "give exactly one note per sentence, numbered 1, 2, ... in order"
        ]
    problems = []
    for number, (sentence, note) in enumerate(zip(sentences, notes, strict=True), start=1):
        text = note.note.strip()
        words, limit = word_count(text), note_limit(sentence)
        if words > limit:
            problems.append(f"note {number}: {words} words, the limit is {limit}")
        if not text:
            problems.append(f"note {number} is empty")
        missing = sorted(set(numbers_of(sentence)) - set(numbers_of(text)))
        if missing:
            problems.append(f"note {number}: the number(s) {', '.join(missing)} of the sentence are missing")
        extra = sorted(set(numbers_of(text)) - set(numbers_of(sentence)))
        if extra:
            problems.append(f"note {number}: the number(s) {', '.join(extra)} are not in the sentence")
        lost = [term for term in terms_in(sentence, protected) if term not in text]
        if lost:
            problems.append(f"note {number}: the term(s) {', '.join(lost)} must appear exactly as written")
        if "[@" in text or (not references_allowed and INVENTED_REFERENCE_RE.search(text)):
            problems.append(f"note {number}: no citation marker and no reference in a note")
        copied = refs.exemplar_overlap(text, sentence, n=NOTE_OVERLAP_WORDS)
        if copied:
            problems.append(
                f"note {number}: reuses the sentence's wording ('{copied[0]}'); write it in your own "
                "shorthand"
            )
    return problems


def make_notes(
    gateway: LLMGateway,
    *,
    section: str,
    sentences: Sequence[str],
    protected: Sequence[str],
    what: str,
    references_allowed: bool = False,
) -> list[str]:
    """One checked ``probe_notes`` call (re-asked once): the note of each sentence. Raises when problems are
    left, so that no level runs on notes that lost a number or copy the sentence."""
    from papertrail.nodes.checked import ask_checked
    from papertrail.nodes.revision import terms_in

    plain = [strip_citations(sentence).strip() for sentence in sentences]
    terms = list(dict.fromkeys(term for sentence in plain for term in terms_in(sentence, protected)))
    reply = ask_checked(
        _NoEvents(),  # type: ignore[arg-type]
        gateway,
        "judge",
        NOTES_PROMPT_ID,
        {
            "section": section,
            "protected_terms": ", ".join(terms) or "none",
            "sentences": "\n".join(
                f"{i}. (at most {note_limit(s)} words) {s}" for i, s in enumerate(plain, start=1)
            ),
        },
        NotesDraft,
        lambda draft: note_problems(plain, draft.notes, protected, references_allowed=references_allowed),
        what=what,
        stage="probe",
    )
    if reply.problems:
        raise probe.ProbeError(
            f"notes for {what} still have problems after one re-ask: " + "; ".join(reply.problems)
        )
    return [note.note.strip() for note in reply.draft.notes]


def paragraph_notes(
    gateway: LLMGateway, source: probe.ProbeParagraph, folder: Path | None = None
) -> list[dict[str, Any]]:
    """The notes of a probe paragraph, one entry per sentence with the sentence, its citation markers and the
    status of its claim card. Written once to ``notes/<paragraph>.json`` and read from there afterwards."""
    folder = folder or probe.results_dir()
    path = folder / NOTES_DIR / f"{source.id}.json"
    if path.is_file():
        return probe._read_json(path)["notes"]
    sentences = split_sentences(source.text)
    cards = list(source.cards or [])
    if len(cards) != len(sentences):
        raise probe.ProbeError(
            f"{source.id}: {len(cards)} archived claim card(s) for {len(sentences)} sentence(s); the levels "
            "that keep the content need one card per sentence"
        )
    notes = make_notes(
        gateway,
        section=SECTION_TITLES[source.section],
        sentences=sentences,
        protected=source.protected_terms,
        what=f"paragraph {source.id}",
    )
    entries = [
        {
            "n": number,
            "note": note,
            "sentence": sentence,
            "cite": " ".join(CITE_RE.findall(sentence)),
            "status": card["status"],
            "certainty": card["certainty"],
        }
        for number, (sentence, note, card) in enumerate(zip(sentences, notes, cards, strict=True), start=1)
    ]
    probe._write_json(
        path, {"paragraph": source.id, "prompt": load_prompt(NOTES_PROMPT_ID).ref, "notes": entries}
    )
    return entries


def exemplar_notes(
    gateway: LLMGateway, exemplar: refs.RefParagraph, folder: Path | None = None
) -> list[dict[str, Any]]:
    """The notes of a human example paragraph (its numeric bracket references removed first)."""
    folder = folder or probe.results_dir()
    path = folder / NOTES_DIR / f"{exemplar.id}.json"
    if path.is_file():
        return probe._read_json(path)["notes"]
    sentences = split_sentences(calibration_scan.scan_text(exemplar.text))
    notes = make_notes(
        gateway,
        section=exemplar.section_type.replace("_", " ").title(),
        sentences=sentences,
        protected=(),
        what=f"example paragraph {exemplar.id}",
        references_allowed=True,
    )
    entries = [
        {"n": number, "note": note, "sentence": sentence}
        for number, (sentence, note) in enumerate(zip(sentences, notes, strict=True), start=1)
    ]
    probe._write_json(
        path, {"paragraph": exemplar.id, "prompt": load_prompt(NOTES_PROMPT_ID).ref, "notes": entries}
    )
    return entries


# =========================================================================== frames
def _heading_then(section: str) -> str:
    return probe_generate.target_opening(section)


def notes_list(notes: Sequence[Mapping[str, Any]], *, with_markers: bool) -> str:
    """The notes of one paragraph as a list (level B2)."""
    lines = [B2_NOTES_HEADER]
    for entry in notes:
        cite = f" {entry['cite']}" if with_markers and entry.get("cite") else ""
        lines.append(f"- {entry['note']}{cite}")
    return "\n".join(lines)


def b2_frame(
    source: probe.ProbeParagraph,
    examples: Sequence[Sequence[Mapping[str, Any]]],
    target: Sequence[Mapping[str, Any]],
    *,
    lead: str,
) -> str:
    """Notes then paragraph, for the two examples; then the target's notes and its first words."""
    parts = [probe_generate.PRIOR_HEADING, ""]
    for notes in examples:
        parts += [
            notes_list(notes, with_markers=False),
            "",
            " ".join(entry["sentence"] for entry in notes),
            "",
        ]
    draft = "\n".join(parts) + "\n" + _heading_then(source.section) + notes_list(target, with_markers=True)
    return load_prompt(DRAFT_FRAME_PROMPT_ID).render({"title": source.title, "draft": f"{draft}\n\n{lead}"})


def b3_frame(
    source: probe.ProbeParagraph,
    examples: Sequence[Sequence[Mapping[str, Any]]],
    target: Sequence[Mapping[str, Any]],
    fixed: Sequence[str],
    *,
    opening: str = "",
) -> str:
    """Every note followed by its sentence; ends after the note of sentence ``len(fixed) + 1`` of the
    target, where the model writes that sentence. With ``opening`` (level B4) the frame ends with the first
    words of that sentence, and the model only finishes it."""
    parts = [B3_INTRO, "", probe_generate.PRIOR_HEADING, ""]
    for notes in examples:
        for entry in notes:
            parts += [f"{NOTE_LABEL} {entry['note']}", f"{TEXT_LABEL} {entry['sentence']}"]
        parts.append("")
    draft = "\n".join(parts) + "\n" + _heading_then(source.section)
    lines = []
    for entry, sentence in zip(target, fixed, strict=False):
        lines += [f"{NOTE_LABEL} {entry['note']}", f"{TEXT_LABEL} {strip_citations(sentence).strip()}"]
    lines += [f"{NOTE_LABEL} {target[len(fixed)]['note']}", f"{TEXT_LABEL} {opening}".rstrip()]
    return load_prompt(DRAFT_FRAME_PROMPT_ID).render(
        {"title": source.title, "draft": draft + "\n".join(lines)}
    )


# =========================================================================== checks on top of the probe's
def invented_references(text: str) -> list[str]:
    """References in ``text`` that are not the run's own citation markers: the model made them up."""
    return [match.group(0) for match in INVENTED_REFERENCE_RE.finditer(strip_citations(text))]


def checked(
    source: probe.ProbeParagraph,
    text: str,
    exemplars: Sequence[refs.RefParagraph],
    *,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """The probe's deterministic checks plus the made-up-reference check."""
    result = probe.check_text(source, text, exemplars=exemplars, runs_dir=runs_dir)
    invented = invented_references(text)
    if invented:
        result["failed"].append(INVENTED_REFERENCE)
        result["messages"].append(f"{INVENTED_REFERENCE}: {', '.join(invented[:6])}")
        result["passed"] = False
    result["invented_references"] = invented
    return result


def attach_markers(sentence: str, cite: str) -> str:
    """``sentence`` without markers of its own, with ``cite`` before its final punctuation."""
    body = _MARKER_SPACE_RE.sub(r"\1", " ".join(strip_citations(sentence).split()))
    if not cite:
        return body
    end = _SENTENCE_END_RE.search(body)
    if end is None:
        return f"{body} {cite}"
    return f"{body[: end.start()].rstrip()} {cite}{end.group(1)}"


def first_sentence(text: str) -> str:
    """The first sentence of a continuation (its first line only)."""
    line = next((part.strip() for part in text.splitlines() if part.strip()), "")
    sentences = split_sentences(line)
    return sentences[0].strip() if sentences else ""


def sentence_problems(
    entry: Mapping[str, Any],
    candidate: str,
    *,
    protected: Sequence[str],
    exemplars: Sequence[refs.RefParagraph] = (),
) -> list[str]:
    """Why ``candidate`` cannot be sentence ``entry["n"]`` (empty: it can). Compared with the source
    sentence: the same numbers, every protected term, planned work written as planned; and on its own: one
    finished sentence of 5 to 70 words, no reference, nothing copied from an example, not the source sentence
    itself."""
    from papertrail.nodes.revision import terms_in

    original = entry["sentence"]
    problems = []
    plain = strip_citations(candidate).strip()
    words = word_count(plain)
    if not plain or not _SENTENCE_END_RE.search(plain):
        problems.append("not a finished sentence")
    if len(split_sentences(plain)) > 1:
        problems.append("more than one sentence")
    if not 5 <= words <= 70:
        problems.append(f"{words} words (a sentence has 5 to 70)")
    wanted, given = numbers_of(original), numbers_of(plain)
    if wanted != given:
        missing, added = sorted((wanted - given).elements()), sorted((given - wanted).elements())
        problems.append(f"numbers differ from the note: missing {missing or 'none'}, added {added or 'none'}")
    lost = [term for term in terms_in(original, protected) if term not in plain]
    if lost:
        problems.append(f"term(s) missing: {', '.join(lost)}")
    if entry.get("status") == "our_plan" and not PLAN_RE.search(plain):
        problems.append("planned work is not written as planned")
    invented = invented_references(plain)
    if invented:
        problems.append(f"a reference of its own: {', '.join(invented[:3])}")
    for exemplar in exemplars:
        if refs.exemplar_overlap(plain, exemplar.text, n=config.REAUTHOR_OVERLAP_WORDS):
            problems.append(f"copies example {exemplar.id}")
    if " ".join(plain.split()) == " ".join(strip_citations(original).split()):
        problems.append("the source sentence itself")
    return problems


def content_words(text: str) -> set[str]:
    """The content words of ``text``: lower-case words of four or more letters, cut to their first six
    letters (so that "evaluate" and "evaluated" count as one), without a few function words."""
    words = re.findall(r"[a-z]{4,}", strip_citations(text).lower())
    return {word[:6] for word in words if word not in _FUNCTION_WORDS}


def note_coverage(note: str, candidate: str) -> float:
    """The share of the note's content words that the candidate sentence contains (0 to 1). A plain lexical
    measure of "does the sentence say what the note says"; it is not a detector score."""
    wanted = content_words(note)
    if not wanted:
        return 0.0
    return round(len(wanted & content_words(candidate)) / len(wanted), 4)


# =========================================================================== the audit
def audit_text(
    gateway: LLMGateway,
    source: probe.ProbeParagraph,
    text: str,
    *,
    soft_flags: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The content audit of strategy R (prompt ``reauthor_audit``, judge model) on one probe text against
    the source paragraph and its archived claim cards. ``status`` is passed only when all five checks hold;
    a missing verdict after one re-ask is a failure. Returns ``{"status", "record", "cost_usd"}``."""
    from papertrail.nodes import reauthor
    from papertrail.nodes.checked import ask_checked
    from papertrail.nodes.style_loop import R_AUDIT_PROMPT_ID
    from papertrail.nodes.verify import answered_problems
    from papertrail.schemas import (
        REAUTHOR_AUDIT_CHECKS,
        ClaimCardDraft,
        ReauthorAuditDraft,
        reauthor_audit_record,
    )

    if not source.cards:
        raise probe.ProbeError(
            f"{source.id} has no archived claim cards; the audit compares the text with them"
        )
    work = reauthor.ParagraphWork(
        section=source.section,
        index=source.index,
        count=source.index + 1,
        block_id=source.block_id,
        original=source.text,
        current=source.text,
        why=[],
        findings=[],
        cards=[ClaimCardDraft.model_validate(card) for card in source.cards],
    )
    attempt = reauthor.Attempt(number=1, text=text, soft_flags=[dict(flag) for flag in soft_flags])
    reply = ask_checked(
        _NoEvents(),  # type: ignore[arg-type]
        gateway,
        "judge",
        R_AUDIT_PROMPT_ID,
        {"section": SECTION_TITLES[source.section], "items": reauthor.audit_items_text([(work, attempt)])},
        ReauthorAuditDraft,
        lambda draft: answered_problems(
            [reauthor.block_id_in(item.item_id) for item in draft.items], [source.block_id], "items"
        ),
        what=f"audit of a probe text for {source.id}",
        stage="probe",
    )
    cost = round(sum(float(a["cost_usd"]) for a in reply.attempts), 6)
    verdict = next((i for i in reply.draft.items if reauthor.block_id_in(i.item_id) == source.block_id), None)
    if verdict is None:
        return {
            "status": probe.AUDIT_FAILED,
            "record": None,
            "failed": [reauthor.AUDIT_MISSING],
            "cost_usd": cost,
        }
    record = reauthor_audit_record(
        verdict,
        target=source.block_id,
        model=gateway.model_for("judge"),
        prompt_id=load_prompt(R_AUDIT_PROMPT_ID).ref,
    )
    failed = [reauthor.AUDIT_CHECK_CODES[name] for name in REAUTHOR_AUDIT_CHECKS if not record.checks[name]]
    return {
        "status": probe.AUDIT_PASSED if not failed else probe.AUDIT_FAILED,
        "record": record.model_dump(mode="json"),
        "failed": failed,
        "cost_usd": cost,
    }


# =========================================================================== B2
def generate_b2(
    gateway: LLMGateway,
    client: base_model.OllamaClient,
    source: probe.ProbeParagraph,
    *,
    pool: Mapping[str, Sequence[refs.RefParagraph]] | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
    warm_up: bool = True,
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """Level B2 for one paragraph (module docstring). Returns the generation record, also written to
    ``generation/B2/<paragraph>.json``."""
    folder = folder or probe.results_dir()
    pool = pool if pool is not None else refs.require_exemplar_pool()
    exemplars = probe_generate.frame_exemplars(source, pool)
    everyone = [p for paragraphs in pool.values() for p in paragraphs]
    example_notes = [exemplar_notes(gateway, exemplar, folder) for exemplar in exemplars]
    target = paragraph_notes(gateway, source, folder)
    lead = probe_generate.lead_words(source)
    frame = b2_frame(source, example_notes, target, lead=lead)
    model = gateway.model_for(base_model.ROLE)
    if warm_up:
        base_model.complete(
            gateway,
            client,
            frame,
            base_model.Sampling(seed=0, num_predict=1),
            cache=False,
            node="probe/warm_up",
        )
    samples: list[dict[str, Any]] = []
    usable: list[dict[str, Any]] = []
    for attempt in range(config.PROBE_B2_MAX_ATTEMPTS):
        if len(usable) >= config.PROBE_B2_SAMPLES:
            break
        sampling = base_model.Sampling(
            seed=probe_generate.seed_for("B2", source.id, attempt),
            num_predict=config.PROBE_B1_MAX_TOKENS,
            stop=("\n\n",),
        )
        completion = base_model.complete(
            gateway, client, frame, sampling, prompt_id=DRAFT_FRAME_PROMPT_ID, node="probe/B2"
        )
        text, how = probe_generate.fit_length(f"{lead}{completion.text}", source.words)
        sample: dict[str, Any] = {
            "attempt": attempt,
            "seed": sampling.seed,
            "done_reason": completion.done_reason,
            "raw": completion.text,
            "usable": text is not None,
            "fit": how,
            "text": text,
            "words": word_count(text) if text else 0,
        }
        if text is not None:
            sample["checks"] = checked(source, text, everyone, runs_dir=runs_dir)
            usable.append(sample)
        samples.append(sample)
        outcome = (
            f"dropped ({how})"
            if text is None
            else "checks passed"
            if sample["checks"]["passed"]
            else "checks failed: " + ", ".join(sample["checks"]["failed"])
        )
        progress(f"  {source.id} seed {sampling.seed}: {outcome}")
    if len(usable) < config.PROBE_B2_SAMPLES:
        raise probe.ProbeError(
            f"{source.id}: only {len(usable)} usable sample(s) from {len(samples)} seeds; "
            f"{config.PROBE_B2_SAMPLES} are needed (nothing was registered)"
        )
    passing = [s for s in usable if s["checks"]["passed"]]
    audit_cost = 0.0
    passed_audit: list[dict[str, Any]] = []
    for sample in passing:
        if len(passed_audit) >= config.PROBE_B2_SCANS:
            break
        sample["audit"] = audit_text(
            gateway, source, sample["text"], soft_flags=sample["checks"]["quality_guard"]["soft"]
        )
        audit_cost += sample["audit"]["cost_usd"]
        progress(f"  {source.id} seed {sample['seed']}: audit {sample['audit']['status']}")
        if sample["audit"]["status"] == probe.AUDIT_PASSED:
            passed_audit.append(sample)
    if passed_audit:
        chosen = [(s, "passed the checks and the audit") for s in passed_audit]
    elif passing:
        chosen = [(passing[0], "passed the checks, failed the audit; for reference only")]
    else:
        nearest = min(usable, key=lambda s: (len(s["checks"]["failed"]), s["attempt"]))
        chosen = [(nearest, "no sample passed the checks; the one failing the fewest, for reference only")]
    registered = []
    for sample, why in chosen:
        record = probe.add_probe(
            method="base_notes",
            source=source,
            text=sample["text"],
            generator=model,
            note=f"B2 sample of seed {sample['seed']}: {why}",
            generation={
                "level": "B2",
                "seed": sample["seed"],
                "attempt": sample["attempt"],
                "fit": sample["fit"],
                "lead": lead,
                "exemplars": [e.id for e in exemplars],
                "prompt": load_prompt(DRAFT_FRAME_PROMPT_ID).ref,
                "notes_prompt": load_prompt(NOTES_PROMPT_ID).ref,
            },
            cost_usd=sample.get("audit", {}).get("cost_usd", 0.0),
            exemplars=everyone,
            folder=folder,
            runs_dir=runs_dir,
        )
        _apply_extra(record["id"], sample, folder)
        sample["probe"] = record["id"]
        registered.append(record["id"])
    record = {
        "level": "B2",
        "paragraph": source.id,
        "model": model,
        "prompt": load_prompt(DRAFT_FRAME_PROMPT_ID).ref,
        "frame": frame,
        "lead": lead,
        "exemplars": [e.id for e in exemplars],
        "length_range_words": list(probe_generate.length_range(source.words)),
        "samples": samples,
        "usable": len(usable),
        "passed_checks": len(passing),
        "passed_audit": len(passed_audit),
        "audit_cost_usd": round(audit_cost, 6),
        "registered": registered,
    }
    probe._write_json(folder / probe.GENERATION_DIR / "B2" / f"{source.id}.json", record)
    return record


def _apply_extra(probe_id: str, sample: Mapping[str, Any], folder: Path) -> None:
    """Carry the made-up-reference check and the audit of a sample over to its probe record."""
    stored = probe._read_json(probe.probe_path(probe_id, folder))
    checks = stored["checks"]
    invented = sample["checks"].get("invented_references") or []
    if invented and INVENTED_REFERENCE not in checks["failed"]:
        checks["failed"].append(INVENTED_REFERENCE)
        checks["messages"].append(f"{INVENTED_REFERENCE}: {', '.join(invented[:6])}")
        checks["passed"] = False
    checks["invented_references"] = invented
    fields: dict[str, Any] = {"checks": checks}
    if "audit" in sample:
        fields["audit"] = {"status": sample["audit"]["status"], "record": sample["audit"]["record"]}
    probe.update_probe(probe_id, folder, **fields)


# =========================================================================== B3
def _fallback_sentence(
    gateway: LLMGateway,
    source: probe.ProbeParagraph,
    entry: Mapping[str, Any],
    fixed: Sequence[str],
    count: int,
    exemplars: Sequence[refs.RefParagraph],
) -> tuple[str | None, dict[str, Any]]:
    """The writer model writes one sentence from its note (re-asked once). None when it still fails."""
    from papertrail.nodes.checked import ask_text_checked
    from papertrail.nodes.revision import terms_in

    original = entry["sentence"]
    reply = ask_text_checked(
        _NoEvents(),  # type: ignore[arg-type]
        gateway,
        SENTENCE_PROMPT_ID,
        {
            "index": entry["n"],
            "count": count,
            "section": SECTION_TITLES[source.section],
            "previous": "\n".join(strip_citations(s).strip() for s in fixed) or "(none yet)",
            "note": entry["note"],
            "numbers": ", ".join(sorted(numbers_of(original).elements())) or "none",
            "terms": ", ".join(terms_in(original, source.protected_terms)) or "none",
        },
        lambda text: sentence_problems(
            entry, first_sentence(text), protected=source.protected_terms, exemplars=exemplars
        ),
        what=f"sentence {entry['n']} of {source.id}",
        stage="probe",
    )
    log = {
        "attempts": reply.attempts,
        "problems_left": reply.problems,
        "cost_usd": round(sum(float(a["cost_usd"]) for a in reply.attempts), 6),
    }
    return (None if reply.problems else first_sentence(reply.text)), log


def generate_b3(
    gateway: LLMGateway,
    client: base_model.OllamaClient,
    source: probe.ProbeParagraph,
    *,
    candidates: int | None = None,
    select: str = SELECT_FIRST,
    pool: Mapping[str, Sequence[refs.RefParagraph]] | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
    warm_up: bool = True,
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """Level B3 for one paragraph (module docstring), with ``candidates`` one-sentence samples per sentence
    (default ``config.PROBE_B3_CANDIDATES``). ``select`` says which passing candidate is taken: the first in
    seed order, or the one that covers most of the note's content words (:func:`note_coverage`; ties go to
    the earlier seed). Returns the generation record, also written to
    ``generation/<level>/<paragraph>.json``; the level is ``B3``, or ``B3-<candidates>[-coverage]`` for
    other settings, and it is part of the seeds."""
    if select not in (SELECT_FIRST, SELECT_COVERAGE):
        raise probe.ProbeError(f"unknown selection {select!r}; expected {SELECT_FIRST} or {SELECT_COVERAGE}")
    folder = folder or probe.results_dir()
    candidates = candidates or config.PROBE_B3_CANDIDATES
    level = "B3"
    if candidates != config.PROBE_B3_CANDIDATES or select != SELECT_FIRST:
        level = f"B3-{candidates}" + ("" if select == SELECT_FIRST else f"-{select}")
    pool = pool if pool is not None else refs.require_exemplar_pool()
    exemplars = probe_generate.frame_exemplars(source, pool)
    everyone = [p for paragraphs in pool.values() for p in paragraphs]
    example_notes = [exemplar_notes(gateway, exemplar, folder) for exemplar in exemplars]
    target = paragraph_notes(gateway, source, folder)
    model = gateway.model_for(base_model.ROLE)
    fixed: list[str] = []
    steps: list[dict[str, Any]] = []
    cost = 0.0
    failed_at = None
    for entry in target:
        frame = b3_frame(source, example_notes, target, fixed)
        if warm_up and not fixed:
            base_model.complete(
                gateway,
                client,
                frame,
                base_model.Sampling(seed=0, num_predict=1),
                cache=False,
                node="probe/warm_up",
            )
        tried = []
        chosen = None
        for attempt in range(candidates):
            sampling = base_model.Sampling(
                seed=probe_generate.seed_for(f"{level}|s{entry['n']}", source.id, attempt),
                num_predict=config.PROBE_B3_MAX_TOKENS,
                stop=("\n",),
            )
            completion = base_model.complete(
                gateway, client, frame, sampling, prompt_id=DRAFT_FRAME_PROMPT_ID, node=f"probe/{level}"
            )
            candidate = first_sentence(completion.text)
            problems = sentence_problems(
                entry, candidate, protected=source.protected_terms, exemplars=exemplars
            )
            tried.append(
                {
                    "attempt": attempt,
                    "seed": sampling.seed,
                    "raw": completion.text,
                    "sentence": candidate,
                    "problems": problems,
                    "note_coverage": note_coverage(entry["note"], candidate),
                }
            )
        passed = [t for t in tried if not t["problems"]]
        if passed and select == SELECT_COVERAGE:
            chosen = max(passed, key=lambda t: (t["note_coverage"], -t["attempt"]))["sentence"]
        elif passed:
            chosen = passed[0]["sentence"]
        step: dict[str, Any] = {"n": entry["n"], "note": entry["note"], "frame": frame, "candidates": tried}
        passing = sum(1 for t in tried if not t["problems"])
        if chosen is not None:
            step["written_by"] = "base"
        else:
            chosen, log = _fallback_sentence(gateway, source, entry, fixed, len(target), exemplars)
            cost += log["cost_usd"]
            step["fallback"] = log
            step["written_by"] = "writer_fallback" if chosen is not None else "nobody"
        progress(
            f"  {source.id} sentence {entry['n']}: {passing} of {len(tried)} base candidate(s) passed; "
            f"written by {step['written_by']}"
        )
        if chosen is None:
            failed_at = entry["n"]
            steps.append(step)
            break
        step["sentence"] = attach_markers(chosen, entry.get("cite", ""))
        fixed.append(step["sentence"])
        steps.append(step)
    record: dict[str, Any] = {
        "level": level,
        "paragraph": source.id,
        "model": model,
        "candidates_per_sentence": candidates,
        "select": select,
        "prompt": load_prompt(DRAFT_FRAME_PROMPT_ID).ref,
        "exemplars": [e.id for e in exemplars],
        "steps": steps,
        "registered": [],
    }
    if failed_at is not None:
        record["failed"] = f"sentence {failed_at} could not be written by the base model or the fallback"
        probe._write_json(folder / probe.GENERATION_DIR / level / f"{source.id}.json", record)
        return record
    text = " ".join(fixed)
    by_base = sum(1 for s in steps if s["written_by"] == "base")
    checks = checked(source, text, everyone, runs_dir=runs_dir)
    sample: dict[str, Any] = {"checks": checks}
    if checks["passed"]:
        sample["audit"] = audit_text(gateway, source, text, soft_flags=checks["quality_guard"]["soft"])
        cost += sample["audit"]["cost_usd"]
    why = (
        "checks failed; for reference only"
        if not checks["passed"]
        else f"checks passed, audit {sample['audit']['status']}"
    )
    stored = probe.add_probe(
        method="base_stitch",
        source=source,
        text=text,
        generator=f"{model}" + (f" + {gateway.model_for('writer')} fallback" if by_base < len(steps) else ""),
        note=(
            f"{level}: {by_base} of {len(steps)} sentences by the base model, candidate chosen: {select}; "
            f"{why}"
        ),
        generation={
            "level": level,
            "candidates_per_sentence": candidates,
            "select": select,
            "base_sentences": by_base,
            "sentences": len(steps),
            "written_by": [s["written_by"] for s in steps],
            "exemplars": [e.id for e in exemplars],
            "prompt": load_prompt(DRAFT_FRAME_PROMPT_ID).ref,
            "notes_prompt": load_prompt(NOTES_PROMPT_ID).ref,
        },
        cost_usd=cost,
        exemplars=everyone,
        folder=folder,
        runs_dir=runs_dir,
    )
    _apply_extra(stored["id"], sample, folder)
    record |= {
        "text": text,
        "base_sentences": by_base,
        "sentences": len(steps),
        "checks": checks,
        "audit": sample.get("audit"),
        "cost_usd": round(cost, 6),
        "registered": [stored["id"]],
    }
    probe._write_json(folder / probe.GENERATION_DIR / level / f"{source.id}.json", record)
    return record


__all__ = [
    "DRAFT_FRAME_PROMPT_ID",
    "INVENTED_REFERENCE",
    "NOTES_PROMPT_ID",
    "SELECT_COVERAGE",
    "SELECT_FIRST",
    "SENTENCE_PROMPT_ID",
    "NoteDraft",
    "NotesDraft",
    "attach_markers",
    "audit_text",
    "b2_frame",
    "b3_frame",
    "checked",
    "content_words",
    "exemplar_notes",
    "first_sentence",
    "generate_b2",
    "generate_b3",
    "invented_references",
    "make_notes",
    "note_coverage",
    "note_limit",
    "note_problems",
    "notes_list",
    "paragraph_notes",
    "sentence_problems",
]
