from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from spacemaker.domain.transfer_session import (
	TransferIngestDisposition,
	TransferItemKind,
	TransferOrigin,
	TransferSessionItem,
	allocate_transfer_display_name,
	folder_zip_display_name,
	next_suffixed_display_name,
)
from spacemaker.domain.transfer_zip import FolderFileListing, TransferItemState
from spacemaker.ports.outbound.content_hasher import ContentHasher
from spacemaker.ports.outbound.filesystem import FileSystemPort


class EmptyTransferFolderError(ValueError):
	"""User selected a folder with zero files."""


EMPTY_TRANSFER_FOLDER_MESSAGE = "This folder has no files. Choose a folder that contains at least one file."


@dataclass(frozen=True, slots=True)
class TransferStageOutcome:
	disposition: TransferIngestDisposition
	item: TransferSessionItem | None
	listing: FolderFileListing | None = None  # the files to zip, for a newly staged PC folder


@dataclass(frozen=True, slots=True)
class SavedTransferDocument:
	"""Result of copying a transfer item into the save folder."""

	saved_path: str
	saved_name: str


class SaveTransferItemToDocuments:
	"""Copy a transfer file (staged or a PC original, which is only read) into the save root (collision-safe)."""

	def __init__(self, filesystem: FileSystemPort) -> None:
		self._filesystem = filesystem

	def reserve_destination(self, documents_root: str, display_name: str) -> str:
		"""Pick a free name in ``documents_root`` (never overwrites) and return its full path; copies nothing."""
		clean = display_name.strip()
		if not clean or "/" in clean.replace("\\", "/") or clean in {".", ".."}:
			raise ValueError("invalid display name")
		placeholder = str(Path(documents_root) / ".spacemaker-keep")
		self._filesystem.ensure_parent_directory(placeholder)
		Path(documents_root).mkdir(parents=True, exist_ok=True)
		taken: set[str] = set()
		while True:
			candidate = next_suffixed_display_name(clean, taken)
			dest = str(Path(documents_root) / candidate)
			if not self._filesystem.exists(dest):
				return dest
			taken.add(candidate)

	def save(
		self,
		*,
		source_path: str,
		display_name: str,
		documents_root: str,
	) -> SavedTransferDocument:
		if not self._filesystem.exists(source_path):
			raise FileNotFoundError("transfer item is no longer available")
		dest = self.reserve_destination(documents_root, display_name)
		self._filesystem.copy_file(source_path, dest)
		return SavedTransferDocument(saved_path=dest, saved_name=Path(dest).name)


