from __future__ import annotations

import time
from pathlib import Path

import pytest

from spacemaker.bootstrap.services import AppServices
from spacemaker.domain.app_module import AppModule
from spacemaker.domain.transfer_save import TransferSaveFolderMissingError, TransferSaveState
from spacemaker.domain.transfer_session import TransferOrigin


def _wait_for_state(services: AppServices, file_id: str, state: TransferSaveState, timeout_s: float = 5.0) -> None:
	deadline = time.monotonic() + timeout_s
	while time.monotonic() < deadline:
		row = services.transfer_auto_save.progress_of(file_id)
		if row is not None and row.state is state:
			return
		time.sleep(0.01)
	raise AssertionError(f"{file_id} never reached {state}")


def _services_with_docs(tmp_path: Path) -> tuple[AppServices, Path]:
	services = AppServices(port=8765, bind_host="127.0.0.1")
	docs = tmp_path / "Documents" / "SpaceMaker"
	docs.mkdir(parents=True)
	services._documents_receive_root = str(docs)
	return services, docs


def _upload(services: AppServices, tmp_path: Path, name: str, origin: TransferOrigin):
	services.enter_module(AppModule.TRANSFERS)
	token = services._transfer_session_token
	temp = tmp_path / name
	temp.write_text(f"content of {name}", encoding="utf-8")
	item = services.handle_transfer_upload_file(token, requested_name=name, temp_path=str(temp), origin=origin)
	assert item is not None
	return item


def test_given_phone_upload_and_switch_on_when_received_then_saved_to_folder(tmp_path: Path) -> None:  # S1
	# given
	services, docs = _services_with_docs(tmp_path)
	try:
		# when
		item = _upload(services, tmp_path, "holiday.jpg", TransferOrigin.PHONE)
		# then
		_wait_for_state(services, item.file_id, TransferSaveState.SAVED)
		assert (docs / "holiday.jpg").read_text(encoding="utf-8") == "content of holiday.jpg"
		snap = services._transfer_save_snapshot()
		items = snap["items"]
		assert isinstance(items, dict)
		row = items[item.file_id]
		assert isinstance(row, dict)
		assert row["saved"] is True
		assert snap["auto_download"] is True
	finally:
		services.shutdown()


def test_given_pc_upload_when_received_then_never_auto_saved(tmp_path: Path) -> None:  # S3
	# given
	services, docs = _services_with_docs(tmp_path)
	try:
		# when
		item = _upload(services, tmp_path, "mine.txt", TransferOrigin.PC)
		# then
		assert services.transfer_auto_save.progress_of(item.file_id) is None
		assert not (docs / "mine.txt").exists()
	finally:
		services.shutdown()


def test_given_switch_off_when_phone_upload_then_waiting_until_save_waiting(tmp_path: Path) -> None:  # S2, S4
	# given
	services, docs = _services_with_docs(tmp_path)
	try:
		services.transfer_save_folder.set_auto_download(False)
		# when
		item = _upload(services, tmp_path, "a.pdf", TransferOrigin.PHONE)
		# then
		assert services.transfer_auto_save.waiting_ids() == [item.file_id]
		assert not (docs / "a.pdf").exists()
		# when the user answers Yes to the dialog
		services.transfer_auto_save.save_waiting()
		_wait_for_state(services, item.file_id, TransferSaveState.SAVED)
		assert (docs / "a.pdf").exists()
	finally:
		services.shutdown()


def test_given_pc_item_when_download_then_saved_to_folder_and_path_returned(tmp_path: Path) -> None:  # S3
	# given
	services, docs = _services_with_docs(tmp_path)
	try:
		item = _upload(services, tmp_path, "report.txt", TransferOrigin.PC)
		# when
		saved = services.save_transfer_item_to_documents(item.file_id)
		# then
		assert saved["saved_path"] == str(docs / "report.txt")
		assert saved["saved_name"] == "report.txt"
	finally:
		services.shutdown()


def test_given_folder_missing_when_open_folder_then_f8(tmp_path: Path) -> None:  # S13
	# given
	services = AppServices(port=8765, bind_host="127.0.0.1")
	services._documents_receive_root = str(tmp_path / "does-not-exist")
	try:
		# when / then
		with pytest.raises(TransferSaveFolderMissingError):
			services.open_transfer_save_folder()
	finally:
		services.shutdown()


def test_given_custom_folder_when_download_then_file_goes_to_custom_folder(tmp_path: Path) -> None:  # S5
	# given
	services, _ = _services_with_docs(tmp_path)
	custom = tmp_path / "Received"
	custom.mkdir()
	try:
		services.transfer_save_folder.set_folder(str(custom))
		item = _upload(services, tmp_path, "notes.txt", TransferOrigin.PC)
		# when
		saved = services.save_transfer_item_to_documents(item.file_id)
		# then
		assert saved["saved_path"] == str(custom / "notes.txt")
	finally:
		services.shutdown()


def _saved_flag(services: AppServices, file_id: str) -> object:
	items = services._transfer_save_snapshot()["items"]
	assert isinstance(items, dict)
	row = items[file_id]
	assert isinstance(row, dict)
	return row["saved"]


def test_given_saved_file_deleted_when_snapshot_then_saved_is_false(tmp_path: Path) -> None:  # review G13
	# given
	services, docs = _services_with_docs(tmp_path)
	try:
		item = _upload(services, tmp_path, "holiday.jpg", TransferOrigin.PHONE)
		_wait_for_state(services, item.file_id, TransferSaveState.SAVED)
		assert _saved_flag(services, item.file_id) is True
		# when
		(docs / "holiday.jpg").unlink()
		# then
		assert _saved_flag(services, item.file_id) is False
	finally:
		services.shutdown()


def test_given_save_folder_changed_when_snapshot_then_saved_is_false(tmp_path: Path) -> None:  # review G13
	# given
	services, docs = _services_with_docs(tmp_path)
	custom = tmp_path / "Received"
	custom.mkdir()
	try:
		item = _upload(services, tmp_path, "holiday.jpg", TransferOrigin.PHONE)
		_wait_for_state(services, item.file_id, TransferSaveState.SAVED)
		assert (docs / "holiday.jpg").exists()
		# when
		services.transfer_save_folder.set_folder(str(custom))
		# then
		assert _saved_flag(services, item.file_id) is False
	finally:
		services.shutdown()
