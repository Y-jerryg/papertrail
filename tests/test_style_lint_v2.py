"""Style rule set v2 (the default since D-117): one hit and one miss per new rule, the switch, the sources,
a phrase counted once, and rule set v1 still available and unchanged.

Offline: the revise test uses FakeLLM through the helpers of tests/test_revise.py.
"""

from __future__ import annotations

import io
import json

import pytest

from papertrail import cli
from papertrail.nodes.style_loop import read_loop_report
from papertrail.revise_command import run_revise_command
from papertrail.tools import style_lint as sl
from papertrail.tools.style_lint import lint
from tests.test_revise import answers, make_gateway, revisable_store

V2 = {"rule_set": "v2"}
V1 = {"rule_set": "v1"}


def v2_matches(text: str, category: str) -> list[str]:
    return [f.match for f in lint(text, V2).findings if f.category == category]


# =========================================================================== one hit and one miss per rule
HITS_AND_MISSES = [
    # Wikipedia rules
    (
        "significance",
        "The 2024 halving marks a shift in miner revenue.",
        "The 2024 halving cut the block reward to 3.125 BTC.",
    ),
    (
        "superficial_ing",
        "Volume rose by 12%, highlighting the role of retail traders.",
        "Ensuring complete data is the first step.",
    ),
    (
        "vague_connection",
        "Price jumps are associated with large inflows.",
        "The association between jumps and inflows is weak.",
    ),
    ("ai_vocab", "The results are practical for exchanges.", "The estimator is robust to outliers."),
    ("copula_avoidance", "The halving represents a supply shock.", "The halving is a supply shock."),
    ("negative_parallelism", "We use daily rather than hourly data.", "We use daily data, not hourly data."),
    (
        "corrective_framing",
        "Volume does not by itself predict returns.",
        "Volume alone does not predict returns.",
    ),
    (
        "vague_attribution",
        "Experts argue that halvings raise prices.",
        "Several studies [@S01; @S02] report higher prices after halvings.",
    ),
    ("stiff_synonym", "We attempted three window sizes.", "We tried three window sizes."),
    # supplementary rules
    (
        "about_the_document",
        "This paper addresses the timing of miner sales.",
        "This paper studies the timing of miner sales.",
    ),
    (
        "staged_opener",
        "In practice, exchanges report volume once a day.",
        "Exchanges report volume once a day in practice.",
    ),
    (
        "repeated_opening",
        "The model uses volume. The model uses price. The model uses sentiment.",
        "The model uses volume. The model uses price. Sentiment enters later.",
    ),
    (
        "borrowed_authority",
        "Studies have shown that volume predicts volatility.",
        "Studies have shown that volume predicts volatility [@S03].",
    ),
]


@pytest.mark.parametrize(("category", "hit", "miss"), HITS_AND_MISSES, ids=[c for c, _, _ in HITS_AND_MISSES])
def test_each_new_rule_flags_its_pattern_and_not_a_near_miss(category, hit, miss):
    found = [f for f in lint(hit, V2).findings if f.category == category]
    assert found, f"{category} did not flag: {hit}"
    assert all(f.rule == category and f.weight == 0.5 for f in found)
    assert all(f.source == sl.V2_SOURCES[category] and f.hint == sl.V2_HINTS[category] for f in found)
    assert v2_matches(miss, category) == [], f"{category} flagged the near miss: {miss}"


def test_every_new_rule_has_a_test_a_hint_and_a_source():
    assert [c for c, _, _ in HITS_AND_MISSES] == list(sl.V2_CATEGORIES)
    assert set(sl.V2_HINTS) == set(sl.V2_CATEGORIES) == set(sl.V2_SOURCES)
    assert [sl.V2_SOURCES[c] for c in sl.V2_CATEGORIES].count("wikipedia") == 9
    assert [sl.V2_SOURCES[c] for c in sl.V2_EXTRA_CATEGORIES] == ["extra"] * 4


def test_negative_parallelism_hint_keeps_both_halves_and_other_forms_are_flagged():
    hint = sl.V2_HINTS["negative_parallelism"]
    assert "both halves" in hint and "sentence pattern" in hint
    assert v2_matches("This is not a forecast; it is a description.", "negative_parallelism")
    assert v2_matches("Fees matter not only to miners but to users.", "negative_parallelism")
    assert v2_matches("The test is not simply a replication.", "negative_parallelism")


def test_instead_of_is_flagged_like_rather_than():
    # A supplement to Wikipedia's literal list: the writer swapped "rather than" for "instead of" to lower
    # the score in the first v2 runs.
    assert v2_matches("We use daily instead of hourly data.", "negative_parallelism") == ["instead of"]
    assert v2_matches("We use daily data, not hourly data.", "negative_parallelism") == []
    assert v2_matches("Instead, we use daily data.", "negative_parallelism") == []
    assert [f for f in lint("We use daily instead of hourly data.", V1).findings] == []


