"""GPTZero scoring (SPEC §7 ``score_ai_likelihood``, §10; build step 10).

Four things live here; the run-level workflow (units, plan, export, import, report) is in
:mod:`papertrail.scans`.

1. **The text a detector sees** (:func:`plain_paragraph`, :func:`version_scan_texts`; rule ``scan_text@v1``).
   One rule for every unit and both routes (manual paste and API), so that a score always belongs to the same
   kind of text:

   - the source is the archived version's sections (``versions/<id>.json``, the same text as ``<id>.md``);
   - only prose is scanned: the section headings, the paper title and the reference list are not part of any
     unit (they are fixed labels or code-generated lists, identical before and after revision);
   - in each paragraph, citation markers (``[@S01]``, ``[@S01; @S04]``) are deleted together with the white
     space before them (``text.strip_citations``), so "interest [@S01]." becomes "interest.";
   - inline Markdown is unwrapped: ``**x**``, ``__x__``, ``*x*``, ``_x_``, `` `x` `` and ``[x](url)`` become
     ``x`` (the archived drafts contain none; the rule is there so a later strategy cannot leak markup into
     a scan); runs of white space become one space;
   - a section's text is its paragraphs in order, separated by one blank line; the ``full`` unit is the six
     section texts in paper order (abstract, introduction, related_work, methodology, experiments,
     conclusion), separated by one blank line, so its words are the sum of the six sections' words;
   - words are counted with ``text.word_count`` (the linter's tokenizer: 3.5 and well-known are one word
     each; GPTZero's own count may differ) and the hash is ``text.text_sha256`` (NFC, line endings and
     white space normalised), the hash stored in every ``ScoreRecord``.

   A citation marker the rule does not recognise (``[@`` left over) is an error, never scanned.

2. **Manual entries** (:func:`parse_entered_probabilities`, :class:`ManualEntry`): the three probabilities
   as read off the website, either as percentages (``98``, ``98%``) or as 0-1 decimals (``0.98``). They must
   sum to 100 % within the rounding of what was typed (1.5 units of the last typed decimal place: whole
   percentages may sum to 99-101). Stored as 0-1 decimals; ``values.precision`` records the typed precision
   (0.01 for whole percentages) and ``values.entered`` the strings as typed.

3. **The official API** (:class:`GPTZeroClient`, :func:`parse_gptzero_response`): ``POST
   https://api.gptzero.me/v2/predict/text`` with the key in ``x-api-key`` and the text in ``document``.
   Only the fields SPEC §10 lists as confirmed are parsed: ``documents[0].class_probabilities{ai,human,
   mixed}``, ``predicted_class``, ``confidence_category``, ``document_classification`` and ``version``
   (in the document, else at the top level). Anything missing or malformed raises
   :class:`DetectorResponseError`; nothing gets a default. Sentence-level fields such as
   ``highlight_sentence_for_ai`` stay in the raw JSON until the first real response shows their structure
   (step 10, item 5). No test here has ever seen a real GPTZero response: the API path is tested only with
   ``httpx.MockTransport`` and synthetic bodies.

4. :func:`score_ai_likelihood`: text + unit id + mode (``api`` or ``manual``) -> ``ScoreRecord``. Mock
   scores (``detector="mock"``) are made only by the tests; every report refuses them
   (``schemas.reportable_scores``).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx

from papertrail import config
from papertrail import text as textutils
from papertrail.schemas import SECTION_NAMES, DraftVersion, ScoreRecord, Section, utc_now

DETECTOR = "gptzero"
#: Name and version of the plain-text rule; stored with every exported unit and every score.
SCAN_TEXT_RULE = "scan_text@v1"
#: The 7 scan units of a version: the whole paper and the six sections (SPEC §10).
SCOPES: tuple[str, ...] = ("full", *SECTION_NAMES)
#: GPTZero's three classes (the keys of ``class_probabilities`` and the values of ``predicted_class``).
CLASSES: tuple[str, ...] = ("ai", "human", "mixed")
ScoreMode = Literal["api", "manual"]


class DetectorError(RuntimeError):
    """A detector call or its answer is unusable (the message says why)."""


class DetectorAPIError(DetectorError):
    """The GPTZero API could not be reached or did not answer with HTTP 200."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class DetectorResponseError(DetectorError):
    """The API answered, but not with the fields SPEC §10 lists as confirmed."""


