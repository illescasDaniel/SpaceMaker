from __future__ import annotations

from pathlib import Path

from spacemaker.adapters.outbound.filesystem.local import LocalFileSystem
from spacemaker.domain.gallery_batch import ArchiveEntry


def _write(path: Path, data: bytes) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_bytes(data)


def test_given_nested_folder_when_listed_then_entries_are_sorted_with_posix_names_and_total_bytes(tmp_path):
	# given
	folder = tmp_path / "vacation"
	_write(folder / "b.txt", b"bb")
	_write(folder / "a.txt", b"a")
	_write(folder / "sub" / "deep" / "c.txt", b"ccc")
	(folder / "empty-sub").mkdir()

	# when
	listing = LocalFileSystem().list_folder_regular_files(str(folder))

	# then the empty subfolder is omitted; order is stable (files of a folder by name, then its subfolders)
	assert [entry.entry_name for entry in listing.entries] == ["a.txt", "b.txt", "sub/deep/c.txt"]
	assert listing.entries[0] == ArchiveEntry(str(folder / "a.txt"), "a.txt")
	assert listing.total_bytes == 6


def test_given_symlinks_to_file_and_folder_when_listed_then_they_are_skipped_not_followed(tmp_path):
	# given
	outside = tmp_path / "outside"
	_write(outside / "secret.txt", b"secret")
	folder = tmp_path / "shared"
	_write(folder / "mine.txt", b"m")
	(folder / "link.txt").symlink_to(outside / "secret.txt")
	(folder / "linked-dir").symlink_to(outside, target_is_directory=True)

	# when
	listing = LocalFileSystem().list_folder_regular_files(str(folder))

	# then
	assert [entry.entry_name for entry in listing.entries] == ["mine.txt"]
	assert listing.total_bytes == 1


def test_given_folder_without_files_or_a_missing_folder_when_listed_then_empty(tmp_path):
	# given
	(tmp_path / "hollow" / "nothing").mkdir(parents=True)

	# when
	hollow = LocalFileSystem().list_folder_regular_files(str(tmp_path / "hollow"))
	missing = LocalFileSystem().list_folder_regular_files(str(tmp_path / "gone"))

	# then
	assert hollow.entries == () and hollow.total_bytes == 0
	assert missing.entries == () and missing.total_bytes == 0
