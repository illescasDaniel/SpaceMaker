from __future__ import annotations

import sys
from pathlib import Path

import pytest
from tests._isolation import Listing, changed_entries, snapshot

from spacemaker.bootstrap.paths import default_documents_receive_root


# Resolved at import time, before any test re-points HOME.
_REAL_RECEIVE_ROOT = Path(default_documents_receive_root())
_ISOLATED_HOME_ENV = ("HOME", "USERPROFILE")
_UNSET_ENV = ("XDG_DOCUMENTS_DIR", "XDG_PICTURES_DIR", "LOCALAPPDATA", "XDG_CACHE_HOME", "XDG_DATA_HOME")


_real_receive_root_before: Listing | None = None


def pytest_sessionstart(session: pytest.Session) -> None:
	global _real_receive_root_before
	_real_receive_root_before = snapshot(_REAL_RECEIVE_ROOT) if _REAL_RECEIVE_ROOT.is_dir() else None


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
	before = _real_receive_root_before
	if before is None:
		return
	changed = changed_entries(before, snapshot(_REAL_RECEIVE_ROOT))
	if not changed:
		return
	sys.stderr.write(f"\nTEST ISOLATION LEAK: tests modified the real receive folder {_REAL_RECEIVE_ROOT}: {changed}\n")
	if exitstatus == pytest.ExitCode.OK:
		session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
	"""Point the home directory at a temp dir so default Documents/Pictures roots never hit the real ones."""
	home = tmp_path_factory.mktemp("home")
	for name in _ISOLATED_HOME_ENV:
		monkeypatch.setenv(name, str(home))
	for name in _UNSET_ENV:
		monkeypatch.delenv(name, raising=False)
	return home


@pytest.fixture(autouse=True)
def isolated_managed_tools_dir(tmp_path, monkeypatch):
	tools = tmp_path / "managed-tools"
	tools.mkdir()
	monkeypatch.setenv("SPACEMAKER_TOOLS_DIR", str(tools))
