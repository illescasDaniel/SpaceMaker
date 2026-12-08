from __future__ import annotations

from typing import Protocol

from spacemaker.domain.device_browse import DeviceBrowseSort
from spacemaker.domain.device_view import DeviceViewMemory, DeviceViewSetting


class UserPreferencesPort(Protocol):
	"""Disk-backed user preferences that survive app relaunch.

	``get_compress_media`` returns ``None`` when the user has never saved a choice
	(callers apply the domain default via ``resolve_compress_media_preference``).
	"""

	def get_compress_media(self) -> bool | None: ...

	def set_compress_media(self, enabled: bool) -> None: ...

	def get_usb_transfer_destination(self) -> str | None:
		"""Absolute folder chosen for USB file transfer, or ``None`` for the default."""
		...

	def set_usb_transfer_destination(self, path: str | None) -> None:
		"""Store the chosen destination; ``None`` (or empty) restores the default."""
		...

	def get_transfer_auto_download(self) -> bool | None:
		"""Auto-download switch for transfers (key ``transfer_auto_download``), or ``None`` when never saved."""
		...

	def set_transfer_auto_download(self, enabled: bool) -> None: ...

	def get_transfer_save_folder(self) -> str | None:
		"""Custom save folder for transfers (key ``transfer_save_folder``), or ``None`` for the default."""
		...

	def set_transfer_save_folder(self, path: str | None) -> None:
		"""Store the save folder; ``None`` (or empty) restores the default."""
		...

	def get_transfer_upload_policy(self) -> str | None:
		"""Who may upload to Transfers (key ``transfer_upload_policy``: ``pc_only`` / ``anyone_with_qr``), or ``None`` when never saved."""
		...

	def set_transfer_upload_policy(self, value: str) -> None: ...

	def get_device_picker_sort(self) -> DeviceBrowseSort | None:
		"""Last sort used in the phone picker, or ``None`` when never saved or unreadable (caller applies
		``DEFAULT_BROWSE_SORT``). Stored values are re-validated with ``parse_device_browse_sort``.
		"""
		...

	def set_device_picker_sort(self, sort: DeviceBrowseSort | None) -> None:
		"""Store the picker sort (key ``device_picker_sort``); ``None`` restores the default."""
		...

	def get_device_picker_views(self) -> DeviceViewMemory:
		"""Per-folder layout choices (key ``device_picker_views``), least → most recently set.

		Re-validated with ``parse_device_view_memory``; missing or unreadable → ``EMPTY_VIEW_MEMORY``, never an error.
		"""
		...

	def set_device_picker_view(self, path: str, setting: DeviceViewSetting) -> None:
		"""Apply ``remember_view`` for one normalized ``path`` as a single read-modify-write (LRU cap included)."""
		...

	def clear(self) -> None:
		"""Remove all saved preferences (defaults apply on next read)."""
		...
