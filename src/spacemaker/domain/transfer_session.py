from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from spacemaker.domain.transfer_zip import TransferFailure, TransferItemState


class TransferItemKind(StrEnum):
	FILE = "file"
	FOLDER_ZIP = "folder_zip"
	TEXT = "text"


class TransferOrigin(StrEnum):
	PC = "pc"
	PHONE = "phone"


class TransferIngestDisposition(StrEnum):
	ADDED = "added"
	SKIPPED_DUPLICATE = "skipped_duplicate"


@dataclass(frozen=True, slots=True)
class TransferSessionItem:
	file_id: str
	display_name: str
	source_path: str  # where the bytes are read from
	owned: bool  # True: a file in session staging (deleted with the session); False: the user's file, never touched
	content_hash: str | None  # computed only on a name collision (always set for messages)
	kind: TransferItemKind
	origin: TransferOrigin
	text_preview: str | None = None
	text_truncated: bool = False
	state: TransferItemState = TransferItemState.READY
	failure: TransferFailure | None = None
	# The PC folder a zip is built from (deduped by it, shown as "shared from"); ``None`` for everything else.
	folder_path: str | None = None
	# Counted when the folder is listed (add or retry), for the PC's "N files, zipped when added" line; zips only.
	file_count: int | None = None
	total_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class TransferNameAllocation:
	disposition: TransferIngestDisposition
	display_name: str


def folder_zip_display_name(folder_name: str) -> str:
	"""Display name for a folder staged as a single zip row."""
	base = PurePosixPath(folder_name.replace("\\", "/")).name.strip()
	if not base:
		raise ValueError("invalid folder name")
	if base.lower().endswith(".zip"):
		return base
	return f"{base}.zip"


def split_filename_stem_suffix(name: str) -> tuple[str, str]:
	"""Split before the final extension: report.pdf → (report, .pdf)."""
	pure = PurePosixPath(name)
	if pure.suffix:
		return pure.stem, pure.suffix
	return name, ""


def next_suffixed_display_name(requested_name: str, taken: set[str]) -> str:
	"""Return requested_name if free; otherwise name (2).ext, name (3).ext, …"""
	if requested_name not in taken:
		return requested_name
	stem, suffix = split_filename_stem_suffix(requested_name)
	n = 2
	while True:
		candidate = f"{stem} ({n}){suffix}"
		if candidate not in taken:
			return candidate
		n += 1


def allocate_transfer_display_name(
	requested_name: str,
	content_hash: str | Callable[[], str],
	existing: Sequence[TransferSessionItem],
	*,
	hash_of: Callable[[TransferSessionItem], str | None] | None = None,
) -> TransferNameAllocation:
	"""Resolve collisions: same name+hash → skip; same name+different hash → suffix.

	Hashes are lazy: nothing is hashed unless an existing item has the same name. ``content_hash`` may be
	the digest or a function that computes it; an existing item's digest is its ``content_hash`` or,
	when unset, ``hash_of(item)``. A digest that cannot be computed (``None``) counts as different.
	"""
	clean = requested_name.strip()
	if not clean or "/" in clean.replace("\\", "/") or clean in {".", ".."}:
		raise ValueError("invalid display name")
	incoming: str | None = content_hash if isinstance(content_hash, str) else None
	compute = None if isinstance(content_hash, str) else content_hash
	for item in existing:
		if item.display_name != clean:
			continue
		if incoming is None and compute is not None:
			incoming = compute()
		other = item.content_hash
		if other is None and hash_of is not None:
			other = hash_of(item)
		if other is not None and other == incoming:
			return TransferNameAllocation(TransferIngestDisposition.SKIPPED_DUPLICATE, clean)
	taken = {item.display_name for item in existing}
	return TransferNameAllocation(
		TransferIngestDisposition.ADDED,
		next_suffixed_display_name(clean, taken),
	)


def effective_transfer_state(item: TransferSessionItem, source_exists: bool) -> TransferItemState:
	"""The state to show now: a ready item whose file is gone is ``UNAVAILABLE`` (F1); recovers by itself."""
	if item.state is TransferItemState.READY and not source_exists:
		return TransferItemState.UNAVAILABLE
	return item.state
