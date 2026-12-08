"""Build step 16, part C: scripts/check_secrets.py finds secrets by location and never prints them.

Every case runs in a temporary repository with made-up values; the real .env is never read here.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from papertrail import config

SCRIPT = config.REPO_ROOT / "scripts" / "check_secrets.py"
# Built at run time so that this test file itself never carries a key-shaped string.
FAKE_VALUE = "fake" + "-gptzero-" + "value-7Qm2Zr9Lk4"
FAKE_OPENAI = "sk-" + "Zr8Lq2Wm5Tn7Yp3Kd9Hx4Vb6"
FAKE_BASE64 = "Qx7mZ2" + "tEsTv9Lk4Pw+abc/def=="
EXAMPLE = "OPENAI_API_KEY=\n# ANTHROPIC_API_KEY=\nS2_API_KEY=\nGPTZERO_API_KEY=\nAPP_PASSCODE=\n"


def load_script():
    spec = importlib.util.spec_from_file_location("check_secrets", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def git_env(tmp_path, monkeypatch):
    """Git that reads ``global.gitconfig`` (empty unless a test writes to it) instead of the user's own."""
    gitconfig = tmp_path / "global.gitconfig"
    gitconfig.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GPTZERO_API_KEY", "OPENAI_API_KEY", "S2_API_KEY", "APP_PASSCODE"):
        monkeypatch.delenv(name, raising=False)
    return gitconfig


def git(repo: Path, *args: str) -> str:
    command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    return subprocess.run(
        command, capture_output=True, check=True, text=True, encoding="utf-8"
    ).stdout.strip()


def make_repo(tmp_path: Path, env_text: str | None = None) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    # Untracked, as in a fresh copy of the template: the only source of names the script prints.
    (repo / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    if env_text is not None:
        (repo / ".env").write_text(env_text, encoding="utf-8")
    return repo


def commit_file(repo: Path, name: str, text: str, message: str = "change") -> str:
    file = repo / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    git(repo, "add", "--", name)
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def run(repo: Path, capsys) -> tuple[int, str]:
    code = load_script().main(["--repo", str(repo)])
    return code, capsys.readouterr().out


def assert_nothing_leaked(out: str, *secrets: str, size: int = 6) -> None:
    for secret in secrets:
        pieces = [secret[i : i + size] for i in range(len(secret) - size + 1)]
        leaked = [piece for piece in pieces if piece in out]
        assert not leaked, "a part of a secret was printed"


def test_every_location_is_found_and_no_part_of_a_secret_is_printed(tmp_path, git_env, capsys):
    repo = make_repo(
        tmp_path,
        f"GPTZERO_API_KEY={FAKE_VALUE}\nAPP_PASSCODE=pass99\nS2_API_KEY=\nPAPERTRAIL_RUN_BUDGET_USD=0.60\n",
    )
    added = commit_file(repo, "notes.txt", f"line one\nkey = {FAKE_VALUE}\n", "add notes")
    removed = commit_file(repo, "notes.txt", "line one\n", "remove the key")
    commit_file(repo, "shape.txt", f"a\nb\nclient = Client({FAKE_OPENAI})\n")
    commit_file(repo, "clean.txt", "nothing here\n", f"message with {FAKE_VALUE}")
    commit_file(repo, "ps.txt", "$env:APP_PASSCODE = 'pass99'\npass99 alone is not reported\n")
    runs = repo / "runs" / "r1"
    runs.mkdir(parents=True)
    (runs / "calls.jsonl").write_text(f'{{}}\n{{}}\n{{"header": "{FAKE_VALUE}"}}\n', encoding="utf-8")

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, FAKE_VALUE, FAKE_OPENAI)
    assert "pass99" not in out
    assert "searched: GPTZERO_API_KEY (value from .env)" in out
    assert "searched: APP_PASSCODE (short value from .env, searched only where it is assigned" in out
    assert "not searched: S2_API_KEY: empty in .env" in out and "PAPERTRAIL_RUN_BUDGET_USD" not in out
    assert "[tracked files] 4 file(s): " in out  # .env and runs/ are not tracked
    assert "[runs/] 1 file(s): 1 hit(s)" in out
    assert "  shape.txt:3  openai-key-shape  (not a value from .env; does not look like one)" in out
    assert f"commit {added[:12]}  notes.txt:2  GPTZERO_API_KEY  (added; value from .env)" in out
    assert f"commit {removed[:12]}  notes.txt:2  GPTZERO_API_KEY  (removed; value from .env)" in out
    assert "(commit message):1  GPTZERO_API_KEY" in out
    assert "  ps.txt:1  APP_PASSCODE" in out and "ps.txt:2" not in out
    assert "  runs/r1/calls.jsonl:3  GPTZERO_API_KEY  (value from .env)" in out
    assert "[git objects]" in out and "blob " in out


