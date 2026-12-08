from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class TransferFileCopier(Protocol):
	"""Copy a staged transfer item to a reserved destination in chunks.

	Creates the destination's parent folder. Reports ``(bytes_done, bytes_total)`` after each chunk,
	checks ``should_cancel`` before each chunk, and removes the partial file on any failure or cancel.
	Raises the domain errors in ``spacemaker.domain.transfer_save``.
	"""

	def copy(
		self,
		source: str,
		destination: str,
		*,
		chunk_bytes: int,
		on_progress: Callable[[int, int], None],
		should_cancel: Callable[[], bool],
	) -> None: ...
