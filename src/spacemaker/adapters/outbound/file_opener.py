"""Open a saved file or folder with the desktop's default app. Argument lists only, never a shell."""

from __future__ import annotations

import os
import subprocess
import sys

from spacemaker.domain.transfer_save import OpenFailedError


def _launcher() -> list[str]:
	if sys.platform == "darwin":
		return ["open"]
	if sys.platform.startswith("win"):
		return []
	return ["xdg-open"]


class SystemFileOpener:
	def real_path(self, path: str) -> str:
		return os.path.realpath(path)

	def open_file(self, path: str) -> None:
		self._launch(path)

	def open_folder(self, path: str) -> None:
		self._launch(path)

	def _launch(self, path: str) -> None:
		try:
			if sys.platform.startswith("win"):
				os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606 - Windows-only API, argument is a plain path
				return
			subprocess.Popen([*_launcher(), path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
		except OSError as exc:
			raise OpenFailedError(str(exc)) from exc