def test_a_clean_repository_reports_nothing_and_a_placeholder_is_marked(tmp_path, git_env, capsys):
    repo = make_repo(tmp_path)
    commit_file(
        repo, "README.md", "Put your key into .env: OPENAI_API_KEY=\nA disk-cache-implementation-2024 note.\n"
    )

    code, out = run(repo, capsys)
    assert code == 0 and "Result: nothing found." in out and ".env: not found" in out

    placeholder = "sk-" + "your" + "-key-goes-here-xxxxxxxx-1"
    commit_file(repo, "doc.md", f"export OPENAI_API_KEY={placeholder}\n")
    code, out = run(repo, capsys)
    assert code == 1
    assert "doc.md:1  openai-key-shape  (not a value from .env; looks like a placeholder)" in out


def test_a_mistyped_env_line_is_reported_by_number_only(tmp_path, git_env, capsys):
    colon = "sk-" + "FAKEq9Zr8Lq2Wm5Tn7Yp3Kd"
    glued = "fakeGZ7Qm2" + "Zr9Lk4Pw"
    repo = make_repo(
        tmp_path,
        f'OPENAI_API_KEY:{colon}\nGPTZERO_API_KEY{glued}\nGPTZERO_API_KEY{glued}=x\nBROKEN_SECRET="open\n',
    )
    commit_file(repo, "a.txt", "nothing\n")

    code, out = run(repo, capsys)

    assert_nothing_leaked(out, colon, glued)
    assert code == 3 and "could not be searched" in out
    assert "not searched: .env line 1: not of the form NAME=value (its text is not shown)" in out
    assert "not searched: .env line 2: not of the form NAME=value" in out
    assert "the .env entry on line 3" in out  # a valid name, but not printed: it may hold part of a value
    assert "could not be parsed (its text is not shown)" in out


def test_a_value_with_base64_characters_is_reported_once_under_its_name(tmp_path, git_env, capsys):
    repo = make_repo(tmp_path, f"GPTZERO_API_KEY='{FAKE_BASE64}'\n")
    commit_file(repo, "cfg.txt", f"GPTZERO_API_KEY={FAKE_BASE64}\n")

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, FAKE_BASE64)
    assert "  cfg.txt:1  GPTZERO_API_KEY  (value from .env)" in out
    assert "api-key-assignment  (" not in out and "placeholder" not in out


def test_a_file_name_holding_part_of_a_secret_is_withheld_and_counted(tmp_path, git_env, capsys):
    repo = make_repo(tmp_path, f"GPTZERO_API_KEY={FAKE_VALUE}\n")
    name = f"note-{FAKE_VALUE[:14]}.txt"
    commit_file(repo, name, "harmless text\n")

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, FAKE_VALUE)
    assert (
        "<file name withheld #1: it contains part of a secret>  GPTZERO_API_KEY  "
        "(in the file name; contains part of this value)" in out
    )


