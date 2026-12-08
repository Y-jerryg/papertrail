"""Level R3 of the detector probes (build step 09D): an instruction model at a high temperature.

A control, not a method: it rules out that the system's text is flagged only because of its sampling
settings. A non-reasoning model that accepts a temperature writes the probe paragraph again from strategy R's
claim cards and two human example paragraphs, with strategy R's own writer prompt (``reauthor_write``), at
``config.PROBE_SAMPLER_TEMPERATURE``. The model is named by the environment variable
``config.SAMPLER_MODEL_VAR`` only (``provider:model``; its price must be in ``config/prices.yaml``); it is not
a pipeline role and nothing else uses it.

``config.PROBE_SAMPLER_CANDIDATES`` candidates per paragraph (the prompt returns three per call, so two
calls are made and the first four candidates are kept) go through the probe's deterministic checks, the
made-up-reference check and, in order, the content audit; the first one that passes everything is registered
for scanning. When none passes, the one that fails the fewest checks is registered "for reference only".
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import config, probe, probe_controlled, probe_generate
from papertrail import human_refs as refs
from papertrail.llm import LLMGateway, ModelParams, load_prompt
from papertrail.store import RunStore

LEVEL = "R3"
METHOD = "temp_instruct"


def sampler_model() -> str:
    """``provider:model`` of the high-temperature model, from the environment; raises when it is not set."""
    spec = os.environ.get(config.SAMPLER_MODEL_VAR, "").strip()
    if not spec:
        raise probe.ProbeError(
            f"{config.SAMPLER_MODEL_VAR} is not set. Level R3 needs an instruction model that accepts a "
            "temperature, e.g. in PowerShell: $env:PAPERTRAIL_SAMPLER_MODEL = 'openai:<model>' (its price "
            "must be in config/prices.yaml)"
        )
    config.split_model(spec)
    return spec


def write_request(
    source: probe.ProbeParagraph,
    exemplars: Sequence[refs.RefParagraph],
    *,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """The variables of strategy R's ``reauthor_write`` prompt for the probe paragraph, built the way the
    revision loop builds them (the paragraph's cards, the gist of its neighbours, the two examples)."""
    from papertrail.nodes import reauthor, run_data
    from papertrail.nodes.revision import GuardSettings
    from papertrail.nodes.style_loop import chain_dir
    from papertrail.schemas import ClaimCardDraft

    if not source.cards:
        raise probe.ProbeError(f"{source.id} has no archived claim cards")
    store = RunStore.open(source.run_id, runs_dir=runs_dir)
    section = next(s for s in run_data.read_v0(store).sections if s.name == source.section)
    archived = store.read_json(f"{chain_dir(probe.CARDS_CHAIN)}/cards/r1/{source.section}.json")["paragraphs"]
    section_cards = {
        block.id: (
            [ClaimCardDraft.model_validate(card) for card in archived[block.id]["cards"]]
            if archived.get(block.id, {}).get("cards")
            else None
        )
        for block in section.blocks
    }
    work = reauthor.ParagraphWork(
        section=source.section,
        index=source.index,
        count=len(section.blocks),
        block_id=source.block_id,
        original=source.text,
        current=source.text,
        why=[],
        findings=[],
        cards=[ClaimCardDraft.model_validate(card) for card in source.cards],
        exemplars=tuple(exemplars),
    )
    return reauthor.write_variables(
        work,
        section_cards=section_cards,
        neighbours=[block.id for block in section.blocks],
        protected=source.protected_terms,
        length_ratio=GuardSettings().length_ratio,
    )


def generate_r3(
    gateway: LLMGateway,
    source: probe.ProbeParagraph,
    *,
    pool: Mapping[str, Sequence[refs.RefParagraph]] | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """Level R3 for one paragraph (module docstring). Returns the generation record, also written to
    ``generation/R3/<paragraph>.json``."""
    from papertrail.nodes.style_loop import R_WRITE_PROMPT_ID
    from papertrail.schemas import ReauthorCandidatesDraft

    folder = folder or probe.results_dir()
    model = sampler_model()
    pool = pool if pool is not None else refs.require_exemplar_pool()
    exemplars = probe_generate.frame_exemplars(source, pool)
    everyone = [p for paragraphs in pool.values() for p in paragraphs]
    variables = write_request(source, exemplars, runs_dir=runs_dir)
    params = ModelParams(
        max_output_tokens=config.PROBE_SAMPLER_MAX_TOKENS,
        timeout_s=config.ROLE_PARAMS["writer"].timeout_s,
        reasoning_effort=None,
        temperature=config.PROBE_SAMPLER_TEMPERATURE,
    )
    texts: list[str] = []
    cost = 0.0
    calls = 0
    while len(texts) < config.PROBE_SAMPLER_CANDIDATES:
        draft, record = gateway.invoke(
            role="writer",
            model=model,
            params=params,
            prompt_id=R_WRITE_PROMPT_ID,
            variables=variables,
            schema=ReauthorCandidatesDraft,
            nonce=f"probe-{LEVEL}-{source.id}-{calls}",
            node=f"probe/{LEVEL}",
        )
        cost += record.cost_usd
        calls += 1
        texts += [text.strip() for text in draft.texts()]
    samples: list[dict[str, Any]] = []
    for number, text in enumerate(texts[: config.PROBE_SAMPLER_CANDIDATES], start=1):
        samples.append(
            {
                "candidate": number,
                "text": text,
                "checks": probe_controlled.checked(source, text, everyone, runs_dir=runs_dir),
            }
        )
    chosen, why = None, ""
    for sample in samples:
        if not sample["checks"]["passed"]:
            continue
        sample["audit"] = probe_controlled.audit_text(
            gateway, source, sample["text"], soft_flags=sample["checks"]["quality_guard"]["soft"]
        )
        cost += sample["audit"]["cost_usd"]
        progress(
            f"  {source.id} candidate {sample['candidate']}: checks passed, audit {sample['audit']['status']}"
        )
        if sample["audit"]["status"] == probe.AUDIT_PASSED:
            chosen, why = sample, "passed the checks and the audit"
            break
    passing = [s for s in samples if s["checks"]["passed"]]
    if chosen is None and passing:
        chosen, why = passing[0], "passed the checks, failed the audit; for reference only"
    if chosen is None:
        chosen = min(samples, key=lambda s: (len(s["checks"]["failed"]), s["candidate"]))
        why = "no candidate passed the checks; the one failing the fewest, for reference only"
    stored = probe.add_probe(
        method=METHOD,
        source=source,
        text=chosen["text"],
        generator=f"{model} at temperature {config.PROBE_SAMPLER_TEMPERATURE:g}",
        note=f"{LEVEL} candidate {chosen['candidate']} of {len(samples)}: {why}",
        generation={
            "level": LEVEL,
            "model": model,
            "temperature": config.PROBE_SAMPLER_TEMPERATURE,
            "candidate": chosen["candidate"],
            "exemplars": [e.id for e in exemplars],
            "prompt": load_prompt(R_WRITE_PROMPT_ID).ref,
        },
        cost_usd=cost,
        exemplars=everyone,
        folder=folder,
        runs_dir=runs_dir,
    )
    probe_controlled._apply_extra(stored["id"], chosen, folder)
    chosen["probe"] = stored["id"]
    record_out = {
        "level": LEVEL,
        "paragraph": source.id,
        "model": model,
        "temperature": config.PROBE_SAMPLER_TEMPERATURE,
        "prompt": load_prompt(R_WRITE_PROMPT_ID).ref,
        "exemplars": [e.id for e in exemplars],
        "calls": calls,
        "samples": samples,
        "passed_checks": len(passing),
        "cost_usd": round(cost, 6),
        "registered": [stored["id"]],
    }
    probe._write_json(folder / probe.GENERATION_DIR / LEVEL / f"{source.id}.json", record_out)
    return record_out


__all__ = ["LEVEL", "METHOD", "generate_r3", "sampler_model", "write_request"]
