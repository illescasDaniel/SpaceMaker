from __future__ import annotations

import os
from pathlib import Path

import pytest
from tests import _isolation
from tests._isolation import changed_entries, snapshot


@pytest.fixture
def root(tmp_path: Path) -> Path:
	# tmp_path itself already holds fixture-made directories
	folder = tmp_path / "root"
	folder.mkdir()
	return folder


def test_given_dangling_symlink_when_snapshot_then_it_is_listed_without_raising(root: Path) -> None:
	# given
	(root / "gone.txt").symlink_to(root / "missing-target")
	(root / "a.txt").write_text("a")

	# when
	listing = snapshot(root)

	# then
	assert set(listing) == {"gone.txt", "a.txt"}


def test_given_file_removed_mid_walk_when_snapshot_then_it_is_skipped(
	root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	# given
	(root / "keep.txt").write_text("k")
	(root / "vanish.txt").write_text("v")
	real_walk = os.walk

	def walk_then_delete(top: Path):
		for entry in real_walk(top):
			(root / "vanish.txt").unlink(missing_ok=True)
			yield entry

	monkeypatch.setattr(_isolation, "_walk", walk_then_delete)

	# when
	listing = snapshot(root)

	# then
	assert set(listing) == {"keep.txt"}


def test_given_added_file_when_compared_then_it_is_reported(root: Path) -> None:
	# given
	(root / "a.txt").write_text("a")
	before = snapshot(root)

	# when
	(root / "b.txt").write_text("b")

	# then
	assert changed_entries(before, snapshot(root)) == ["b.txt"]


def test_given_changed_size_when_compared_then_it_is_reported(root: Path) -> None:
	# given
	(root / "a.txt").write_text("a")
	before = snapshot(root)

	# when
	(root / "a.txt").write_text("longer")

	# then
	assert changed_entries(before, snapshot(root)) == ["a.txt"]


def test_given_removed_file_when_compared_then_it_is_reported(root: Path) -> None:
	# given
	(root / "a.txt").write_text("a")
	(root / "b.txt").write_text("b")
	before = snapshot(root)

	# when
	(root / "a.txt").unlink()

	# then
	assert changed_entries(before, snapshot(root)) == ["a.txt"]


def test_given_nothing_changed_when_compared_then_nothing_is_reported(root: Path) -> None:
	# given
	(root / "a.txt").write_text("a")
	before = snapshot(root)

	# when / then
	assert changed_entries(before, snapshot(root)) == []
