from __future__ import annotations

import sys
from pathlib import Path
from typing import IO


class FileInstanceLock:
	"""Advisory exclusive lock on a file (flock on POSIX, msvcrt on Windows); the OS frees it on exit or crash."""

	def __init__(self, path: Path) -> None:
		self._path = path
		self._handle: IO[bytes] | None = None

	@property
	def location(self) -> str:
		return str(self._path)

	def try_acquire(self) -> bool:
		if self._handle is not None:
			return True
		self._path.parent.mkdir(parents=True, exist_ok=True)
		handle = self._path.open("a+b")
		try:
			if sys.platform == "win32":
				import msvcrt

				handle.seek(0)
				msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
			else:
				import fcntl

				fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
		except OSError:
			handle.close()
			return False
		self._handle = handle
		return True
