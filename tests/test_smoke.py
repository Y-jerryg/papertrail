"""Step 01 smoke tests: the package imports and `doctor` behaves without a .env file."""

from __future__ import annotations

import io

import pytest

import papertrail
from papertrail import cli, config
from papertrail.doctor import run_doctor


def test_package_imports_and_has_a_version():
    assert papertrail.__version__


def test_paths_follow_papertrail_home(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_HOME", str(tmp_path))
    assert config.runs_dir() == tmp_path.resolve() / "runs"
    assert config.env_file() == tmp_path.resolve() / ".env"


def test_doctor_without_env_file_warns_but_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    out = io.StringIO()
    code = run_doctor(online=False, out=out)
    text = out.getvalue()
    assert code == 0, text
    assert "[WARN] .env" in text
    assert "[WARN] OPENAI_API_KEY" in text
    assert "[FAIL]" not in text
    for name in config.RUNTIME_DIRS:
        assert (tmp_path / name).is_dir()


def test_doctor_never_prints_key_values(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_HOME", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key-123")
    out = io.StringIO()
    run_doctor(online=False, out=out)
    assert "sk-test-not-a-real-key-123" not in out.getvalue()
    assert "[PASS] OPENAI_API_KEY" in out.getvalue()


def test_env_file_is_read_from_project_root_with_utf8(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_HOME", str(tmp_path))
    monkeypatch.delenv("PAPERTRAIL_CONTACT", raising=False)
    (tmp_path / ".env").write_text("PAPERTRAIL_CONTACT=研究生 <student@example.org>\n", encoding="utf-8")
    assert config.load_env() is True
    assert "研究生" in config.user_agent()


def test_planned_command_exits_non_zero(capsys):
    # `run` was the example until step 11 implemented it and `baseline` until step 13 did; `calibrate-style`
    # (step 08's deferred calibration) is still a placeholder.
    assert cli.main(["calibrate-style", "--anything"]) != 0
    assert "not implemented yet" in capsys.readouterr().err


def test_model_spec_validation(monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_WRITER_MODEL", "gpt-5.4-mini")
    with pytest.raises(ValueError):
        config.split_model(config.model_for("writer"))
    assert config.split_model("openai:gpt-5.4-mini") == ("openai", "gpt-5.4-mini")


def test_offline_tests_cannot_reach_the_network():
    import httpx

    with pytest.raises(Exception) as excinfo:
        httpx.get("https://api.openai.com/v1/models", timeout=2.0)
    assert "blocked" in str(excinfo.value).lower()
