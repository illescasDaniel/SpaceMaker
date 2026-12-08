from __future__ import annotations

from pathlib import Path

import pytest

from spacemaker.adapters.outbound.filesystem.local import LocalFileSystem
from spacemaker.application.transfer_save_folder import TransferSaveFolder
from spacemaker.domain.transfer_save import OpenFailedError, TransferSaveFolderMissingError


DEFAULT_ROOT = "/home/u/Documents/SpaceMaker"


class InMemoryPreferences:
	def __init__(self) -> None:
		self.auto_download: bool | None = None
		self.save_folder: str | None = None

	def get_transfer_auto_download(self) -> bool | None:
		return self.auto_download

	def set_transfer_auto_download(self, enabled: bool) -> None:
		self.auto_download = enabled

	def get_transfer_save_folder(self) -> str | None:
		return self.save_folder

	def set_transfer_save_folder(self, path: str | None) -> None:
		self.save_folder = path


class FakeFileSystem:
	def __init__(self, existing: set[str]) -> None:
		self.existing = existing

	def exists(self, path: str) -> bool:
		return path in self.existing

	def directory_exists(self, path: str) -> bool:
		return path in self.existing


class FakeOpener:
	def __init__(self, failure: Exception | None = None) -> None:
		self.failure = failure
		self.opened: list[str] = []
		self.opened_folders: list[str] = []

	def real_path(self, path: str) -> str:
		return path

	def open_file(self, path: str) -> None:
		if self.failure is not None:
			raise self.failure
		self.opened.append(path)

	def open_folder(self, path: str) -> None:
		self.opened_folders.append(path)


def _folder(prefs: InMemoryPreferences, existing: set[str], opener: FakeOpener | None = None) -> TransferSaveFolder:
	return TransferSaveFolder(
		preferences=prefs,
		default_root=lambda: DEFAULT_ROOT,
		filesystem=FakeFileSystem(existing),
		opener=opener or FakeOpener(),
	)


def test_given_no_setting_when_folder_then_default_root() -> None:
	# given / when / then
	assert _folder(InMemoryPreferences(), set()).folder() == DEFAULT_ROOT


def test_given_no_setting_when_auto_download_read_then_on() -> None:
	# given / when / then (Q1: on by default)
	assert _folder(InMemoryPreferences(), set()).auto_download_enabled() is True


def test_given_new_folder_when_set_then_folder_changes_and_default_restores_stored_none() -> None:
	# given
	prefs = InMemoryPreferences()
	folder = _folder(prefs, set())
	# when (S5)
	folder.set_folder("/mnt/data/Received")
	# then
	assert folder.folder() == "/mnt/data/Received"
	# when the default is chosen again, nothing custom is stored
	folder.set_folder(DEFAULT_ROOT)
	assert prefs.save_folder is None
	assert folder.folder() == DEFAULT_ROOT


def test_given_relative_path_when_set_folder_then_value_error() -> None:
	# given / when / then
	with pytest.raises(ValueError):
		_folder(InMemoryPreferences(), set()).set_folder("Documents/SpaceMaker")


def test_given_existing_folder_when_open_folder_then_opener_called() -> None:
	# given
	opener = FakeOpener()
	folder = _folder(InMemoryPreferences(), {DEFAULT_ROOT}, opener)
	# when
	folder.open_folder()
	# then (S13)
	assert opener.opened_folders == [DEFAULT_ROOT]


def test_given_missing_folder_when_open_folder_then_missing_error(  # S13 / F8
) -> None:
	# given
	folder = _folder(InMemoryPreferences(), set())
	# when / then
	with pytest.raises(TransferSaveFolderMissingError):
		folder.open_folder()


def test_given_file_inside_folder_when_open_saved_then_opened(  # S8 happy path
) -> None:
	# given
	saved = f"{DEFAULT_ROOT}/holiday.jpg"
	opener = FakeOpener()
	folder = _folder(InMemoryPreferences(), {saved}, opener)
	# when
	folder.open_saved_file(saved)
	# then
	assert opener.opened == [saved]


def test_given_file_outside_folder_when_open_saved_then_refused(  # S16
) -> None:
	# given
	outside = "/home/u/Documents/SpaceMakerOther/x.jpg"
	opener = FakeOpener()
	folder = _folder(InMemoryPreferences(), {outside}, opener)
	# when / then
	with pytest.raises(OpenFailedError):
		folder.open_saved_file(outside)
	assert opener.opened == []


def test_given_moved_file_when_open_saved_then_open_failed(  # S8 / F3
) -> None:
	# given
	saved = f"{DEFAULT_ROOT}/moved.jpg"
	folder = _folder(InMemoryPreferences(), set())
	# when / then
	with pytest.raises(OpenFailedError):
		folder.open_saved_file(saved)


def _real_folder(prefs: InMemoryPreferences, opener: FakeOpener) -> TransferSaveFolder:
	return TransferSaveFolder(
		preferences=prefs,
		default_root=lambda: DEFAULT_ROOT,
		filesystem=LocalFileSystem(),
		opener=opener,
	)


def test_given_existing_directory_on_real_filesystem_when_open_folder_then_opener_called(tmp_path: Path) -> None:  # S13
	# given
	prefs = InMemoryPreferences()
	prefs.save_folder = str(tmp_path)
	opener = FakeOpener()
	# when
	_real_folder(prefs, opener).open_folder()
	# then
	assert opener.opened_folders == [str(tmp_path)]


def test_given_missing_directory_on_real_filesystem_when_open_folder_then_f8(tmp_path: Path) -> None:  # F8
	# given
	prefs = InMemoryPreferences()
	prefs.save_folder = str(tmp_path / "gone")
	opener = FakeOpener()
	# when / then
	with pytest.raises(TransferSaveFolderMissingError):
		_real_folder(prefs, opener).open_folder()
	assert opener.opened_folders == []


def test_given_save_folder_is_a_file_on_real_filesystem_when_open_folder_then_f8(tmp_path: Path) -> None:  # F8
	# given
	a_file = tmp_path / "not-a-folder.txt"
	a_file.write_text("x", encoding="utf-8")
	prefs = InMemoryPreferences()
	prefs.save_folder = str(a_file)
	opener = FakeOpener()
	# when / then
	with pytest.raises(TransferSaveFolderMissingError):
		_real_folder(prefs, opener).open_folder()
	assert opener.opened_folders == []
