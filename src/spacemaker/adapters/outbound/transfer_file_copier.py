"""Chunked copy for transfer saves: progress, cancel, and partial-file cleanup."""

from __future__ import annotations

import errno
import os
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from spacemaker.domain.transfer_save import (
	FolderNotWritableError,
	NoSpaceError,
	TransferCopyCancelledError,
)


_DENIED_ERRNOS = {errno.EACCES, errno.EPERM, errno.EROFS}


def _open_destination(destination: str) -> BinaryIO:
	# "xb": create exclusively, so a reserved name is never overwritten.
	return open(destination, "xb")  # noqa: SIM115 - the caller closes it


def _write_chunk(handle: BinaryIO, data: bytes) -> None:
	handle.write(data)


def _map_os_error(exc: OSError) -> Exception:
	if exc.errno == errno.ENOSPC:
		return NoSpaceError(str(exc))
	if exc.errno in _DENIED_ERRNOS or isinstance(exc, PermissionError):
		return FolderNotWritableError(str(exc))
	return exc


def _remove_quietly(path: str) -> None:
	try:
		os.remove(path)
	except OSError:
		pass


class ChunkedTransferFileCopier:
	def copy(
		self,
		source: str,
		destination: str,
		*,
		chunk_bytes: int,
		on_progress: Callable[[int, int], None],
		should_cancel: Callable[[], bool],
	) -> None:
		total = os.path.getsize(source)
		try:
			Path(destination).parent.mkdir(parents=True, exist_ok=True)
			handle = _open_destination(destination)
		except OSError as exc:
			raise _map_os_error(exc) from exc
		done = 0
		try:
			with handle, open(source, "rb") as src:
				on_progress(0, total)
				while True:
					if should_cancel():
						raise TransferCopyCancelledError
					chunk = src.read(chunk_bytes)
					if not chunk:
						break
					_write_chunk(handle, chunk)
					done += len(chunk)
					on_progress(done, total)
		except TransferCopyCancelledError:
			_remove_quietly(destination)
			raise
		except OSError as exc:
			_remove_quietly(destination)
			raise _map_os_error(exc) from exc
