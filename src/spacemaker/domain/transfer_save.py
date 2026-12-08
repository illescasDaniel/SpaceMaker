"""Auto-download and save-folder rules for transfers (pure: no I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath

from spacemaker.domain.transfer_session import TransferOrigin


MAX_CONCURRENT_SAVES = 2
COPY_CHUNK_BYTES = 1024 * 1024
PROGRESS_MIN_INTERVAL_MS = 250


class TransferSaveState(StrEnum):
	QUEUED = "queued"
	SAVING = "saving"
	SAVED = "saved"
	FAILED = "failed"
	CANCELLED = "cancelled"


class TransferSaveFailure(StrEnum):
	"""Failure IDs from the design page (F1, F2, F3, F8). Never renumber."""

	FOLDER_NOT_WRITABLE = "F1"
	NO_SPACE = "F2"
	OPEN_FAILED = "F3"
	FOLDER_MISSING = "F8"


@dataclass(frozen=True, slots=True)
class TransferSaveProgress:
	file_id: str
	state: TransferSaveState
	bytes_done: int
	bytes_total: int
	failure: TransferSaveFailure | None = None


class TransferCopyCancelledError(Exception):
	"""The user cancelled a running save; the partial file is removed."""


class NoSpaceError(Exception):
	"""The save folder ran out of space (F2)."""


class FolderNotWritableError(Exception):
	"""The save folder cannot be written (F1)."""


class OpenFailedError(Exception):
	"""A saved file cannot be opened: missing, outside the save folder, or no app (F3)."""


class TransferSaveFolderMissingError(Exception):
	"""The save folder does not exist (F8)."""


class TransferSaveFailedError(Exception):
	"""A save finished without a file. ``failure`` is the design failure ID when known, else None."""

	def __init__(self, failure: TransferSaveFailure | None) -> None:
		super().__init__(failure.value if failure else "save failed")
		self.failure = failure


def is_auto_save_candidate(origin: TransferOrigin) -> bool:
	"""Items from any device other than this PC are saved automatically (never this PC's own)."""
	return origin is not TransferOrigin.PC


def is_absolute_save_folder(path: str) -> bool:
	return PurePath(path).is_absolute()


def is_inside_folder(child: str, folder: str) -> bool:
	"""True when ``child`` is a path strictly inside ``folder``.

	Both paths must already be resolved by the caller (see ``FileOpener.real_path``).
	Parent traversal is refused; a shared name prefix is not containment.
	"""
	child_path = PurePath(child)
	folder_path = PurePath(folder)
	if ".." in child_path.parts:
		return False
	return folder_path in child_path.parents
