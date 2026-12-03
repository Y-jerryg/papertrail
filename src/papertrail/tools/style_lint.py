"""Style diagnostics for the six Track 5 symptoms (plus two auxiliary groups).

This is a deterministic linter, NOT an AI detector. It reports "style issues per 1,000 words"; never
present its output as an "AI probability".

Ported from ``reference/style_lint.py`` with the same names, rules, weights and thresholds, so the
reference golden cases pass unchanged (``tests/test_style_lint.py``). The weights and thresholds are the
reference's INITIAL values; the calibration on human reference paragraphs (step 08, deferred until the
paper direction is fixed) replaces them through a JSON file read with ``load_config``.

Added in step 08 (D-034). With the default configuration ``lint`` gives exactly the reference results.

- ``word_weights``: per-word weights for the word-list rules (``WORD_WEIGHT_KEYS``) that refine ``weights``.
- ``target_density``: the revision loop's stopping target (SPEC §9); ``None`` until calibrated.
- ``resolve_config`` / ``load_config``: a configuration is checked before use. Unknown keys, values that
  are not finite numbers in range, and per-word entries a rule can never flag raise ``StyleConfigError``
  instead of being ignored.
- ``split_sections`` / ``lint_markdown`` / ``combine_reports``: score a Markdown file section by section,
  the way SPEC §9 defines the draft score D = 1000 x total weight / total words.
- ``run_lint``: ``uv run papertrail lint --file <path> [--config <json>]``.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, TextIO

from papertrail.text import split_paragraphs, split_sentences, word_count, words

CATEGORIES = (
    "scaffolding",  # 1 empty scaffolding
    "hedge_stack",  # 2 hedge stacking
    "triad",  # 3 the rule of three
    "promo",  # 4 promotional adjectives
    "symmetry",  # 5 symmetrical paragraphs
    "transition",  # 6 contentless transitions
    "lexical",  # aux: LLM-favoured vocabulary
    "construction",  # aux: stock constructions
)

DEFAULT_CONFIG: dict = {
    "weights": {
        "scaffolding": 1.0,
        "hedge_stack": 1.0,
        "triad_strong": 1.0,
        "triad_weak": 0.5,
        "promo_strong": 1.0,
        "promo_weak": 0.5,
        "symmetry": 2.0,
        "symmetry_minor": 1.0,
        "transition": 1.0,
        "connector_density": 1.0,
        "lexical": 0.5,
        "construction": 0.5,
    },
    "hedges_per_sentence": 3,  # flag a sentence with this many hedge terms
    "sentence_len_cv_min": 0.30,  # flag a section whose sentence-length CV is below this
    "paragraph_len_cv_min": 0.15,  # flag a section whose paragraph-length CV is below this
    "connector_share_max": 0.35,  # flag when more sentences than this start with a connector
    "uniform_paragraph_share": 0.75,
    "em_dash_per_300_words": 2,
    # Added in step 08; both stay empty until the deferred calibration fills them.
    "word_weights": {},  # per-word weights for the word-list rules, see WORD_WEIGHT_KEYS
    "target_density": None,  # the revision loop stops once D <= target_density (SPEC §9)
}

# Weight keys whose findings come from a fixed list of words or phrases. ``word_weights`` refines them
# word by word, e.g. {"promo_weak": {"significant": 0.0}}; a key is compared with the flagged text without
# regard to case. A weight of 0 keeps the finding in the report but takes it out of the score, which is
# how calibration can switch off a word that human authors use as often as the model does.
WORD_WEIGHT_KEYS = ("scaffolding", "promo_strong", "promo_weak", "transition", "lexical")

# Allowed range of each threshold: (minimum, maximum or None for no maximum).
_THRESHOLD_RANGES: dict[str, tuple[float, float | None]] = {
    "hedges_per_sentence": (1, None),
    "sentence_len_cv_min": (0, None),
    "paragraph_len_cv_min": (0, None),
    "connector_share_max": (0, 1),
    "uniform_paragraph_share": (0, 1),
    "em_dash_per_300_words": (0, None),
}

_I = re.IGNORECASE

SCAFFOLDING = [
    re.compile(p, _I)
    for p in [
        r"\bin (today'?s|the|an?) (rapidly |ever[- ]|fast[- ]|constantly )?"
        r"(evolving|changing|growing|expanding|advancing) (landscape|world|field|era|domain)\b",
        r"\bin the (realm|landscape|era|age|world) of\b",
        r"\bit is (important|worth|crucial|essential|interesting|noteworthy) "
        r"(to note|noting|to mention|mentioning|to emphasi[sz]e|to highlight|to recogni[sz]e)\b",
        r"\bplays? an? (crucial|vital|pivotal|key|important|significant|essential|critical|central) "
        r"role\b",
        r"\b(has|have) (attracted|gained|garnered|received|drawn) "
        r"(significant|considerable|increasing|growing|substantial|much|widespread|tremendous) "
        r"(attention|interest|traction)\b",
        r"\bthe (rest|remainder) of (this|the) paper is (organi[sz]ed|structured) as follows\b",
        r"\bwhen it comes to\b",
        r"\bat (its|the) (core|heart)\b",
        r"\b(serves?|stands?) as an? (testament|reminder|cornerstone|foundation|catalyst)\b",
        r"\bpav(e|es|ed|ing) the way for\b",
        r"\bopen(s|ed|ing)? (up )?(new|exciting|promising) "
        r"(avenues|possibilities|doors|directions|horizons)\b",
        r"\bshed(s|ding)? (new |further )?light on\b",
        r"\bthis (highlights|underscores|underlines|demonstrates|illustrates|emphasi[sz]es|showcases) "
        r"the (importance|need|potential|significance|value|power) of\b",
        r"\b(needless to say|it goes without saying)\b",
        r"\bin recent years\b",
    ]
]

HEDGE = re.compile(
    r"\b(may|might|could|potentially|possibly|perhaps|arguably|presumably|seemingly|apparently|"
    r"somewhat|likely|probably|conceivably|suggests?|suggesting|appears? to|seems? to|tends? to|"
    r"to some extent|to a certain (?:extent|degree)|in some cases|it is possible that)\b",
    _I,
)
DOUBLE_HEDGE = re.compile(
    r"\b(?:may|might|could|can) (?:potentially|possibly|perhaps|conceivably)\b|"
    r"\b(?:potentially|possibly|perhaps) (?:may|might|could)\b",
    _I,
)

_ITEM = r"[a-z][a-z-]*(?: [a-z][a-z-]*)?"
TRIAD = re.compile(rf"(?<!, )(?<![\w-])({_ITEM}), ({_ITEM}),? and ({_ITEM})(?![\w-])")
_ADJ_SUFFIX = re.compile(r"(able|ible|ive|ous|ful|ic|al|ent|ant|ary|less)$")
_ADJ_WORDS = {
    "robust",
    "novel",
    "fast",
    "simple",
    "cheap",
    "clear",
    "safe",
    "rich",
    "deep",
    "smart",
    "accurate",
}

PROMO_STRONG = re.compile(
    r"\b(ground-?breaking|revolutionary|revolutioni[sz]\w+|transformative|game-changing|paradigm shift|"
    r"unprecedented|remarkabl[ey]|seamless(?:ly)?|cutting-edge|pioneering|unparalleled|invaluable|"
    r"tremendous(?:ly)?|pivotal|paramount|indispensable|meticulous(?:ly)?|intricate|vibrant|compelling|"
    r"world-class|extraordinar(?:y|ily)|immense(?:ly)?)\b",
    _I,
)
PROMO_WEAK = re.compile(
    r"\b(novel|significant(?:ly)?|substantial(?:ly)?|comprehensive(?:ly)?|robust(?:ly)?|crucial|vital|"
    r"powerful|innovative|superior|state-of-the-art|holistic|vast|profound(?:ly)?|dramatic(?:ally)?|"
    r"impressive(?:ly)?|exceptional(?:ly)?|excellent|outstanding|striking(?:ly)?)\b",
    _I,
)
PROMO_EXCEPTIONS = [
    re.compile(p, _I)
    for p in [
        r"statistically significant(ly)?",
        r"significant(ly)? at\b",
        r"significance (level|test)",
        r"robust standard errors?",
        r"robust to\b",
        r"robustness (check|test|analysis)",
    ]
]

TRANSITION = re.compile(
    r"^(Furthermore|Moreover|Additionally|In addition|Notably|Importantly|Indeed|Overall|In conclusion|"
    r"In summary|To summari[sz]e|Ultimately|In this regard|In this context|Interestingly|Crucially|"
    r"Significantly|It is worth noting that|It should be noted that|Needless to say),?\s"
)
CONNECTOR = re.compile(
    r"^(Furthermore|Moreover|Additionally|In addition|Notably|Importantly|Indeed|Overall|In conclusion|"
    r"In summary|Ultimately|However|Therefore|Thus|Hence|Consequently|As a result|Specifically|"
    r"In particular|In contrast|Nevertheless|Nonetheless|Similarly|Likewise|Meanwhile|Accordingly|"
    r"As such|That said|On the other hand|For example|For instance),?\s"
)

LEXICAL = re.compile(
    r"\b(delv(?:e|es|ed|ing)|leverag(?:e|es|ed|ing)|harness(?:es|ed|ing)?|underscor(?:e|es|ed|ing)|"
    r"tapestry|testament|realm|landscape|multifaceted|myriad|plethora|foster(?:s|ed|ing)?|embark(?:s|ed|ing)?|"
    r"unlock(?:s|ed|ing)?|unleash(?:es|ed|ing)?|elevat(?:e|es|ed|ing)|empower(?:s|ed|ing)?|synerg\w+|"
    r"bolster(?:s|ed|ing)?|streamlin(?:e|es|ed|ing)|ever-evolving|showcas(?:e|es|ed|ing)|"
    r"utili[sz](?:e|es|ed|ing))\b",
    _I,
)
CONSTRUCTION = [
    re.compile(p, _I)
    for p in [
        r"\bnot only\b.{1,90}?\bbut also\b",
        r"\b(is|are|was|were) not (just|merely)\b",
    ]
]


@dataclass
class Finding:
    category: str
    rule: str
    weight: float
    paragraph: int  # 0-based paragraph index, -1 for section-level findings
    sentence: int  # 0-based sentence index inside the paragraph, -1 if not applicable
    match: str
    hint: str


@dataclass
class StyleReport:
    words: int
    findings: list[Finding] = field(default_factory=list)

    @property
    def weighted_total(self) -> float:
        return round(sum(f.weight for f in self.findings), 3)

    @property
    def density(self) -> float:
        """Weighted style issues per 1,000 words (the loop's score; lower is better)."""
        return round(1000 * self.weighted_total / self.words, 2) if self.words else 0.0

    def by_category(self) -> dict[str, float]:
        totals: Counter = Counter()
        for f in self.findings:
            totals[f.category] += f.weight
        return {c: round(totals.get(c, 0.0), 3) for c in CATEGORIES}

    def to_dict(self) -> dict:
        return {
            "words": self.words,
            "density": self.density,
            "weighted_total": self.weighted_total,
            "by_category": self.by_category(),
            "findings": [asdict(f) for f in self.findings],
        }


def _cv(values: list[int]) -> float:
    mean = statistics.fmean(values)
    return statistics.pstdev(values) / mean if mean else 0.0


def _is_adjective_like(item: str) -> bool:
    return " " not in item and (item in _ADJ_WORDS or bool(_ADJ_SUFFIX.search(item)))


# ---------------------------------------------------------------- configuration (step 08)
class StyleConfigError(ValueError):
    """A style-lint configuration has an unknown key or an unusable value."""


def _word_key(text: str) -> str:
    """Form in which ``word_weights`` stores a word or phrase: lower case, single spaces."""
    return " ".join(text.lower().split())


def _flaggable(weight_key: str, word: str) -> bool:
    """True if the word-list rule behind ``weight_key`` can flag exactly ``word`` (a ``_word_key``)."""
    if weight_key == "scaffolding":
        return any(pattern.fullmatch(word) for pattern in SCAFFOLDING)
    if weight_key == "transition":
        # TRANSITION is case-sensitive and anchored at the start of a sentence: try the capitalised opener.
        m = TRANSITION.match(word.capitalize() + " ")
        return m is not None and _word_key(m.group(1)) == word
    pattern = {"promo_strong": PROMO_STRONG, "promo_weak": PROMO_WEAK, "lexical": LEXICAL}[weight_key]
    return pattern.fullmatch(word) is not None


def _number(value: Any, where: str, low: float = 0, high: float | None = None) -> Any:
    """Return ``value`` unchanged if it is a finite number in [low, high]; raise otherwise."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise StyleConfigError(f"{where} must be a finite number, got {value!r}")
    if value < low or (high is not None and value > high):
        bounds = f">= {low}" if high is None else f"between {low} and {high}"
        raise StyleConfigError(f"{where} must be {bounds}, got {value!r}")
    return value


def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise StyleConfigError(f"{where} must be a JSON object, got {type(value).__name__}")
    return value


def resolve_config(config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Check a (possibly partial) configuration and return it merged over ``DEFAULT_CONFIG``.

    Missing keys and missing weights take their default values; weights and ``target_density`` are
    stored as floats. Raises ``StyleConfigError`` on unknown keys, on values that are not finite numbers
    in range, and on per-word weights for a word or phrase that the rule can never flag (a typo there
    would otherwise change nothing, without any warning).
    """
    given = _mapping({} if config is None else config, "the configuration")
    unknown = sorted(set(given) - set(DEFAULT_CONFIG))
    if unknown:
        raise StyleConfigError(
            f"unknown configuration keys {unknown}; allowed keys: {sorted(DEFAULT_CONFIG)}"
        )

    weights = dict(DEFAULT_CONFIG["weights"])
    for key, value in _mapping(given.get("weights", {}), "weights").items():
        if key not in weights:
            raise StyleConfigError(f"unknown weight {key!r}; known weights: {sorted(weights)}")
        weights[key] = float(_number(value, f"weights.{key}"))

    word_weights: dict[str, dict[str, float]] = {}
    for key, table in _mapping(given.get("word_weights", {}), "word_weights").items():
        if key not in WORD_WEIGHT_KEYS:
            raise StyleConfigError(f"word_weights: {key!r} is not one of {list(WORD_WEIGHT_KEYS)}")
        entries: dict[str, float] = {}
        for word, value in _mapping(table, f"word_weights.{key}").items():
            normalised = _word_key(word) if isinstance(word, str) else ""
            if not normalised or not _flaggable(key, normalised):
                raise StyleConfigError(
                    f"word_weights.{key}: {word!r} is not a word or phrase this rule flags"
                )
            if normalised in entries:
                raise StyleConfigError(f"word_weights.{key}: {word!r} is listed twice (case is ignored)")
            entries[normalised] = float(_number(value, f"word_weights.{key}.{word}"))
        word_weights[key] = entries

    resolved: dict[str, Any] = {**DEFAULT_CONFIG, "weights": weights, "word_weights": word_weights}
    for key, (low, high) in _THRESHOLD_RANGES.items():
        resolved[key] = _number(given.get(key, DEFAULT_CONFIG[key]), key, low, high)
    target = given.get("target_density")
    resolved["target_density"] = None if target is None else float(_number(target, "target_density"))
    return resolved


def load_config(path: str | Path) -> dict[str, Any]:
    """Read a JSON configuration file (UTF-8; a BOM is tolerated) and return it checked and merged.

    The file has the shape of ``DEFAULT_CONFIG`` and may leave keys out, for example
    ``{"weights": {"triad_weak": 0.0}, "word_weights": {"promo_weak": {"significant": 0.0}},
    "sentence_len_cv_min": 0.25, "target_density": 12.0}``. Raises ``OSError`` when the file cannot be
    read and ``StyleConfigError`` when it is not a valid configuration.
    """
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StyleConfigError(f"{path}: not a UTF-8 JSON file ({exc})") from exc
    try:
        return resolve_config(data)
    except StyleConfigError as exc:
        raise StyleConfigError(f"{path}: {exc}") from exc


# ---------------------------------------------------------------- the linter
def lint(text: str, config: Mapping[str, Any] | None = None) -> StyleReport:
    """Lint one section (or any block of prose) and return findings plus a density score.

    ``config`` may be partial; it is checked and merged over ``DEFAULT_CONFIG`` (``resolve_config``).
    """
    cfg = resolve_config(config)
    w = cfg["weights"]
    word_w = cfg["word_weights"]

    def weight(key: str, matched: str) -> float:
        # A per-word weight when one is configured for the flagged word, else the weight of the rule.
        return word_w.get(key, {}).get(_word_key(matched), w[key])

    paragraphs = split_paragraphs(text)
    report = StyleReport(words=word_count(text))
    add = report.findings.append
    sentence_lengths: list[int] = []
    sentences_per_paragraph: list[int] = []
    connector_starts = 0

    for p_idx, paragraph in enumerate(paragraphs):
        sentences = split_sentences(paragraph)
        sentences_per_paragraph.append(len(sentences))
        for s_idx, sentence in enumerate(sentences):
            sentence_lengths.append(word_count(sentence))
            if CONNECTOR.match(sentence):
                connector_starts += 1

            for pattern in SCAFFOLDING:
                for m in pattern.finditer(sentence):
                    add(
                        Finding(
                            "scaffolding",
                            "scaffold_phrase",
                            weight("scaffolding", m.group(0)),
                            p_idx,
                            s_idx,
                            m.group(0),
                            "State the specific fact or delete the phrase.",
                        )
                    )

            hedges = [m.group(0) for m in HEDGE.finditer(sentence)]
            double = DOUBLE_HEDGE.search(sentence)
            if len(hedges) >= cfg["hedges_per_sentence"] or double:
                add(
                    Finding(
                        "hedge_stack",
                        "hedge_stack",
                        w["hedge_stack"],
                        p_idx,
                        s_idx,
                        ", ".join(hedges) or double.group(0),
                        "Keep at most one hedge, placed where the uncertainty really is.",
                    )
                )

            for m in TRIAD.finditer(sentence):
                # The first item may have swallowed the preceding word ("offer robust") and the last
                # item the following noun ("efficient solutions"): judge the words next to the commas.
                edge_words = (m.group(1).split()[-1], m.group(2), m.group(3).split()[0])
                strong = all(_is_adjective_like(word) for word in edge_words)
                add(
                    Finding(
                        "triad",
                        "triad_strong" if strong else "triad_weak",
                        w["triad_strong"] if strong else w["triad_weak"],
                        p_idx,
                        s_idx,
                        m.group(0),
                        "Keep a list of three only if all three items are factual and needed.",
                    )
                )

            has_cite = "[@S" in sentence
            for pattern, rule in ((PROMO_STRONG, "promo_strong"), (PROMO_WEAK, "promo_weak")):
                for m in pattern.finditer(sentence):
                    window = sentence[max(0, m.start() - 15) : m.end() + 20]
                    if any(e.search(window) for e in PROMO_EXCEPTIONS):
                        continue
                    if m.group(0).lower() == "state-of-the-art" and has_cite:
                        continue
                    add(
                        Finding(
                            "promo",
                            rule,
                            weight(rule, m.group(0)),
                            p_idx,
                            s_idx,
                            m.group(0),
                            "Replace the adjective with the measurable property it stands for.",
                        )
                    )

            m = TRANSITION.match(sentence)
            if m:
                add(
                    Finding(
                        "transition",
                        "contentless_transition",
                        weight("transition", m.group(1)),
                        p_idx,
                        s_idx,
                        m.group(1),
                        "Drop the opener or name the actual logical relation.",
                    )
                )

            for m in LEXICAL.finditer(sentence):
                add(
                    Finding(
                        "lexical",
                        "llm_vocabulary",
                        weight("lexical", m.group(0)),
                        p_idx,
                        s_idx,
                        m.group(0),
                        "Use the plain verb or noun.",
                    )
                )
            for pattern in CONSTRUCTION:
                for m in pattern.finditer(sentence):
                    add(
                        Finding(
                            "construction",
                            "stock_construction",
                            w["construction"],
                            p_idx,
                            s_idx,
                            m.group(0)[:60],
                            "Say the point directly.",
                        )
                    )
            if sentence.rstrip().endswith("?"):
                add(
                    Finding(
                        "construction",
                        "rhetorical_question",
                        w["construction"],
                        p_idx,
                        s_idx,
                        sentence[:60],
                        "State the claim instead of asking.",
                    )
                )

    # ---- section-level checks (symptom 5 and connector density) ----
    n_par, n_sent = len(paragraphs), len(sentence_lengths)
    if n_par >= 3:
        modal_count, modal_freq = Counter(sentences_per_paragraph).most_common(1)[0]
        if modal_count >= 2 and modal_freq / n_par >= cfg["uniform_paragraph_share"]:
            add(
                Finding(
                    "symmetry",
                    "uniform_paragraph_shape",
                    w["symmetry"],
                    -1,
                    -1,
                    f"{modal_freq}/{n_par} paragraphs have {modal_count} sentences",
                    "Let paragraph length follow the content: merge thin ones, split dense ones.",
                )
            )
        par_cv = _cv([word_count(p) for p in paragraphs])
        if par_cv < cfg["paragraph_len_cv_min"]:
            add(
                Finding(
                    "symmetry",
                    "paragraph_length_uniform",
                    w["symmetry_minor"],
                    -1,
                    -1,
                    f"paragraph-length CV={par_cv:.2f}",
                    "Vary paragraph length.",
                )
            )
    if n_sent >= 6:
        sent_cv = _cv(sentence_lengths)
        if sent_cv < cfg["sentence_len_cv_min"]:
            add(
                Finding(
                    "symmetry",
                    "sentence_length_uniform",
                    w["symmetry"],
                    -1,
                    -1,
                    f"sentence-length CV={sent_cv:.2f}",
                    "Mix short and long sentences; do not pad or split artificially.",
                )
            )
        share = connector_starts / n_sent
        if share > cfg["connector_share_max"]:
            add(
                Finding(
                    "transition",
                    "connector_density",
                    w["connector_density"],
                    -1,
                    -1,
                    f"{connector_starts}/{n_sent} sentences start with a connector",
                    "Let most sentences start with their subject.",
                )
            )
    dashes = text.count("\N{EM DASH}")
    if report.words and dashes > cfg["em_dash_per_300_words"] * max(report.words / 300, 1):
        add(
            Finding(
                "construction",
                "em_dash_density",
                w["construction"],
                -1,
                -1,
                f"{dashes} em dashes",
                "Use commas, parentheses or separate sentences.",
            )
        )
    return report


def sentence_stats(text: str) -> dict:
    """Shape statistics used for calibration against human reference paragraphs."""
    paragraphs = split_paragraphs(text)
    lengths = [word_count(s) for p in paragraphs for s in split_sentences(p)]
    return {
        "paragraphs": len(paragraphs),
        "sentences": len(lengths),
        "words": len(words(text)),
        "sentence_len_mean": round(statistics.fmean(lengths), 2) if lengths else 0.0,
        "sentence_len_cv": round(_cv(lengths), 3) if len(lengths) > 1 else 0.0,
    }


# ---------------------------------------------------------------- whole documents (step 08)
_SECTION_HEADING = re.compile(r"#{1,2}\s+(.*?)(?:\s+#+)?\s*")


def split_sections(markdown: str) -> list[tuple[str, str]]:
    """Split Markdown at level-1 and level-2 headings into ``(heading, body)`` pairs.

    Text before the first heading comes first, with the heading ``""``; it is left out when blank. Deeper
    headings stay in the body, where ``split_paragraphs`` drops heading lines, so they are never linted.
    """
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in markdown.splitlines():
        heading = _SECTION_HEADING.fullmatch(line.strip())
        if heading:
            sections.append((heading.group(1), []))
        else:
            sections[-1][1].append(line)
    pairs = [(title, "\n".join(lines)) for title, lines in sections]
    return [(title, body) for title, body in pairs if title or body.strip()]


def lint_markdown(markdown: str, config: Mapping[str, Any] | None = None) -> list[tuple[str, StyleReport]]:
    """Lint each section of a Markdown text on its own, the way the revision loop scores a draft."""
    cfg = resolve_config(config)
    return [(title, lint(body, cfg)) for title, body in split_sections(markdown)]


def combine_reports(reports: Iterable[StyleReport]) -> StyleReport:
    """One report over several sections: density = 1000 x total weight / total words (SPEC §9's D).

    This is not the mean of the section densities. Paragraph and sentence indexes of the findings stay
    relative to their own section.
    """
    reports = list(reports)
    return StyleReport(words=sum(r.words for r in reports), findings=[f for r in reports for f in r.findings])


# ---------------------------------------------------------------- command line (step 08)
DISCLAIMER = (
    "Rule-based style diagnostics: weighted style issues per 1,000 words (lower is better). "
    'This is not an AI detector, and the density is not an "AI probability".'
)


def _position(finding: Finding) -> str:
    if finding.paragraph < 0:
        return "section"
    sentence = f".s{finding.sentence + 1}" if finding.sentence >= 0 else ""
    return f"p{finding.paragraph + 1}{sentence}"


def run_lint(
    file: str | Path,
    *,
    config_path: str | Path | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """``papertrail lint --file <path> [--config <json>]``: category scores, density and every finding.

    Markdown sections (``#`` and ``##`` headings) are linted separately and combined as in SPEC §9.
    Returns the exit code: 0 on success, 1 when the file or the configuration cannot be used.
    """
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    path = Path(file)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        print(
            f"error: lint: cannot read {path} as UTF-8 text ({exc}). Check the path and encoding.", file=err
        )
        return 1
    try:
        cfg = resolve_config() if config_path is None else load_config(config_path)
    except (OSError, StyleConfigError) as exc:
        print(
            f"error: lint: unusable --config ({exc}). Fix the file, or leave out --config to use the "
            "built-in initial values.",
            file=err,
        )
        return 1

    sections = [(title, report) for title, report in lint_markdown(text, cfg) if report.words]
    total = combine_reports(report for _, report in sections)
    target = cfg["target_density"]

    def say(line: str = "") -> None:
        print(line, file=out)

    say(f"Style diagnostics for {path}")
    say(DISCLAIMER)
    say(f"Config: {config_path if config_path is not None else 'built-in initial values (not calibrated)'}")
    if target is None:
        say("Target density: not set")
    else:
        say(f"Target density: {target} ({'reached' if total.density <= target else 'not reached'})")
    say()
    if not total.words:
        say("No prose found (0 words): nothing to lint.")
        return 0
    say(f"Density: {total.density} per 1,000 words")
    # weighted_total is the int 0 when there are no findings (reference behaviour); print floats throughout.
    say(f"Weighted issues: {float(total.weighted_total)} in {total.words} words, {len(sections)} section(s)")
    say()
    say("By category (weighted issues):")
    for category, value in total.by_category().items():
        say(f"  {category:<13} {value:>7}")
    say()
    say("By section:")
    say(f"  {'words':>6} {'weighted':>9} {'density':>8}  section")
    for title, report in sections:
        weighted = float(report.weighted_total)
        say(f"  {report.words:>6} {weighted:>9} {report.density:>8}  {title or '(no heading)'}")
    say()
    say(f"Findings ({len(total.findings)}; p = paragraph, s = sentence, counted from 1 within the section):")
    for title, report in sections:
        label = title or "(no heading)"
        for f in report.findings:
            say(f'  [{label}] {_position(f)}  {f.category}/{f.rule}  weight {f.weight}  "{f.match}"')
            say(f"      -> {f.hint}")
    return 0
