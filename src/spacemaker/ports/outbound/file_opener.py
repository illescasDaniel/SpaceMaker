from __future__ import annotations

from typing import Protocol


class FileOpener(Protocol):
	"""Open a file or folder with the desktop's default app. Arguments are plain paths, never shell text.

	``real_path`` resolves symlinks so containment checks compare real locations.
	Failures raise ``OpenFailedError`` from ``spacemaker.domain.transfer_save``.
	"""

	def real_path(self, path: str) -> str: ...

	def open_file(self, path: str) -> None: ...

	def open_folder(self, path: str) -> None: ...
