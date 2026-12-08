from __future__ import annotations

from spacemaker.domain.transfer_save import (
	COPY_CHUNK_BYTES,
	MAX_CONCURRENT_SAVES,
	PROGRESS_MIN_INTERVAL_MS,
	is_absolute_save_folder,
	is_auto_save_candidate,
	is_inside_folder,
)
from spacemaker.domain.transfer_session import TransferOrigin


def test_given_phone_origin_when_auto_save_candidate_then_true() -> None:
	# given / when / then
	assert is_auto_save_candidate(TransferOrigin.PHONE) is True


def test_given_pc_origin_when_auto_save_candidate_then_false() -> None:
	# given / when / then
	assert is_auto_save_candidate(TransferOrigin.PC) is False


def test_given_limits_when_read_then_match_architecture() -> None:
	# given / when / then
	assert MAX_CONCURRENT_SAVES == 2
	assert COPY_CHUNK_BYTES == 1024 * 1024
	assert PROGRESS_MIN_INTERVAL_MS == 250


def test_given_file_inside_folder_when_is_inside_then_true() -> None:
	# given / when / then
	assert is_inside_folder("/home/u/Documents/SpaceMaker/holiday.jpg", "/home/u/Documents/SpaceMaker") is True


def test_given_sibling_folder_with_shared_prefix_when_is_inside_then_false() -> None:
	# given / when / then (S16: a prefix match is not containment)
	assert is_inside_folder("/home/u/Documents/SpaceMakerOther/x.jpg", "/home/u/Documents/SpaceMaker") is False


def test_given_parent_traversal_when_is_inside_then_false() -> None:
	# given / when / then (S16)
	assert is_inside_folder("/home/u/Documents/SpaceMaker/../secret.txt", "/home/u/Documents/SpaceMaker") is False


def test_given_folder_itself_when_is_inside_then_false() -> None:
	# given / when / then
	assert is_inside_folder("/home/u/Documents/SpaceMaker", "/home/u/Documents/SpaceMaker") is False


def test_given_relative_path_when_absolute_save_folder_then_false() -> None:
	# given / when / then
	assert is_absolute_save_folder("Documents/SpaceMaker") is False
	assert is_absolute_save_folder("/home/u/Documents/SpaceMaker") is True
