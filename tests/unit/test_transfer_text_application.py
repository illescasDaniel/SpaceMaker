from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

import pytest
from tests.unit.fakes import FakeFileSystem

from spacemaker.application.transfer_session import StageTransferItem
from spacemaker.application.transfer_text import StageTextMessage, TransferTextOutcome
from spacemaker.domain.transfer_session import (
	TransferIngestDisposition,
	TransferItemKind,
	TransferOrigin,
	TransferSessionItem,
)
from spacemaker.domain.transfer_text import TransferTextError


class _Hasher:
	def __init__(self, fs: FakeFileSystem) -> None:
		self._fs = fs

	def sha256_file(self, path: str) -> str:
		return hashlib.sha256(self._fs.texts[path].encode("utf-8")).hexdigest()


def _digest(text: str) -> str:
	return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _build() -> tuple[StageTextMessage, FakeFileSystem]:
	fs = FakeFileSystem()
	hasher = _Hasher(fs)
	return StageTextMessage(fs, hasher, StageTransferItem(fs, hasher)), fs  # type: ignore[arg-type]


def _stage(
	use_case: StageTextMessage, root: Path, text: str, existing: list[TransferSessionItem]
) -> TransferTextOutcome:
	return use_case.stage(
		str(root),
		file_id="new",
		text=text,
		received_at=datetime(2026, 12, 2, 15, 43),
		origin=TransferOrigin.PHONE,
		existing=existing,
	)


def test_given_text_when_stage_then_added_text_item_with_preview_and_temp_removed(tmp_path: Path) -> None:
	# given
	use_case, fs = _build()

	# when
	outcome = _stage(use_case, tmp_path, "hello", [])

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	assert outcome.item.kind is TransferItemKind.TEXT
	assert outcome.item.display_name == "Message 15-43.txt"
	assert outcome.item.content_hash == _digest("hello")
	assert outcome.item.text_preview == "hello"
	assert outcome.item.text_truncated is False
	assert fs.texts[outcome.item.source_path] == "hello"
	assert not any(path in fs.files for path in fs.temp_files_created)


def test_given_one_megabyte_text_when_stage_then_stored_whole_and_preview_truncated(tmp_path: Path) -> None:
	# given
	use_case, fs = _build()
	text = "y" * 1_000_000

	# when
	outcome = _stage(use_case, tmp_path, text, [])

	# then
	assert fs.files[outcome.item.source_path] == 1_000_000
	assert outcome.item.text_preview == "y" * 200
	assert outcome.item.text_truncated is True


@pytest.mark.parametrize(("text", "code"), [("  \n", "text required"), ("a\x00", "invalid text")])
def test_given_invalid_text_when_stage_then_error_and_nothing_written(tmp_path: Path, text: str, code: str) -> None:
	# given
	use_case, fs = _build()

	# when / then
	with pytest.raises(TransferTextError) as raised:
		_stage(use_case, tmp_path, text, [])
	assert raised.value.code == code
	assert fs.temp_files_created == []
	assert fs.texts == {}


def test_given_existing_text_with_same_hash_when_stage_then_skipped_duplicate_and_temp_removed(tmp_path: Path) -> None:
	# given
	use_case, fs = _build()
	existing = TransferSessionItem(
		"old", "Message 09-00.txt", "/s/old", True, _digest("hello"), TransferItemKind.TEXT, TransferOrigin.PHONE
	)

	# when
	outcome = _stage(use_case, tmp_path, "hello", [existing])

	# then
	assert outcome.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert outcome.item is existing
	assert not any(path in fs.files for path in fs.temp_files_created)
	assert not any(path.startswith(str(tmp_path)) for path in fs.files)


def test_given_same_minute_name_taken_when_stage_then_suffixed_display_name(tmp_path: Path) -> None:
	# given
	use_case, _ = _build()
	existing = TransferSessionItem(
		"old", "Message 15-43.txt", "/s/old", True, _digest("first"), TransferItemKind.TEXT, TransferOrigin.PHONE
	)

	# when
	outcome = _stage(use_case, tmp_path, "second", [existing])

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	assert outcome.item.display_name == "Message 15-43 (2).txt"
