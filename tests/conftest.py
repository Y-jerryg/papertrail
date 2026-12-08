"""Shared test setup.

Every test runs with PAPERTRAIL_HOME pointing at a temporary folder (so nothing touches the real
runs/, cache/, ledger/ or .env), with provider keys removed from the environment, and with outbound
network access blocked. Tests marked ``live`` are exempt from the network block; they are skipped by
default (pyproject: ``-m 'not live'``). This makes ``uv run pytest`` free of API cost by construction.
"""

from __future__ import annotations

import importlib.util
import os
import socket
from pathlib import Path

import pytest

# The local detectors need the optional dependency group `detector` (torch, transformers; build step 09D).
# Their tests are new with that step and are not collected where the group is not installed, so the default
# environment needs neither package.
collect_ignore = (
    []
    if importlib.util.find_spec("torch") and importlib.util.find_spec("transformers")
    else ["test_local_detector.py"]
)


def pytest_configure(config: pytest.Config) -> None:
    """Create the parent folder of ``--basetemp`` before any test asks for a temporary folder.

    pyproject.toml puts the test temp folders in ``build/pytest-tmp`` (DECISIONS D-022 #11), and ``build/`` is
    git-ignored, so a fresh clone has no ``build/``. pytest creates the basetemp folder itself but not its
    parents, which made every test that uses ``tmp_path`` fail at setup in a clean checkout and in CI
    (BLOCKERS B-019). The path is resolved the way pytest resolves it: relative to the working directory.
    """
    basetemp = config.option.basetemp
    if basetemp:
        Path(os.path.abspath(str(basetemp))).parent.mkdir(parents=True, exist_ok=True)


KEY_VARS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "S2_API_KEY", "GPTZERO_API_KEY")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


class NetworkBlockedError(RuntimeError):
    pass


def _is_local(host: object) -> bool:
    return isinstance(host, str) and (host in LOCAL_HOSTS or host.startswith("127."))


@pytest.fixture(autouse=True)
def _isolated_environment(request, tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_HOME", str(tmp_path / "home"))
    for var in KEY_VARS:
        monkeypatch.delenv(var, raising=False)
    # Make sure no previously cached price table or settings leak between tests.
    from papertrail import config

    config.load_prices.cache_clear()

    if request.node.get_closest_marker("live") is None:
        real_connect = socket.socket.connect
        real_getaddrinfo = socket.getaddrinfo

        def guarded_connect(self, address):
            host = address[0] if isinstance(address, tuple) else address
            if not _is_local(host):
                raise NetworkBlockedError(f"network access is blocked in offline tests (tried {address!r})")
            return real_connect(self, address)

        def guarded_getaddrinfo(host, *args, **kwargs):
            if not _is_local(host if isinstance(host, str) else ""):
                raise NetworkBlockedError(f"DNS lookup is blocked in offline tests (tried {host!r})")
            return real_getaddrinfo(host, *args, **kwargs)

        monkeypatch.setattr(socket.socket, "connect", guarded_connect)
        monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    yield
