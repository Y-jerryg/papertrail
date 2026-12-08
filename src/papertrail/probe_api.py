"""Level R7 of the detector probes (build step 09D): the chat-interface rewrite, reproduced through the API.

R7 was added on 2026-12-08, after a rewrite made by hand in the ChatGPT chat interface (probe ``R5-PA-01``,
method ``chat_rewrite``) was classed as mixed by GPTZero while every rewrite the system had made scanned as
AI. It asks which factor that came from: the model (and its reasoning effort), the prompt, or something the
API call does not have (the interface's own system prompt, the chat version of the model, chance). It is not
in the step file's original plan (section 10 of the step file, DECISIONS D-114).

**First step**: every combination of a prompt and a model writes each probe paragraph once.

* Prompts: ``user`` is the user's own request as they typed it (prompt ``probe_rewrite_user``: the paragraph,
  then on a new line one Chinese sentence; we send no system message); ``generic`` is the generic rewrite
  prompt of strategy G (``revise_generic``, unchanged).
* Models: given on the command line as ``provider:model[@reasoning effort]``. Without ``@effort`` no effort
  is sent and the provider's default for that model applies (which differs between models). No model is
  named in the code; each needs a price in ``config/prices.yaml``.

Calls go through the gateway (role ``writer`` with the given model and parameters; Chat Completions), one
call per sample, with an output-token limit by effort (``config.PROBE_R7_MAX_TOKENS``).

**Money.** The limit is for the step as a whole, not for one command: what the step has spent is read from
the cost ledger (every call booked under the nodes of :data:`STEP_NODES`), and before each sample the worst
case of its rewrite call plus two audit calls is added to it; if that would pass the budget, the command
stops without sending. Samples are processed combination by combination, so a stop leaves whole combinations.

**What is kept.** Each sample's record is written to ``generation/R7/`` as soon as the sample is final, also
when it failed. A cell (paragraph, prompt, model, effort, step) that already has a registered probe is not
sent again, and a cell whose record is a failure is not sent again unless asked, so a command can be re-run
to resume. A reply that stops at the token limit, is empty or refused, or cannot be turned into scan text is
recorded as a failed sample and is not retried.

**The paragraph in a reply** (:func:`extract_paragraph`, fixed before the first call): code-fence lines and
lines without any Latin word (a Chinese lead-in or remark) are dropped, a short first line that ends with a
colon is dropped as a lead-in, a blockquote mark and wrapping quotation marks are removed, and of several
blocks separated by blank lines the one with the most words is taken. Whatever was dropped or removed is
listed in the sample's ``flags`` and in the probe's note, and the raw reply is kept; a text that still
contains CJK characters or has less than half the source's words is flagged too. Flagged samples are meant
to be read by a person before they are scanned.

Every sample that yields a text is registered as a probe (method ``api_rewrite``) with the probe's
deterministic checks, the made-up-reference check and the content audit, whether or not it passes them,
because the first step compares detector scores across combinations.

**Second step** (``keep=True``), for the combination with the lowest mean detector score
(:func:`best_combination`): the same request with two added lines that name the paragraph's protected terms
and its citation markers, with how often each occurs, as things to keep word for word
(``probe_rewrite_user_keep`` / ``probe_rewrite_generic_keep``). It asks whether the score stays low once
the guard passes.

The verdict of section 4 is per combination and step (:func:`combinations` lists the paragraphs that moved);
the pooled ``api_rewrite`` row of the probe table mixes combinations and is not that verdict.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from papertrail import config, probe, probe_controlled
from papertrail import human_refs as refs
from papertrail.llm import LLMCallError, LLMGateway, ModelParams, estimate_upper_bound, load_prompt
from papertrail.schemas import CallRecord
from papertrail.store import ledger_path, read_jsonl
from papertrail.text import CITE_RE, word_count
from papertrail.tools.detector import ScanTextError

LEVEL = "R7"
METHOD = "api_rewrite"
NODE = f"probe/{LEVEL}"
#: Ledger nodes whose cost counts against the step's budget: R7's own calls (rewrites and their audits) and
#: the audits of texts registered by hand for the same step (`probe audit`, the chat-interface samples).
STEP_NODES = (NODE, "probe/audit")
#: prompt key -> (prompt id of the first step, prompt id with the keep lines, name of the paragraph variable)
PROMPTS: dict[str, tuple[str, str, str]] = {
    "user": ("probe_rewrite_user", "probe_rewrite_user_keep", "paragraph"),
    "generic": ("revise_generic", "probe_rewrite_generic_keep", "text"),
    # R7-lite (the user's last attempt): the user's request plus one line that names what to keep and asks
    # for the paragraph only. It has no second step: the keep requirement is already in it.
    "lite": ("probe_rewrite_user_lite", "probe_rewrite_user_lite", "paragraph"),
}
#: What the keep lines say when the paragraph has no citation marker, in the language of each prompt.
NO_MARKERS = {
    "user": "无（这段话里没有引用标记）",
    "lite": "无（这段话里没有引用标记）",
    "generic": "none (this text has no citation marker)",
}
NO_NUMBERS = "无（这段话里没有数字）"
NO_TERMS = "无"
_BLOCK_RE = re.compile(r"\n\s*\n")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_CJK_RE = re.compile(r"[㐀-鿿　-〿＀-￯]")
_FENCE_RE = re.compile(r"^\s*```")
_QUOTE_PAIRS = (('"', '"'), ("“", "”"), ("'", "'"), ("‘", "’"), ("「", "」"), ("『", "』"))
LEAD_IN_MAX_WORDS = 15


@dataclass(frozen=True)
class ModelSpec:
    """One model of the comparison: ``provider:model`` and the reasoning effort to send (None: send none)."""

    model: str
    effort: str | None = None

    @property
    def label(self) -> str:
        return f"{self.model}, reasoning effort {self.effort or 'not sent (provider default)'}"

    @property
    def slug(self) -> str:
        return re.sub(r"[^A-Za-z0-9.]+", "-", f"{self.model}-{self.effort or 'default'}").strip("-")

    @property
    def argument(self) -> str:
        """The form :func:`parse_models` reads."""
        return f"{self.model}@{self.effort}" if self.effort else self.model


def parse_models(text: str) -> list[ModelSpec]:
    """``provider:model[@effort],...`` -> the models, in the order given."""
    specs = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        model, _sep, effort = part.partition("@")
        try:
            config.split_model(model.strip())
        except ValueError as exc:
            raise probe.ProbeError(str(exc)) from exc
        effort = effort.strip() or None
        if effort not in config.PROBE_R7_MAX_TOKENS:
            known = ", ".join(e for e in config.PROBE_R7_MAX_TOKENS if e)
            raise probe.ProbeError(f"{part!r}: reasoning effort must be one of {known} (or left out)")
        specs.append(ModelSpec(model.strip(), effort))
    if not specs:
        raise probe.ProbeError("no model given; expected provider:model[@effort], separated by commas")
    return specs


def parse_prompts(text: str) -> list[str]:
    keys = [p.strip() for p in text.split(",") if p.strip()]
    unknown = [k for k in keys if k not in PROMPTS]
    if unknown or not keys:
        raise probe.ProbeError(f"unknown prompt(s) {unknown}; expected some of {', '.join(PROMPTS)}")
    return keys


def kept_terms(source: probe.ProbeParagraph) -> list[str]:
    """The protected terms and acronyms that occur in the paragraph (what the term guard will look for)."""
    from papertrail.nodes.revision import terms_in

    return terms_in(source.text, source.protected_terms)


def kept_markers(source: probe.ProbeParagraph) -> Counter:
    """The citation markers of the paragraph with how often each occurs (the guard counts occurrences)."""
    return Counter(CITE_RE.findall(source.text))


def markers_text(key: str, source: probe.ProbeParagraph) -> str:
    counts = kept_markers(source)
    if not counts:
        return NO_MARKERS[key]
    if key in ("user", "lite"):
        return "、".join(f"{marker}（出现 {n} 次）" for marker, n in counts.items())
    return ", ".join(f"{marker} ({n} time{'s' if n != 1 else ''})" for marker, n in counts.items())


def prompt_and_variables(key: str, source: probe.ProbeParagraph, *, keep: bool) -> tuple[str, dict[str, str]]:
    """The prompt id and its variables for one request."""
    first, with_keep, variable = PROMPTS[key]
    variables = {variable: source.text}
    if key == "lite":
        from papertrail.nodes.revision import numbers_in

        variables["terms"] = "、".join(kept_terms(source)) or NO_TERMS
        variables["numbers"] = "、".join(dict.fromkeys(numbers_in(source.text))) or NO_NUMBERS
        variables["markers"] = markers_text(key, source)
        return first, variables
    if not keep:
        return first, variables
    variables["terms"] = ("、" if key == "user" else ", ").join(kept_terms(source))
    variables["markers"] = markers_text(key, source)
    return with_keep, variables


def extract_paragraph(reply: str, *, source_words: int | None = None) -> tuple[str, list[str]]:
    """The rewritten paragraph in a reply and what was done to get it (module docstring). An empty list of
    flags means the reply was taken as returned, whitespace squashed."""
    flags: list[str] = []
    blocks = []
    for block in _BLOCK_RE.split(reply.strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        kept = []
        for line in lines:
            if _FENCE_RE.match(line):
                flags.append("a code-fence line was dropped")
            elif not _LATIN_WORD_RE.search(line):
                flags.append("a line without Latin text was dropped")
            else:
                kept.append(line.strip())
        lead_in = len(kept) > 1 and kept[0].rstrip().endswith((":", "："))
        if lead_in and word_count(kept[0]) <= LEAD_IN_MAX_WORDS:
            flags.append("a lead-in line ending with a colon was dropped")
            kept = kept[1:]
        stripped = [re.sub(r"^>\s?", "", line) for line in kept]
        if stripped != kept:
            flags.append("blockquote marks were removed")
        text = " ".join(" ".join(stripped).split())
        if text:
            blocks.append(text)
    if not blocks:
        return "", [*flags, "no text left"]
    text = blocks[0]
    if len(blocks) > 1:
        text = max(blocks, key=word_count)
        flags.append(f"the reply had {len(blocks)} blocks of text; the one with the most words was taken")
    for opening, closing in _QUOTE_PAIRS:
        if len(text) > 2 and text.startswith(opening) and text.endswith(closing):
            text = text[len(opening) : -len(closing)].strip()
            flags.append("wrapping quotation marks were removed")
            break
    if _CJK_RE.search(text):
        flags.append("the text still contains CJK characters")
    if source_words and word_count(text) < 0.5 * source_words:
        flags.append("the text has less than half the words of the source paragraph")
    return text, list(dict.fromkeys(flags))


def step_spent_usd() -> float:
    """What the step has cost so far, from the ledger: every call booked under :data:`STEP_NODES`."""
    path = ledger_path()
    if not path.is_file():
        return 0.0
    return round(sum(r.cost_usd for r in read_jsonl(path, CallRecord) if r.node in STEP_NODES), 6)


def audit_bound_usd() -> float:
    """Worst case of the content audit of one sample: two judge calls (one re-ask) at the judge's output
    limit, with a generous prompt size."""
    judge = config.model_for("judge")
    price = config.price_for(judge)
    if price is None:
        raise probe.ProbeError(f"no price for the judge model {judge}")
    filler = "x" * 6000  # the audit prompt with the paragraph, its cards and the rewrite is well below this
    limit = config.ROLE_PARAMS["judge"].max_output_tokens
    return 2 * estimate_upper_bound(price, (("user", filler),), 0, limit)


def registered_cells(records: Sequence[Mapping[str, Any]]) -> dict[tuple, str]:
    """``{(paragraph, prompt, model, effort, keep): probe id}`` of the R7 probes already registered."""
    cells: dict[tuple, str] = {}
    for record in records:
        g = record.get("generation") or {}
        if record["method"] != METHOD or "prompt_key" not in g or "model" not in g:
            continue
        cell = (
            record["source"],
            g["prompt_key"],
            g["model"],
            g.get("reasoning_effort"),
            bool(g.get("keep_lines")),
        )
        cells.setdefault(cell, record["id"])
    return cells


def sample_path(folder: Path, paragraph: str, key: str, spec: ModelSpec, keep: bool) -> Path:
    name = f"{paragraph}__{key}{'-keep' if keep else ''}__{spec.slug}.json"
    return folder / probe.GENERATION_DIR / LEVEL / name


def generate_r7(
    gateway: LLMGateway,
    sources: Sequence[probe.ProbeParagraph],
    *,
    models: Sequence[ModelSpec],
    prompts: Sequence[str],
    keep: bool = False,
    budget_usd: float = config.PROBE_R7_STEP_BUDGET_USD,
    retry_failed: bool = False,
    folder: Path | None = None,
    runs_dir: Path | None = None,
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """One sample per prompt, model and paragraph (module docstring), combination by combination. Raises
    :class:`papertrail.probe.ProbeError` before a sample whose worst case would take the step past
    ``budget_usd``; everything done until then is on disk."""
    folder = folder or probe.results_dir()
    for spec in models:
        if config.price_for(spec.model) is None or config.price_problems(spec.model):
            raise probe.ProbeError(f"no usable price for {spec.model}: {config.price_fix_hint(spec.model)}")
    pool, _report = refs.exemplar_pool()
    everyone = [p for paragraphs in pool.values() for p in paragraphs]
    step = "keep" if keep else "first"
    started_at = step_spent_usd()
    audit_bound = audit_bound_usd()
    samples: list[dict[str, Any]] = []
    skipped: list[str] = []
    for key in prompts:
        for spec in models:
            for source in sources:
                where = f"{source.id} {key} x {spec.label}"
                path = sample_path(folder, source.id, key, spec, keep)
                cell = (source.id, key, spec.model, spec.effort, keep)
                existing = registered_cells(probe.read_probes(folder)).get(cell)
                if existing:
                    skipped.append(f"{where}: already registered as {existing}")
                    progress(f"  {skipped[-1]}; not sent again")
                    continue
                if path.is_file() and "error" in probe._read_json(path) and not retry_failed:
                    skipped.append(f"{where}: failed before ({probe._read_json(path)['error']})")
                    progress(f"  {skipped[-1]}; not sent again without --retry-failed")
                    continue
                prompt_id, variables = prompt_and_variables(key, source, keep=keep)
                prompt = load_prompt(prompt_id)
                limit = config.PROBE_R7_MAX_TOKENS[spec.effort]
                rendered = (("user", prompt.render(variables)),)
                worst = estimate_upper_bound(config.price_for(spec.model), rendered, 0, limit) + audit_bound
                spent = step_spent_usd()
                if spent + worst > budget_usd + 1e-12:
                    raise probe.ProbeError(
                        f"{where}: the step has spent ${spent:.4f} (ledger) and the worst case of the next "
                        f"sample is ${worst:.4f} (rewrite call and audit); that would pass the budget of "
                        f"${budget_usd:.2f}. Nothing more was sent; what was done is in "
                        f"{folder / probe.GENERATION_DIR / LEVEL}"
                    )
                sample: dict[str, Any] = {
                    "paragraph": source.id,
                    "step": step,
                    "prompt_key": key,
                    "prompt": prompt.ref,
                    "model": spec.model,
                    "reasoning_effort": spec.effort,
                    "api": "chat_completions",
                    "max_output_tokens": limit,
                    "keep_lines": keep,
                }
                if keep:
                    sample["keep"] = {"terms": variables["terms"], "markers": variables["markers"]}
                _one_sample(
                    gateway, source, spec, key, prompt_id, variables, sample, everyone, folder, runs_dir
                )
                probe._write_json(path, sample)
                samples.append(sample)
                progress(f"  {where}: {_outcome(sample)}")
    return {
        "level": LEVEL,
        "step": step,
        "samples": samples,
        "registered": [s["probe"] for s in samples if "probe" in s],
        "failed": [s for s in samples if "error" in s],
        "flagged": [s["probe"] for s in samples if s.get("flags") and "probe" in s],
        "skipped": skipped,
        "spent_usd": round(step_spent_usd() - started_at, 6),
        "step_spent_usd": step_spent_usd(),
    }


def _outcome(sample: Mapping[str, Any]) -> str:
    if "error" in sample:
        return f"FAILED ({sample['error']}); not retried"
    checks = sample["checks"]
    outcome = "checks passed" if checks["passed"] else "checks failed: " + ", ".join(checks["failed"])
    flags = f"; FLAGGED: {'; '.join(sample['flags'])}" if sample.get("flags") else ""
    return (
        f"{sample['probe']}, {sample['words']} words, {outcome}; audit {sample['audit']['status']}; "
        f"output tokens {sample.get('output_tokens')} (reasoning {sample.get('reasoning_tokens')}); "
        f"${sample['cost_usd']:.4f}{flags}"
    )


def _one_sample(
    gateway: LLMGateway,
    source: probe.ProbeParagraph,
    spec: ModelSpec,
    key: str,
    prompt_id: str,
    variables: Mapping[str, str],
    sample: dict[str, Any],
    everyone: Sequence[refs.RefParagraph],
    folder: Path,
    runs_dir: Path | None,
) -> None:
    """Call, extract, check, audit and register one sample; fills ``sample`` in place. A failure of the
    call, of the extraction or of the registration is written into ``sample["error"]`` and nothing raises
    for it (the gateway's own spending caps and configuration errors still raise)."""
    params = ModelParams(
        max_output_tokens=sample["max_output_tokens"],
        timeout_s=config.ROLE_PARAMS["writer"].timeout_s,
        reasoning_effort=spec.effort,
        temperature=None,
    )
    try:
        reply, record = gateway.invoke(
            role="writer",
            model=spec.model,
            params=params,
            prompt_id=prompt_id,
            variables=variables,
            schema=None,
            node=NODE,
        )
    except LLMCallError as exc:  # truncated at the token limit, empty, refused, rejected by the provider
        cost = float(exc.record.cost_usd) if exc.record is not None else 0.0
        sample |= {"error": f"{exc.status}: {exc}"[:600], "cost_usd": cost}
        return
    entry = gateway.cache_entry(record.cache_key) or {}
    text, flags = extract_paragraph(str(reply), source_words=source.words)
    sample |= {
        "raw": str(reply),
        "text": text,
        "flags": flags,
        "provider_model": entry.get("provider_model"),
        "output_tokens": record.output_tokens,
        "reasoning_tokens": record.reasoning_tokens,
        "cache_hit": record.cache_hit,
        "call_cost_usd": record.cost_usd,
        "cost_usd": record.cost_usd,
    }
    if not text:
        sample["error"] = "no text could be taken from the reply"
        return
    try:
        sample["words"] = word_count(probe.scan_text(text))
        sample["checks"] = probe_controlled.checked(source, text, everyone, runs_dir=runs_dir)
    except ScanTextError as exc:
        sample["error"] = f"the reply cannot be turned into scan text: {exc}"
        return
    soft = sample["checks"]["quality_guard"]["soft"]
    try:
        sample["audit"] = probe_controlled.audit_text(gateway, source, text, soft_flags=soft)
    except LLMCallError as exc:
        cost = float(exc.record.cost_usd) if exc.record is not None else 0.0
        failed = {
            "status": probe.AUDIT_FAILED,
            "record": None,
            "failed": ["audit:call_failed"],
            "cost_usd": cost,
        }
        sample["audit"] = failed
        sample["audit_error"] = f"{exc.status}: {exc}"[:400]
    sample["cost_usd"] = round(record.cost_usd + sample["audit"]["cost_usd"], 6)
    how = "; ".join(flags) if flags else "taken as returned"
    step_name = "second step (keep lines added)" if sample["keep_lines"] else "first step"
    try:
        stored = probe.add_probe(
            method=METHOD,
            source=source,
            text=text,
            generator=spec.label,
            note=(
                f"{LEVEL}, {step_name}: prompt '{key}' ({sample['prompt']}); reply {how}"
                + (" [FLAGGED: read before scanning]" if flags else "")
            ),
            generation={
                "level": LEVEL,
                "step": sample["step"],
                "prompt_key": key,
                "prompt": sample["prompt"],
                "model": spec.model,
                "provider_model": sample["provider_model"],
                "reasoning_effort": spec.effort,
                "api": sample["api"],
                "max_output_tokens": sample["max_output_tokens"],
                "keep_lines": sample["keep_lines"],
                "flags": flags,
            },
            cost_usd=sample["cost_usd"],
            exemplars=everyone,
            folder=folder,
            runs_dir=runs_dir,
        )
    except probe.ProbeError as exc:
        if "already registered" not in str(exc):
            raise
        sample["error"] = f"not registered: {exc}"
        return
    probe_controlled._apply_extra(stored["id"], sample, folder)
    sample["probe"] = stored["id"]


def combinations(records: Sequence[Mapping[str, Any]], *, keep: bool = False) -> list[dict[str, Any]]:
    """Per prompt and model of the given step: GPTZero's ai on each paragraph, the mean, and the paragraphs
    that moved by section 4; best first (lowest mean ai; then more paragraphs not classed as ai; then the
    order of registration). Only combinations with a scanned sample on every fixed paragraph are ranked; the
    others follow with ``mean`` None. Records without R7's generation fields are left out."""
    groups: dict[tuple[str, str, str | None], dict[str, Mapping[str, Any]]] = {}
    for record in records:
        generation = record.get("generation") or {}
        if record["method"] != METHOD or "prompt_key" not in generation or "model" not in generation:
            continue
        if bool(generation.get("keep_lines")) != keep:
            continue
        key = (generation["prompt_key"], generation["model"], generation.get("reasoning_effort"))
        groups.setdefault(key, {}).setdefault(record["source"], record)
    controls = sorted({r["source"] for r in records if r["method"] == "v0_original"})
    paragraphs = controls or list(probe.PARAGRAPH_IDS)
    rows = []
    for order, ((prompt_key, model, effort), by_paragraph) in enumerate(groups.items()):
        scores = {
            p: (by_paragraph[p].get("gptzero") or {}).get("ai") for p in paragraphs if p in by_paragraph
        }
        complete = len(scores) == len(paragraphs) and all(v is not None for v in scores.values())
        moved = sorted(p for p, r in by_paragraph.items() if probe.moved(r)[0])
        classes = [(r.get("gptzero") or {}).get("predicted_class", "ai") for r in by_paragraph.values()]
        rows.append(
            {
                "prompt_key": prompt_key,
                "model": model,
                "reasoning_effort": effort,
                "argument": ModelSpec(model, effort).argument,
                "ai": scores,
                "probes": {p: by_paragraph[p]["id"] for p in by_paragraph},
                "mean": round(sum(scores.values()) / len(scores), 6) if complete else None,
                "not_ai": sum(1 for c in classes if c != "ai"),
                "checks_passed": sum(1 for r in by_paragraph.values() if r["checks"]["passed"]),
                "audit_passed": sum(
                    1 for r in by_paragraph.values() if r["audit"]["status"] == probe.AUDIT_PASSED
                ),
                "paragraphs_moved": moved,
                "moved": len(moved) >= 2,
                "order": order,
            }
        )
    return sorted(rows, key=lambda r: (r["mean"] is None, r["mean"] or 0.0, -r["not_ai"], r["order"]))


def best_combination(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The first-step combination with the lowest mean detector score; raises when none is complete."""
    ranked = [row for row in combinations(records) if row["mean"] is not None]
    if not ranked:
        raise probe.ProbeError("no R7 combination has a scanned sample on every paragraph yet")
    return ranked[0]


__all__ = [
    "LEVEL",
    "METHOD",
    "NODE",
    "PROMPTS",
    "STEP_NODES",
    "ModelSpec",
    "audit_bound_usd",
    "best_combination",
    "combinations",
    "extract_paragraph",
    "generate_r7",
    "kept_markers",
    "kept_terms",
    "markers_text",
    "parse_models",
    "parse_prompts",
    "prompt_and_variables",
    "registered_cells",
    "sample_path",
    "step_spent_usd",
]
