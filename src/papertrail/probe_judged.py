"""Level B4 of the detector probes (build step 09D): level B3 with three changes.

B4 was added on 2026-12-08, after the results of B3 were seen and outside the decision table of the step
file, at the user's request. It answers one more question: do the base model's sentences keep the content
when each one is anchored and checked for meaning before it is taken? Three things differ from B3
(:mod:`papertrail.probe_controlled`):

1. **The opening of every sentence is given by code** (:func:`sentence_opening`): the first three to six
   words of the source sentence, up to and including its first verb group. The frame ends with these words
   and the base model only finishes the sentence. The words are never changed. Without a part-of-speech
   tagger the verb is found with a list of auxiliaries and of common verbs of academic prose
   (:data:`VERB_STEMS`); when no verb is found among the first six words, the opening is those six words.
2. **A judge model checks each candidate against its note** before it is taken (prompt
   ``probe_sentence_check``): does it say what the note says, is it attributed to the right party (earlier
   work or the authors), is it planned or done as the claim card says, is nothing added. Candidates are
   sampled one at a time, at most ``config.PROBE_B4_CANDIDATES`` per sentence; a candidate goes to the judge
   only after it passed the deterministic sentence checks of B3; the first one the judge passes is taken.
   Nothing is ranked.
3. **The fallback is written from the claim card** (prompt ``probe_card_sentence``, writer model) when no
   candidate was taken, and is marked as a fallback. The share of sentences the base model wrote is recorded.

Everything else is as in B3: the notes, the example paragraphs, the citation markers attached by code, and
the finished paragraph goes through the unchanged deterministic checks and ``reauthor_audit``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from papertrail import config, probe, probe_controlled, probe_generate
from papertrail import human_refs as refs
from papertrail.llm import LLMGateway, load_prompt
from papertrail.schemas import SECTION_TITLES
from papertrail.text import strip_citations
from papertrail.tools import base_model

LEVEL = "B4"
METHOD = "base_stitch_judged"
CHECK_PROMPT_ID = "probe_sentence_check"
CARD_SENTENCE_PROMPT_ID = "probe_card_sentence"
OPENING_WORDS: tuple[int, int] = (3, 6)
JUDGE_CHECKS = ("says_the_note", "attribution_ok", "plan_or_done_ok", "nothing_added")
AUXILIARIES = frozenset(
    "is are was were be been being has have had do does did will would shall should can could may might "
    "must".split()
)
#: Verbs of academic prose that are rarely nouns. Used only to find where a sentence's first verb is.
VERB_STEMS = (
    "appear report differ treat matter assume generate motivate describe show propose evaluate compare "
    "examine use suggest indicate demonstrate argue consider define depend remain provide present introduce "
    "develop apply achieve outperform observe investigate explore analyze analyse address build construct "
    "combine compute estimate predict require allow enable make take give see seem become hold keep ask "
    "need include contain represent reflect capture extend rely follow lead yield produce obtain employ "
    "adopt train learn improve reduce increase affect determine identify highlight exist occur arise emerge "
    "vary perform carry add offer raise leave let find"
).split()
IRREGULAR_VERBS = frozenset(
    "found held kept made took taken gave given saw seen became led built left shown arose arisen".split()
)
STATUS_KIND = {
    "prior_work": "it reports what an earlier study by other authors did or found; it is not the work of "
    "the authors of this paper",
    "background": "it is a general statement about the field, attributed to nobody in particular and not a "
    "contribution of the authors of this paper",
    "limitation": "it is what earlier work leaves open or does not do, as the authors of this paper see it",
    "our_position": "it is the position or approach of the authors of this paper, stated in the present "
    "tense; it is neither planned future work nor a result already obtained",
    "our_plan": "it is work the authors of this paper plan to do; it has not been done yet",
}
CERTAINTY_KIND = {
    "states": "It is stated plainly.",
    "suggests": "It is hedged (suggests, appears, indicates).",
    "may": "It is a possibility (may, might, could).",
    "planned": "It is planned (will, plan to).",
}


class SentenceCheckDraft(BaseModel):
    """Output of prompt ``probe_sentence_check``."""

    model_config = ConfigDict(extra="forbid")
    says_the_note: bool
    attribution_ok: bool
    plan_or_done_ok: bool
    nothing_added: bool
    reasons: list[str]


def _verb_forms() -> frozenset[str]:
    forms: set[str] = set(IRREGULAR_VERBS)
    for stem in VERB_STEMS:
        forms |= {stem, stem + "s", stem + "ed", stem + "ing"}
        if stem.endswith("e"):
            forms |= {stem + "d", stem[:-1] + "ing"}
        if stem.endswith("y") and stem[-2] not in "aeiou":
            forms |= {stem[:-1] + "ies", stem[:-1] + "ied"}
        if stem.endswith(("s", "sh", "ch", "x")):
            forms.add(stem + "es")
    return frozenset(forms)


_VERB_FORMS = _verb_forms()


def _bare(word: str) -> str:
    return word.strip(",.;:()\"'").lower()


def is_verb(word: str) -> bool:
    """Whether ``word`` is an auxiliary or a form of one of the listed verbs."""
    bare = _bare(word)
    return bare in AUXILIARIES or bare in _VERB_FORMS


def sentence_opening(sentence: str) -> str:
    """The first three to six words of ``sentence`` (citation markers removed), up to and including its
    first verb group: the first verb among the first six words, then further auxiliaries, "not" and verbs
    while the six words last. Without a verb there, the first six words. At least three words of the
    sentence are always left for the model to write."""
    words = strip_citations(sentence).split()
    low, high = OPENING_WORDS
    high = min(high, max(len(words) - 3, 1))
    first = next((i for i in range(1, high) if is_verb(words[i])), None)
    if first is None:
        end = high
    else:
        end = first + 1
        while end < high and (is_verb(words[end]) or _bare(words[end]) == "not"):
            end += 1
    end = min(max(end, low), high)
    return " ".join(words[:end])


def statement_kind(entry: Mapping[str, Any]) -> str:
    """What the judge is told about the sentence: whose statement it is and how sure, from its claim card."""
    status = STATUS_KIND.get(entry.get("status", ""), "not recorded")
    certainty = CERTAINTY_KIND.get(entry.get("certainty", ""), "")
    return f"{status}. {certainty}".strip()


def judge_sentence(gateway: LLMGateway, entry: Mapping[str, Any], candidate: str) -> dict[str, Any]:
    """One ``probe_sentence_check`` call. ``passed`` only when all four answers are true."""
    draft, record = gateway.call_structured(
        "judge",
        CHECK_PROMPT_ID,
        {
            "note": entry["note"],
            "kind": statement_kind(entry),
            "sentence": strip_citations(candidate).strip(),
        },
        SentenceCheckDraft,
    )
    answers = {name: bool(getattr(draft, name)) for name in JUDGE_CHECKS}
    return {
        "passed": all(answers.values()),
        "answers": answers,
        "reasons": list(draft.reasons),
        "cost_usd": record.cost_usd,
        "cache_hit": record.cache_hit,
    }


def _card_line(card: Mapping[str, Any]) -> str:
    claim = strip_citations(str(card["claim"])).strip()
    return f"{claim} | status: {card['status']} | certainty: {card['certainty']}"


def card_fallback(
    gateway: LLMGateway,
    source: probe.ProbeParagraph,
    entry: Mapping[str, Any],
    card: Mapping[str, Any],
    fixed: Sequence[str],
    count: int,
    exemplars: Sequence[refs.RefParagraph],
) -> tuple[str | None, dict[str, Any]]:
    """The writer model writes one sentence from its claim card (re-asked once). None when the answer
    still fails the deterministic sentence checks."""
    from papertrail.nodes.checked import ask_text_checked
    from papertrail.nodes.revision import terms_in

    original = entry["sentence"]
    reply = ask_text_checked(
        probe_controlled._NoEvents(),  # type: ignore[arg-type]
        gateway,
        CARD_SENTENCE_PROMPT_ID,
        {
            "index": entry["n"],
            "count": count,
            "section": SECTION_TITLES[source.section],
            "previous": "\n".join(strip_citations(s).strip() for s in fixed) or "(none yet)",
            "card": _card_line(card),
            "numbers": ", ".join(sorted(probe_controlled.numbers_of(original).elements())) or "none",
            "terms": ", ".join(terms_in(original, source.protected_terms)) or "none",
        },
        lambda text: probe_controlled.sentence_problems(
            entry,
            probe_controlled.first_sentence(text),
            protected=source.protected_terms,
            exemplars=exemplars,
        ),
        what=f"sentence {entry['n']} of {source.id} from its claim card",
        stage="probe",
    )
    log = {
        "attempts": reply.attempts,
        "problems_left": reply.problems,
        "cost_usd": round(sum(float(a["cost_usd"]) for a in reply.attempts), 6),
    }
    return (None if reply.problems else probe_controlled.first_sentence(reply.text)), log


def generate_b4(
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
    """Level B4 for one paragraph (module docstring). Returns the generation record, also written to
    ``generation/B4/<paragraph>.json``."""
    folder = folder or probe.results_dir()
    pool = pool if pool is not None else refs.require_exemplar_pool()
    exemplars = probe_generate.frame_exemplars(source, pool)
    everyone = [p for paragraphs in pool.values() for p in paragraphs]
    example_notes = [probe_controlled.exemplar_notes(gateway, exemplar, folder) for exemplar in exemplars]
    target = probe_controlled.paragraph_notes(gateway, source, folder)
    cards = list(source.cards or [])
    model = gateway.model_for(base_model.ROLE)
    fixed: list[str] = []
    steps: list[dict[str, Any]] = []
    cost = 0.0
    failed_at = None
    for entry, card in zip(target, cards, strict=True):
        opening = sentence_opening(entry["sentence"])
        frame = probe_controlled.b3_frame(source, example_notes, target, fixed, opening=opening)
        if warm_up and not fixed:
            base_model.complete(
                gateway,
                client,
                frame,
                base_model.Sampling(seed=0, num_predict=1),
                cache=False,
                node="probe/warm_up",
            )
        tried: list[dict[str, Any]] = []
        chosen = None
        for attempt in range(config.PROBE_B4_CANDIDATES):
            sampling = base_model.Sampling(
                seed=probe_generate.seed_for(f"{LEVEL}|s{entry['n']}", source.id, attempt),
                num_predict=config.PROBE_B3_MAX_TOKENS,
                stop=("\n",),
            )
            completion = base_model.complete(
                gateway,
                client,
                frame,
                sampling,
                prompt_id=probe_controlled.DRAFT_FRAME_PROMPT_ID,
                node=f"probe/{LEVEL}",
            )
            candidate = probe_controlled.first_sentence(f"{opening}{completion.text}")
            problems = probe_controlled.sentence_problems(
                entry, candidate, protected=source.protected_terms, exemplars=exemplars
            )
            if not candidate.startswith(opening):
                problems.append("the given opening was not kept")
            trial: dict[str, Any] = {
                "attempt": attempt,
                "seed": sampling.seed,
                "raw": completion.text,
                "sentence": candidate,
                "problems": problems,
            }
            if not problems:
                trial["judge"] = judge_sentence(gateway, entry, candidate)
                cost += trial["judge"]["cost_usd"]
            tried.append(trial)
            if not problems and trial["judge"]["passed"]:
                chosen = candidate
                break
        passed_code = sum(1 for t in tried if not t["problems"])
        step: dict[str, Any] = {
            "n": entry["n"],
            "note": entry["note"],
            "opening": opening,
            "frame": frame,
            "candidates": tried,
            "candidates_sampled": len(tried),
            "passed_sentence_checks": passed_code,
        }
        if chosen is not None:
            step["written_by"] = "base"
        else:
            chosen, log = card_fallback(gateway, source, entry, card, fixed, len(target), exemplars)
            cost += log["cost_usd"]
            step["fallback"] = log
            step["written_by"] = "writer_fallback" if chosen is not None else "nobody"
        progress(
            f"  {source.id} sentence {entry['n']} ('{opening} ...'): {len(tried)} sampled, {passed_code} "
            f"passed the sentence checks; written by {step['written_by']}"
        )
        if chosen is None:
            failed_at = entry["n"]
            steps.append(step)
            break
        step["sentence"] = probe_controlled.attach_markers(chosen, entry.get("cite", ""))
        fixed.append(step["sentence"])
        steps.append(step)
    record: dict[str, Any] = {
        "level": LEVEL,
        "paragraph": source.id,
        "model": model,
        "judge_model": gateway.model_for("judge"),
        "max_candidates_per_sentence": config.PROBE_B4_CANDIDATES,
        "prompt": load_prompt(probe_controlled.DRAFT_FRAME_PROMPT_ID).ref,
        "check_prompt": load_prompt(CHECK_PROMPT_ID).ref,
        "exemplars": [e.id for e in exemplars],
        "steps": steps,
        "registered": [],
    }
    path = folder / probe.GENERATION_DIR / LEVEL / f"{source.id}.json"
    if failed_at is not None:
        record["failed"] = f"sentence {failed_at} could not be written by the base model or the fallback"
        probe._write_json(path, record)
        return record
    text = " ".join(fixed)
    by_base = sum(1 for s in steps if s["written_by"] == "base")
    checks = probe_controlled.checked(source, text, everyone, runs_dir=runs_dir)
    sample: dict[str, Any] = {"checks": checks}
    if checks["passed"]:
        sample["audit"] = probe_controlled.audit_text(
            gateway, source, text, soft_flags=checks["quality_guard"]["soft"]
        )
        cost += sample["audit"]["cost_usd"]
    why = (
        "checks failed; for reference only"
        if not checks["passed"]
        else f"checks passed, audit {sample['audit']['status']}"
    )
    stored = probe.add_probe(
        method=METHOD,
        source=source,
        text=text,
        generator=f"{model}" + (f" + {gateway.model_for('writer')} fallback" if by_base < len(steps) else ""),
        note=f"{LEVEL}: {by_base} of {len(steps)} sentences by the base model; {why}",
        generation={
            "level": LEVEL,
            "max_candidates_per_sentence": config.PROBE_B4_CANDIDATES,
            "base_sentences": by_base,
            "sentences": len(steps),
            "written_by": [s["written_by"] for s in steps],
            "openings": [s["opening"] for s in steps],
            "exemplars": [e.id for e in exemplars],
            "prompt": load_prompt(probe_controlled.DRAFT_FRAME_PROMPT_ID).ref,
            "check_prompt": load_prompt(CHECK_PROMPT_ID).ref,
        },
        cost_usd=cost,
        exemplars=everyone,
        folder=folder,
        runs_dir=runs_dir,
    )
    probe_controlled._apply_extra(stored["id"], sample, folder)
    record |= {
        "text": text,
        "base_sentences": by_base,
        "sentences": len(steps),
        "checks": checks,
        "audit": sample.get("audit"),
        "cost_usd": round(cost, 6),
        "registered": [stored["id"]],
    }
    probe._write_json(path, record)
    return record


__all__ = [
    "CARD_SENTENCE_PROMPT_ID",
    "CHECK_PROMPT_ID",
    "JUDGE_CHECKS",
    "LEVEL",
    "METHOD",
    "SentenceCheckDraft",
    "card_fallback",
    "generate_b4",
    "is_verb",
    "judge_sentence",
    "sentence_opening",
    "statement_kind",
]