class StageTransferItem:
	"""Turn an uploaded file, a PC file or a folder into a session item.

	A PC file stays where it is (``owned=False``, never copied, hashed or deleted). An upload is copied into
	ephemeral staging (``owned=True``). A folder becomes a ``PREPARING`` zip row; the zip itself is built
	by ``PrepareTransferZip``. Hashes are computed only when a name collides.
	"""

	def __init__(self, filesystem: FileSystemPort, hasher: ContentHasher) -> None:
		self._filesystem = filesystem
		self._hasher = hasher

	def _existing_hash(self, item: TransferSessionItem) -> str | None:
		"""Digest of an existing item for a collision check; zips are never hashed, a vanished file is ``None``."""
		if item.kind is TransferItemKind.FOLDER_ZIP or item.state is not TransferItemState.READY:
			return None
		try:
			return self._hasher.sha256_file(item.source_path)
		except OSError:
			return None

	def stage_file(
		self,
		staging_root: str,
		*,
		file_id: str,
		requested_name: str,
		temp_path: str,
		origin: TransferOrigin,
		existing: list[TransferSessionItem],
		kind: TransferItemKind = TransferItemKind.FILE,
		content_hash: str | None = None,
	) -> TransferStageOutcome:
		"""Copy an uploaded temp file into staging. ``temp_path`` is the upload's own temp file: it is deleted."""
		computed: dict[str, str] = {}

		def incoming_hash() -> str:
			if content_hash is not None:
				return content_hash
			if "digest" not in computed:
				computed["digest"] = self._hasher.sha256_file(temp_path)
			return computed["digest"]

		allocation = allocate_transfer_display_name(
			requested_name, incoming_hash, existing, hash_of=self._existing_hash
		)
		if allocation.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE:
			digest = incoming_hash()
			self._filesystem.delete_file(temp_path)
			match = next(
				item
				for item in existing
				if item.display_name == allocation.display_name
				and (item.content_hash or self._existing_hash(item)) == digest
			)
			return TransferStageOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, match)

		Path(staging_root).mkdir(parents=True, exist_ok=True)
		staged_path = str(Path(staging_root) / file_id)
		self._filesystem.ensure_parent_directory(staged_path)
		self._filesystem.copy_file(temp_path, staged_path)
		self._filesystem.delete_file(temp_path)
		item = TransferSessionItem(
			file_id=file_id,
			display_name=allocation.display_name,
			source_path=staged_path,
			owned=True,
			content_hash=content_hash if content_hash is not None else computed.get("digest"),
			kind=kind,
			origin=origin,
		)
		return TransferStageOutcome(TransferIngestDisposition.ADDED, item)

	def stage_in_place(
		self,
		*,
		file_id: str,
		source_path: str,
		origin: TransferOrigin,
		existing: list[TransferSessionItem],
	) -> TransferStageOutcome:
		"""Share a PC file where it is: no copy, no hash unless the name collides, nothing deleted (S1, S2)."""
		resolved = str(Path(source_path).expanduser().resolve())
		if not self._filesystem.exists(resolved):
			raise FileNotFoundError(resolved)
		for item in existing:
			if not item.owned and item.kind is TransferItemKind.FILE and item.source_path == resolved:
				return TransferStageOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, item)
		allocation = allocate_transfer_display_name(
			Path(resolved).name,
			lambda: self._hasher.sha256_file(resolved),
			existing,
			hash_of=self._existing_hash,
		)
		if allocation.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE:
			match = next(item for item in existing if item.display_name == allocation.display_name)
			return TransferStageOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, match)
		item = TransferSessionItem(
			file_id=file_id,
			display_name=allocation.display_name,
			source_path=resolved,
			owned=False,
			content_hash=None,
			kind=TransferItemKind.FILE,
			origin=origin,
		)
		return TransferStageOutcome(TransferIngestDisposition.ADDED, item)

	def stage_zip_placeholder(
		self,
		staging_root: str,
		*,
		file_id: str,
		requested_name: str,
		origin: TransferOrigin,
		existing: list[TransferSessionItem],
		folder_path: str | None = None,
		file_count: int | None = None,
		total_bytes: int | None = None,
	) -> TransferStageOutcome:
		"""A ``PREPARING`` zip row whose archive will be written to ``staging_root/file_id``.

		The same PC folder twice is one row; same-named zips get ``(2)`` (zips are never compared by content).
		"""
		if folder_path is not None:
			for item in existing:
				if item.kind is TransferItemKind.FOLDER_ZIP and item.folder_path == folder_path:
					return TransferStageOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, item)
		taken = {item.display_name for item in existing}
		item = TransferSessionItem(
			file_id=file_id,
			display_name=next_suffixed_display_name(requested_name, taken),
			source_path=str(Path(staging_root) / file_id),
			owned=True,
			content_hash=None,
			kind=TransferItemKind.FOLDER_ZIP,
			origin=origin,
			state=TransferItemState.PREPARING,
			folder_path=folder_path,
			file_count=file_count,
			total_bytes=total_bytes,
		)
		return TransferStageOutcome(TransferIngestDisposition.ADDED, item)

	def stage_folder_as_zip(
		self,
		staging_root: str,
		*,
		file_id: str,
		folder_path: str,
		origin: TransferOrigin,
		existing: list[TransferSessionItem],
	) -> TransferStageOutcome:
		"""A ``PREPARING`` zip row for a PC folder; raises when the folder holds no regular file.

		The folder is listed once (the outcome carries the listing for the zip build); a folder that is
		already in the session is recognised by its path before anything is listed.
		"""
		root = str(Path(folder_path).expanduser().resolve())
		for item in existing:
			if item.kind is TransferItemKind.FOLDER_ZIP and item.folder_path == root:
				return TransferStageOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, item)
		listing = self._filesystem.list_folder_regular_files(root)
		if not listing.entries:
			raise EmptyTransferFolderError(EMPTY_TRANSFER_FOLDER_MESSAGE)
		outcome = self.stage_zip_placeholder(
			staging_root,
			file_id=file_id,
			requested_name=folder_zip_display_name(Path(root).name),
			origin=origin,
			existing=existing,
			folder_path=root,
			file_count=len(listing.entries),
			total_bytes=listing.total_bytes,
		)
		return TransferStageOutcome(outcome.disposition, outcome.item, listing)
