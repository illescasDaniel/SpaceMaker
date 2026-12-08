from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ArchiveLeases:
	"""Download-all archives in use. Every method expects the caller to hold ``_transfer_archive_lock``.

	``current`` is the newest archive; replaced ones go to ``stale`` and are deleted once no lease is out.
	The in-process lease count is authoritative: no OS-level "is it open" check.
	"""

	current: Path | None = None
	leases: dict[Path, int] = field(default_factory=dict)
	stale: set[Path] = field(default_factory=set)

	def publish(self, archive: Path) -> None:
		if self.current is not None:
			self.stale.add(self.current)
		self.current = archive
		self.leases[archive] = self.leases.get(archive, 0) + 1
		self.sweep()

	def release(self, archive: Path) -> None:
		count = self.leases.get(archive, 0)
		if count > 1:
			self.leases[archive] = count - 1
		else:
			self.leases.pop(archive, None)
		self.sweep()

	def sweep(self) -> None:
		for path in list(self.stale):
			if self.leases.get(path, 0) > 0:
				continue
			try:
				path.unlink(missing_ok=True)
			except OSError:
				continue  # PermissionError included: stays stale for a later sweep
			self.stale.discard(path)

	def clear(self) -> None:
		self.current = None
		self.leases.clear()
		self.stale.clear()
