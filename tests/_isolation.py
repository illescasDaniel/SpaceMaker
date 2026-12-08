"""Helpers for the real-Documents leak guard in ``conftest.py``."""

from __future__ import annotations

import os
from pathlib import Path


Listing = dict[str, tuple[int, int]]

_walk = os.walk


def snapshot(root: Path) -> Listing:
	"""Relative path -> (size, mtime_ns) of everything under ``root``.

	Uses ``lstat`` and skips entries that vanish or cannot be read, so a dangling symlink or a file removed
	mid-walk never raises.
	"""
	listing: Listing = {}
	for dirpath, dirnames, filenames in _walk(root):
		for name in sorted(dirnames + filenames):
			path = Path(dirpath) / name
			try:
				stat = os.lstat(path)
			except OSError:
				continue
			listing[str(path.relative_to(root))] = (stat.st_size, stat.st_mtime_ns)
	return listing


def changed_entries(before: Listing, after: Listing) -> list[str]:
	return sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