class ScanTextError(ValueError):
    """A draft cannot be turned into scan text by the rule (e.g. a citation marker it does not know)."""


class ScoreInputError(ValueError):
    """Values typed in from a manual scan are invalid (the message says which and why)."""


# =========================================================================== 1. the text a detector sees
_LINK_RE = re.compile(r"!?\[([^\]\n]*)\]\([^)\s]*\)")
_CODE_RE = re.compile(r"`([^`\n]+)`")
_STRONG_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_EMPHASIS_STAR_RE = re.compile(r"\*(?=\S)([^*\n]+?)(?<=\S)\*")
_EMPHASIS_UNDERSCORE_RE = re.compile(r"(?<![A-Za-z0-9_])_(?=\S)([^_\n]+?)(?<=\S)_(?![A-Za-z0-9_])")
_WHITESPACE_RE = re.compile(r"\s+")


def plain_paragraph(paragraph: str) -> str:
    """One paragraph as plain scan text (rule ``scan_text@v1``, see the module docstring)."""
    text = textutils.strip_citations(paragraph)
    text = _LINK_RE.sub(r"\1", text)
    text = _CODE_RE.sub(r"\1", text)
    text = _STRONG_RE.sub(r"\2", text)
    text = _EMPHASIS_STAR_RE.sub(r"\1", text)
    text = _EMPHASIS_UNDERSCORE_RE.sub(r"\1", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if "[@" in text:
        start = text.index("[@")
        raise ScanTextError(
            f"the paragraph contains a citation marker the plain-text rule does not recognise near "
            f"{text[start : start + 40]!r} (expected [@S01] or [@S01; @S04])"
        )
    return text


def section_scan_text(section: Section) -> str:
    """A section's scan text: its paragraphs as plain text, separated by one blank line (no heading)."""
    try:
        paragraphs = [plain_paragraph(block.text) for block in section.blocks]
    except ScanTextError as exc:
        raise ScanTextError(f"section {section.name}: {exc}") from None
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]
    if not paragraphs:
        raise ScanTextError(f"section {section.name} has no text left to scan")
    return "\n\n".join(paragraphs)


def version_scan_texts(version: DraftVersion) -> dict[str, str]:
    """Scan text of each unit of a version: ``full`` first, then the six sections in paper order. A version
    without all six sections cannot be scanned (the units would not be comparable)."""
    found = {name: version.section(name) for name in SECTION_NAMES}
    missing = [name for name, section in found.items() if section is None]
    if missing:
        raise ScanTextError(f"version {version.version_id} has no {', '.join(missing)} section")
    sections = {name: section_scan_text(section) for name, section in found.items() if section is not None}
    return {"full": "\n\n".join(sections[name] for name in SECTION_NAMES), **sections}


def scan_file_text(text: str) -> str:
    """What a unit's ``.txt`` file holds: the scan text with LF line endings and one final newline."""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n"


# =========================================================================== 2. manual entries
_NUMBER_RE = re.compile(r"(?:\d+(?:\.\d+)?|\.\d+)")


@dataclass(frozen=True)
class Probabilities:
    """GPTZero's three class probabilities as 0-1 decimals, and how they were obtained."""

    ai: float
    human: float
    mixed: float
    entered_as: Literal["percent", "fraction", "api"]
    precision: float | None  # step of the typed values as a 0-1 decimal; None for API values
    entered: Mapping[str, str] | None = None  # the strings as typed (manual entries only)

    def as_dict(self) -> dict[str, float]:
        return {"ai": self.ai, "human": self.human, "mixed": self.mixed}

    def largest(self) -> str:
        values = self.as_dict()
        return max(CLASSES, key=lambda name: values[name])


