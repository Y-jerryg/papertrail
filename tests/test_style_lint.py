"""Tests for papertrail.tools.style_lint (ported from reference/style_lint.py).

The first ten tests are the reference golden cases, moved here unchanged from
reference/test_reference.py. The tests after them were added in step 08 (configuration file,
per-word weights, Markdown sections, the ``lint`` command).

Every test here is about style rule set v1, the reference implementation's rules, and names it
explicitly (``lint`` below, ``V1``, ``--lint-rules v1``): since D-117 the default rule set is v2, which is
tested in tests/test_style_lint_v2.py.
"""

from __future__ import annotations

import codecs
import io
import json

import pytest

from papertrail import cli
from papertrail.tools import style_lint as sl

V1 = {"rule_set": "v1"}


def lint(text: str, config: dict | None = None) -> sl.StyleReport:
    """``style_lint.lint`` with rule set v1 named explicitly (a config may still override any other key)."""
    return sl.lint(text, {**V1, **(config or {})})


def cats(text: str) -> dict[str, float]:
    return {k: v for k, v in lint(text).by_category().items() if v > 0}


# ---------------------------------------------------------------- golden cases from the reference
def test_scaffolding_example_from_the_track():
    assert "scaffolding" in cats(
        "In today's rapidly evolving landscape of artificial intelligence, forecasting matters."
    )


def test_hedge_stack_is_flagged_but_a_single_academic_hedge_is_not():
    assert "hedge_stack" in cats(
        "This may potentially suggest that it could possibly be the case that returns are predictable."
    )
    assert "hedge_stack" not in cats("These results may suggest that returns are partly predictable.")


def test_triads():
    strong = lint("The framework is robust, scalable, and efficient.")
    assert [f.rule for f in strong.findings if f.category == "triad"] == ["triad_strong"]
    trailing_noun = lint("These models offer robust, scalable, and efficient solutions.")
    assert [f.rule for f in trailing_noun.findings if f.category == "triad"] == ["triad_strong"]
    factual = lint("Inputs are price volatility, trading volume, and market sentiment.")
    assert [f.rule for f in factual.findings if f.category == "triad"] == ["triad_weak"]
    assert "triad" not in cats("We use data from Bitcoin, Ethereum, and Litecoin.")
    assert "triad" not in cats("We compute returns, volume, volatility, and momentum.")
    weak = lint("The pipeline covers collection, cleaning, and labelling.")
    assert [f.rule for f in weak.findings if f.category == "triad"] == ["triad_weak"]


def test_promotional_adjectives_and_technical_exceptions():
    report = lint("We present a groundbreaking, transformative paradigm shift.")
    assert len([f for f in report.findings if f.category == "promo"]) == 3
    assert "promo" not in cats("The coefficient is statistically significant at the 5% level.")
    assert "promo" not in cats("It matches the state-of-the-art model [@S03].")
    assert "promo" not in cats("The estimator is robust to outliers.")


def test_contentless_transition_plus_scaffolding():
    found = cats("Furthermore, it is important to note that volume matters.")
    assert "transition" in found and "scaffolding" in found


def test_logical_connectors_are_not_flagged_individually():
    assert "transition" not in cats("Therefore, the test set starts after the last training day.")


def test_symmetry_detects_uniform_paragraphs():
    para = (
        "The model reads daily prices from one exchange. It builds lagged features for each day. "
        "It trains a gradient boosting classifier. It predicts the next day direction."
    )
    uniform = "\n\n".join([para, para.replace("model", "system"), para.replace("daily", "hourly")])
    rules = {f.rule for f in lint(uniform).findings if f.category == "symmetry"}
    assert "uniform_paragraph_shape" in rules and "sentence_length_uniform" in rules


def test_varied_prose_has_no_symmetry_finding():
    varied = (
        "Daily closing prices come from Bitstamp. We keep 2015 to 2019 because earlier volume is thin "
        "and the exchange changed its fee schedule twice before that, which makes returns hard to compare "
        "across years.\n\n"
        "Labels are next-day directions.\n\n"
        "Three models are compared. The first is logistic regression on five lagged returns; the second adds "
        "volume and realised volatility; the third is a gradient boosting classifier with the same inputs. "
        "All are refit every 30 days."
    )
    assert "symmetry" not in cats(varied)


