from __future__ import annotations

import zipfile

import pytest

from spacemaker.adapters.outbound.filesystem.zip_archive_writer import StoredZipArchiveWriter
from spacemaker.domain.gallery_batch import ArchiveEntry
from spacemaker.domain.transfer_zip import ZipCancelledError


def _entries(tmp_path, count: int, size: int = 10) -> list[ArchiveEntry]:
	source = tmp_path / "src"
	(source / "sub").mkdir(parents=True)
	entries = []
	for n in range(count):
		path = source / "sub" / f"{n}.bin"
		path.write_bytes(bytes([n]) * size)
		entries.append(ArchiveEntry(str(path), f"sub/{n}.bin"))
	return entries


def test_given_entries_when_write_with_on_progress_then_reports_done_of_total_per_entry(tmp_path):
	# given
	entries = _entries(tmp_path, 3)
	seen: list[tuple[int, int]] = []

	# when
	written = StoredZipArchiveWriter().write_stored_zip(
		str(tmp_path / "out.zip"), entries, on_progress=lambda done, total: seen.append((done, total))
	)

	# then
	assert written == 3
	assert seen == [(1, 3), (2, 3), (3, 3)]
	with zipfile.ZipFile(tmp_path / "out.zip") as archive:
		assert archive.namelist() == ["sub/0.bin", "sub/1.bin", "sub/2.bin"]
		assert archive.read("sub/2.bin") == bytes([2]) * 10
		assert all(info.compress_type == zipfile.ZIP_STORED for info in archive.infolist())


def test_given_should_cancel_true_after_first_entry_when_write_then_raises_and_leaves_no_files(tmp_path):
	# given
	entries = _entries(tmp_path, 3)
	calls = {"n": 0}

	def should_cancel() -> bool:
		calls["n"] += 1
		return calls["n"] > 1

	out = tmp_path / "dest"
	out.mkdir()

	# when / then
	with pytest.raises(ZipCancelledError):
		StoredZipArchiveWriter().write_stored_zip(str(out / "out.zip"), entries, should_cancel=should_cancel)
	assert list(out.iterdir()) == []


def test_given_large_entry_when_cancelled_between_chunks_then_stops_inside_the_file(tmp_path):
	# given
	big = tmp_path / "big.bin"
	big.write_bytes(b"x" * (3 * 1024 * 1024))
	checks = {"n": 0}

	def should_cancel() -> bool:
		checks["n"] += 1
		return checks["n"] > 2  # before the entry, then after the first 1 MB chunk

	# when / then
	with pytest.raises(ZipCancelledError):
		StoredZipArchiveWriter().write_stored_zip(
			str(tmp_path / "o.zip"), [ArchiveEntry(str(big), "big.bin")], should_cancel=should_cancel
		)
	assert checks["n"] == 3
	assert not (tmp_path / "o.zip").exists()


def test_given_cancel_after_the_last_entry_when_write_then_nothing_is_published(tmp_path):
	# given
	entries = _entries(tmp_path, 1)
	state = {"cancel": False}

	def on_progress(done: int, total: int) -> None:
		state["cancel"] = True

	# when / then
	with pytest.raises(ZipCancelledError):
		StoredZipArchiveWriter().write_stored_zip(
			str(tmp_path / "o.zip"), entries, on_progress=on_progress, should_cancel=lambda: state["cancel"]
		)
	assert not (tmp_path / "o.zip").exists()
