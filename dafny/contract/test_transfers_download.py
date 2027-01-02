"""Transfers, what gets out of the list: downloads, ranges, Download all, zip states, retry, remove and QR."""

from __future__ import annotations

import shutil

from api import Transfers, disposition_name, need_free_space, ok, sparse_file, wait_for, zip_entries


def _add_one(transfers: Transfers, name: str, content: bytes) -> str:
	transfers.add(transfers.source(name, content))
	return transfers.rows()[-1]["id"]


def test_given_file_when_downloaded_then_attachment_with_its_name_and_length(transfers: Transfers) -> None:
	for name in ("plain.bin", "año (1) 写真.jpg", 'quo"te.txt'):
		# given
		file_id = _add_one(transfers, name, name.encode())
		# when
		answer = transfers.download(file_id)
		# then
		assert answer.status_code == 200
		assert answer.content == name.encode()
		assert answer.headers["content-length"] == str(len(name.encode()))
		assert disposition_name(answer) == name.replace('"', "")
		answer.headers["content-disposition"].encode("ascii")


def test_given_file_when_range_asked_then_206_with_that_part(transfers: Transfers) -> None:
	# given
	file_id = _add_one(transfers, "ten.bin", b"0123456789")
	assert transfers.download(file_id).headers["accept-ranges"] == "bytes"
	for asked, content_range, part in (
		("bytes=2-5", "bytes 2-5/10", b"2345"),
		("bytes=7-", "bytes 7-9/10", b"789"),
		("bytes=-3", "bytes 7-9/10", b"789"),
		("bytes=4-400", "bytes 4-9/10", b"456789"),
	):
		# when
		answer = transfers.download(file_id, Range=asked)
		# then
		assert (answer.status_code, answer.headers["content-range"], answer.content) == (206, content_range, part)
		assert answer.headers["content-length"] == str(len(part))
	assert transfers.download(file_id, Range="bytes=100-").status_code == 416


def test_given_bad_download_requests_when_sent_then_400_or_404(transfers: Transfers) -> None:
	# given
	_add_one(transfers, "a.txt", b"a")
	# then
	missing = transfers.phone.get(f"/api/transfer/download?t={transfers.token}")
	assert (missing.status_code, missing.json()) == (400, {"detail": "file_id required"})
	unknown = transfers.download("nothing")
	assert (unknown.status_code, unknown.json()) == (404, {"detail": "file not found"})
	assert transfers.download("../../etc/passwd").status_code == 404
	assert transfers.phone.get("/api/transfer/download?t=wrong&file_id=x").status_code == 404


def test_given_source_deleted_when_listed_then_unavailable_410_and_removable(transfers: Transfers) -> None:
	# given
	source = transfers.source("gone.txt")
	transfers.add(source)
	file_id = transfers.rows()[0]["id"]
	# when
	source.unlink()
	# then
	row = transfers.row(file_id)
	assert (row["state"], row["failure"]) == ("unavailable", "source_missing")
	answer = transfers.download(file_id)
	assert (answer.status_code, answer.json()) == (410, {"detail": "unavailable"})
	source.write_bytes(b"back")
	assert transfers.row(file_id)["state"] == "ready"
	source.unlink()
	state = ok(transfers.pc.post("/api/transfer/remove", json={"file_id": file_id}))
	assert state["transfers_session"]["items"] == []


def test_given_ready_or_unknown_row_when_removed_or_retried_then_409_or_404(transfers: Transfers) -> None:
	# given
	file_id = _add_one(transfers, "a.txt", b"a")
	for action in ("remove", "retry"):
		# then
		assert transfers.pc.post(f"/api/transfer/{action}", json={"file_id": file_id}).status_code == 409
		assert transfers.pc.post(f"/api/transfer/{action}", json={"file_id": "nothing"}).status_code == 404


def test_given_folder_larger_than_the_disk_when_added_then_failed_no_space_and_retry_works(
	transfers: Transfers,
) -> None:
	# given: a sparse file that no disk here can hold
	huge = sparse_file(transfers.sources / "Big" / "huge.bin", shutil.disk_usage(transfers.sources).free + (1 << 40))
	transfers.add(huge.parent)
	# when
	row = transfers.wait_state("Big.zip", "failed")
	# then
	assert row["failure"] == "no_space"
	assert row["failure_detail"].startswith("Not enough free disk space")
	(phone_row,) = ok(transfers.phone.get(f"/api/transfer/session?t={transfers.token}"))["files"]
	assert "failure_detail" not in phone_row
	answer = transfers.download(row["id"])
	assert (answer.status_code, answer.json()) == (410, {"detail": "unavailable"})
	huge.write_bytes(b"small now")
	ok(transfers.pc.post("/api/transfer/retry", json={"file_id": row["id"]}))
	ready = transfers.wait_state("Big.zip", "ready")
	assert "failure" not in ready
	assert zip_entries(transfers.download(row["id"]).content) == {"huge.bin": b"small now"}


def test_given_failed_zip_when_removed_then_row_gone(transfers: Transfers) -> None:
	# given
	huge = sparse_file(transfers.sources / "Big" / "huge.bin", shutil.disk_usage(transfers.sources).free + (1 << 40))
	transfers.add(huge.parent)
	row = transfers.wait_state("Big.zip", "failed")
	# when
	ok(transfers.pc.post("/api/transfer/remove", json={"file_id": row["id"]}))
	# then
	assert transfers.rows() == []
	assert huge.exists()


