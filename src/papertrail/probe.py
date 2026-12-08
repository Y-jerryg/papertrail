"""Paragraph-level detector probes (build step 09D, ``docs/build/STEP_09D_detector_probe.md``).

A probe is one text written in place of one of three fixed paragraphs of the dev-set drafts (P-A, P-B, P-C),
by one method: the v0 paragraph itself (the control), a base model's continuation, a person's rewrite, ...
The question of the step is whether any way of producing the text moves GPTZero while the content is kept, so
every probe carries, next to its detector scores, what the system's own checks say about it:

* the strict quality guard against the source paragraph (numbers, citation keys, protected terms, length,
  readability; ``tools.quality.check_revision`` with the revision loop's settings, unchanged),
* the per-sentence citation checks (``nodes.revision.citation_regressions``),
* the copy check against the human example paragraphs (``human_refs.exemplar_overlap``),
* the content audit, once a level runs it (``audit`` stays ``not_run`` until then),
* the style density D and the Flesch-Kincaid grade.

Files, under ``eval/results/probe/`` (``config.probe_results_dir()``):

``paragraphs.json``   the three fixed paragraphs with their source run, claim cards and protected terms
``probes/<id>.json``  one record per probe; ``probes/<id>.txt`` the text as written (citation markers kept)
``generation/``       what the generating levels produced, every sample, selected or not
``probe.csv/.md``     the table (:func:`write_table`)

and under ``eval/gptzero/probe/``: ``raw/<id>-<UTC time>.json`` (GPTZero's unmodified answer) and
``<id>.json`` (the parsed score with the hash of the text that was sent).

Rules the code enforces:

* The scan text is ``scan_text@v1`` (``tools.detector.plain_paragraph``: citation markers and Markdown
  removed). A text whose scan text was already registered is refused, so the same text is never sent twice.
* ``scan`` refuses to pass ``config.PROBE_GPTZERO_WORD_LIMIT`` words in total, before anything is sent.
* :func:`moved` implements section 4 of the step file. A probe whose guard, audit or readability condition
  is not met is never counted as "moved", whatever the detector says.
"""

from __future__ import annotations

import csv
import io
import json
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import human_refs as refs
from papertrail.schemas import utc_now
from papertrail.store import RunStore, atomic_write_bytes, to_plain
from papertrail.text import fk_grade, strip_citations, text_sha256, word_count
from papertrail.tools import detector

TEXT_RULE = "scan_text@v1"
PARAGRAPHS_FILE = "paragraphs.json"
PROBES_DIR = "probes"
GENERATION_DIR = "generation"
PARAGRAPH_IDS = ("P-A", "P-B", "P-C")
CARDS_CHAIN = "R-w"  # the claim cards of strategy R's archived chain (anchored on v0), reused as they are
#: method -> (level of the step file, what it is)
METHODS: dict[str, tuple[str, str]] = {
    "v0_original": ("R0", "the v0 paragraph as the system wrote it (control)"),
    "base_continue": ("B1", "base model, plain continuation from the paragraph's first words"),
    "base_notes": ("B2", "base model, continuation after the author's notes (claim cards)"),
    "base_stitch": ("B3", "base model, sentence by sentence from the claim cards"),
    "base_stitch_judged": (
        "B4",
        "base model, sentence by sentence with a given opening and a judge check per sentence",
    ),
    "temp_instruct": ("R3", "instruction model at a high temperature, from the claim cards"),
    "small_rewriter": ("R4", "open rewriting model"),
    "api_rewrite": (
        "R7",
        "an instruction model asked through the API to rewrite the paragraph, with the one-line prompt "
        "of the chat-interface rewrite or with the generic rewrite prompt",
    ),
    "human_edit": ("R5", "rewritten by a person"),
    "chat_rewrite": (
        "RC",
        "rewritten by a chat assistant in its own interface from a one-line prompt and pasted in by a "
        "person (a manual step, not an API call; the interface may add a system prompt of its own)",
    ),
    "commercial_humanizer": ("R6", "a commercial rewriting tool, pasted in by a person (reference only)"),
}
#: What a correction of a probe's labels may change (:func:`relabel_probe`), and nothing else may.
LABEL_FIELDS = ("method", "level", "generator", "note")
#: Fields :func:`update_probe` never changes: what the probe is, and its labels and their history.
FIXED_FIELDS = (
    "id",
    "text_file",
    "scan_text_sha256",
    "words",
    "source",
    "created_at",
    "corrections",
    "fk_grade",
    "source_fk_grade",
    "readability_rule",  # a probe is judged by the rule in force when it was registered
    *LABEL_FIELDS,
)
AUDIT_NOT_RUN = "not_run"
AUDIT_PASSED = "passed"
AUDIT_FAILED = "failed"


