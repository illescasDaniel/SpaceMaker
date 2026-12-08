"""States and limits of a folder shared as a zip that is prepared in the background (pure: no I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from spacemaker.domain.gallery_batch import ArchiveEntry


class TransferItemState(StrEnum):
	"""``READY``, ``PREPARING`` and ``FAILED`` are stored on an item; ``UNAVAILABLE`` is only computed
	for a snapshot, when the file the item reads from is gone (F1)."""

	READY = "ready"
	PREPARING = "preparing"
	FAILED = "failed"
	UNAVAILABLE = "unavailable"


class TransferFailure(StrEnum):
	SOURCE_MISSING = "source_missing"
	ZIP_FAILED = "zip_failed"
	NO_SPACE = "no_space"


@dataclass(frozen=True, slots=True)
class TransferZipProgress:
	done: int
	total: int


@dataclass(frozen=True, slots=True)
class FolderFileListing:
	"""The regular files of a shared folder (symlinks left out) as archive entries, and their combined size."""

	entries: tuple[ArchiveEntry, ...]
	total_bytes: int


class TransferItemStateError(Exception):
	"""The item is not in a state where the requested action applies (maps to HTTP 409)."""


class TransferStillPreparingError(Exception):
	"""A zip did not finish within the wait cap (F4): retriable, nothing changed (maps to HTTP 503)."""


class TransferItemUnavailableError(Exception):
	"""The item's file is gone or its zip failed (F1, F2): maps to HTTP 410."""


class ZipCancelledError(Exception):
	"""A zip build was cancelled; the writer removed its partial file."""


WAIT_SECONDS = 120
RETRY_AFTER_SECONDS = 5
MAX_CONCURRENT_ZIPS = 1
MIN_FREE_MARGIN_BYTES = 64 * 1024 * 1024
ZIP_COPY_CHUNK_BYTES = 1024 * 1024
ZIP_PROGRESS_MIN_INTERVAL_MS = 250
