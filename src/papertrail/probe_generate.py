"""Texts written by the base model for the detector probes (build step 09D, levels B1 and later).

The base model is not instructed. It is shown the opening of a document and continues it (prompt file
``base_frame``, sent in raw mode by :mod:`papertrail.tools.base_model`):

    <paper title>
    Anonymous Author(s) / Paper under double-blind review
    1 Introduction
    <two human-written reference paragraphs, the "text so far">
    <heading of the target section, unless the target continues the introduction>
    <the first words of the paragraph to write>

The two paragraphs come from ``eval/human_refs/calib`` only, chosen like strategy R chooses its examples
(:func:`papertrail.human_refs.pick_exemplars`), and a sample that copies six consecutive words from the pool
fails the probe's checks like any rewrite does.

**B1, plain continuation** (:func:`generate_b1`): the frame ends with the first ``config.PROBE_LEAD_WORDS``
words of the source paragraph; the model writes on to the first blank line. A sample is the lead plus the
continuation, as generated: nothing is corrected. A usable sample has ``config.PROBE_SAMPLE_LENGTH_RATIO``
times the words of the source paragraph: a longer one is cut at a sentence end, a shorter one is dropped and
another seed is tried, until ``config.PROBE_B1_SAMPLES`` are usable. The content will not match the source
(the model was told nothing about it), so these probes fail the content checks by design; B1 only asks
whether base-model text is taken for human writing by today's detector.

Seeds are derived from the level, the paragraph and the attempt number, so a rerun asks the same questions and
is answered from the gateway's disk cache. (With the model loaded, the same request gives the same text; the
first request after a cold load was seen to differ, which is why one unrecorded warm-up request is sent
first.) Every sample, usable or not, is written to ``generation/<level>/<paragraph>.json``.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import config, probe
from papertrail import human_refs as refs
from papertrail.llm import LLMGateway, load_prompt
from papertrail.text import split_sentences, word_count
from papertrail.tools import base_model

PRIOR_HEADING = "1 Introduction"
SECTION_HEADINGS = {
    "introduction": "1 Introduction",
    "related_work": "2 Related Work",
    "methodology": "3 Methodology",
    "experiments": "4 Experiments",
}
_SENTENCE_END_RE = re.compile(r"[.!?][\"')\]]*$")
#: scores of several texts by the local detectors: {detector name: [score per text]}
LocalScorer = Callable[[Sequence[str]], Mapping[str, Sequence[float]]]


def seed_for(level: str, paragraph_id: str, attempt: int) -> int:
    """A 31-bit seed from the level, the paragraph and the attempt number."""
    digest = hashlib.sha256(f"probe|{level}|{paragraph_id}|{attempt}".encode()).hexdigest()
    return int(digest[:8], 16) & 0x7FFFFFFF


def lead_words(source: probe.ProbeParagraph, count: int = config.PROBE_LEAD_WORDS) -> str:
    """The first ``count`` words of the source paragraph's scan text (fewer when its first sentence is
    short: at least three words of the sentence are left for the model to write)."""
    first = split_sentences(probe.scan_text(source.text))[0].split()
    return " ".join(first[: max(1, min(count, len(first) - 3))])


def target_opening(section: str) -> str:
    """The heading of the target section and a blank line; empty when the target continues the section of
    the two example paragraphs."""
    heading = SECTION_HEADINGS.get(section)
    if heading is None:
        raise probe.ProbeError(f"no frame heading for section {section!r}")
    return "" if heading == PRIOR_HEADING else f"{heading}\n\n"


def frame_exemplars(
    source: probe.ProbeParagraph, pool: Mapping[str, Sequence[refs.RefParagraph]]
) -> tuple[refs.RefParagraph, refs.RefParagraph]:
    """The two calib paragraphs shown before the paragraph of ``source`` (the same for every level)."""
    return refs.pick_exemplars(
        pool, run_id="probe", section=source.section, paragraph=source.index + 1, round_number=0, batch=0
    )


def build_frame(
    source: probe.ProbeParagraph,
    exemplars: Sequence[refs.RefParagraph],
    *,
    lead: str,
    notes: str = "",
) -> str:
    """The document opening the base model continues (prompt ``base_frame``)."""
    return load_prompt(config.BASE_FRAME_PROMPT_ID).render(
        {
            "title": source.title,
            "prior_heading": PRIOR_HEADING,
            "exemplar_1": exemplars[0].text,
            "exemplar_2": exemplars[1].text,
            "target_opening": target_opening(source.section) + notes,
            "lead": lead,
        }
    )


def length_range(
    source_words: int, ratio: tuple[float, float] = config.PROBE_SAMPLE_LENGTH_RATIO
) -> tuple[int, int]:
    return math.ceil(source_words * ratio[0]), math.floor(source_words * ratio[1])


def fit_length(text: str, source_words: int) -> tuple[str | None, str]:
    """``text`` as one paragraph within the allowed length, or None with the reason. An unfinished last
    sentence (the token limit was reached) is dropped; a text that is too long is cut at the last sentence
    end that fits; a text that is, or then becomes, too short is not usable."""
    low, high = length_range(source_words)
    sentences = split_sentences(" ".join(text.split()))
    notes = []
    if sentences and not _SENTENCE_END_RE.search(sentences[-1]):
        sentences = sentences[:-1]
        notes.append("unfinished last sentence dropped")
    cut = 0
    while sentences and word_count(" ".join(sentences)) > high:
        sentences = sentences[:-1]
        cut += 1
    if cut:
        notes.append(f"cut at a sentence end ({cut} sentence(s) removed)")
    body = " ".join(sentences)
    words = word_count(body) if body else 0
    if words < low:
        return None, "; ".join([*notes, f"{words} words, fewer than the {low} needed"])
    return body, "; ".join(notes) or "as generated"


def pick_for_scan(
    paragraph_id: str,
    usable: Sequence[Mapping[str, Any]],
    scores: Sequence[float] | None,
    *,
    count: int = config.PROBE_B1_SCANS,
) -> list[tuple[int, str]]:
    """Which usable samples to scan, as ``(position in usable, why)``. With local scores: the lowest
    ``count - 1`` and one drawn at random from the rest. Without (the local detector did not qualify, or is
    not installed): ``count`` drawn at random. The draw is seeded by the paragraph id."""
    positions = list(range(len(usable)))
    digest = int(hashlib.sha256(f"probe|pick|{paragraph_id}".encode()).hexdigest(), 16)

    def draw(pool: list[int], how_many: int) -> list[int]:
        pool, number, out = list(pool), digest, []
        while pool and len(out) < how_many:
            out.append(pool.pop(number % len(pool)))
            number //= 7
        return out

    if scores is None:
        return [(p, "drawn at random (no local score)") for p in draw(positions, count)]
    ranked = sorted(positions, key=lambda p: (scores[p], p))
    lowest = ranked[: max(count - 1, 0)]
    rest = [p for p in positions if p not in lowest]
    return [(p, "lowest local score") for p in lowest] + [(p, "drawn at random") for p in draw(rest, 1)]


def generate_b1(
    gateway: LLMGateway,
    client: base_model.OllamaClient,
    source: probe.ProbeParagraph,
    *,
    pool: Mapping[str, Sequence[refs.RefParagraph]] | None = None,
    scorer: LocalScorer | None = None,
    rank_by: str | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
    warm_up: bool = True,
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """Level B1 for one paragraph: sample continuations until ``config.PROBE_B1_SAMPLES`` are usable, score
    them locally when a ``scorer`` is given, pick ``config.PROBE_B1_SCANS`` and register those as probes
    (method ``base_continue``). Returns the generation record (also written to
    ``generation/B1/<paragraph>.json``); raises when too few usable samples came out of
    ``config.PROBE_B1_MAX_ATTEMPTS`` seeds."""
    folder = folder or probe.results_dir()
    pool = pool if pool is not None else refs.require_exemplar_pool()
    exemplars = frame_exemplars(source, pool)
    lead = lead_words(source)
    frame = build_frame(source, exemplars, lead=lead)
    model = gateway.model_for(base_model.ROLE)
    if warm_up:  # see the module docstring; not cached, not part of the record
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
    for attempt in range(config.PROBE_B1_MAX_ATTEMPTS):
        if len(usable) >= config.PROBE_B1_SAMPLES:
            break
        sampling = base_model.Sampling(
            seed=seed_for("B1", source.id, attempt), num_predict=config.PROBE_B1_MAX_TOKENS, stop=("\n\n",)
        )
        completion = base_model.complete(gateway, client, frame, sampling, node="probe/B1")
        text, how = fit_length(f"{lead}{completion.text}", source.words)
        sample = {
            "attempt": attempt,
            "seed": sampling.seed,
            "done_reason": completion.done_reason,
            "output_tokens": completion.record.output_tokens,
            "cache_hit": completion.record.cache_hit,
            "raw": completion.text,
            "usable": text is not None,
            "fit": how,
            "text": text,
            "words": word_count(text) if text else 0,
        }
        samples.append(sample)
        if text is not None:
            usable.append(sample)
        progress(
            f"  {source.id} seed {sampling.seed}: "
            + (f"usable, {sample['words']} words ({how})" if text else f"dropped ({how})")
        )
    if len(usable) < config.PROBE_B1_SAMPLES:
        raise probe.ProbeError(
            f"{source.id}: only {len(usable)} usable sample(s) from {len(samples)} seeds; "
            f"{config.PROBE_B1_SAMPLES} are needed (nothing was registered)"
        )
    local: Mapping[str, Sequence[float]] = {}
    if scorer is not None:
        local = scorer([probe.scan_text(s["text"]) for s in usable])
        for position, sample in enumerate(usable):
            sample["local"] = {name: round(float(values[position]), 6) for name, values in local.items()}
    ranking = list(local[rank_by]) if rank_by and rank_by in local else None
    picks = pick_for_scan(source.id, usable, ranking)
    registered = []
    for position, why in picks:
        sample = usable[position]
        record = probe.add_probe(
            method="base_continue",
            source=source,
            text=sample["text"],
            generator=model,
            note=f"B1 sample of seed {sample['seed']}, picked: {why}"
            + (f" ({rank_by})" if ranking is not None and "lowest" in why else ""),
            generation={
                "level": "B1",
                "seed": sample["seed"],
                "attempt": sample["attempt"],
                "fit": sample["fit"],
                "done_reason": sample["done_reason"],
                "lead": lead,
                "exemplars": [e.id for e in exemplars],
                "prompt": load_prompt(config.BASE_FRAME_PROMPT_ID).ref,
            },
            exemplars=[p for paragraphs in pool.values() for p in paragraphs],
            folder=folder,
            runs_dir=runs_dir,
        )
        if "local" in sample:
            record = probe.update_probe(record["id"], folder, local=sample["local"])
        sample["probe"] = record["id"]
        sample["picked"] = why
        registered.append(record["id"])
    record = {
        "level": "B1",
        "paragraph": source.id,
        "model": model,
        "prompt": load_prompt(config.BASE_FRAME_PROMPT_ID).ref,
        "frame": frame,
        "lead": lead,
        "exemplars": [e.id for e in exemplars],
        "options": base_model.Sampling(
            seed=0, num_predict=config.PROBE_B1_MAX_TOKENS, stop=("\n\n",)
        ).options()
        | {"seed": "per sample"},
        "length_range_words": list(length_range(source.words)),
        "source_words": source.words,
        "rank_by": rank_by if ranking is not None else None,
        "samples": samples,
        "registered": registered,
    }
    probe._write_json(folder / probe.GENERATION_DIR / "B1" / f"{source.id}.json", record)
    return record


__all__ = [
    "PRIOR_HEADING",
    "SECTION_HEADINGS",
    "LocalScorer",
    "build_frame",
    "fit_length",
    "frame_exemplars",
    "generate_b1",
    "lead_words",
    "length_range",
    "pick_for_scan",
    "seed_for",
    "target_opening",
]
