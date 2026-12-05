from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from spacemaker.application.transfer_session import StageTransferItem
from spacemaker.domain.transfer_session import (
	TransferIngestDisposition,
	TransferItemKind,
	TransferOrigin,
	TransferSessionItem,
)
from spacemaker.domain.transfer_text import (
	find_text_duplicate,
	message_display_name,
	message_preview,
	validate_message_text,
)
from spacemaker.ports.outbound.content_hasher import ContentHasher
from spacemaker.ports.outbound.filesystem import FileSystemPort


@dataclass(frozen=True, slots=True)
class TransferTextOutcome:
	disposition: TransferIngestDisposition
	item: TransferSessionItem


class StageTextMessage:
	"""Stage a pasted text message as a TEXT transfer item."""

	def __init__(self, filesystem: FileSystemPort, hasher: ContentHasher, stage: StageTransferItem) -> None:
		self._filesystem = filesystem
		self._hasher = hasher
		self._stage = stage

	def stage(
		self,
		staging_root: str,
		*,
		file_id: str,
		text: str,
		received_at: datetime,
		origin: TransferOrigin,
		existing: list[TransferSessionItem],
	) -> TransferTextOutcome:
		validate_message_text(text)
		temp_path = self._filesystem.make_temp_file(".txt")
		try:
			self._filesystem.write_text_file(temp_path, text)
			digest = self._hasher.sha256_file(temp_path)
			duplicate = find_text_duplicate(existing, digest)
			if duplicate is not None:
				return TransferTextOutcome(TransferIngestDisposition.SKIPPED_DUPLICATE, duplicate)
			outcome = self._stage.stage_file(
				staging_root,
				file_id=file_id,
				requested_name=message_display_name(received_at),
				temp_path=temp_path,
				origin=origin,
				existing=existing,
				kind=TransferItemKind.TEXT,
				content_hash=digest,
			)
		finally:
			self._filesystem.delete_file(temp_path)
		if outcome.item is None:
			raise RuntimeError("stage_file returned no item")
		preview, truncated = message_preview(text)
		item = replace(outcome.item, text_preview=preview, text_truncated=truncated)
		return TransferTextOutcome(outcome.disposition, item)