def test_highlight_counts_as_a_verb_only():
    assert v2_matches("Figure 2 highlights the 2021 peak.", "ai_vocab") == ["highlights"]
    assert v2_matches("The highlight of the data is the 2021 peak.", "ai_vocab") == []


def test_staged_openers_and_additionally_count_only_at_the_start_of_a_sentence():
    assert v2_matches("At the same time, fees fell.", "staged_opener") == ["At the same time"]
    assert v2_matches("Fees fell at the same time.", "staged_opener") == []
    # "Additionally" opening a sentence is v1's contentless transition: v2 does not count it twice
    report = lint("Additionally, fees fell.", V2)
    assert [f.rule for f in report.findings] == ["contentless_transition"]


def test_repeated_opening_flags_the_sentences_that_repeat_the_opening():
    text = "The model uses volume. The model uses price. The model uses sentiment. Fees come last."
    found = [f for f in lint(text, V2).findings if f.category == "repeated_opening"]
    assert [(f.sentence, f.match) for f in found] == [(1, "The model"), (2, "The model")]


# =========================================================================== counted once
def test_a_phrase_is_counted_once():
    # v1 counts the scaffolding phrase and "crucial"; the v2 phrases inside them add nothing
    report = lint("Liquidity plays a crucial role in price discovery.", V2)
    assert sorted(f.rule for f in report.findings) == ["promo_weak", "scaffold_phrase"]
    # "valuable" inside "valuable insights" is counted by superficial_ing only
    assert [f.category for f in lint("The survey gives valuable insights.", V2).findings] == [
        "superficial_ing"
    ]
    # "serves as" is in two Wikipedia lists: the earlier rule (significance) counts it
    assert [f.category for f in lint("The index serves as the benchmark.", V2).findings] == ["significance"]


def test_a_longer_pattern_around_a_counted_phrase_still_counts():
    text = "Volume should be treated as a signal rather than a cause."
    categories = [f.category for f in lint(text, V2).findings]
    assert categories == ["negative_parallelism", "corrective_framing"]


# =========================================================================== the switch and the weights
def test_v2_is_the_default_and_v1_stays_available_unchanged():
    assert sl.DEFAULT_RULE_SET == "v2"
    assert sl.resolve_config() == sl.resolve_config(V2) and sl.resolve_config()["rule_set"] == "v2"
    v1 = sl.resolve_config(V1)
    assert v1["rule_set"] == "v1" and sl.resolve_config(v1) == v1  # resolving again keeps v1
    assert v1["weights"] == sl.DEFAULT_CONFIG["weights"]
    # a v1 chain's input hash uses the configuration as it was before rule set v2 existed
    assert sl.hash_form(v1) == {k: v for k, v in v1.items() if k != "rule_set"}
    assert set(sl.hash_form(v1)) == set(sl.DEFAULT_CONFIG)
    assert sl.hash_form(sl.resolve_config())["rule_set"] == "v2"
    text = "The halving marks a shift. In practice, fees rose, highlighting demand rather than supply."
    assert {f.source for f in lint(text).findings} >= {"wikipedia", "extra"}
    report = lint(text, V1)
    assert all(f.category in sl.CATEGORIES for f in report.findings)
    assert list(report.by_category()) == list(sl.CATEGORIES)
    assert all("source" not in f for f in report.to_dict()["findings"])


def test_rule_set_v2_weights_and_the_weak_triad():
    cfg = sl.resolve_config(V2)
    assert cfg["rule_set"] == "v2" and sl.rule_set_of(cfg) == "v2" and sl.rule_set_of({}) == "v2"
    assert cfg["weights"]["triad_weak"] == 0.0 and cfg["weights"]["triad_strong"] == 1.0
    assert all(cfg["weights"][c] == 0.5 for c in sl.V2_CATEGORIES)
    assert sl.resolve_config(cfg) == cfg  # resolving again changes nothing
    weak = "The pipeline covers collection, cleaning, and labelling."
    assert [(f.rule, f.weight) for f in lint(weak, V1).findings] == [("triad_weak", 0.5)]
    assert [(f.rule, f.weight) for f in lint(weak, V2).findings] == [("triad_weak", 0.0)]
    strong = "The framework is robust, scalable, and efficient."
    assert ("triad_strong", 1.0) in [(f.rule, f.weight) for f in lint(strong, V2).findings]
    # given weights still win, v2 weights are unknown under v1, an unknown rule set is refused
    assert (
        sl.resolve_config({"rule_set": "v2", "weights": {"triad_weak": 0.5}})["weights"]["triad_weak"] == 0.5
    )
    with pytest.raises(sl.StyleConfigError, match="unknown weight"):
        sl.resolve_config({"rule_set": "v1", "weights": {"significance": 0.5}})
    with pytest.raises(sl.StyleConfigError, match="rule_set"):
        sl.resolve_config({"rule_set": "v3"})


