"""Step 12: every page renders on a copy of a real archived run (DEV-01, made with real model calls on the
developer's machine; DEVLOG steps 07-10).

``runs/`` is not in Git, so the test is skipped where that run folder does not exist (CI, a fresh clone). The
run is copied into the test's temporary PAPERTRAIL_HOME: the test never writes into ``runs/``, never reads
``.env`` and, like every test, cannot reach the network (conftest.py)."""

from __future__ import annotations

import shutil

import pytest
from streamlit.testing.v1 import AppTest

from papertrail import config
from papertrail.store import RunStore
from papertrail.ui import data, draft_revise, research, state, wording

REAL_RUN = "20261203-195706-dev-01-b224"
SOURCE = config.REPO_ROOT / "runs" / REAL_RUN
APP = config.REPO_ROOT / "app.py"

pytestmark = pytest.mark.skipif(
    not (SOURCE / "manifest.json").is_file(), reason=f"the real run {REAL_RUN} is not on this machine"
)


def assert_clean(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def test_every_page_renders_on_a_copy_of_the_real_dev01_run(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)
    shutil.copytree(SOURCE, config.runs_dir() / REAL_RUN)
    store = RunStore.open(REAL_RUN)
    catalog = data.version_catalog(store)
    final, _ = data.final_version_id(store, catalog)

    at = AppTest.from_file(str(APP), default_timeout=120)
    at.query_params["run"] = REAL_RUN
    at.run()
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_START
    sources = next(d.value for d in at.dataframe if "Why it was chosen" in d.value.columns)
    assert len(sources) == len(data.source_rows(store))  # the table of the papers
    assert sum(research.NEW_LABEL in m.value for m in at.markdown) == len(data.ideas_view(store).ideas)

    at.switch_page("src/papertrail/ui/pages/draft_revise.py").run()
    assert_clean(at)
    assert at.selectbox(key="version_pick").value == final
    cite = next(b for b in at.button if b.key and b.key.startswith(f"cite_{final}_"))
    at.button(key=cite.key).click().run()
    assert_clean(at)
    assert any(f"**{draft_revise.SUPPORT_HEADING}**" in m.value for m in at.markdown)
    # one version of each kind renders: v0, an H version (agent traces), one that was not accepted
    kinds = {"v0": "v0"}
    for info in catalog.versions:
        if info.strategy == "H":
            kinds.setdefault("H", info.version_id)
        if not info.accepted:
            kinds.setdefault("not accepted", info.version_id)
    for version_id in kinds.values():
        at.selectbox(key="version_pick").set_value(version_id).run()
        assert_clean(at)

    at.switch_page("src/papertrail/ui/pages/evaluation.py").run()
    assert_clean(at)
    assert len(at.dataframe[0].value) == 14  # v0 and the final version, full text + six sections each

    at.switch_page("src/papertrail/ui/pages/runs_export.py").run()
    assert_clean(at)
    at.selectbox(key="replay_run").set_value(REAL_RUN).run()
    at.select_slider(key="replay_speed").set_value("instant").run()
    at.button(key="replay_start").click().run()
    for button in [b for b in at.button if str(b.key).startswith("replay_choose_") and not b.disabled]:
        button.click().run()  # the replay stops to ask for the idea: choose the saved paper's
    assert_clean(at)
    events = store.read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    assert not (SOURCE / "chains" / "human").exists()  # the real run folder was only read
