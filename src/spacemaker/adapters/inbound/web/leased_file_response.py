from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from starlette.responses import FileResponse
from starlette.types import Receive, Scope, Send


class LeasedFileResponse(FileResponse):
	"""A file response that gives its archive lease back however the response ends.

	Starlette skips ``background`` tasks on client disconnects and errors, so the release runs in a ``finally``
	around the whole ASGI call (normal finish, disconnect, cancellation, stat failure, 400/416 replies).
	If a server advertised ``http.response.pathsend`` the file would be sent after this returns and the release
	would be early (Uvicorn does not).
	"""

	def __init__(
		self,
		path: Path,
		release: Callable[[], None],
		*,
		media_type: str | None = None,
		headers: dict[str, str] | None = None,
	) -> None:
		super().__init__(path, media_type=media_type, headers=headers)
		self._release = release

	async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
		try:
			await super().__call__(scope, receive, send)
		finally:
			self._release()