def test_utf16_files_from_powershell_are_searched(tmp_path, git_env, capsys):
    repo = make_repo(tmp_path, f"GPTZERO_API_KEY={FAKE_VALUE}\n")
    commit_file(repo, "a.txt", "nothing\n")
    runs = repo / "runs"
    runs.mkdir()
    (runs / "log.txt").write_bytes(f"first\r\nGPTZERO {FAKE_VALUE}\r\n".encode("utf-16"))

    code, out = run(repo, capsys)

    assert code == 1
    assert "  runs/log.txt:2  GPTZERO_API_KEY  (value from .env; UTF-16 text)" in out


def test_the_users_git_settings_do_not_hide_anything_from_the_history(tmp_path, git_env, capsys):
    git_env.write_text(
        "[diff]\n\tsuppressBlankEmpty = true\n\tnoprefix = true\n"
        "[log]\n\tshowRoot = false\n[core]\n\tquotePath = true\n",
        encoding="utf-8",
    )
    repo = make_repo(tmp_path, f"GPTZERO_API_KEY={FAKE_VALUE}\n")
    root = commit_file(repo, "文件 b/root.txt", f"1\n\n{FAKE_VALUE}\n")
    commit_file(repo, "later.txt", "1\n\n3\n4\n5\n")
    second = commit_file(
        repo, "later.txt", f"1\n\n3\n{FAKE_VALUE}\n5\n", "subject\n\ndiff --git a/q b/q\n" + FAKE_VALUE
    )

    code, out = run(repo, capsys)

    assert code == 1
    assert f"commit {root[:12]}  文件 b/root.txt:3  GPTZERO_API_KEY  (added; value from .env)" in out
    assert f"commit {second[:12]}  later.txt:4  GPTZERO_API_KEY  (added; value from .env)" in out
    assert f"commit {second[:12]}  (commit message):4  GPTZERO_API_KEY" in out


def test_old_values_multi_line_values_and_the_environment_are_searched(
    tmp_path, git_env, capsys, monkeypatch
):
    old = "old" + "-revoked-key-5Wq8Zt3Lm"
    from_environment = "env" + "-only-key-4Hs9Kd2Pr7"
    first, second = "line1Fake9Zq" + "Xw3", "line2Fake8Wr" + "Tn4"
    monkeypatch.setenv("S2_API_KEY", from_environment)
    repo = make_repo(
        tmp_path,
        f"# GPTZERO_API_KEY={old}\nGPTZERO_API_KEY={FAKE_VALUE}\n"
        f'MULTI_TOKEN="{first}\n{second}"\nS2_API_KEY=\n',
    )
    commit_file(repo, "a.txt", f"{old}\nx {second}\n{from_environment}\n")

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, old, from_environment, first, second)
    assert "  a.txt:1  GPTZERO_API_KEY  (value from a commented-out line of .env (line 1))" in out
    # MULTI_TOKEN is not in .env.example, so it is called by its line number
    assert "  a.txt:2  the .env entry on line 3  (line 2 of a multi-line value from .env)" in out
    assert "MULTI_TOKEN" not in out
    assert "  a.txt:3  S2_API_KEY  (value from the environment)" in out


def test_a_name_that_may_carry_a_value_is_never_printed(tmp_path, git_env, capsys):
    tail = "dGhpc2lz" + "YXNlY3JldA"
    repo = make_repo(
        tmp_path,
        f"SECRET_KEY_{tail}==\n# SECRET_KEY_{tail}==\nexport API_TOKEN_{tail}x9==\nAPI_KEY_{tail}=\n",
    )
    commit_file(repo, "a.txt", "nothing\n")

    code, out = run(repo, capsys)

    assert_nothing_leaked(out, tail)
    assert code == 3
    assert ".env line 1: a value with no letter or digit (its text is not shown)" in out
    assert ".env line 3: a value with no letter or digit" in out
    assert "the .env entry on line 4: empty in .env" in out


