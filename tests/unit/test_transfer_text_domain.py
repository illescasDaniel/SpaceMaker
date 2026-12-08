from __future__ import annotations

from datetime import datetime

import pytest

from spacemaker.domain.transfer_session import TransferItemKind, TransferOrigin, TransferSessionItem
from spacemaker.domain.transfer_text import (
	PREVIEW_CHARS,
	TransferTextError,
	find_text_duplicate,
	message_display_name,
	message_preview,
	validate_message_text,
)


EMOJI = chr(0x1F600)


def _item(name: str, digest: str, kind: TransferItemKind) -> TransferSessionItem:
	return TransferSessionItem("id-" + name, name, "/s/" + name, True, digest, kind, TransferOrigin.PHONE)


@pytest.mark.parametrize("text", ["", "   ", "\t\n\r \n"])
def test_given_blank_text_when_validate_then_text_required(text: str) -> None:
	# when / then
	with pytest.raises(TransferTextError) as raised:
		validate_message_text(text)
	assert raised.value.code == "text required"


@pytest.mark.parametrize("text", ["a\x00b", "a\x07b", "a\x1bb", "a\x7fb", "a\ud800b"])
def test_given_control_characters_when_validate_then_invalid_text(text: str) -> None:
	# when / then
	with pytest.raises(TransferTextError) as raised:
		validate_message_text(text)
	assert raised.value.code == "invalid text"


def test_given_tabs_and_line_breaks_when_validate_then_accepted() -> None:
	# when / then
	validate_message_text("a\tb\r\nc\nd")


def test_given_one_megabyte_text_when_validate_and_preview_then_accepted_and_truncated() -> None:
	# given
	text = "x" * 1_000_000

	# when
	validate_message_text(text)
	preview, truncated = message_preview(text)

	# then
	assert preview == "x" * PREVIEW_CHARS
	assert truncated is True


def test_given_astral_code_points_when_preview_then_counts_code_points() -> None:
	# given
	text = EMOJI * 200

	# when
	preview, truncated = message_preview(text)

	# then
	assert preview == text
	assert truncated is False
	assert message_preview(text + "a") == (text, True)


def test_given_short_text_when_preview_then_unchanged_and_not_truncated() -> None:
	# when / then
	assert message_preview("hello") == ("hello", False)


def test_given_local_time_when_display_name_then_message_hh_mm() -> None:
	# when / then
	assert message_display_name(datetime(2026, 12, 2, 15, 43)) == "Message 15-43.txt"


def test_given_text_and_file_with_same_hash_when_find_duplicate_then_only_text_matches() -> None:
	# given
	file_item = _item("a.txt", "h", TransferItemKind.FILE)
	text_item = _item("Message 10-00.txt", "h", TransferItemKind.TEXT)

	# when / then
	assert find_text_duplicate([file_item, text_item], "h") is text_item
	assert find_text_duplicate([file_item], "h") is None
	assert find_text_duplicate([text_item], "other") is None