def _decimals(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def parse_entered_probabilities(ai: str, human: str, mixed: str) -> Probabilities:
    """The three probabilities typed in from the website, checked and converted to 0-1 decimals.

    Each is a plain number, optionally with ``%``. They are percentages when any carries ``%`` or any is
    above 1 (three values that sum to about 100 always have one above 1), otherwise 0-1 decimals. They must
    sum to 100 % within 1.5 units of the last typed decimal place (whole percentages: 98.5-101.5), and never
    by more than 1.5 percentage points. Raises :class:`ScoreInputError`.
    """
    typed = {"ai": ai, "human": human, "mixed": mixed}
    numbers: dict[str, Decimal] = {}
    has_percent = False
    for name, raw in typed.items():
        value = (raw or "").strip().replace(" ", "")
        if value.endswith("%"):
            has_percent = True
            value = value[:-1]
        if not _NUMBER_RE.fullmatch(value):
            raise ScoreInputError(f"--{name} {raw!r} is not a number such as 98, 98% or 0.98")
        try:
            numbers[name] = Decimal(value)
        except InvalidOperation:  # pragma: no cover - the regex admits only valid decimals
            raise ScoreInputError(f"--{name} {raw!r} is not a number") from None
    percent = has_percent or any(number > 1 for number in numbers.values())
    unit = Decimal(100) if percent else Decimal(1)
    for name, number in numbers.items():
        if number > unit:
            raise ScoreInputError(f"--{name} {typed[name]!r} is above {'100 %' if percent else '1'}")
    decimals = max(_decimals(number) for number in numbers.values())
    step = Decimal(1).scaleb(-decimals)  # the last typed decimal place, in the typed unit
    tolerance = min(step * Decimal("1.5"), unit * Decimal("0.015"))
    total = sum(numbers.values(), Decimal(0))
    if abs(total - unit) > tolerance:
        shown = f"{total}%" if percent else str(total)
        raise ScoreInputError(
            f"the three probabilities must sum to {'100 %' if percent else '1'} (ai + human + mixed), got "
            f"{shown}; allowed rounding: +/-{tolerance}{'%' if percent else ''}. Check the values on the "
            "screenshot"
        )  # e.g. 90 + 5 + 2 = 97 is refused; 98 + 1 + 2 = 101 is within the rounding of whole percentages
    converted = {name: float(number / unit) for name, number in numbers.items()}
    return Probabilities(
        ai=converted["ai"],
        human=converted["human"],
        mixed=converted["mixed"],
        entered_as="percent" if percent else "fraction",
        precision=float(step / unit),
        entered=dict(typed),
    )


def parse_predicted_class(value: str) -> str:
    """``ai``, ``human`` or ``mixed`` (any case); anything else raises :class:`ScoreInputError`."""
    cleaned = (value or "").strip().lower()
    if cleaned not in CLASSES:
        raise ScoreInputError(f"predicted class {value!r} must be one of {', '.join(CLASSES)}")
    return cleaned


_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_scan_date(value: str, *, today: date | None = None) -> date:
    """A scan date ``YYYY-MM-DD`` that is not in the future (local calendar)."""
    cleaned = (value or "").strip()
    if not _DATE_RE.fullmatch(cleaned):
        raise ScoreInputError(f"scan date {value!r} must have the form YYYY-MM-DD")
    try:
        day = date.fromisoformat(cleaned)
    except ValueError:
        raise ScoreInputError(f"scan date {value!r} is not a calendar date") from None
    limit = today or date.today()
    if day > limit:
        raise ScoreInputError(f"scan date {day} is in the future (today is {limit})")
    return day


@dataclass(frozen=True)
class ManualEntry:
    """What a person read off one manual GPTZero scan, with the screenshot that proves it."""

    probabilities: Probabilities
    predicted_class: str
    scanned_on: date
    screenshot_path: str  # relative to the project root, forward slashes
    screenshot_sha256: str
    detector_version: str | None = None
    warnings: tuple[str, ...] = field(default=())


def entry_warnings(probabilities: Probabilities, predicted_class: str) -> list[str]:
    """Plausibility notes that do not block an import (the website is the authority)."""
    largest = probabilities.largest()
    if predicted_class != largest:
        return [
            f"the predicted class {predicted_class!r} is not the class with the largest probability "
            f"({largest!r}); recorded as typed, check the screenshot"
        ]
    return []


# =========================================================================== 3. the official API
def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[GPTZERO_API_KEY redacted]") if secret else text


def _excerpt(body: bytes, limit: int = 300) -> str:
    flat = " ".join(body.decode("utf-8", "replace").split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


class GPTZeroClient:
    """``POST https://api.gptzero.me/v2/predict/text`` with ``x-api-key`` and ``{"document": text}``.

    One request per call, no automatic retry (API scans are billed; a failed command is run again and skips
    the units already scored). ``transport`` replaces the network in tests (``httpx.MockTransport``).
    """

    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = config.GPTZERO_TIMEOUT_S,
        url: str = config.GPTZERO_API_URL,
    ) -> None:
        key = (api_key or "").strip()
        if not key:
            raise DetectorAPIError(f"no GPTZero API key ({config.GPTZERO_KEY_VAR} is empty)")
        self._key = key
        self.url = url
        # A generic User-Agent: the contact details some literature APIs ask for are not sent to GPTZero.
        self._client = httpx.Client(
            timeout=timeout_s,
            transport=transport,
            follow_redirects=False,
            headers={"User-Agent": f"{config.APP_NAME}/{config.APP_VERSION}", "Accept": "application/json"},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> GPTZeroClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def predict(self, document: str) -> bytes:
        """The raw body of GPTZero's HTTP 200 answer for one document; raises :class:`DetectorAPIError`."""
        try:
            response = self._client.post(
                self.url, json={"document": document}, headers={"x-api-key": self._key}
            )
        except httpx.HTTPError as exc:
            message = _redact(f"{type(exc).__name__}: {exc}", self._key)
            raise DetectorAPIError(f"could not reach the GPTZero API ({message})") from None
        if response.status_code == 200:
            return response.content
        status = response.status_code
        body = _redact(_excerpt(response.content), self._key)
        if status in (401, 403):
            why = (
                "the key was refused or the plan does not include API access: check the key on your GPTZero "
                "account page, or use the manual route (scan export -> scan by hand -> scan import)"
            )
        elif status == 429:
            why = "rate limit or quota reached: wait, check the quota, or use the manual route"
        else:
            why = "unexpected answer"
        raise DetectorAPIError(f"GPTZero API returned HTTP {status}: {why}. Body: {body}", status=status)


@dataclass(frozen=True)
class GPTZeroResult:
    """The confirmed fields of one GPTZero API answer (SPEC §10)."""

    probabilities: Probabilities
    predicted_class: str
    confidence_category: str
    document_classification: str
    version: str
    version_field: str  # where the version was found: "documents[0].version" or "version"


def _required_string(container: Mapping[str, Any], key: str, where: str) -> str:
    value = container.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DetectorResponseError(f"{where}{key} is missing or not a non-empty string (got {value!r})")
    return value.strip()


def _probability(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise DetectorResponseError(f"{where} is not a number (got {value!r})")
    if not 0.0 <= float(value) <= 1.0:
        raise DetectorResponseError(f"{where} = {value} is outside 0-1")
    return float(value)


def parse_gptzero_response(data: Any) -> GPTZeroResult:
    """Parse the fields SPEC §10 lists as confirmed; raise :class:`DetectorResponseError` on anything else.

    We send one document, so ``documents`` must hold exactly one entry.
    """
    if not isinstance(data, dict):
        raise DetectorResponseError(f"the answer is not a JSON object (got {type(data).__name__})")
    documents = data.get("documents")
    if not isinstance(documents, list) or len(documents) != 1:
        count = len(documents) if isinstance(documents, list) else None
        raise DetectorResponseError(
            f"'documents' must be a list with exactly one entry for the one document sent (got "
            f"{type(documents).__name__}{'' if count is None else f' of {count}'})"
        )
    document = documents[0]
    if not isinstance(document, dict):
        raise DetectorResponseError(f"documents[0] is not an object (got {type(document).__name__})")
    probabilities = document.get("class_probabilities")
    if not isinstance(probabilities, dict):
        raise DetectorResponseError(f"documents[0].class_probabilities is missing (got {probabilities!r})")
    values = {
        name: _probability(probabilities.get(name), f"documents[0].class_probabilities.{name}")
        for name in CLASSES
    }
    total = sum(values.values())
    if abs(total - 1.0) > 0.01:
        raise DetectorResponseError(f"documents[0].class_probabilities sum to {total:.4f}, not 1")
    predicted = _required_string(document, "predicted_class", "documents[0].")
    if predicted not in CLASSES:
        raise DetectorResponseError(
            f"documents[0].predicted_class {predicted!r} is not one of the class_probabilities keys {CLASSES}"
        )
    confidence = _required_string(document, "confidence_category", "documents[0].")
    classification = _required_string(document, "document_classification", "documents[0].")
    if isinstance(document.get("version"), str) and document["version"].strip():
        version, version_field = document["version"].strip(), "documents[0].version"
    elif isinstance(data.get("version"), str) and data["version"].strip():
        version, version_field = data["version"].strip(), "version"
    else:
        raise DetectorResponseError("no model version: neither documents[0].version nor version is a string")
    return GPTZeroResult(
        probabilities=Probabilities(entered_as="api", precision=None, **values),
        predicted_class=predicted,
        confidence_category=confidence,
        document_classification=classification,
        version=version,
        version_field=version_field,
    )


# =========================================================================== 4. score_ai_likelihood
def _scanned_on_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def score_ai_likelihood(
    text: str,
    unit_id: str,
    mode: ScoreMode,
    *,
    manual: ManualEntry | None = None,
    client: GPTZeroClient | None = None,
    save_raw: Callable[[bytes], str] | None = None,
    now: datetime | None = None,
) -> ScoreRecord:
    """GPTZero score of one scan unit's text as a ``ScoreRecord`` (SPEC §7).

    ``manual``: the values a person read off a scan on the website (``manual`` is required); the record's
    ``scanned_at`` is the scan date at 00:00 UTC (only the date is known; ``values.scanned_on`` keeps it as
    typed). ``api``: one request through ``client``; ``save_raw`` stores the raw body *before* it is parsed
    and returns the path to record, so the answer is kept even when parsing fails. The text's hash and word
    count come from ``text`` itself, which must be the unit's scan text.
    """
    words = textutils.word_count(text)
    if words == 0:
        raise ValueError(f"unit {unit_id}: there is no text to score")
    digest = textutils.text_sha256(text)
    if mode == "manual":
        if manual is None:
            raise ValueError("a manual score needs the values read off the scan (manual=ManualEntry(...))")
        p = manual.probabilities
        return ScoreRecord(
            unit_id=unit_id,
            detector=DETECTOR,
            text_sha256=digest,
            words=words,
            values={
                **p.as_dict(),
                "predicted_class": manual.predicted_class,
                "entered_as": p.entered_as,
                "entered": dict(p.entered or {}),
                "precision": p.precision,
                "scanned_on": manual.scanned_on.isoformat(),
                "screenshot_sha256": manual.screenshot_sha256,
                "text_rule": SCAN_TEXT_RULE,
            },
            source_mode="manual",
            screenshot_path=manual.screenshot_path,
            detector_version=manual.detector_version,
            scanned_at=_scanned_on_midnight(manual.scanned_on),
        )
    if mode == "api":
        if client is None or save_raw is None:
            raise ValueError("an API score needs a GPTZeroClient and a place to save the raw answer")
        scanned_at = now or utc_now()
        raw = client.predict(text)
        raw_path = save_raw(raw)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DetectorResponseError(
                f"the answer is not JSON ({exc}); raw answer kept in {raw_path}"
            ) from None
        try:
            result = parse_gptzero_response(data)
        except DetectorResponseError as exc:
            raise DetectorResponseError(f"{exc}; raw answer kept in {raw_path}") from None
        p = result.probabilities
        return ScoreRecord(
            unit_id=unit_id,
            detector=DETECTOR,
            text_sha256=digest,
            words=words,
            values={
                **p.as_dict(),
                "predicted_class": result.predicted_class,
                "confidence_category": result.confidence_category,
                "document_classification": result.document_classification,
                "entered_as": "api",
                "precision": None,
                "version_field": result.version_field,
                "text_rule": SCAN_TEXT_RULE,
            },
            source_mode="api",
            raw_path=raw_path,
            detector_version=result.version,
            scanned_at=scanned_at,
        )
    raise ValueError(
        f"mode {mode!r} is not 'api' or 'manual'; mock scores are made only by the tests and every report "
        "refuses them"
    )