def test_short_secrets_and_worktree_paths_are_withheld_from_file_names(tmp_path, git_env, capsys):
    passcode = "k9Xq" + "2Zp"
    repo = make_repo(tmp_path, f"APP_PASSCODE={passcode}\nGPTZERO_API_KEY={FAKE_VALUE}\n")
    commit_file(repo, f"{passcode}_backup.txt", f"APP_PASSCODE={passcode}\n")
    commit_file(repo, "gone.txt", "x\n")
    empty = f"gone_{FAKE_VALUE[5:16]}"
    commit_file(repo, empty, "")
    git(repo, "rm", "-q", "--", empty)
    git(repo, "commit", "-q", "-m", "remove")
    tree = tmp_path / f"wt_{FAKE_VALUE[4:14]}"
    git(repo, "worktree", "add", "-q", str(tree))

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, passcode, FAKE_VALUE)
    assert "tracked files, worktree 1: <file name withheld #" in out
    assert "APP_PASSCODE  (short value from .env" in out
    assert (
        out.count("GPTZERO_API_KEY  (in the file name; contains part of this value)") >= 2
    )  # added, removed


def test_part_of_a_known_value_is_named_without_a_placeholder_verdict(tmp_path, git_env, capsys):
    key = "sk-proj-" + "Ab3dE5gH7jK9mN1pQ3sT5vW7yZ9bC2dF4hJ6"
    repo = make_repo(tmp_path, f"OPENAI_API_KEY={key}\n")
    commit_file(repo, "notes.txt", f"pasted: {key[:-3]}\n")
    commit_file(repo, "log.json", '{"msg": "key:\\n' + "sk-" + 'Pq8Rs7Tu6Vw5Xy4Za3Bc2"}\n')

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, key)
    assert "  notes.txt:1  OPENAI_API_KEY  (openai-key-shape: contains part of this value)" in out
    assert "  log.json:1  openai-key-shape  (not a value from .env; does not look like one)" in out


def test_the_public_prefix_of_a_key_is_not_taken_for_part_of_it(tmp_path, git_env, capsys):
    key = "sk-proj-" + "Ab3dE5gH7jK9mN1pQ3sT5vW7yZ9bC2dF4hJ6"
    placeholder = "sk-proj-" + "xxxxxxxxxxxxxxxxxxxxxxxx1"
    repo = make_repo(tmp_path, f"OPENAI_API_KEY={key}\n")
    commit_file(repo, "test_x.py", f'client = Client("{placeholder}")\n')

    code, out = run(repo, capsys)

    assert code == 1
    assert "  test_x.py:1  openai-key-shape  (not a value from .env; looks like a placeholder)" in out
    assert "contains part of this value" not in out


def test_env_line_numbers_count_blank_lines_and_blank_values_are_empty(tmp_path, git_env, capsys):
    repo = make_repo(tmp_path, 'A=1\n\n\n\nsk-proj-Zz9Yy8Xx7Ww6\nS2_API_KEY="   "\n')
    commit_file(repo, "a.txt", "S2_API_KEY=\n")

    code, out = run(repo, capsys)

    assert code == 3
    assert ".env line 5: not of the form NAME=value" in out
    assert "S2_API_KEY: empty in .env" in out and "[tracked files] 1 file(s): 0 hit(s)" in out


def test_odd_commented_out_lines_still_give_their_old_values(tmp_path, git_env, capsys):
    first = "Qw3rTy7Ui" + "Op1AsDf5GhJk"
    second = "Lm4nB8vC2" + "xZ6aS0dF3gH9"
    repo = make_repo(tmp_path, f"# S2_API_KEY={first} (revoked)\n# old one: GPTZERO_API_KEY={second}\n")
    commit_file(repo, "cfg.py", f'a = "{first}"\nb = "{second}"\n')

    code, out = run(repo, capsys)

    assert code == 1
    assert_nothing_leaked(out, first, second)
    assert "  cfg.py:1  S2_API_KEY" in out and "  cfg.py:2  GPTZERO_API_KEY" in out


def test_an_error_prints_its_type_only(tmp_path, capsys, monkeypatch):
    module = load_script()

    def broken(*_args, **_kwargs):
        raise ValueError(FAKE_VALUE)

    monkeypatch.setattr(module, "search", broken)
    assert module.main(["--repo", str(tmp_path)]) == 2
    assert capsys.readouterr().out.strip() == "Search failed: ValueError"