def test_llm_vocabulary_and_clean_sentence():
    assert cats("We delve into the intricate tapestry of on-chain data.").get("lexical", 0) >= 1.0
    assert cats("Daily closing prices were taken from Bitstamp between 2015 and 2019 [@S02].") == {}


def test_density_drops_when_issues_are_removed():
    before = (
        "Furthermore, it is important to note that this groundbreaking approach is robust, scalable, and "
        "efficient. Moreover, it may potentially suggest that returns could possibly be predictable."
    )
    after = (
        "The approach retrains every 30 days and needs one CPU hour per refit. "
        "Next-day direction was predicted correctly on 54% of test days [@S01]."
    )
    assert lint(after).density < lint(before).density
    assert lint(after).density == 0.0


# ---------------------------------------------------------------- step 08: configuration
SAMPLE = (
    "In recent years, the gains were significant and the evaluation was comprehensive. "
    "Furthermore, we leverage daily data. These results may suggest that returns are partly predictable."
)


def test_default_config_has_no_target_and_no_word_weights():
    cfg = sl.resolve_config(V1)
    assert cfg["target_density"] is None and cfg["word_weights"] == {}
    assert cfg["weights"] == sl.DEFAULT_CONFIG["weights"]


def test_empty_or_resolved_config_gives_the_default_result():
    expected = lint(SAMPLE).to_dict()
    assert lint(SAMPLE, {}).to_dict() == expected
    assert lint(SAMPLE, sl.resolve_config(V1)).to_dict() == expected


def test_weights_and_thresholds_come_from_the_config():
    text = "Inputs are price volatility, trading volume, and market sentiment."
    assert [(f.rule, f.weight) for f in lint(text).findings] == [("triad_weak", 0.5)]
    # Weight 0: the finding is still reported (calibration counts it) but no longer scored.
    silenced = lint(text, {"weights": {"triad_weak": 0.0}})
    assert [(f.rule, f.weight) for f in silenced.findings] == [("triad_weak", 0.0)]
    assert silenced.density == 0.0
    two_hedges = "These results may suggest that returns are partly predictable."
    assert "hedge_stack" not in cats(two_hedges)
    assert lint(two_hedges, {"hedges_per_sentence": 2}).by_category()["hedge_stack"] == 1.0


def test_word_weights_refine_a_rule_word_by_word():
    config = {
        "word_weights": {
            "promo_weak": {"Significant": 0.0},  # keys ignore case
            "scaffolding": {"in recent years": 0.25},
            "transition": {"furthermore": 0.5},
            "lexical": {"leverage": 0.0},
        }
    }
    weights = {f.match: f.weight for f in lint(SAMPLE, config).findings}
    assert weights == {
        "In recent years": 0.25,
        "significant": 0.0,
        "comprehensive": 0.5,  # same rule, no override: keeps the rule's weight
        "Furthermore": 0.5,
        "leverage": 0.0,
    }
    assert {f.match: f.weight for f in lint(SAMPLE).findings} == {
        "In recent years": 1.0,
        "significant": 0.5,
        "comprehensive": 0.5,
        "Furthermore": 1.0,
        "leverage": 0.5,
    }