def test_given_zip_being_built_when_acted_on_then_preparing_and_409_and_next_one_waits(transfers: Transfers) -> None:
	# given: 3 GiB of zeros take seconds to zip; leaving the session cancels the build
	need_free_space(transfers.sources, 3 << 30)
	big = sparse_file(transfers.sources / "Huge" / "zeros.bin", 3 << 30)
	small = transfers.source("Small/a.txt", b"a")
	# when
	transfers.add(big.parent)
	transfers.add(small.parent)
	# then
	first, second = transfers.rows()
	for row in (first, second):
		assert row["state"] == "preparing"
		assert set(row["progress"]) == {"done", "total"}
	assert "failure" not in first
	for path in ("save", "remove", "retry"):
		answer = transfers.pc.post(f"/api/transfer/{path}", json={"file_id": first["id"]})
		assert answer.status_code == 409, path
	transfers.end()
	assert big.stat().st_size == 3 << 30


def test_given_zip_not_ready_when_downloaded_at_once_then_waits_for_the_whole_zip(transfers: Transfers) -> None:
	# given
	big = sparse_file(transfers.sources / "Medium" / "zeros.bin", 128 << 20)
	transfers.add(big.parent)
	file_id = transfers.rows()[0]["id"]
	# when
	answer = transfers.download(file_id)
	# then
	assert answer.status_code == 200
	assert len(zip_entries(answer.content)["zeros.bin"]) == 128 << 20


def test_given_items_when_download_all_then_one_zip_with_unique_names(transfers: Transfers) -> None:
	# given
	transfers.add(transfers.source("a.txt", b"pc"))
	transfers.upload(("b.txt", b"phone"), ("ñ.txt", b"n"))
	ok(transfers.upload_folder("F", ("F/x.txt", b"x")))
	gone = transfers.source("gone.txt")
	transfers.add(gone)
	gone.unlink()
	# when
	answer = transfers.phone.get(f"/api/transfer/download-all?t={transfers.token}")
	# then
	assert answer.status_code == 200
	assert answer.headers["content-type"] == "application/zip"
	assert disposition_name(answer) == "SpaceMaker-transfer.zip"
	entries = zip_entries(answer.content)
	folder_zip = entries.pop("F.zip")
	assert entries == {"a.txt": b"pc", "b.txt": b"phone", "ñ.txt": b"n"}
	assert zip_entries(folder_zip) == {"x.txt": b"x"}


def test_given_new_item_when_download_all_again_then_it_is_in_the_zip(transfers: Transfers) -> None:
	# given
	transfers.upload(("a.txt", b"a"))
	url = f"/api/transfer/download-all?t={transfers.token}"
	assert set(zip_entries(transfers.phone.get(url).content)) == {"a.txt"}
	# when
	transfers.upload(("b.txt", b"b"))
	# then
	assert set(zip_entries(transfers.phone.get(url).content)) == {"a.txt", "b.txt"}


def test_given_nothing_or_ended_when_download_all_then_404_or_403(transfers: Transfers) -> None:
	# given
	url = f"/api/transfer/download-all?t={transfers.token}"
	# then
	empty = transfers.phone.get(url)
	assert (empty.status_code, empty.json()) == (404, {"detail": "nothing to download"})
	saved = transfers.pc.post("/api/transfer/save-all")
	assert (saved.status_code, saved.json()) == (404, {"detail": "nothing to download"})
	transfers.end()
	ended = transfers.phone.get(url)
	assert (ended.status_code, ended.json()) == (403, {"detail": "session ended"})
	assert transfers.pc.post("/api/transfer/save-all").status_code == 403


def test_given_items_when_save_all_then_zip_in_save_folder_and_never_overwritten(transfers: Transfers) -> None:
	# given
	transfers.add(transfers.source("a.txt", b"pc"))
	# when
	first = ok(transfers.pc.post("/api/transfer/save-all"))
	second = ok(transfers.pc.post("/api/transfer/save-all"))
	# then
	assert first["saved_name"] == "SpaceMaker-transfer.zip"
	assert second["saved_name"] == "SpaceMaker-transfer (2).zip"
	assert first["saved_path"] == str(transfers.saves / first["saved_name"])
	assert first["saved_path_display"]
	assert zip_entries((transfers.saves / second["saved_name"]).read_bytes()) == {"a.txt": b"pc"}


def test_given_session_when_qr_asked_then_svg_and_page_served(transfers: Transfers) -> None:
	# given
	session = ok(transfers.pc.get("/api/settings"))["transfers_session"]
	# when
	qr = transfers.pc.get(session["qr_url"])
	page = transfers.phone.get(f"/transfer?t={transfers.token}")
	# then
	assert qr.status_code == 200
	assert qr.headers["content-type"].startswith("image/svg+xml")
	assert qr.headers["cache-control"] == "no-store"
	assert "<svg" in qr.text
	assert session["page_url"] == f"{transfers.server.lan_url}/transfer?t={transfers.token}"
	assert page.status_code == 200
	assert "transfer" in page.text.lower()
	assert transfers.pc.get("/api/transfer/qr.svg?t=wrong").status_code == 404
	transfers.end()
	assert transfers.pc.get(session["qr_url"]).status_code == 404
	ended = transfers.phone.get(f"/transfer?t={transfers.token}")
	assert ended.status_code == 200
	assert ended.text == transfers.phone.get("/upload/ended").text


def test_given_phone_upload_when_zip_rows_poll_then_session_stays_answering(transfers: Transfers) -> None:
	# given
	transfers.upload_folder("F", *((f"F/{n}.txt", b"x") for n in range(200)))
	# when
	row = wait_for(lambda: next((r for r in transfers.rows() if r["state"] == "ready"), None), "the zip")
	# then
	assert len(zip_entries(transfers.download(row["id"]).content)) == 200
