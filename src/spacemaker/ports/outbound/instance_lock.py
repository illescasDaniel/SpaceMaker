from __future__ import annotations

from typing import Protocol


class InstanceLock(Protocol):
	"""Cross-process single-instance guard, held until the process exits."""

	@property
	def location(self) -> str:
		"""Human-readable lock identity for messages (for example the lock file path)."""
		...

	def try_acquire(self) -> bool:
		"""Take the lock without blocking; False when another process holds it. Idempotent once held."""
		...
