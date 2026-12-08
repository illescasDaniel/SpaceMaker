from __future__ import annotations

from pathlib import Path


def count_shareable_files_in_root(path: Path) -> int:
	"""Count regular files under a share root (file itself or directory tree)."""
	resolved = path.expanduser().resolve()
	if not resolved.exists():
		return 0
	if resolved.is_file():
		return 1
	if resolved.is_dir():
		return sum(1 for child in resolved.rglob("*") if child.is_file())
	return 0
