"""Tests for the plateau table of experiment E1 (``papertrail eval plateau``): rows per round read from the
archives, missing chains listed, nothing filled in."""

from __future__ import annotations

import csv
import io

from papertrail import config
from papertrail.evalkit import plateau
from papertrail.evalkit.commands import main
from papertrail.nodes.style_loop import run_revision_chain
from tests.test_draft import make_gateway
from tests.test_reauthor import g_fake
from tests.test_revise import answers, revisable_store


def state_for(run_id: str) -> dict:
    return {"tasks": {"DEV-01": {"arms": {"v0": {"run_id": run_id, "status": "done"}}}}}


def test_the_plateau_table_has_one_row_per_round_and_lists_what_is_missing(tmp_path):
    store = revisable_store()
    run_revision_chain(store, make_gateway(g_fake()), "G", 3, chain="G5", keep_going=True)
    run_revision_chain(store, make_gateway(answers()), "O", 5, chain="O5")
    result = plateau.build_plateau(
        "dev", state_for(store.run_id), tasks=["DEV-01"], chains=["G5", "O5", "R5"], out_dir=tmp_path / "out"
    )
    rows = list(csv.DictReader(io.StringIO((tmp_path / "out" / "plateau.csv").read_text(encoding="utf-8"))))
    g_rows = [row for row in rows if row["arm"] == "G5"]
    assert [row["round"] for row in g_rows] == ["0", "1", "2", "3"]
    assert [row["version_id"] for row in g_rows] == ["v0", "G5-v1", "G5-v2", "G5-v3"]
    assert [row["met_rule"] for row in g_rows] == ["", "False", "False", "False"]
    assert g_rows[0]["outcome"] == "start" and g_rows[0]["accepted"] == "" and g_rows[0]["cost_usd"] == ""
    assert all(row["D"] and row["words"] and row["fk_grade"] for row in g_rows)
    assert all(row["gptzero_ai"] == "" and "pending" in row["note"] for row in g_rows)  # never zero-filled
    o_rows = [row for row in rows if row["arm"] == "O5"]
    assert o_rows[1]["met_rule"] == "True" and float(o_rows[1]["D"]) < float(o_rows[0]["D"])
    last = o_rows[-1]  # the round that accepted nothing wrote no version: a row without D
    assert last["outcome"] == "no_accepted_changes" and last["D"] == "" and "no version" in last["note"]
    assert "scaffolding" in rows[0] and "symmetry" in rows[0]  # the linter's categories are columns
    assert result.missing[0] == f"DEV-01: chain R5 was not run in {store.run_id}"
    assert any("no version of these chains has a GPTZero score" in item for item in result.missing)
    names = {path.name for path in result.files}
    assert {"plateau.csv", "D_DEV-01.svg", "plateau.md"} <= names and "gptzero_DEV-01.svg" not in names
    summary = (tmp_path / "out" / "plateau.md").read_text(encoding="utf-8")
    assert "| DEV-01 | G5 | G | yes | 3 | max_rounds | v0 |" in summary and "chain R5 was not run" in summary
    svg = (tmp_path / "out" / "D_DEV-01.svg").read_text(encoding="utf-8")
    assert "G5 (G; stop: max_rounds after round 3)" in svg and "round 3" in svg


def test_the_plateau_command_needs_a_system_run_for_every_task(capsys):
    code = main(["eval", "plateau", "--split", "dev", "--tasks", "DEV-09", "--chains", "G5"])
    assert code == 2 and "task DEV-09 has no system run" in capsys.readouterr().err
    assert not (config.eval_results_dir() / "plateau" / "plateau.csv").exists()
