from __future__ import annotations

import os
import uuid
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

from spacemaker.domain.gallery_batch import ArchiveEntry
from spacemaker.domain.transfer_zip import ZIP_COPY_CHUNK_BYTES, ZipCancelledError


class StoredZipArchiveWriter:
	"""Streams files into an uncompressed zip (JPEG/MP4 are already compressed), never holding them in memory."""

	def write_stored_zip(
		self,
		destination: str,
		entries: Sequence[ArchiveEntry],
		*,
		skip_missing: bool = False,
		on_progress: Callable[[int, int], None] | None = None,
		should_cancel: Callable[[], bool] | None = None,
	) -> int:
		target = Path(destination)
		target.parent.mkdir(parents=True, exist_ok=True)
		staging = target.with_name(f".{uuid.uuid4().hex}.partial{target.suffix}")
		written = 0
		total = len(entries)
		try:
			with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
				for index, entry in enumerate(entries, start=1):
					_raise_if_cancelled(should_cancel)
					try:
						_write_entry(archive, entry, should_cancel)
					except FileNotFoundError:
						if not skip_missing:
							raise
					else:
						written += 1
					if on_progress is not None:
						on_progress(index, total)
			_raise_if_cancelled(should_cancel)
			os.replace(staging, target)
			return written
		finally:
			staging.unlink(missing_ok=True)


def _raise_if_cancelled(should_cancel: Callable[[], bool] | None) -> None:
	if should_cancel is not None and should_cancel():
		raise ZipCancelledError


def _write_entry(
	archive: zipfile.ZipFile,
	entry: ArchiveEntry,
	should_cancel: Callable[[], bool] | None,
) -> None:
	info = zipfile.ZipInfo.from_file(entry.source_path, arcname=entry.entry_name)
	info.compress_type = zipfile.ZIP_STORED
	with open(entry.source_path, "rb") as source, archive.open(info, "w", force_zip64=True) as out:
		while True:
			chunk = source.read(ZIP_COPY_CHUNK_BYTES)
			if not chunk:
				break
			out.write(chunk)
			_raise_if_cancelled(should_cancel)