@pytest.mark.parametrize(
    "config",
    [
        {"weight": {}},  # unknown top-level key
        {"weights": {"triad-weak": 0.0}},  # unknown weight
        {"weights": {"triad_weak": -1}},
        {"weights": {"triad_weak": True}},
        {"weights": {"triad_weak": "0.5"}},
        {"weights": {"triad_weak": float("nan")}},
        {"weights": ["triad_weak"]},
        {"hedges_per_sentence": 0},
        {"connector_share_max": 1.5},
        {"sentence_len_cv_min": None},
        {"word_weights": {"hedge_stack": {"may": 0.0}}},  # not a word-list rule
        {"word_weights": {"promo_weak": {"signifcant": 0.0}}},  # typo: the rule can never flag it
        {"word_weights": {"promo_weak": {"groundbreaking": 0.0}}},  # flagged by promo_strong, not promo_weak
        {"word_weights": {"promo_weak": {"significant": 0.0, "SIGNIFICANT": 1.0}}},  # listed twice
        {"word_weights": {"promo_weak": ["significant"]}},
        {"word_weights": {"transition": {"however": 0.0}}},  # a logical connector, never flagged
        {"target_density": -1},
        {"target_density": "low"},
    ],
)
def test_invalid_configurations_are_rejected(config):
    with pytest.raises(sl.StyleConfigError):
        sl.resolve_config({**V1, **config})
    with pytest.raises(sl.StyleConfigError):
        lint(SAMPLE, config)


