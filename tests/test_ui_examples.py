"""Step 12B, acceptance 2 and 3, and parts C6-C7, on the example papers that come with the repository and on
the small test archive.

- **First screens** (acceptance 2): on every page, without opening anything, none of the developer's words
  appears (``--auto``, ``breakpoint``, ``chain``, ``scan_text@``, ``class_probabilities``, ``report.json``)
  and no raw version id (``v0``, ``O-v1``): for the test archive, for the two example papers, after replaying
  them, with the scan wizard open, and with no paper selected. Times on a first screen are local; "UTC" is
  under Details only.
- **The same final drafts** (acceptance 3): the example papers' final texts have the hashes they had before
  the interface was reworked (computed at commit 77567ec with the code of that commit), and replaying and
  reading them in the app writes nothing into their folders.
- History & export: the list with Open, Replay and Download per paper, the search, and the banner's replay.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from papertrail import config
from papertrail.store import RunStore
from papertrail.tools.style_lint import DEFAULT_RULE_SET, RULE_SET_KEY
from papertrail.ui import data, draft_revise, evaluation, research, runs_export, shell, state, wording
from tests.test_ui import PAGES, assert_clean, choose_replay_idea, start_replay, texts
from tests.ui_archive import copy_archive, isolated_template
from tests.ui_screen import first_screen, forbidden_on

APP = config.REPO_ROOT / "app.py"
REPO_EXAMPLES = config.REPO_ROOT / "tests" / "fixtures" / "example_runs"
#: The papers that come with the repository (``examples/runs``): what a fresh clone lists and replays.
BUNDLED_EXAMPLES = config.REPO_ROOT / "examples" / "runs"
BUNDLED = tuple(sorted(p.name for p in BUNDLED_EXAMPLES.iterdir() if (p / "manifest.json").is_file()))
#: Two older quick papers (style rule set v1, strategies O and H), kept as fixtures for the tests below.
EXAMPLE_O = "20261203-235357-dev-01-b9fe"  # quick, targeted edits
EXAMPLE_H = "20261203-235704-dev-01-c743"  # quick, humanizer agent
EXAMPLES = (EXAMPLE_O, EXAMPLE_H)
#: The final drafts of the example papers before step 12B (commit 77567ec): the id of the final version, the
#: hash of its text as the archive stores it, the SHA-256 of final.md and final_numbered.md, and the SHA-256
#: of the Markdown the Download button gives for the final version.
FINAL_DRAFTS = {
    EXAMPLE_O: {
        "final_version_id": "O-v1",
        "text_sha256": "2a5e82aeed816175250793e57861a843990ec3806d61501baf5ba617acd6f956",
        "final.md": "d0415482a1b7b15538e8d2ef67c759ab2a57c72774fc9cfa7237fa3ba481819f",
        "final_numbered.md": "fdda848d4770ba9972a9a374b890e577a689c6cd90d06d90517b7e8afa9ae235",
        "download": "460ce501f32e22c80b9e1acc3161d5cb89c1a5cd1fcd71c227a725c1f6480376",
    },
    EXAMPLE_H: {
        "final_version_id": "H-v1",
        "text_sha256": "570e21981a11f7a92b0b20b79053f7f56325753c59b80b3d8b09fa5511c9961b",
        "final.md": "f6e8e69ec1ac73e569bf13d8f0edc983fb224fcc4794b7af77f038dea0180a65",
        "final_numbered.md": "6fb5bebb6a29f24237e7e20a45936eb4043358dac1cf2cbddc61d7cba4d0a59c",
        "download": "f7ff3be0333a40b71cf63451b92f5f54bd0e5be7c280cbe34cf07136085e1977",
    },
}
#: Every button of the interface starts with a verb (step 12B, C7).
VERBS = {
    "Start",
    "Check",
    "Use",
    "Resume",
    "Show",
    "Open",
    "Replay",
    "Download",
    "Read",
    "See",
    "Scan",
    "Save",
    "Skip",
    "Continue",
    "Close",
    "Go",
    "Choose",
    "Watch",
    "Enter",
}


@pytest.fixture(autouse=True)
def _no_strategy_or_passcode(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)


@pytest.fixture(scope="module")
def _archive_template(tmp_path_factory) -> tuple[Path, str]:
    folder = tmp_path_factory.mktemp("ui-examples-template")
    return folder, isolated_template(folder)


@pytest.fixture
def archive(_archive_template) -> RunStore:
    return copy_archive(*_archive_template)


@pytest.fixture
def examples() -> tuple[str, ...]:
    """The committed example papers, copied into this test's ``examples/runs`` (read-only in the app)."""
    for run_id in EXAMPLES:
        shutil.copytree(REPO_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    return EXAMPLES


def open_app(run_id: str | None = None) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=120)
    if run_id is not None:
        at.query_params["run"] = run_id
    return at.run()


