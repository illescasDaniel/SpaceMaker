from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from datetime import datetime

from spacemaker.domain.transfer_session import TransferItemKind, TransferSessionItem


PREVIEW_CHARS = 200


class TransferTextError(ValueError):
	"""Message text rejected; ``code`` is "text required" or "invalid text"."""

	def __init__(self, code: str) -> None:
		super().__init__(code)
		self.code = code


def validate_message_text(text: str) -> None:
	"""Blank after strip -> "text required"; control char other than tab, LF, CR, or unpaired surrogate -> "invalid text"."""
	if not text.strip():
		raise TransferTextError("text required")
	for char in text:
		category = unicodedata.category(char)
		if category == "Cs" or (category == "Cc" and char not in "\t\n\r"):
			raise TransferTextError("invalid text")


def message_preview(text: str) -> tuple[str, bool]:
	"""First 200 Unicode code points; truncated when longer."""
	return text[:PREVIEW_CHARS], len(text) > PREVIEW_CHARS


def message_display_name(received_at: datetime) -> str:
	"""Display name "Message HH-MM.txt" from local time."""
	return f"Message {received_at:%H-%M}.txt"


def find_text_duplicate(existing: Sequence[TransferSessionItem], content_hash: str) -> TransferSessionItem | None:
	"""First existing item with kind TEXT and equal content_hash."""
	return next(
		(item for item in existing if item.kind is TransferItemKind.TEXT and item.content_hash == content_hash), None
	)