def test_load_config_reads_a_partial_json_file(tmp_path):
    path = tmp_path / "style_thresholds.json"
    data = {
        "weights": {"triad_weak": 0},  # an integer in the file is stored as a float
        "word_weights": {"promo_weak": {"significant": 0.0}},
        "sentence_len_cv_min": 0.25,
        "target_density": 12.5,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    cfg = sl.load_config(path, rule_set="v1")
    assert cfg["target_density"] == 12.5
    assert cfg["weights"]["triad_weak"] == 0.0 and isinstance(cfg["weights"]["triad_weak"], float)
    assert cfg["weights"]["triad_strong"] == 1.0
    assert cfg["sentence_len_cv_min"] == 0.25 and cfg["hedges_per_sentence"] == 3
    assert cfg["word_weights"] == {"promo_weak": {"significant": 0.0}}
    assert sl.resolve_config(cfg) == cfg  # resolving twice changes nothing
    assert sl.DEFAULT_CONFIG["weights"]["triad_weak"] == 0.5  # the defaults are not modified
    assert sl.DEFAULT_CONFIG["word_weights"] == {} and sl.DEFAULT_CONFIG["target_density"] is None


def test_load_config_tolerates_a_bom_and_rejects_bad_files(tmp_path):
    bom = tmp_path / "bom.json"
    bom.write_bytes(codecs.BOM_UTF8 + b'{"target_density": null}')
    assert sl.load_config(bom)["target_density"] is None
    for name, content in (("broken.json", "{not json"), ("list.json", "[]"), ("bad.json", '{"x": 1}')):
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        with pytest.raises(sl.StyleConfigError, match=name):
            sl.load_config(path)
    with pytest.raises(FileNotFoundError):
        sl.load_config(tmp_path / "missing.json")


# ---------------------------------------------------------------- step 08: whole documents
DRAFT = (
    "# A paper title\n\n"
    "## Abstract\n\n"
    "Furthermore, we leverage daily data.\n\n"
    "## Methodology\n\n"
    "We use daily closing prices from Bitstamp.\n\n"
    "The sample ends in 2019.\n"
)


def test_split_sections_at_level_one_and_two_headings():
    sections = sl.split_sections(DRAFT)
    assert [title for title, _ in sections] == ["A paper title", "Abstract", "Methodology"]
    assert sections[0][1].strip() == ""
    methodology = "We use daily closing prices from Bitstamp. The sample ends in 2019."
    assert sections[2][1].split() == methodology.split()
    # Deeper headings stay inside their section; split_paragraphs drops them, so they are not linted.
    nested = sl.split_sections("Intro text.\n\n## Data ##\n\n### Source\n\nDaily prices.")
    assert nested == [("", "Intro text.\n"), ("Data", "\n### Source\n\nDaily prices.")]
    assert sl.split_sections("Just one paragraph.\r\n") == [("", "Just one paragraph.")]
    assert sl.split_sections("#hashtag is not a heading") == [("", "#hashtag is not a heading")]
    assert sl.split_sections("") == []


def test_document_density_is_total_weight_over_total_words():
    results = dict(sl.lint_markdown(DRAFT, V1))
    assert (results["Abstract"].words, results["Abstract"].weighted_total) == (5, 1.5)
    assert (results["Methodology"].words, results["Methodology"].weighted_total) == (12, 0.0)
    total = sl.combine_reports(results.values())
    assert total.words == 17 and total.weighted_total == 1.5
    assert total.density == 88.24  # 1000 * 1.5 / 17, not the mean of the section densities (150.0)


def test_sentence_stats():
    assert sl.sentence_stats("One two three. Four five.\n\nSix.") == {
        "paragraphs": 2,
        "sentences": 3,
        "words": 6,
        "sentence_len_mean": 2.0,
        "sentence_len_cv": 0.408,
    }


# ---------------------------------------------------------------- step 08: the lint command
def test_cli_lint_prints_categories_density_and_findings(tmp_path, capsys):
    path = tmp_path / "v0.md"
    path.write_text(DRAFT, encoding="utf-8")
    assert cli.main(["lint", "--file", str(path), "--lint-rules", "v1"]) == 0
    out = capsys.readouterr().out
    assert "Rule set: v1" in out
    assert "not an AI detector" in out
    assert "Config: built-in initial values (not calibrated)" in out
    assert "Target density: not set" in out
    assert "Density: 88.24 per 1,000 words" in out
    for category in sl.CATEGORIES:
        assert category in out
    assert '[Abstract] p1.s1  transition/contentless_transition  weight 1.0  "Furthermore"' in out
    assert '[Abstract] p1.s1  lexical/llm_vocabulary  weight 0.5  "leverage"' in out
    assert "-> Drop the opener or name the actual logical relation." in out


def test_cli_lint_uses_a_config_file(tmp_path, capsys):
    draft = tmp_path / "v0.md"
    draft.write_text(DRAFT, encoding="utf-8")
    config = tmp_path / "style.json"
    settings = {"word_weights": {"lexical": {"leverage": 0.0}}, "target_density": 100.0}
    config.write_text(json.dumps(settings), encoding="utf-8")
    assert cli.main(["lint", "--file", str(draft), "--config", str(config), "--lint-rules", "v1"]) == 0
    out = capsys.readouterr().out
    assert f"Config: {config}" in out
    assert "Target density: 100.0 (reached)" in out  # 1000 * 1.0 / 17 = 58.82
    assert "Density: 58.82 per 1,000 words" in out
    assert 'lexical/llm_vocabulary  weight 0.0  "leverage"' in out


def test_cli_lint_reports_unusable_input(tmp_path, capsys):
    assert cli.main(["lint", "--file", str(tmp_path / "missing.md")]) == 1
    assert "error: lint: cannot read" in capsys.readouterr().err
    draft = tmp_path / "v0.md"
    draft.write_text(DRAFT, encoding="utf-8")
    config = tmp_path / "style.json"
    config.write_text('{"weights": {"triad-weak": 0}}', encoding="utf-8")
    assert cli.main(["lint", "--file", str(draft), "--config", str(config)]) == 1
    assert "unknown weight 'triad-weak'" in capsys.readouterr().err
    assert cli.main(["lint", "--file", str(draft), "--config", str(tmp_path / "missing.json")]) == 1
    assert "error: lint: unusable --config" in capsys.readouterr().err


def test_file_with_a_bom_or_crlf_gives_the_same_result(tmp_path):
    # Windows editors add a BOM and CRLF line endings; without utf-8-sig the BOM would hide "Furthermore".
    plain, bom = tmp_path / "plain.md", tmp_path / "bom.md"
    plain.write_text(DRAFT, encoding="utf-8")
    bom.write_bytes(codecs.BOM_UTF8 + DRAFT.replace("\n", "\r\n").encode("utf-8"))
    outputs = []
    for path in (plain, bom):
        out = io.StringIO()
        assert sl.run_lint(path, rule_set="v1", out=out) == 0
        outputs.append(out.getvalue().split("\n", 1)[1])  # drop the first line, which names the file
    assert outputs[0] == outputs[1]
    assert "contentless_transition" in outputs[1]
