"""Save folder and auto-download switch for transfers (settings rules and desktop open actions)."""

from __future__ import annotations

from collections.abc import Callable

from spacemaker.domain.transfer_save import (
	OpenFailedError,
	TransferSaveFolderMissingError,
	is_absolute_save_folder,
	is_inside_folder,
)
from spacemaker.ports.outbound.file_opener import FileOpener
from spacemaker.ports.outbound.filesystem import FileSystemPort
from spacemaker.ports.outbound.user_preferences import UserPreferencesPort


class TransferSaveFolder:
	def __init__(
		self,
		*,
		preferences: UserPreferencesPort,
		default_root: Callable[[], str],
		filesystem: FileSystemPort,
		opener: FileOpener,
	) -> None:
		self._preferences = preferences
		self._default_root = default_root
		self._filesystem = filesystem
		self._opener = opener

	def folder(self) -> str:
		"""The folder every transfer download uses: the custom one, or the default root."""
		stored = self._preferences.get_transfer_save_folder()
		if stored and is_absolute_save_folder(stored):
			return stored
		return self._default_root()

	def set_folder(self, path: str | None) -> None:
		"""Store ``path`` (absolute). ``None``, empty or the default root restores the default."""
		text = (path or "").strip()
		if not text or text == self._default_root():
			self._preferences.set_transfer_save_folder(None)
			return
		if not is_absolute_save_folder(text):
			raise ValueError("save folder must be an absolute path")
		self._preferences.set_transfer_save_folder(text)

	def auto_download_enabled(self) -> bool:
		stored = self._preferences.get_transfer_auto_download()
		return True if stored is None else stored

	def set_auto_download(self, enabled: bool) -> None:
		self._preferences.set_transfer_auto_download(enabled)

	def open_folder(self) -> None:
		"""Open the save folder in the file manager (S13, F8 when missing)."""
		folder = self.folder()
		if not self._filesystem.directory_exists(folder):
			raise TransferSaveFolderMissingError(folder)
		self._opener.open_folder(self._opener.real_path(folder))

	def open_saved_file(self, saved_path: str) -> None:
		"""Open a file the transfer saved (S8, S16). Refused unless it is inside the save folder."""
		if not self._filesystem.exists(saved_path):
			raise OpenFailedError(saved_path)
		real = self._opener.real_path(saved_path)
		folder_real = self._opener.real_path(self.folder())
		if not is_inside_folder(real, folder_real):
			raise OpenFailedError(saved_path)
		self._opener.open_file(real)
