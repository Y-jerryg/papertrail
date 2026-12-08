"""The test suite starts in a fresh clone (BLOCKERS B-019).

pyproject.toml sets ``--basetemp=build/pytest-tmp`` and ``build/`` is git-ignored, so a clean checkout has no
``build/``. pytest creates the basetemp folder but not its parents, so ``tests/conftest.py`` creates them.
"""

from __future__ import annotations

import subprocess
import sys

from papertrail import config

# A real test that uses tmp_path; it costs nothing and needs no network.
PROBE_TEST = "tests/test_smoke.py::test_doctor_never_prints_key_values"


def test_a_basetemp_inside_a_folder_that_does_not_exist_yet_works(tmp_path):
    basetemp = tmp_path / "fresh-clone" / "build" / "pytest-tmp"
    assert not basetemp.parent.exists()

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            f"--basetemp={basetemp}",
            PROBE_TEST,
        ],
        cwd=config.REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
    assert "1 passed" in result.stdout
    assert basetemp.is_dir()
