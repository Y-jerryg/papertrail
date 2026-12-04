"""A small, complete run archive for the UI tests (build step 12). Test code only.

Built offline with the stages' own code and FakeLLM answers: the run of tests/test_revise.py (sources S01-S04,
verified evidence, a chosen idea, a plan and a frozen v0), a support-audit file for v0 (synthetic verdicts),
chain O with one round (the Introduction edit accepted, the Related Work edit rejected by the revision audit),
chain H with one round (tests/test_humanizer.py: an added sentence, agent traces) and, optionally, the GPTZero
units of v0 and O-v1 exported with one manual score imported for v0/full (synthetic values, test screenshot).
"""

from __future__ import annotations

import shutil
import socket
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from papertrail import config, scans
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import run_revision_chain
from papertrail.nodes.verify import SUPPORT_AUDIT_FILE
from papertrail.store import RunStore
from papertrail.ui import data
from tests.conftest import KEY_VARS, NetworkBlockedError
from tests.test_draft import make_gateway
from tests.test_humanizer import run_h
from tests.test_revise import INTRO, INTRO_FIXED, auditor, revisable_store
from tests.test_revise import answers as o_answers
from tests.test_scans import PNG

#: Only the Related Work candidate of chain O contains this (its two first paragraphs merged).
REJECTED_MARK = "[@S01]. Sentiment"
#: The sentence of v0's Introduction that cites S01 (E01-1 holds its numbers).
CITED_INTRO = "An LSTM on daily prices reached an accuracy of 54.3% on 1,000 test days [@S01]."
SUPPORT_REASON = "Synthetic verdict written by the UI test archive."


def write_support_audit(store: RunStore) -> None:
    """A minimal ``audit/support_v0.json``: every cited sentence of v0 judged supported (synthetic)."""
    v0 = run_data.read_v0(store)
    entries: list[dict[str, Any]] = []
    for section, paragraphs in data.version_paragraphs(v0).items():
        for paragraph in paragraphs:
            for sentence in paragraph.sentences:
                if sentence.keys:
                    entries.append(
                        {
                            "sentence_id": sentence.sid,
                            "section": section,
                            "text": sentence.text,
                            "keys": list(sentence.keys),
                            "verdict": "supported",
                            "reason": SUPPORT_REASON,
                            "origin": "draft",
                            "spot_check": False,
                        }
                    )
    store.write_json(SUPPORT_AUDIT_FILE, {"version_id": "v0", "v0_sentences": entries})


def build_archive(*, with_h: bool = True, with_scan: bool = True) -> RunStore:
    store = revisable_store()
    write_support_audit(store)
    fake = o_answers(audit=auditor(fail={REJECTED_MARK: "meaning_preserved"}))
    result = run_revision_chain(store, make_gateway(fake), "O", 1)
    assert result.final_version.version_id == "O-v1"
    assert result.final_version.section("introduction").blocks[0].text == INTRO_FIXED
    assert run_data.read_v0(store).section("introduction").blocks[0].text == INTRO
    if with_h:
        run_h(store)
    if with_scan:
        selection = scans.select_units(store, ["v0", "O-v1"])
        scans.export_units(store, list(selection.units))
        shot = scans.screenshot_path(store.run_id, "v0", "full")
        shot.parent.mkdir(parents=True, exist_ok=True)
        shot.write_bytes(PNG)
        scans.import_manual_score(
            store,
            "v0/full",
            ai="98",
            human="1",
            mixed="1",
            predicted_class="ai",
            scanned_on=date.today().isoformat(),
        )
    return store


def _no_network(*args: Any, **kwargs: Any) -> Any:
    raise NetworkBlockedError(f"network access is blocked while the UI test archive is built ({args[1:2]!r})")


def isolated_template(folder: Path) -> str:
    """Build the archive once into ``folder`` (used as PAPERTRAIL_HOME) under the same isolation as every test
    (no keys, no network; see conftest.py), for a module-scoped fixture. Returns the run id."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("PAPERTRAIL_HOME", str(folder))
        for var in KEY_VARS:
            mp.delenv(var, raising=False)
        mp.setattr(socket.socket, "connect", _no_network)
        mp.setattr(socket, "getaddrinfo", _no_network)
        config.load_prices.cache_clear()
        store = build_archive()
    config.load_prices.cache_clear()
    return store.run_id


def copy_archive(template: Path, run_id: str) -> RunStore:
    """Copy the template's runs/ and eval/ into the current test's PAPERTRAIL_HOME and open the run."""
    home = config.project_root()
    for name in ("runs", "eval"):
        if (template / name).exists():
            shutil.copytree(template / name, home / name, dirs_exist_ok=True)
    return RunStore.open(run_id)