def replay(at: AppTest, run_id: str) -> AppTest:
    at.selectbox(key=runs_export.REPLAY_KEY).set_value(run_id).run()
    at.select_slider(key=runs_export.SPEED_KEY).set_value("instant").run()
    return start_replay(at)


def sha256(data_bytes: bytes) -> str:
    return hashlib.sha256(data_bytes).hexdigest()


def final_draft(root: Path) -> dict[str, str]:
    """The fingerprints of a paper's final draft, computed as FINAL_DRAFTS was."""
    store = RunStore.open(root.name, runs_dir=root.parent)
    catalog = data.version_catalog(store)
    final_id, _how = data.final_version_id(store, catalog)
    version = data.read_version(store, final_id)
    sources, _ = data.sources_and_evidence(store)
    download = data.version_markdown_for_download(version, sources, data.plan_title(store))
    return {
        "final_version_id": final_id,
        "text_sha256": version.text_sha256,
        "final.md": sha256((root / "final.md").read_bytes()),
        "final_numbered.md": sha256((root / "final_numbered.md").read_bytes()),
        "download": sha256(download.encode("utf-8")),
    }


def check_first_screen(at: AppTest, where: str) -> None:
    assert not at.exception, (where, [e.value for e in at.exception])
    shown = first_screen(at)
    assert shown, where
    assert forbidden_on(shown) == [], where
    assert not [text for text in shown if "UTC" in text], where  # local times; UTC is under Details


def check_buttons(at: AppTest, where: str) -> None:
    labels = [b.label for b in at.button if not (b.key or "").startswith("example_")]
    labels += [b.label for b in at.download_button]
    odd = [label for label in labels if label.split()[0] not in VERBS]
    assert not odd, (where, odd)


# =========================================================================== acceptance 2: first screens
def test_no_developer_words_on_the_first_screens_of_the_test_archive(archive):
    at = open_app(archive.run_id)
    for name in ("research", "draft", "evaluation", "runs"):
        at.switch_page(PAGES[name]).run()
        check_first_screen(at, name)
        check_buttons(at, name)
    replay(at, archive.run_id)
    check_first_screen(at, "runs, after the replay")
    at.switch_page(PAGES["draft"]).run()
    at.selectbox(key=draft_revise.VERSION_KEY).set_value("v0").run()  # the first draft
    check_first_screen(at, "draft, first draft")
    at.selectbox(key=draft_revise.VERSION_KEY).set_value("H-v1").run()  # a version of the agent
    check_first_screen(at, "draft, humanizer agent")
    at.radio(key=draft_revise.FILTER_KEY).set_value(wording.FILTER_REJECTED).run()
    check_first_screen(at, "draft, rejected edits")
    cite = next(b for b in at.button if b.key and b.key.startswith("cite_H-v1_"))
    at.button(key=cite.key).click().run()
    check_first_screen(at, "draft, evidence of a sentence")
    at.switch_page(PAGES["evaluation"]).run()
    at.button(key="wizard_open").click().run()
    check_first_screen(at, "evaluation, scan wizard")
    check_buttons(at, "evaluation, scan wizard")


@pytest.mark.parametrize("run_id", EXAMPLES)
def test_no_developer_words_on_the_first_screens_of_an_example_paper_replayed(examples, run_id):
    at = open_app(run_id)
    check_first_screen(at, "start")
    at.switch_page(PAGES["runs"]).run()
    replay(at, run_id)  # "open the example with the replay"
    assert_clean(at)
    events = RunStore.open(run_id, runs_dir=config.examples_runs_dir()).read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    check_first_screen(at, "runs, after the replay")
    at.button(key="replay_open").click().run()
    assert at.session_state[state.RUN_KEY] == run_id
    for name in ("research", "draft", "evaluation", "runs"):
        at.switch_page(PAGES[name]).run()
        assert_clean(at)
        check_first_screen(at, name)
        check_buttons(at, name)
    at.switch_page(PAGES["draft"]).run()
    at.selectbox(key=draft_revise.VERSION_KEY).set_value("v0").run()
    check_first_screen(at, "draft, first draft")


