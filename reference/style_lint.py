"""Style diagnostics for the six Track 5 symptoms (plus two auxiliary groups).

This is a deterministic linter, NOT an AI detector. It reports "style issues per
1,000 words"; never present its output as an "AI probability".

Reference implementation shipped with the PaperTrail build kit. All weights and
thresholds below are INITIAL values: Step 8 recalibrates them on human-written
reference paragraphs and stores the result in a JSON file passed as ``config``.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import asdict, dataclass, field

from text_utils import split_paragraphs, split_sentences, word_count, words

CATEGORIES = (
    "scaffolding",  # 1 empty scaffolding
    "hedge_stack",  # 2 hedge stacking
    "triad",        # 3 the rule of three
    "promo",        # 4 promotional adjectives
    "symmetry",     # 5 symmetrical paragraphs
    "transition",   # 6 contentless transitions
    "lexical",      # aux: LLM-favoured vocabulary
    "construction", # aux: stock constructions
)

DEFAULT_CONFIG: dict = {
    "weights": {
        "scaffolding": 1.0, "hedge_stack": 1.0, "triad_strong": 1.0, "triad_weak": 0.5,
        "promo_strong": 1.0, "promo_weak": 0.5, "symmetry": 2.0, "symmetry_minor": 1.0,
        "transition": 1.0, "connector_density": 1.0, "lexical": 0.5, "construction": 0.5,
    },
    "hedges_per_sentence": 3,       # flag a sentence with this many hedge terms
    "sentence_len_cv_min": 0.30,    # flag a section whose sentence-length CV is below this
    "paragraph_len_cv_min": 0.15,   # flag a section whose paragraph-length CV is below this
    "connector_share_max": 0.35,    # flag when more sentences than this start with a connector
    "uniform_paragraph_share": 0.75,
    "em_dash_per_300_words": 2,
}

_I = re.IGNORECASE

SCAFFOLDING = [re.compile(p, _I) for p in [
    r"\bin (today'?s|the|an?) (rapidly |ever[- ]|fast[- ]|constantly )?(evolving|changing|growing|expanding|advancing) (landscape|world|field|era|domain)\b",
    r"\bin the (realm|landscape|era|age|world) of\b",
    r"\bit is (important|worth|crucial|essential|interesting|noteworthy) (to note|noting|to mention|mentioning|to emphasi[sz]e|to highlight|to recogni[sz]e)\b",
    r"\bplays? an? (crucial|vital|pivotal|key|important|significant|essential|critical|central) role\b",
    r"\b(has|have) (attracted|gained|garnered|received|drawn) (significant|considerable|increasing|growing|substantial|much|widespread|tremendous) (attention|interest|traction)\b",
    r"\bthe (rest|remainder) of (this|the) paper is (organi[sz]ed|structured) as follows\b",
    r"\bwhen it comes to\b",
    r"\bat (its|the) (core|heart)\b",
    r"\b(serves?|stands?) as an? (testament|reminder|cornerstone|foundation|catalyst)\b",
    r"\bpav(e|es|ed|ing) the way for\b",
    r"\bopen(s|ed|ing)? (up )?(new|exciting|promising) (avenues|possibilities|doors|directions|horizons)\b",
    r"\bshed(s|ding)? (new |further )?light on\b",
    r"\bthis (highlights|underscores|underlines|demonstrates|illustrates|emphasi[sz]es|showcases) the (importance|need|potential|significance|value|power) of\b",
    r"\b(needless to say|it goes without saying)\b",
    r"\bin recent years\b",
]]

HEDGE = re.compile(
    r"\b(may|might|could|potentially|possibly|perhaps|arguably|presumably|seemingly|apparently|"
    r"somewhat|likely|probably|conceivably|suggests?|suggesting|appears? to|seems? to|tends? to|"
    r"to some extent|to a certain (?:extent|degree)|in some cases|it is possible that)\b", _I)
DOUBLE_HEDGE = re.compile(
    r"\b(?:may|might|could|can) (?:potentially|possibly|perhaps|conceivably)\b|"
    r"\b(?:potentially|possibly|perhaps) (?:may|might|could)\b", _I)

_ITEM = r"[a-z][a-z-]*(?: [a-z][a-z-]*)?"
TRIAD = re.compile(rf"(?<!, )(?<![\w-])({_ITEM}), ({_ITEM}),? and ({_ITEM})(?![\w-])")
_ADJ_SUFFIX = re.compile(r"(able|ible|ive|ous|ful|ic|al|ent|ant|ary|less)$")
_ADJ_WORDS = {"robust", "novel", "fast", "simple", "cheap", "clear", "safe", "rich", "deep", "smart", "accurate"}

PROMO_STRONG = re.compile(
    r"\b(ground-?breaking|revolutionary|revolutioni[sz]\w+|transformative|game-changing|paradigm shift|"
    r"unprecedented|remarkabl[ey]|seamless(?:ly)?|cutting-edge|pioneering|unparalleled|invaluable|"
    r"tremendous(?:ly)?|pivotal|paramount|indispensable|meticulous(?:ly)?|intricate|vibrant|compelling|"
    r"world-class|extraordinar(?:y|ily)|immense(?:ly)?)\b", _I)
PROMO_WEAK = re.compile(
    r"\b(novel|significant(?:ly)?|substantial(?:ly)?|comprehensive(?:ly)?|robust(?:ly)?|crucial|vital|"
    r"powerful|innovative|superior|state-of-the-art|holistic|vast|profound(?:ly)?|dramatic(?:ally)?|"
    r"impressive(?:ly)?|exceptional(?:ly)?|excellent|outstanding|striking(?:ly)?)\b", _I)
PROMO_EXCEPTIONS = [re.compile(p, _I) for p in [
    r"statistically significant(ly)?", r"significant(ly)? at\b", r"significance (level|test)",
    r"robust standard errors?", r"robust to\b", r"robustness (check|test|analysis)",
]]

TRANSITION = re.compile(
    r"^(Furthermore|Moreover|Additionally|In addition|Notably|Importantly|Indeed|Overall|In conclusion|"
    r"In summary|To summari[sz]e|Ultimately|In this regard|In this context|Interestingly|Crucially|"
    r"Significantly|It is worth noting that|It should be noted that|Needless to say),?\s")
CONNECTOR = re.compile(
    r"^(Furthermore|Moreover|Additionally|In addition|Notably|Importantly|Indeed|Overall|In conclusion|"
    r"In summary|Ultimately|However|Therefore|Thus|Hence|Consequently|As a result|Specifically|"
    r"In particular|In contrast|Nevertheless|Nonetheless|Similarly|Likewise|Meanwhile|Accordingly|"
    r"As such|That said|On the other hand|For example|For instance),?\s")

LEXICAL = re.compile(
    r"\b(delv(?:e|es|ed|ing)|leverag(?:e|es|ed|ing)|harness(?:es|ed|ing)?|underscor(?:e|es|ed|ing)|"
    r"tapestry|testament|realm|landscape|multifaceted|myriad|plethora|foster(?:s|ed|ing)?|embark(?:s|ed|ing)?|"
    r"unlock(?:s|ed|ing)?|unleash(?:es|ed|ing)?|elevat(?:e|es|ed|ing)|empower(?:s|ed|ing)?|synerg\w+|"
    r"bolster(?:s|ed|ing)?|streamlin(?:e|es|ed|ing)|ever-evolving|showcas(?:e|es|ed|ing)|"
    r"utili[sz](?:e|es|ed|ing))\b", _I)
CONSTRUCTION = [re.compile(p, _I) for p in [
    r"\bnot only\b.{1,90}?\bbut also\b", r"\b(is|are|was|were) not (just|merely)\b",
]]


@dataclass
class Finding:
    category: str
    rule: str
    weight: float
    paragraph: int  # 0-based paragraph index, -1 for section-level findings
    sentence: int   # 0-based sentence index inside the paragraph, -1 if not applicable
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
        return {"words": self.words, "density": self.density, "weighted_total": self.weighted_total,
                "by_category": self.by_category(), "findings": [asdict(f) for f in self.findings]}


def _cv(values: list[int]) -> float:
    mean = statistics.fmean(values)
    return statistics.pstdev(values) / mean if mean else 0.0


def _is_adjective_like(item: str) -> bool:
    return " " not in item and (item in _ADJ_WORDS or bool(_ADJ_SUFFIX.search(item)))


def lint(text: str, config: dict | None = None) -> StyleReport:
    """Lint one section (or any block of prose) and return findings plus a density score."""
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    w = {**DEFAULT_CONFIG["weights"], **cfg.get("weights", {})}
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
                    add(Finding("scaffolding", "scaffold_phrase", w["scaffolding"], p_idx, s_idx, m.group(0),
                                "State the specific fact or delete the phrase."))

            hedges = [m.group(0) for m in HEDGE.finditer(sentence)]
            double = DOUBLE_HEDGE.search(sentence)
            if len(hedges) >= cfg["hedges_per_sentence"] or double:
                add(Finding("hedge_stack", "hedge_stack", w["hedge_stack"], p_idx, s_idx,
                            ", ".join(hedges) or double.group(0),
                            "Keep at most one hedge, placed where the uncertainty really is."))

            for m in TRIAD.finditer(sentence):
                # The first item may have swallowed the preceding word ("offer robust") and the last
                # item the following noun ("efficient solutions"): judge the words next to the commas.
                edge_words = (m.group(1).split()[-1], m.group(2), m.group(3).split()[0])
                strong = all(_is_adjective_like(word) for word in edge_words)
                add(Finding("triad", "triad_strong" if strong else "triad_weak",
                            w["triad_strong"] if strong else w["triad_weak"], p_idx, s_idx, m.group(0),
                            "Keep a list of three only if all three items are factual and needed."))

            has_cite = "[@S" in sentence
            for pattern, rule in ((PROMO_STRONG, "promo_strong"), (PROMO_WEAK, "promo_weak")):
                for m in pattern.finditer(sentence):
                    window = sentence[max(0, m.start() - 15): m.end() + 20]
                    if any(e.search(window) for e in PROMO_EXCEPTIONS):
                        continue
                    if m.group(0).lower() == "state-of-the-art" and has_cite:
                        continue
                    add(Finding("promo", rule, w[rule], p_idx, s_idx, m.group(0),
                                "Replace the adjective with the measurable property it stands for."))

            m = TRANSITION.match(sentence)
            if m:
                add(Finding("transition", "contentless_transition", w["transition"], p_idx, s_idx,
                            m.group(1), "Drop the opener or name the actual logical relation."))

            for m in LEXICAL.finditer(sentence):
                add(Finding("lexical", "llm_vocabulary", w["lexical"], p_idx, s_idx, m.group(0),
                            "Use the plain verb or noun."))
            for pattern in CONSTRUCTION:
                for m in pattern.finditer(sentence):
                    add(Finding("construction", "stock_construction", w["construction"], p_idx, s_idx,
                                m.group(0)[:60], "Say the point directly."))
            if sentence.rstrip().endswith("?"):
                add(Finding("construction", "rhetorical_question", w["construction"], p_idx, s_idx,
                            sentence[:60], "State the claim instead of asking."))

    # ---- section-level checks (symptom 5 and connector density) ----
    n_par, n_sent = len(paragraphs), len(sentence_lengths)
    if n_par >= 3:
        modal_count, modal_freq = Counter(sentences_per_paragraph).most_common(1)[0]
        if modal_count >= 2 and modal_freq / n_par >= cfg["uniform_paragraph_share"]:
            add(Finding("symmetry", "uniform_paragraph_shape", w["symmetry"], -1, -1,
                        f"{modal_freq}/{n_par} paragraphs have {modal_count} sentences",
                        "Let paragraph length follow the content: merge thin ones, split dense ones."))
        par_cv = _cv([word_count(p) for p in paragraphs])
        if par_cv < cfg["paragraph_len_cv_min"]:
            add(Finding("symmetry", "paragraph_length_uniform", w["symmetry_minor"], -1, -1,
                        f"paragraph-length CV={par_cv:.2f}", "Vary paragraph length."))
    if n_sent >= 6:
        sent_cv = _cv(sentence_lengths)
        if sent_cv < cfg["sentence_len_cv_min"]:
            add(Finding("symmetry", "sentence_length_uniform", w["symmetry"], -1, -1,
                        f"sentence-length CV={sent_cv:.2f}",
                        "Mix short and long sentences; do not pad or split artificially."))
        share = connector_starts / n_sent
        if share > cfg["connector_share_max"]:
            add(Finding("transition", "connector_density", w["connector_density"], -1, -1,
                        f"{connector_starts}/{n_sent} sentences start with a connector",
                        "Let most sentences start with their subject."))
    dashes = text.count("—")
    if report.words and dashes > cfg["em_dash_per_300_words"] * max(report.words / 300, 1):
        add(Finding("construction", "em_dash_density", w["construction"], -1, -1,
                    f"{dashes} em dashes", "Use commas, parentheses or separate sentences."))
    return report


def sentence_stats(text: str) -> dict:
    """Shape statistics used for calibration against human reference paragraphs."""
    paragraphs = split_paragraphs(text)
    lengths = [word_count(s) for p in paragraphs for s in split_sentences(p)]
    return {
        "paragraphs": len(paragraphs), "sentences": len(lengths), "words": len(words(text)),
        "sentence_len_mean": round(statistics.fmean(lengths), 2) if lengths else 0.0,
        "sentence_len_cv": round(_cv(lengths), 3) if len(lengths) > 1 else 0.0,
    }