class ProbeError(RuntimeError):
    """A probe command cannot do what was asked (the message says why; nothing was sent or changed)."""


# =========================================================================== storage helpers
def results_dir() -> Path:
    return config.probe_results_dir()


def gptzero_dir() -> Path:
    return config.probe_gptzero_dir()


def _write_json(path: Path, data: Any) -> None:
    payload = json.dumps(to_plain(data), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_bytes(path, payload.encode("utf-8"))


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def scan_text(text: str) -> str:
    """What a detector is shown for ``text``: rule ``scan_text@v1``."""
    return detector.plain_paragraph(text)


def density(text: str) -> float:
    """Weighted style findings per 1,000 words of one free-standing paragraph (the E6 measure)."""
    from papertrail.evalkit import metrics

    return round(metrics.text_density(text)[0], 4)


def grade(text: str) -> float:
    """Flesch-Kincaid grade of the text without its citation markers."""
    return round(fk_grade(strip_citations(text)), 2)


# =========================================================================== the three fixed paragraphs
@dataclass(frozen=True)
class ProbeParagraph:
    """One of the fixed paragraphs: a v0 paragraph of a dev-set run with what the checks need."""

    id: str
    task_id: str | None
    run_id: str
    section: str
    block_id: str
    index: int  # 0-based position in its section
    title: str
    text: str  # as in v0, citation markers kept
    words: int  # of the scan text
    sha256: str  # of the scan text
    fk_grade: float
    density: float
    protected_terms: tuple[str, ...]
    cards: tuple[dict[str, Any], ...] | None  # strategy R's claim cards of the paragraph, if archived
    cards_source: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "run_id": self.run_id,
            "section": self.section,
            "block_id": self.block_id,
            "index": self.index,
            "title": self.title,
            "text": self.text,
            "words": self.words,
            "sha256": self.sha256,
            "fk_grade": self.fk_grade,
            "density": self.density,
            "protected_terms": list(self.protected_terms),
            "cards": list(self.cards) if self.cards is not None else None,
            "cards_source": self.cards_source,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ProbeParagraph:
        cards = data.get("cards")
        return cls(
            id=data["id"],
            task_id=data.get("task_id"),
            run_id=data["run_id"],
            section=data["section"],
            block_id=data["block_id"],
            index=int(data["index"]),
            title=data["title"],
            text=data["text"],
            words=int(data["words"]),
            sha256=data["sha256"],
            fk_grade=float(data["fk_grade"]),
            density=float(data["density"]),
            protected_terms=tuple(data.get("protected_terms", ())),
            cards=tuple(cards) if cards is not None else None,
            cards_source=data.get("cards_source"),
        )


def paragraph_from_run(
    paragraph_id: str, run_id: str, block_id: str, *, runs_dir: Path | None = None
) -> ProbeParagraph:
    """Read one v0 paragraph of a run as a probe paragraph. Raises when the paragraph does not exist or its
    scan text is outside ``config.PROBE_PARAGRAPH_WORDS``."""
    from papertrail.nodes import run_data
    from papertrail.nodes.plan import PLAN_FILE
    from papertrail.nodes.style_loop import chain_dir, revision_protected_terms

    if paragraph_id not in PARAGRAPH_IDS:
        raise ProbeError(f"{paragraph_id!r} is not one of {', '.join(PARAGRAPH_IDS)}")
    store = RunStore.open(run_id, runs_dir=runs_dir)
    v0 = run_data.read_v0(store)
    found = [
        (section, index, block)
        for section in v0.sections
        for index, block in enumerate(section.blocks)
        if block.id == block_id
    ]
    if not found:
        raise ProbeError(f"run {run_id} has no v0 paragraph {block_id!r}")
    section, index, block = found[0]
    plain = scan_text(block.text)
    words = word_count(plain)
    low, high = config.PROBE_PARAGRAPH_WORDS
    if not low <= words <= high:
        raise ProbeError(
            f"{run_id} {block_id}: {words} words of scan text; a probe paragraph has {low} to {high}"
        )
    cards, cards_source = None, None
    relative = f"{chain_dir(CARDS_CHAIN)}/cards/r1/{section.name}.json"
    if store.exists(relative):
        entry = store.read_json(relative).get("paragraphs", {}).get(block_id) or {}
        if entry.get("cards"):
            cards, cards_source = tuple(entry["cards"]), f"runs/{run_id}/{relative}"
    brief = store.read_json("brief.json")
    return ProbeParagraph(
        id=paragraph_id,
        task_id=brief.get("task_id"),
        run_id=run_id,
        section=section.name,
        block_id=block_id,
        index=index,
        title=str(store.read_json(PLAN_FILE)["title"]),
        text=block.text,
        words=words,
        sha256=text_sha256(plain),
        fk_grade=grade(block.text),
        density=density(block.text),
        protected_terms=tuple(revision_protected_terms(store)),
        cards=cards,
        cards_source=cards_source,
    )


def read_paragraphs(folder: Path | None = None) -> dict[str, ProbeParagraph]:
    path = (folder or results_dir()) / PARAGRAPHS_FILE
    if not path.is_file():
        return {}
    return {item["id"]: ProbeParagraph.from_dict(item) for item in _read_json(path)["paragraphs"]}


def paragraph(paragraph_id: str, folder: Path | None = None) -> ProbeParagraph:
    known = read_paragraphs(folder)
    if paragraph_id not in known:
        raise ProbeError(
            f"probe paragraph {paragraph_id!r} is not fixed yet (known: {', '.join(known) or 'none'}); "
            "fix it with `papertrail probe init`"
        )
    return known[paragraph_id]


def set_paragraphs(
    chosen: Mapping[str, tuple[str, str]],
    *,
    reason: str | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
) -> dict[str, ProbeParagraph]:
    """Fix probe paragraphs (``{id: (run id, block id)}``). A paragraph that is already fixed is replaced only
    with a ``reason`` (step file, R0: a v0 paragraph that scans below 0.9 on its own is replaced, and that is
    written down); the replaced choice stays in the file's history."""
    folder = folder or results_dir()
    path = folder / PARAGRAPHS_FILE
    data = _read_json(path) if path.is_file() else {"text_rule": TEXT_RULE, "paragraphs": [], "history": []}
    current = {item["id"]: item for item in data["paragraphs"]}
    for paragraph_id, (run_id, block_id) in chosen.items():
        new = paragraph_from_run(paragraph_id, run_id, block_id, runs_dir=runs_dir)
        old = current.get(paragraph_id)
        if old is not None:
            if (old["run_id"], old["block_id"]) == (run_id, block_id):
                continue
            if not reason:
                raise ProbeError(
                    f"{paragraph_id} is already fixed as {old['run_id']} {old['block_id']}; the paragraphs "
                    "are not exchanged once chosen. To replace it for the reason the step file "
                    "allows, give --reason"
                )
            data["history"].append({"replaced": old, "reason": reason, "at": utc_now()})
        current[paragraph_id] = new.to_dict()
    data["paragraphs"] = [current[i] for i in PARAGRAPH_IDS if i in current]
    _write_json(path, data)
    return read_paragraphs(folder)


# =========================================================================== the checks of one probe text
def check_text(
    source: ProbeParagraph,
    text: str,
    *,
    exemplars: Sequence[refs.RefParagraph] | None = None,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """The deterministic checks of a probe text against its source paragraph, with the revision loop's own
    settings: the strict quality guard, the per-sentence citation checks and the copy check against the human
    example paragraphs (every usable calib paragraph when ``exemplars`` is None). ``passed`` is True only when
    nothing failed; ``failed`` lists the reason codes as the revision loop names them."""
    from papertrail.nodes.revision import GuardSettings, citation_regressions, describe_guard_failure
    from papertrail.nodes.verify import run_context
    from papertrail.tools.quality import check_revision

    settings = GuardSettings()
    guard = check_revision(
        source.text,
        text,
        section=source.section,
        protected_terms=list(source.protected_terms),
        grade_band=settings.grade_band,
        max_grade_shift=settings.max_grade_shift,
        length_ratio=settings.length_ratio,
    )
    failed = [f"guard:{failure['check']}" for failure in guard.hard]
    messages = [f"guard:{failure['check']}: {describe_guard_failure(failure)}" for failure in guard.hard]
    context, _titles = run_context(RunStore.open(source.run_id, runs_dir=runs_dir))
    regressions = citation_regressions(source.text, text, section=source.section, context=context)
    if regressions:
        failed.append("citation_check")
        messages += [f"citation_check: {problem}" for problem in regressions]
    if exemplars is None:
        pool, _report = refs.exemplar_pool()
        exemplars = [p for paragraphs in pool.values() for p in paragraphs]
    copied = {
        exemplar.id: runs
        for exemplar in exemplars
        if (runs := refs.exemplar_overlap(text, exemplar.text, n=config.REAUTHOR_OVERLAP_WORDS))
    }
    if copied:
        failed.append("guard:exemplar_overlap")
        messages += [
            f"guard:exemplar_overlap: shares {config.REAUTHOR_OVERLAP_WORDS} or more consecutive words with "
            f"example {exemplar_id}: {'; '.join(runs)}"
            for exemplar_id, runs in copied.items()
        ]
    return {
        "applicable": True,
        "passed": not failed,
        "failed": list(dict.fromkeys(failed)),
        "messages": messages,
        "quality_guard": guard.to_dict(),
        "citation_check": regressions,
        "exemplar_overlap": copied,
    }


# =========================================================================== registering a probe
def probe_path(probe_id: str, folder: Path | None = None) -> Path:
    return (folder or results_dir()) / PROBES_DIR / f"{probe_id}.json"


def read_probes(folder: Path | None = None) -> list[dict[str, Any]]:
    """Every probe record, in id order, each with its GPTZero score (``gptzero``) when one is stored."""
    base = (folder or results_dir()) / PROBES_DIR
    if not base.is_dir():
        return []
    return [_read_json(path) for path in sorted(base.glob("*.json"))]


def next_probe_id(method: str, paragraph_id: str, folder: Path | None = None) -> str:
    level = METHODS[method][0]
    stem = f"{level}-{paragraph_id.replace('-', '')}-"
    taken = [r["id"] for r in read_probes(folder) if r["id"].startswith(stem)]
    return f"{stem}{len(taken) + 1:02d}"


def add_probe(
    *,
    method: str,
    source: ProbeParagraph,
    text: str,
    generator: str,
    note: str = "",
    generation: Mapping[str, Any] | None = None,
    cost_usd: float = 0.0,
    exemplars: Sequence[refs.RefParagraph] | None = None,
    probe_id: str | None = None,
    folder: Path | None = None,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """Register one probe text: its scan text, words, hash, D, grade and the deterministic checks against the
    source paragraph. Refused when its scan text is already registered (the same text is never scanned
    twice). Returns the record written to ``probes/<id>.json``."""
    if method not in METHODS:
        raise ProbeError(f"unknown method {method!r}; expected one of {', '.join(METHODS)}")
    folder = folder or results_dir()
    body = " ".join(text.split())
    if not body:
        raise ProbeError("the probe text is empty")
    plain = scan_text(body)
    sha = text_sha256(plain)
    for existing in read_probes(folder):
        if existing["scan_text_sha256"] == sha:
            raise ProbeError(
                f"this text is already registered as probe {existing['id']} (same scan text); a text is "
                "scored once"
            )
    if method == "v0_original":
        if sha != source.sha256:
            raise ProbeError(f"a v0_original probe must be the text of {source.id} itself")
        checks: dict[str, Any] = {
            "applicable": False,
            "passed": True,
            "failed": [],
            "messages": ["the source paragraph itself: nothing to compare"],
        }
    else:
        checks = check_text(source, body, exemplars=exemplars, runs_dir=runs_dir)
    probe_id = probe_id or next_probe_id(method, source.id, folder)
    if probe_path(probe_id, folder).exists():
        raise ProbeError(f"probe {probe_id} already exists; probes are not replaced")
    record = {
        "id": probe_id,
        "level": METHODS[method][0],
        "method": method,
        "generator": generator,
        "source": source.id,
        "source_run_id": source.run_id,
        "source_block_id": source.block_id,
        "text_file": f"{PROBES_DIR}/{probe_id}.txt",
        "text_rule": TEXT_RULE,
        "scan_text_sha256": sha,
        "words": word_count(plain),
        "source_words": source.words,
        "density": density(body),
        "fk_grade": grade(body),
        "source_fk_grade": source.fk_grade,
        "readability_rule": config.PROBE_READABILITY_RULE,
        "checks": checks,
        "audit": {"status": AUDIT_NOT_RUN, "record": None},
        "local": {},
        "gptzero": None,
        "cost_usd": round(cost_usd, 6),
        "generation": dict(generation) if generation else None,
        "note": note,
        "created_at": utc_now(),
    }
    atomic_write_bytes(folder / PROBES_DIR / f"{probe_id}.txt", (body + "\n").encode("utf-8"))
    _write_json(probe_path(probe_id, folder), record)
    return _read_json(probe_path(probe_id, folder))


def probe_text(record: Mapping[str, Any], folder: Path | None = None) -> str:
    return ((folder or results_dir()) / record["text_file"]).read_text(encoding="utf-8").strip()


def update_probe(probe_id: str, folder: Path | None = None, **fields: Any) -> dict[str, Any]:
    """Set fields of a stored probe record (scores, the audit); the text and its hash never change."""
    path = probe_path(probe_id, folder)
    record = _read_json(path)
    for name in FIXED_FIELDS:
        if name in fields:
            raise ProbeError(
                f"field {name} of a probe is fixed"
                + (
                    " (labels are corrected with relabel_probe, which keeps a record)"
                    if name in LABEL_FIELDS
                    else ""
                )
            )
    record.update(fields)
    _write_json(path, record)
    return _read_json(path)


def relabel_probe(
    probe_id: str,
    *,
    method: str,
    generator: str,
    note: str,
    reason: str,
    folder: Path | None = None,
) -> dict[str, Any]:
    """Correct how a probe is labelled: its method (and with it the level), generator and note. For a record
    that was registered under a wrong description of where its text came from. The text, its hash, the
    checks, the audit and every score stay exactly as they are, and so does the id (the raw detector answers
    are filed under it); what the labels were before, the reason and the time are appended to the record's
    ``corrections``."""
    if method not in METHODS:
        raise ProbeError(f"unknown method {method!r}; expected one of {', '.join(METHODS)}")
    if not reason.strip():
        raise ProbeError("a correction needs a reason")
    if probe_id not in {record["id"] for record in read_probes(folder)}:
        raise ProbeError(f"unknown probe {probe_id}")
    path = probe_path(probe_id, folder)
    record = _read_json(path)
    if record["method"] == "v0_original" or method == "v0_original":
        raise ProbeError("the control cannot be relabelled")
    if not generator.strip() or not note.strip():
        raise ProbeError("a corrected probe needs a generator and a note that say where its text came from")
    before = {name: record.get(name) for name in LABEL_FIELDS}
    if (before["method"], before["generator"], before["note"]) == (method, generator, note):
        raise ProbeError(f"{probe_id} already carries these labels; nothing to correct")
    record.setdefault("corrections", []).append({"at": utc_now(), "reason": reason.strip(), "before": before})
    record.update(method=method, level=METHODS[method][0], generator=generator, note=note)
    _write_json(path, record)
    return _read_json(path)


# =========================================================================== GPTZero
def sentence_stats(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Per-sentence AI probabilities of one raw GPTZero answer: count, minimum, median (None when the answer
    has no sentence list)."""
    try:
        values = [float(s["generated_prob"]) for s in raw["documents"][0]["sentences"]]
    except (KeyError, IndexError, TypeError, ValueError):
        values = []
    if not values:
        return {"sentences": 0, "sentence_ai_min": None, "sentence_ai_median": None}
    return {
        "sentences": len(values),
        "sentence_ai_min": round(min(values), 4),
        "sentence_ai_median": round(statistics.median(values), 4),
    }


def words_sent(folder: Path | None = None) -> int:
    """Words of every probe text that GPTZero has scored so far."""
    return sum(r["words"] for r in read_probes(folder) if r.get("gptzero"))


def scan_gptzero(
    client: detector.GPTZeroClient,
    probe_ids: Sequence[str] | None = None,
    *,
    max_words: int,
    folder: Path | None = None,
    raw_folder: Path | None = None,
    progress: Callable[[str], None] = lambda _line: None,
) -> list[dict[str, Any]]:
    """Send the probes that have no GPTZero score (all of them, or ``probe_ids``), one request each. Nothing
    is sent when the words to send exceed ``max_words``, or when they would take the probes past
    ``config.PROBE_GPTZERO_WORD_LIMIT`` in total. The raw answer is stored before it is parsed."""
    folder = folder or results_dir()
    raw_folder = raw_folder or gptzero_dir()
    records = read_probes(folder)
    known = {r["id"]: r for r in records}
    if probe_ids:
        missing = [i for i in probe_ids if i not in known]
        if missing:
            raise ProbeError(f"unknown probe(s): {', '.join(missing)}")
        wanted = [known[i] for i in probe_ids]
    else:
        wanted = records
    todo = [r for r in wanted if not r.get("gptzero")]
    scored_hashes = {r["scan_text_sha256"] for r in records if r.get("gptzero")}
    repeated = [r["id"] for r in todo if r["scan_text_sha256"] in scored_hashes]
    if repeated:
        raise ProbeError(f"the text of {', '.join(repeated)} already has a score under another probe")
    total = sum(r["words"] for r in todo)
    already = words_sent(folder)
    if total > max_words:
        raise ProbeError(f"{total:,} words to send, more than --max-words {max_words:,}; nothing was sent")
    if already + total > config.PROBE_GPTZERO_WORD_LIMIT:
        raise ProbeError(
            f"{already:,} words already scored + {total:,} to send would pass the stop line of "
            f"{config.PROBE_GPTZERO_WORD_LIMIT:,} probe words; nothing was sent. Stop and report."
        )
    progress(f"Sending {len(todo)} request(s), {total:,} words; {already:,} probe words scored before.")
    done = []
    for record in todo:
        text = scan_text(probe_text(record, folder))
        if text_sha256(text) != record["scan_text_sha256"]:
            raise ProbeError(f"the text file of {record['id']} no longer matches its recorded hash")
        scanned_at = utc_now()
        body = client.predict(text)
        raw_path = raw_folder / "raw" / f"{record['id']}-{scanned_at:%Y%m%dT%H%M%S%fZ}.json"
        atomic_write_bytes(raw_path, body)
        try:
            data = json.loads(body.decode("utf-8"))
        except ValueError as exc:
            raise detector.DetectorResponseError(f"{record['id']}: the answer is not JSON ({exc})") from exc
        result = detector.parse_gptzero_response(data)
        score = {
            "ai": result.probabilities.ai,
            "human": result.probabilities.human,
            "mixed": result.probabilities.mixed,
            "predicted_class": result.predicted_class,
            "confidence_category": result.confidence_category,
            "document_classification": result.document_classification,
            "detector_version": result.version,
            "source_mode": "api",
            "scanned_at": scanned_at,
            "text_sha256": record["scan_text_sha256"],
            "words": record["words"],
            "raw_path": raw_path.relative_to(raw_folder).as_posix(),
            **sentence_stats(data),
        }
        _write_json(raw_folder / f"{record['id']}.json", {"id": record["id"], **score})
        done.append(update_probe(record["id"], folder, gptzero=score))
        low = score["sentence_ai_min"]
        progress(
            f"  {record['id']} ({record['method']}, {record['source']}, {record['words']} words): "
            f"ai {score['ai']:.3f}, mixed {score['mixed']:.3f}, human {score['human']:.3f}, predicted class "
            f"{score['predicted_class']}; sentence ai min {'n/a' if low is None else f'{low:.3f}'}; "
            f"model version {score['detector_version']}"
        )
    return done


# =========================================================================== the verdict of section 4
def moved(record: Mapping[str, Any]) -> tuple[bool, list[str]]:
    """Whether one probe counts as "moved" (step file, section 4) and what stands in the way. All of:
    GPTZero ai at most 0.50 or a predicted class other than ai; every deterministic check passed; the audit
    passed; the readability condition (:func:`readability_ok`). The reading by a person (no broken
    sentences) comes on top and is not decided here. The control (v0_original) never counts."""
    reasons: list[str] = []
    if record["method"] == "v0_original":
        return False, ["the control"]
    score = record.get("gptzero")
    if not score:
        reasons.append("no GPTZero score")
    elif not (score["ai"] <= config.PROBE_MOVED_AI_MAX or score["predicted_class"] != "ai"):
        reasons.append(f"GPTZero ai {score['ai']:.3f}, predicted class {score['predicted_class']}")
    checks = record.get("checks") or {}
    if not checks.get("passed"):
        reasons.append("checks failed: " + ", ".join(checks.get("failed") or ["unknown"]))
    audit = (record.get("audit") or {}).get("status", AUDIT_NOT_RUN)
    if audit != AUDIT_PASSED:
        reasons.append(f"audit {audit}")
    readable, why = readability_ok(record)
    if not readable:
        reasons.append(why)
    return not reasons, reasons


def readability_ok(record: Mapping[str, Any]) -> tuple[bool, str]:
    """The readability condition of section 4 for one probe, by the rule stored in it when it was registered
    (``config.PROBE_READABILITY_RULE`` at that time; a record without the field is judged two-sided).
    Two-sided: the Flesch-Kincaid grade is within 2 of the source paragraph. Not harder: the grade is at
    most 2 above the source paragraph, and a lower grade is not worse. Returns ``(ok, reason when not
    ok)``."""
    shift = float(record["fk_grade"]) - float(record["source_fk_grade"])
    limit = config.PROBE_MAX_GRADE_DIFFERENCE + 1e-9
    if record.get("readability_rule") == config.READABILITY_NOT_HARDER:
        return shift <= limit, f"Flesch-Kincaid grade {shift:.1f} above the source"
    return abs(shift) <= limit, f"Flesch-Kincaid grade {abs(shift):.1f} away from the source"


def detector_moved(record: Mapping[str, Any]) -> bool:
    """The detector condition alone (for B1, whose text is not expected to keep the content)."""
    score = record.get("gptzero")
    return bool(score) and (score["ai"] <= config.PROBE_MOVED_AI_MAX or score["predicted_class"] != "ai")


def verdicts(records: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per method: the paragraphs with a probe that moved (all conditions) and with one where only the
    detector condition held. A method "moved" when at least two of the three paragraphs did."""
    out: dict[str, dict[str, Any]] = {}
    for method in METHODS:
        mine = [r for r in records if r["method"] == method]
        if not mine or method == "v0_original":
            continue
        full = sorted({r["source"] for r in mine if moved(r)[0]})
        detector_only = sorted({r["source"] for r in mine if detector_moved(r)})
        out[method] = {
            "level": METHODS[method][0],
            "probes": len(mine),
            "scanned": sum(1 for r in mine if r.get("gptzero")),
            "paragraphs_moved": full,
            "paragraphs_detector_moved": detector_only,
            "moved": len(full) >= 2,
            "detector_moved": len(detector_only) >= 2,
        }
    return out


# =========================================================================== the table
COLUMNS = (
    "probe",
    "level",
    "method",
    "generator",
    "source",
    "words",
    "gptzero_ai",
    "gptzero_mixed",
    "gptzero_human",
    "predicted_class",
    "sentence_ai_min",
    "sentence_ai_median",
    "local_scores",
    "checks_passed",
    "checks_failed",
    "audit",
    "density",
    "fk_grade",
    "source_fk_grade",
    "readability_rule",
    "cost_usd",
    "counts_as_moved",
    "label_corrections",
    "note",
)


def _row(record: Mapping[str, Any]) -> dict[str, Any]:
    score = record.get("gptzero") or {}
    checks = record.get("checks") or {}

    def number(value: Any, digits: int = 3) -> str:
        return "" if value is None else f"{float(value):.{digits}f}"

    return {
        "probe": record["id"],
        "level": record["level"],
        "method": record["method"],
        "generator": record["generator"],
        "source": record["source"],
        "words": record["words"],
        "gptzero_ai": number(score.get("ai")),
        "gptzero_mixed": number(score.get("mixed")),
        "gptzero_human": number(score.get("human")),
        "predicted_class": score.get("predicted_class", ""),
        "sentence_ai_min": number(score.get("sentence_ai_min")),
        "sentence_ai_median": number(score.get("sentence_ai_median")),
        "local_scores": "; ".join(
            f"{name} {value:.3f}" for name, value in sorted(record.get("local", {}).items())
        ),
        "checks_passed": "n/a"
        if not checks.get("applicable", True)
        else ("yes" if checks.get("passed") else "no"),
        "checks_failed": ", ".join(checks.get("failed") or []),
        "audit": (record.get("audit") or {}).get("status", AUDIT_NOT_RUN),
        "density": number(record.get("density"), 2),
        "fk_grade": number(record.get("fk_grade"), 1),
        "source_fk_grade": number(record.get("source_fk_grade"), 1),
        "readability_rule": record.get("readability_rule", config.READABILITY_TWO_SIDED),
        "cost_usd": number(record.get("cost_usd"), 6),
        "counts_as_moved": "control"
        if record["method"] == "v0_original"
        else ("yes" if moved(record)[0] else "no"),
        "label_corrections": len(record.get("corrections") or []),
        "note": record.get("note", ""),
    }


def write_table(folder: Path | None = None) -> tuple[Path, Path]:
    """``probe.csv`` and ``probe.md`` from every probe record, with the verdict per method."""
    folder = folder or results_dir()
    records = read_probes(folder)
    rows = [_row(r) for r in records]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(COLUMNS), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csv_path = folder / "probe.csv"
    atomic_write_bytes(csv_path, buffer.getvalue().encode("utf-8"))
    scanned = [r for r in records if r.get("gptzero")]
    lines = [
        "# Detector probes (build step 09D)",
        "",
        "One row per probe text. GPTZero through the official API, one scan per text, text rule "
        f"`{TEXT_RULE}` (citation markers removed). A probe counts as moved only when GPTZero's ai is at "
        f"most {config.PROBE_MOVED_AI_MAX:.2f} or its predicted class is not ai, and every deterministic "
        "check passed, and the audit passed, and its readability holds: for probes registered up to the "
        "morning of 2026-12-08 the Flesch-Kincaid grade is within "
        f"{config.PROBE_MAX_GRADE_DIFFERENCE:g} of the source paragraph either way (two_sided); for later "
        "ones it is at most that much above the source and a lower grade is not worse (not_harder; the "
        "rule was changed by the user after probe R5-PA-01 was seen, column readability_rule in the csv). "
        "D is our rule-based style density (not an AI detector). Short texts give unstable detector "
        "scores.",
        "",
        f"{len(records)} probe(s), {len(scanned)} scanned, {sum(r['words'] for r in scanned):,} words sent "
        "to "
        f"GPTZero (stop line {config.PROBE_GPTZERO_WORD_LIMIT:,}).",
        "",
        "| probe | method | generator | source | words | AI | mixed | human | class "
        "| sentence AI min / median "
        "| local | checks | audit | D | FK (source) | moved |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        checks = row["checks_passed"] + (f" ({row['checks_failed']})" if row["checks_failed"] else "")
        sentence = f"{row['sentence_ai_min']} / {row['sentence_ai_median']}" if row["sentence_ai_min"] else ""
        lines.append(
            f"| {row['probe']} | {row['method']} | {row['generator']} | {row['source']} | {row['words']} | "
            f"{row['gptzero_ai']} | {row['gptzero_mixed']} | {row['gptzero_human']} | "
            f"{row['predicted_class']} | "
            f"{sentence} | {row['local_scores']} | {checks} | {row['audit']} | {row['density']} | "
            f"{row['fk_grade']} ({row['source_fk_grade']}) | {row['counts_as_moved']} |"
        )
    summary = verdicts(records)
    if summary:
        lines += [
            "",
            "## By method",
            "",
            "| level | method | probes | scanned | paragraphs where the detector condition held | paragraphs "
            "that moved (all conditions) | method moved (at least 2 of 3) |",
            "|---|---|---|---|---|---|---|",
        ]
        for method, item in summary.items():
            lines.append(
                f"| {item['level']} | {method} | {item['probes']} | {item['scanned']} | "
                f"{', '.join(item['paragraphs_detector_moved']) or 'none'} | "
                f"{', '.join(item['paragraphs_moved']) or 'none'} | {'yes' if item['moved'] else 'no'} |"
            )
    if any(r["method"] == "api_rewrite" for r in records):
        lines += [
            "",
            "The `api_rewrite` row pools several prompt and model combinations of level R7; it is not the "
            "verdict of that level. The verdict is per combination and step: `uv run papertrail probe best`.",
        ]
    notes = [
        (
            r["id"],
            r["note"]
            + (f" [labels corrected {len(r['corrections'])} time(s)]" if r.get("corrections") else ""),
        )
        for r in records
        if r.get("note")
    ]
    if notes:
        lines += ["", "## Notes", ""] + [f"- {probe_id}: {note}" for probe_id, note in notes]
    md_path = folder / "probe.md"
    atomic_write_bytes(md_path, ("\n".join(lines) + "\n").encode("utf-8"))
    return csv_path, md_path


__all__ = [
    "AUDIT_FAILED",
    "AUDIT_NOT_RUN",
    "AUDIT_PASSED",
    "COLUMNS",
    "METHODS",
    "PARAGRAPH_IDS",
    "TEXT_RULE",
    "ProbeError",
    "ProbeParagraph",
    "add_probe",
    "check_text",
    "density",
    "detector_moved",
    "grade",
    "gptzero_dir",
    "moved",
    "next_probe_id",
    "paragraph",
    "paragraph_from_run",
    "probe_text",
    "read_paragraphs",
    "read_probes",
    "readability_ok",
    "relabel_probe",
    "results_dir",
    "scan_gptzero",
    "scan_text",
    "sentence_stats",
    "set_paragraphs",
    "update_probe",
    "verdicts",
    "words_sent",
    "write_table",
]