def test_no_developer_words_without_a_paper(examples):
    at = open_app()
    for name in ("research", "draft", "evaluation", "runs"):
        at.switch_page(PAGES[name]).run()
        check_first_screen(at, name)
        check_buttons(at, name)


def test_the_check_itself_finds_what_it_looks_for():
    found = forbidden_on(
        [
            "Pick the idea automatically (the --auto rule)",
            "Continue from the breakpoint",
            "rejected section:introduction (chain O, round 1)",
            "rule scan_text@v1",
            "Primary metric (full unit, class_probabilities.ai)",
            "report.json (written by finalize) names O-v1",
            "strategy O · parent v0 · accepted",
            "the final version is human-v3",
        ]
    )
    assert len(found) == 9  # each of the six words, and the ids v0, O-v1 and human-v3
    assert (
        forbidden_on(["An on-chain metric of a blockchain paper", "Bitcoin v0.21 has a version 0-v1x"]) == []
    )


# =========================================================================== acceptance 3: the same drafts
@pytest.mark.parametrize("run_id", EXAMPLES)
def test_the_committed_example_papers_have_the_final_drafts_they_had_before_step_12b(run_id):
    assert final_draft(REPO_EXAMPLES / run_id) == FINAL_DRAFTS[run_id]


@pytest.mark.parametrize("run_id", EXAMPLES)
def test_replaying_and_reading_an_example_changes_nothing_in_it(examples, run_id):
    root = config.examples_runs_dir() / run_id
    before = {p.relative_to(root).as_posix(): sha256(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    at = open_app(run_id)
    for name in ("draft", "evaluation", "runs"):
        at.switch_page(PAGES[name]).run()
        assert_clean(at)
    replay(at, run_id)
    assert_clean(at)
    after = {p.relative_to(root).as_posix(): sha256(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    assert after == before  # no file written, changed or removed
    assert final_draft(root) == FINAL_DRAFTS[run_id]
    row = next(d for d in at.download_button if d.key == f"download_row_{run_id}")
    assert row.label == wording.DOWNLOAD_LABEL and not row.disabled


# =========================================================================== a writable copy of a real run
def test_every_page_works_on_a_writable_copy_of_an_example_paper():
    """The example papers were made by the real pipeline, so this is the closest offline stand-in for the
    test on the developer's own run (tests/test_ui_real_archive.py)."""
    shutil.copytree(REPO_EXAMPLES / EXAMPLE_H, config.runs_dir() / EXAMPLE_H)
    store = RunStore.open(EXAMPLE_H)
    catalog = data.version_catalog(store)
    at = open_app(EXAMPLE_H)
    assert_clean(at)
    sources = next(d.value for d in at.dataframe if "Why it was chosen" in d.value.columns)
    assert len(sources) == len(data.source_rows(store))
    assert sum(research.NEW_LABEL in m.value for m in at.markdown) == len(data.ideas_view(store).ideas)
    at.switch_page(PAGES["draft"]).run()
    assert_clean(at)
    assert at.selectbox(key=draft_revise.VERSION_KEY).value == "H-v1"
    cite = next(b for b in at.button if b.key and b.key.startswith("cite_H-v1_"))
    at.button(key=cite.key).click().run()
    assert_clean(at)
    assert any(f"**{draft_revise.SUPPORT_HEADING}**" in m.value for m in at.markdown)
    for version_id in catalog.ids():
        at.selectbox(key=draft_revise.VERSION_KEY).set_value(version_id).run()
        assert_clean(at)
    at.switch_page(PAGES["evaluation"]).run()
    assert_clean(at)
    assert len(at.dataframe[0].value) == 14  # first draft and final version: whole paper + six sections
    at.button(key="wizard_open").click().run()  # a paper of one's own can be scanned
    assert_clean(at)
    assert "**Text 1 of " in texts(at)
    at.switch_page(PAGES["runs"]).run()
    replay(at, EXAMPLE_H)
    assert_clean(at)


# =========================================================================== C6: history and export
def test_the_history_lists_papers_by_title_with_open_replay_and_download(archive, examples):
    at = open_app()
    at.switch_page(PAGES["runs"]).run()
    assert_clean(at)
    shown = texts(at).replace("\\", "")
    summaries = {item.run_id: item for item in state.run_summaries()}
    assert set(summaries) == {archive.run_id, *EXAMPLES}
    for run_id, item in summaries.items():
        assert f"**{item.name}**" in shown and item.title == data.plan_title(data.find_run(run_id).store())
        assert wording.local_time(item.created_at) in shown
    assert f"{wording.strategy_name('H')} · Quick depth · example" in shown  # the method, in words
    assert f"{wording.strategy_name('O')}, {wording.strategy_name('H')} · Full depth" in shown
    keys = {b.key for b in at.button if b.key}
    for run_id in summaries:
        assert {f"open_{run_id}", f"replay_{run_id}"} <= keys
    assert wording.REPLAY_NOTE in [c.value for c in at.caption]
    # Download: the finished paper with numbered references; for a paper made step by step, its final version
    rows = {d.key: d for d in at.download_button}
    assert (
        not rows[f"download_row_{EXAMPLE_O}"].disabled and not rows[f"download_row_{archive.run_id}"].disabled
    )
    ref = data.find_run(EXAMPLE_O)
    text, name = runs_export.paper_download(ref, summaries[EXAMPLE_O])
    assert name == f"{EXAMPLE_O}-final_numbered.md" and sha256(text.encode("utf-8")) == sha256(
        (ref.root / "final_numbered.md").read_text(encoding="utf-8").encode("utf-8")
    )
    text, name = runs_export.paper_download(data.find_run(archive.run_id), summaries[archive.run_id])
    assert name == f"{archive.run_id}-O-v1.md" and "## Introduction" in text
    # Open selects the paper for every page
    at.button(key=f"open_{EXAMPLE_H}").click().run()
    assert at.session_state[state.RUN_KEY] == EXAMPLE_H and at.query_params["run"] == EXAMPLE_H
    # Replay on a row replays that paper at once
    at.button(key=f"replay_{EXAMPLE_O}").click().run()
    assert_clean(at)
    choose_replay_idea(at)  # the replay stops once, to ask for the idea, as a new paper does
    assert_clean(at)
    events = RunStore.open(EXAMPLE_O, runs_dir=config.examples_runs_dir()).read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    assert "No model was called and nothing was spent." in " ".join(s.value for s in at.success)


def test_the_history_can_be_searched(archive, examples):
    at = open_app()
    at.switch_page(PAGES["runs"]).run()
    at.text_input(key=runs_export.SEARCH_KEY).input("humanizer quick").run()
    opened = {b.key for b in at.button if b.key and b.key.startswith("open_")}
    assert opened == {f"open_{EXAMPLE_H}"}
    at.text_input(key=runs_export.SEARCH_KEY).input("no such paper anywhere").run()
    assert any("No paper matches" in i.value for i in at.info)
    assert not [b for b in at.button if b.key and b.key.startswith("open_")]


def test_two_papers_with_the_same_title_stay_two_choices(examples):
    summaries = {item.run_id: item for item in state.run_summaries()}
    assert summaries[EXAMPLE_O].name == summaries[EXAMPLE_H].name  # the same idea, revised in two ways
    labels = wording.distinct_labels({run_id: "Same title" for run_id in EXAMPLES})
    assert len(set(labels.values())) == 2 and all(run_id[-4:] in labels[run_id] for run_id in EXAMPLES)
    at = open_app()
    picker = at.selectbox(key=state.RUN_KEY)
    shown = [picker.format_func(run_id) for run_id in EXAMPLES]
    assert len(set(shown)) == 2 and all(label.startswith(summaries[EXAMPLE_O].name) for label in shown)
    assert all(wording.run_status("completed") in label and label.endswith("example") for label in shown)


# =========================================================================== C7: the no-key banner
def test_the_no_key_banner_replays_an_example_paper(examples):
    at = open_app()
    banner = at.warning[0].value
    assert banner.startswith(f"**{wording.NO_KEY_TEXT}**") and "OPENAI_API_KEY" in banner
    button = at.button(key=shell.BANNER_REPLAY_KEY)
    assert button.label == wording.REPLAY_EXAMPLE_LABEL and not button.disabled
    button.click().run()
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_HISTORY
    choose_replay_idea(at)  # the replay stops once, to ask for the idea, as a new paper does
    assert_clean(at)
    assert any("Replay finished: " in s.value for s in at.success)
    assert at.selectbox(key=runs_export.REPLAY_KEY).value in EXAMPLES


def test_the_bundled_examples_are_the_evaluated_papers_under_the_current_style_rules():
    """What comes with the repository is what the evaluation reports: one finished full-mode paper per
    development brief, every revision chain made with the default style rule set."""
    tasks = []
    for run_id in BUNDLED:
        manifest = RunStore.open(run_id, runs_dir=BUNDLED_EXAMPLES).read_manifest()
        assert manifest.status == "completed" and manifest.mode == "full", run_id
        tasks.append(manifest.brief.task_id)
        reports = sorted((BUNDLED_EXAMPLES / run_id).glob("chains/*/loop_report.json"))
        assert reports, run_id
        for path in reports:
            settings = json.loads(path.read_text(encoding="utf-8"))["settings"]
            assert settings["lint_config_values"][RULE_SET_KEY] == DEFAULT_RULE_SET, path
    assert sorted(tasks) == ["DEV-01", "DEV-02", "DEV-03", "DEV-04"]


@pytest.mark.parametrize("run_id", BUNDLED)
def test_a_bundled_example_opens_on_every_page_and_replays_to_the_end(run_id):
    shutil.copytree(BUNDLED_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    at = open_app(run_id)
    assert at.session_state[state.RUN_KEY] == run_id
    for name in ("research", "draft", "evaluation", "runs"):
        at.switch_page(PAGES[name]).run()
        assert_clean(at)
    replay(at, run_id)
    assert_clean(at)
    events = RunStore.open(run_id, runs_dir=config.examples_runs_dir()).read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    whole = wording.stage_name(runs_export.WHOLE_PAPER_NODE, detailed=True)
    labels = [s.label for s in at.status]
    assert labels[0] == f"{whole}: done" and labels.count(f"{whole}: done") == 1, labels
    assert all(s.state != "running" for s in at.status), labels


def test_the_history_says_which_papers_were_made_again_from_the_cache(examples):
    """A bundled paper cost $0 because its model answers were saved ones; its row says so. A paper whose
    calls were paid for carries no such mark."""
    run_id = BUNDLED[0]
    shutil.copytree(BUNDLED_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    summaries = {ref.run_id: data.run_summary(ref) for ref in data.run_folders()}
    assert summaries[run_id].from_cache and not summaries[EXAMPLE_O].from_cache
    at = open_app(run_id)
    at.switch_page(PAGES["runs"]).run()
    assert_clean(at)
    marks = [c.value for c in at.caption if f" · {runs_export.FROM_CACHE}" in c.value]
    assert len(marks) == 1  # one bundled paper, two with paid calls


def test_a_replay_stops_at_the_idea_and_goes_on_only_with_the_saved_one():
    """Like a new paper, a replay stops to ask which idea to write about. It shows the ideas, lets the
    reader press only the one the saved paper went on with, and then plays the rest."""
    run_id = BUNDLED[0]
    shutil.copytree(BUNDLED_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    store = RunStore.open(run_id, runs_dir=config.examples_runs_dir())
    view = data.ideas_view(store)
    chosen = view.choice.idea.id
    at = open_app(run_id)
    at.switch_page(PAGES["runs"]).run()
    at.selectbox(key=runs_export.REPLAY_KEY).set_value(run_id).run()
    at.select_slider(key=runs_export.SPEED_KEY).set_value("instant").run()
    at.button(key="replay_start").click().run()
    assert_clean(at)
    assert not any("Replay finished" in s.value for s in at.success)  # stopped, not finished
    assert any("The replay is waiting for you" in i.value for i in at.info)
    offered = {b.key: b for b in at.button if str(b.key).startswith("replay_choose_")}
    assert set(offered) == {f"replay_choose_{idea.id}" for idea in view.ideas} and len(offered) == 3
    assert [key for key, b in offered.items() if not b.disabled] == [f"replay_choose_{chosen}"]
    labels = [s.label for s in at.status]
    assert wording.stage_name("ideate", detailed=True) + ": done" in labels  # the steps before the stop
    assert not any(label.startswith(wording.stage_name("plan", detailed=True)) for label in labels)
    offered[f"replay_choose_{chosen}"].click().run()
    assert_clean(at)
    events = store.read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    assert all(s.state != "running" for s in at.status)


DEMO = "20261210-061030-dev-01-a934"  # the Bitcoin paper of the demo; it carries a person's edit


def own_copy(run_id: str) -> None:
    """A bundled paper as a paper of one's own (in ``runs/``), so that it can be edited."""
    shutil.copytree(BUNDLED_EXAMPLES / run_id, config.runs_dir() / run_id)


def test_the_evaluation_shows_what_a_persons_edit_changed():
    edit = data.person_edit(BUNDLED_EXAMPLES / DEMO)
    assert edit is not None and (edit.sentences_changed, edit.sentences_total) == (24, 81)
    assert edit.whole["edited"].label == "AI" and edit.sections["experiments"]["edited"].label == "Mixed"
    assert data.person_edit(BUNDLED_EXAMPLES / BUNDLED[-1]) is None  # only the demo paper has one
    own_copy(DEMO)
    at = open_app(DEMO)
    at.switch_page(PAGES["evaluation"]).run()
    assert_clean(at)
    assert [t.label for t in at.tabs] == [evaluation.PERSON_EDIT_TAB, evaluation.SCAN_TOOLS_TAB]
    assert any("**24 of the 81 sentences**" in m.value for m in at.markdown)
    shown = {m.label: m.value for m in at.metric}
    for (_, title), value in zip(data.PERSON_EDIT_STAGES, ("100% AI", "100% AI", "88.6% AI"), strict=True):
        assert shown[title] == value
    assert evaluation.share_text(0.000272) == "0.03%" and evaluation.share_text(1.0) == "100%"


def test_the_hand_editor_says_where_the_checker_asks_for_a_rewrite():
    own_copy(DEMO)
    at = open_app(DEMO)
    at.switch_page(PAGES["draft"]).run()
    assert_clean(at)
    said = " ".join(m.value for m in at.markdown)
    assert f"**{draft_revise.EDIT_GUIDE_HEADING}**" in said
    assert "The style checker points to 5 places in this version." in said
    assert "**Introduction, paragraph 3**, sentence 1: “matters”" in said
    assert "**Conclusion** (the whole section): its sentences are all about the same length" in said
    # The editor opens on the first paragraph the checker points to, with its advice next to the text.
    assert at.selectbox(key=draft_revise.EDIT_BLOCK_KEY).value == "introduction-p3"
    assert f"**{draft_revise.EDIT_HINTS_HEADING}**" in said and "- Sentence 1: “matters”" in said
    assert "- In Introduction as a whole, its sentences are all about the same length." in said
    at.selectbox(key=draft_revise.EDIT_BLOCK_KEY).set_value("methodology-p1").run()
    assert "The style checker flags nothing in this paragraph or in its section." in [
        c.value for c in at.caption
    ]


def test_the_editor_opens_on_the_first_flagged_paragraph():
    blocks = ["abstract-p1", "introduction-p1", "introduction-p2", "conclusion-p1"]
    words = data.StyleExample("introduction", "ai_vocabulary", "matters", "", 1.0, paragraph=1, sentence=0)
    even = data.StyleExample("conclusion", "burstiness", "sentence-length CV 0.2", "", 1.0)
    assert draft_revise.first_flagged_block([even, words], blocks) == "introduction-p2"
    assert draft_revise.first_flagged_block([even], blocks) == "conclusion-p1"
    assert draft_revise.first_flagged_block([], blocks) == "abstract-p1"
    gone = data.StyleExample("methodology", "ai_vocabulary", "robust", "", 1.0, paragraph=4, sentence=0)
    assert draft_revise.first_flagged_block([gone], blocks) == "abstract-p1"


def test_the_start_form_keeps_the_other_revisions_in_a_fold():
    at = open_app()
    at.switch_page(PAGES["research"]).run()
    assert_clean(at)
    assert research.OTHER_REVISIONS_LABEL in [e.label for e in at.expander]
    choice = at.radio(key=research.FIELDS["strategy"])
    assert choice.value == config.DEFAULT_STYLE_STRATEGY and list(choice.options) != []