def test_v2_findings_name_their_source_and_reports_list_the_new_categories():
    text = "In practice, the halving marks a shift. The study is robust, scalable, and efficient."
    report = lint(text, V2)
    sources = {f.category: f.source for f in report.findings}
    assert sources["staged_opener"] == "extra" and sources["significance"] == "wikipedia"
    assert sources["triad"] == "v1"
    assert all(f["source"] in ("wikipedia", "extra", "v1") for f in report.to_dict()["findings"])
    assert list(report.by_category()) == [*sl.CATEGORIES, *sl.V2_CATEGORIES]
    combined = sl.combine_reports([report, lint("Fees rose.", V2)])
    assert combined.categories == report.categories


def test_load_config_applies_the_switch_before_the_file(tmp_path):
    path = tmp_path / "style.json"
    path.write_text(json.dumps({"weights": {"ai_vocab": 0.25}}), encoding="utf-8")
    with pytest.raises(sl.StyleConfigError, match="unknown weight"):
        sl.load_config(path, rule_set="v1")  # rule set v1 has no ai_vocab
    cfg = sl.load_config(path)  # the default, v2
    assert cfg == sl.load_config(path, rule_set="v2")
    assert cfg["weights"]["ai_vocab"] == 0.25 and cfg["weights"]["triad_weak"] == 0.0
    path.write_text(json.dumps({"rule_set": "v1"}), encoding="utf-8")
    with pytest.raises(sl.StyleConfigError, match="names rule_set 'v1'"):
        sl.load_config(path, rule_set="v2")


def test_lint_command_switch(tmp_path, capsys):
    path = tmp_path / "draft.md"
    path.write_text("## Introduction\n\nIn practice, the halving marks a shift.\n", encoding="utf-8")
    assert cli.main(["lint", "--file", str(path), "--lint-rules", "v1"]) == 0
    plain = capsys.readouterr().out
    assert "Rule set: v1" in plain and "significance" not in plain
    assert cli.main(["lint", "--file", str(path)]) == 0  # v2 is the default
    text = capsys.readouterr().out
    assert "Rule set: v2" in text
    assert 'significance/significance  weight 0.5  "marks a shift"  (wikipedia)' in text
    assert 'staged_opener/staged_opener  weight 0.5  "In practice"  (extra)' in text


# =========================================================================== the chain records the rule set
def test_revise_records_the_rule_set_in_the_settings_and_the_input_hash():
    store = revisable_store()
    out = io.StringIO()
    code = run_revise_command(store.run_id, strategy="O", rounds=1, out=out, gateway=make_gateway(answers()))
    assert code == 0 and "Style rules: v2" in out.getvalue()
    v2_report = read_loop_report(store, "O")
    assert v2_report.settings["lint_rule_set"] == "v2"
    assert v2_report.settings["lint_config_values"]["rule_set"] == "v2"
    assert "significance" in v2_report.start.by_category

    code = run_revise_command(
        store.run_id,
        strategy="O",
        rounds=1,
        chain="O-v1",
        out=io.StringIO(),
        gateway=make_gateway(answers()),
        lint_rules="v1",
    )
    assert code == 0
    v1_report = read_loop_report(store, "O-v1")
    assert v1_report.settings["lint_rule_set"] == "v1"
    assert "significance" not in v1_report.start.by_category
    # the same chain name with the other rule set is another input: refused, nothing replaced
    err = io.StringIO()
    code = run_revise_command(
        store.run_id,
        strategy="O",
        rounds=1,
        out=io.StringIO(),
        err=err,
        gateway=make_gateway(answers()),
        lint_rules="v1",
    )
    assert code == 2 and "other inputs" in err.getvalue()


def test_cli_parses_the_switch():
    parser = cli.build_parser()
    args = parser.parse_args(["revise", "--run-id", "x", "--strategy", "O", "--lint-rules", "v2"])
    assert args.lint_rules == "v2"
    assert parser.parse_args(["revise", "--run-id", "x", "--strategy", "O"]).lint_rules is None
    with pytest.raises(SystemExit):
        parser.parse_args(["lint", "--file", "x.md", "--lint-rules", "v3"])


def test_the_ui_names_every_category_of_both_rule_sets():
    from papertrail.ui import wording

    assert set(sl.CATEGORIES) | set(sl.V2_CATEGORIES) <= set(wording.CATEGORY_NAMES)
    assert all(wording.category_name(c) != c for c in sl.V2_CATEGORIES)
