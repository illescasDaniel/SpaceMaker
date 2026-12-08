from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from spacemaker.domain.gallery_batch import ArchiveEntry


class ArchiveWriterPort(Protocol):
	"""Outbound: write a zip archive of existing files, streamed from disk, never held in memory."""

	def write_stored_zip(
		self,
		destination: str,
		entries: Sequence[ArchiveEntry],
		*,
		skip_missing: bool = False,
		on_progress: Callable[[int, int], None] | None = None,
		should_cancel: Callable[[], bool] | None = None,
	) -> int:
		"""Write ``entries`` uncompressed (JPEG/MP4 are already compressed) to ``destination``.

		Writes to a temporary file beside ``destination`` and renames on success so a failed run
		never leaves a half-written archive. Returns the number of entries written. With
		``skip_missing`` an entry whose source file no longer exists is skipped instead of failing.

		``on_progress(done, total)`` is called after each entry (counted even when skipped). ``should_cancel`` is
		polled before each entry and between chunks of a large one; when it answers true the partial file is
		removed and ``ZipCancelledError`` is raised.
		"""
		...
