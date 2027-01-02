"""Transfers, saving on the PC: auto-download, manual save, progress, cancel, the save folder and its settings."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from api import Transfers, enter, files_under, go_home, need_free_space, ok, snapshot, sparse_file, wait_for
from servers import client


def test_given_auto_download_on_when_phone_sends_then_saved_in_folder(transfers: Transfers) -> None:
	# when
	(result,) = transfers.upload(("n.txt", b"keep"))
	item = transfers.wait_save(result["id"], "saved")
	# then
	assert item == {"state": "saved", "bytes_done": 4, "bytes_total": 4, "failure": None, "saved": True}
	assert files_under(transfers.saves) == {"n.txt": b"keep"}
	assert snapshot(transfers.server)["transfer_save"]["folder"] == str(transfers.saves)


def test_given_message_and_folder_from_phone_when_ready_then_both_saved(transfers: Transfers) -> None:
	# when
	message = ok(transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": "note"}))
	(folder,) = ok(transfers.upload_folder("F", ("F/x.txt", b"x")))["files"]
	transfers.wait_save(message["id"], "saved")
	transfers.wait_save(folder["id"], "saved")
	# then
	assert set(files_under(transfers.saves)) == {message["name"], "F.zip"}


def test_given_pc_items_when_added_then_not_auto_saved(transfers: Transfers) -> None:
	# when
	transfers.add(transfers.source("pc.txt"))
	(result,) = transfers.upload(("phone.txt", b"p"))
	transfers.wait_save(result["id"], "saved")
	# then
	assert set(files_under(transfers.saves)) == {"phone.txt"}


def test_given_auto_download_off_when_phone_sends_then_waiting_until_save_waiting(transfers: Transfers) -> None:
	# given
	transfers.auto_download(False)
	(result,) = transfers.upload(("n.txt", b"keep"))
	state = snapshot(transfers.server)["transfer_save"]
	assert state["auto_download"] is False
	assert state["waiting"] == [result["id"]]
	assert files_under(transfers.saves) == {}
	# when
	ok(transfers.pc.post("/api/transfer/save-waiting"))
	transfers.wait_save(result["id"], "saved")
	# then
	assert snapshot(transfers.server)["transfer_save"]["waiting"] == []
	assert files_under(transfers.saves) == {"n.txt": b"keep"}


def test_given_saved_item_when_saved_again_then_same_file_and_new_copy_only_when_deleted(
	transfers: Transfers,
) -> None:
	# given
	(result,) = transfers.upload(("n.txt", b"keep"))
	transfers.wait_save(result["id"], "saved")
	# when
	again = ok(transfers.pc.post("/api/transfer/save", json={"file_id": result["id"]}))
	# then
	assert again["saved_name"] == "n.txt"
	assert again["saved_path"] == str(transfers.saves / "n.txt")
	assert set(files_under(transfers.saves)) == {"n.txt"}
	(transfers.saves / "n.txt").unlink()
	assert (transfers.save_of(result["id"]) or {})["saved"] is False
	ok(transfers.pc.post("/api/transfer/save", json={"file_id": result["id"]}))
	assert files_under(transfers.saves) == {"n.txt": b"keep"}
	assert (transfers.save_of(result["id"]) or {})["saved"] is True


def test_given_name_taken_in_folder_when_saved_then_suffix_and_nothing_overwritten(transfers: Transfers) -> None:
	# given
	(transfers.saves / "n.txt").write_bytes(b"someone else's")
	# when
	(result,) = transfers.upload(("n.txt", b"keep"))
	transfers.wait_save(result["id"], "saved")
	# then
	assert files_under(transfers.saves) == {"n.txt": b"someone else's", "n (2).txt": b"keep"}


def test_given_pc_file_when_saved_then_copy_and_original_untouched(transfers: Transfers) -> None:
	# given
	source = transfers.source("pc.txt", b"original")
	transfers.add(source)
	# when
	saved = ok(transfers.pc.post("/api/transfer/save", json={"file_id": transfers.rows()[0]["id"]}))
	# then
	assert saved["saved_name"] == "pc.txt"
	assert saved["saved_path_display"]
	assert files_under(transfers.saves) == {"pc.txt": b"original"}
	assert source.read_bytes() == b"original"


def test_given_bad_save_requests_when_sent_then_400_404_403(transfers: Transfers) -> None:
	# given
	source = transfers.source("pc.txt")
	transfers.add(source)
	file_id = transfers.rows()[0]["id"]
	# then
	assert transfers.pc.post("/api/transfer/save", json={"file_id": " "}).status_code == 400
	assert transfers.pc.post("/api/transfer/save", json={"file_id": "nothing"}).status_code == 404
	source.unlink()
	assert transfers.pc.post("/api/transfer/save", json={"file_id": file_id}).status_code == 404
	transfers.end()
	assert transfers.pc.post("/api/transfer/save", json={"file_id": file_id}).status_code == 403


def test_given_folder_that_cannot_be_written_when_saved_then_409_and_failed(transfers: Transfers) -> None:
	# given: a save folder that is a file
	blocker = transfers.source("blocker")
	ok(transfers.pc.put("/api/transfer/save-settings", json={"folder": str(blocker)}))
	transfers.add(transfers.source("pc.txt"))
	file_id = transfers.rows()[0]["id"]
	# when
	answer = transfers.pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert answer.status_code == 409
	assert answer.json()["detail"]["message"] == "Not saved"
	assert answer.json()["detail"]["failure"] in (None, "F1")
	item = transfers.save_of(file_id) or {}
	assert (item["state"], item["saved"]) == ("failed", False)


def test_given_save_settings_when_folder_set_then_absolute_only_and_empty_restores_default(
	transfers: Transfers,
) -> None:
	# given
	default = snapshot(transfers.server)["documents_receive_root"]
	assert default == str(transfers.server.documents / "SpaceMaker")
	# when
	relative = transfers.pc.put("/api/transfer/save-settings", json={"folder": "some/where"})
	# then
	assert relative.status_code == 400
	assert relative.json() == {"detail": "save folder must be an absolute path"}
	assert snapshot(transfers.server)["transfer_save"]["folder"] == str(transfers.saves)
	assert ok(transfers.pc.put("/api/transfer/save-settings", json={"folder": ""})) == {"ok": True}
	assert snapshot(transfers.server)["transfer_save"]["folder"] == default


def test_given_settings_when_session_left_and_entered_then_kept(transfers: Transfers) -> None:
	# given
	transfers.auto_download(False)
	ok(transfers.pc.post("/api/transfer/upload-policy", json={"policy": "pc_only"}))
	# when
	go_home(transfers.server)
	state = enter(transfers.server, "transfers")
	# then
	assert state["transfer_save"]["auto_download"] is False
	assert state["transfer_save"]["folder"] == str(transfers.saves)
	assert state["transfer_upload_policy"] == "pc_only"


def test_given_save_folder_when_opened_then_file_manager_gets_it_and_missing_is_f8(transfers: Transfers) -> None:
	# when
	assert ok(transfers.pc.post("/api/transfer/open-folder")) == {"ok": True}
	# then
	log = transfers.server.opened_log
	wait_for(lambda: log.is_file() and str(transfers.saves) in log.read_text(), "the file manager")
	transfers.saves.rmdir()
	missing = transfers.pc.post("/api/transfer/open-folder")
	assert (missing.status_code, missing.json()["detail"]) == (
		404,
		{"message": "Save folder not found", "failure": "F8"},
	)


def test_given_item_when_opened_then_only_a_saved_one_else_f3(transfers: Transfers) -> None:
	# given
	transfers.auto_download(False)
	(result,) = transfers.upload(("open-me.txt", b"o"))
	unsaved = transfers.pc.post("/api/transfer/open-file", json={"file_id": result["id"]})
	assert (unsaved.status_code, unsaved.json()["detail"]) == (409, {"message": "Could not open", "failure": "F3"})
	ok(transfers.pc.post("/api/transfer/save", json={"file_id": result["id"]}))
	# when
	opened = transfers.pc.post("/api/transfer/open-file", json={"file_id": result["id"]})
	# then
	assert ok(opened) == {"ok": True}
	log = transfers.server.opened_log
	wait_for(lambda: log.is_file() and "open-me.txt" in log.read_text(), "the application")


def test_given_saves_of_large_files_when_cancelled_then_two_run_third_queued_and_no_partial_file(
	transfers: Transfers,
) -> None:
	# given: three files that take seconds to copy
	need_free_space(transfers.saves, 6 << 30)
	for number in range(3):
		transfers.add(sparse_file(transfers.sources / f"big{number}.bin", (2 << 30) + number))
	ids = [row["id"] for row in transfers.rows()]

	def save(file_id: str) -> int:
		with client(transfers.server.loopback_url) as pc:
			return pc.post("/api/transfer/save", json={"file_id": file_id}).status_code

	with ThreadPoolExecutor(max_workers=3) as pool:
		# when
		running = [pool.submit(save, file_id) for file_id in ids[:2]]
		for file_id in ids[:2]:
			item = transfers.wait_save(file_id, "saving")
			assert 0 <= item["bytes_done"] < item["bytes_total"]
		queued = pool.submit(save, ids[2])
		transfers.wait_save(ids[2], "queued")
		ok(transfers.pc.post("/api/transfer/cancel-save", json={"file_id": ids[2]}))
		cancelled_queued = queued.result(timeout=10)
		for file_id in ids[:2]:
			ok(transfers.pc.post("/api/transfer/cancel-save", json={"file_id": file_id}))
		statuses = [future.result(timeout=10) for future in running]
	# then
	assert [*statuses, cancelled_queued] == [409, 409, 409]
	for file_id in ids:
		assert transfers.wait_save(file_id, "cancelled")["saved"] is False
	assert files_under(transfers.saves) == {}


def test_given_no_save_when_cancelled_then_ok_and_nothing_happens(transfers: Transfers) -> None:
	assert ok(transfers.pc.post("/api/transfer/cancel-save", json={"file_id": "nothing"})) == {"ok": True}
