"""Transfers, what gets into the list: PC files and folders, phone uploads, messages, and names that clash."""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor

from api import Transfers, browser_post, go_home, ok, python_bug, server_files_holding, uploads, zip_entries
from servers import client


def test_given_pc_file_when_added_then_ready_row_and_original_untouched(transfers: Transfers) -> None:
	# given
	source = transfers.source("reports/report.pdf", b"%PDF " * 1000)
	os.utime(source, (1_700_000_000, 1_700_000_000))
	# when
	state = transfers.add(source)
	# then
	(row,) = transfers.rows()
	assert (row["name"], row["kind"], row["origin"], row["origin_label"], row["state"]) == (
		"report.pdf",
		"file",
		"pc",
		"PC",
		"ready",
	)
	assert row["download_name"] == "report.pdf"
	assert row["source_display"].endswith("/reports/report.pdf")
	assert state["transfers_session"]["item_count"] == 1
	assert transfers.download(row["id"]).content == source.read_bytes()
	transfers.end()
	assert source.read_bytes() == b"%PDF " * 1000
	assert source.stat().st_mtime == 1_700_000_000


def test_given_pc_items_when_phone_lists_them_then_no_pc_paths(transfers: Transfers) -> None:
	# given
	transfers.add(transfers.source("secret-place/a.txt"))
	# when
	answer = transfers.phone.get(f"/api/transfer/session?t={transfers.token}")
	# then
	assert ok(answer)["active"] is True
	assert "secret-place" not in answer.text
	assert "source_display" not in answer.text


def test_given_same_path_twice_when_added_then_one_row(transfers: Transfers) -> None:
	# given
	source = transfers.source("a.txt")
	# when
	transfers.add(source, source)
	transfers.add(source)
	# then
	assert transfers.names() == ["a.txt"]


def test_given_same_name_when_content_differs_then_suffix_and_when_equal_then_skipped(transfers: Transfers) -> None:
	# given
	first = transfers.source("one/a.txt", b"first")
	other = transfers.source("two/a.txt", b"second")
	third = transfers.source("three/a.txt", b"third")
	equal = transfers.source("four/a.txt", b"first")
	# when
	for path in (first, other, third, equal):
		transfers.add(path)
	# then
	assert transfers.names() == ["a.txt", "a (2).txt", "a (3).txt"]


def test_given_folder_when_added_then_ready_zip_without_links_or_empty_folders(transfers: Transfers) -> None:
	# given
	folder = transfers.source("Trip/sub/f0.txt", b"zero").parents[1]
	transfers.source("Trip/f1.txt", b"one")
	(folder / "empty").mkdir()
	(folder / "link").symlink_to(transfers.source("outside.txt", b"not in the zip"))
	# when
	transfers.add(folder)
	row = transfers.wait_state("Trip.zip", "ready")
	# then
	assert (row["kind"], row["file_count"], row["total_bytes"]) == ("folder_zip", 2, 7)
	answer = transfers.download(row["id"])
	assert answer.headers["content-type"] == "application/zip"
	assert zip_entries(answer.content) == {"f1.txt": b"one", "sub/f0.txt": b"zero"}
	transfers.end()
	assert (folder / "sub" / "f0.txt").read_bytes() == b"zero"


def test_given_folder_listed_when_added_again_then_one_row_and_same_named_folder_gets_suffix(
	transfers: Transfers,
) -> None:
	# given
	first = transfers.source("one/Trip/a.txt").parent
	second = transfers.source("two/Trip/b.txt").parent
	# when
	transfers.add(first)
	transfers.add(first)
	transfers.add(second)
	# then
	assert transfers.names() == ["Trip.zip", "Trip (2).zip"]


def test_given_empty_folder_when_added_then_400_and_nothing(transfers: Transfers) -> None:
	# given
	empty = transfers.sources / "empty"
	empty.mkdir()
	# when
	answer = transfers.pc.post("/api/transfer/add", json={"paths": [str(empty)]})
	# then
	assert answer.status_code == 400
	assert "no files" in answer.json()["detail"]
	assert transfers.rows() == []


def test_given_missing_path_when_added_then_nothing_listed(transfers: Transfers) -> None:
	# given
	good = transfers.source("good.txt")
	# when
	transfers.add(transfers.sources / "nothing-here.txt", good)
	# then
	assert transfers.names() == ["good.txt"]


def test_given_no_session_when_added_then_403(transfers: Transfers) -> None:
	# given
	source = transfers.source("a.txt")
	transfers.end()
	# when
	answer = transfers.pc.post("/api/transfer/add", json={"paths": [str(source)]})
	# then
	assert answer.status_code == 403
	assert answer.json() == {"detail": "transfer session ended"}


def test_given_phone_upload_when_listed_then_phone_row_and_identical_bytes(transfers: Transfers) -> None:
	# given
	content = os.urandom(3 * 1024 * 1024 + 7)
	# when
	(result,) = transfers.upload(("photo.jpg", content))
	# then
	assert result["name"] == "photo.jpg"
	row = transfers.row(result["id"])
	assert (row["origin"], row["origin_label"], row["kind"], row["state"]) == ("phone", "Phone", "file", "ready")
	assert "source_display" not in row
	assert transfers.download(result["id"]).content == content


def test_given_many_files_and_paths_in_names_when_uploaded_then_leaf_names(transfers: Transfers) -> None:
	# when
	answer = browser_post(
		transfers.phone,
		f"/api/transfer?t={transfers.token}",
		("../x.txt", b"1"),
		("/etc/passwd", b"2"),
		("a\\b\\c.txt", b"3"),
		("año 写真.txt", b"4"),
	)
	results = ok(answer)["files"]
	# then
	assert [result["name"] for result in results] == ["x.txt", "passwd", "c.txt", "año 写真.txt"]
	assert transfers.names() == ["x.txt", "passwd", "c.txt", "año 写真.txt"]


def test_given_uploaded_name_when_uploaded_again_then_same_content_skipped_and_other_suffixed(
	transfers: Transfers,
) -> None:
	# given
	(first,) = transfers.upload(("a.txt", b"one"))
	# when
	(again,) = transfers.upload(("a.txt", b"one"))
	(other,) = transfers.upload(("a.txt", b"two"))
	# then
	assert again == first
	assert other["name"] == "a (2).txt"
	assert transfers.names() == ["a.txt", "a (2).txt"]


def test_given_bad_token_when_uploaded_then_403_session_ended(transfers: Transfers) -> None:
	# when
	answer = transfers.phone.post("/api/transfer?t=wrong", files=uploads(("a.txt", b"a")))
	# then
	assert answer.status_code == 403
	assert answer.json() == {"detail": "transfer session ended"}
	assert transfers.rows() == []


def test_given_phone_folder_when_uploaded_then_ready_zip_of_relative_paths(transfers: Transfers) -> None:
	# when
	answer = transfers.upload_folder("Docs", ("Docs/a.txt", b"a"), ("Docs/sub/ñ.txt", b"b"), ("loose.txt", b"c"))
	# then
	assert ok(answer)["uploaded"] == 1
	assert answer.json()["files"][0]["name"] == "Docs.zip"
	row = transfers.wait_state("Docs.zip", "ready")
	assert (row["kind"], row["origin"]) == ("folder_zip", "phone")
	assert zip_entries(transfers.download(row["id"]).content) == {"a.txt": b"a", "sub/ñ.txt": b"b", "loose.txt": b"c"}


def test_given_folder_upload_with_parent_path_when_posted_then_400_and_nothing(transfers: Transfers) -> None:
	# when
	answer = transfers.upload_folder("Docs", ("Docs/ok.txt", b"a"), ("../escape.txt", b"b"))
	# then
	assert answer.status_code == 400
	assert answer.json() == {"detail": "invalid folder path"}
	assert transfers.rows() == []


def test_given_message_from_each_side_when_listed_then_text_rows_with_content(transfers: Transfers) -> None:
	# given
	long = "ü" * 250 + "\n\tend"
	# when
	mine = ok(transfers.pc.post("/api/transfer/add-text", json={"text": "hello from the PC"}))
	theirs = ok(transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": long}))
	# then
	assert mine["status"] == theirs["status"] == "added"
	assert re.fullmatch(r"Message \d\d-\d\d( \(2\))?\.txt", mine["name"])
	first, second = transfers.row(mine["id"]), transfers.row(theirs["id"])
	assert (first["kind"], first["origin"], first["preview"], first["truncated"]) == (
		"text",
		"pc",
		"hello from the PC",
		False,
	)
	assert (second["origin"], second["preview"], second["truncated"]) == ("phone", long[:200], True)
	assert "source_display" not in first
	read = transfers.phone.get(f"/api/transfer/text?t={transfers.token}&file_id={theirs['id']}")
	assert read.text == long
	assert read.headers["content-type"] == "text/plain; charset=utf-8"
	assert read.headers["x-content-type-options"] == "nosniff"
	assert transfers.pc.get(f"/api/transfer/text?file_id={mine['id']}").text == "hello from the PC"
	download = transfers.download(theirs["id"])
	assert download.content == long.encode()
	assert download.headers["content-type"] == "text/plain; charset=utf-8"
	assert download.headers["x-content-type-options"] == "nosniff"


def test_given_listed_message_when_sent_again_then_skipped_duplicate(transfers: Transfers) -> None:
	# given
	first = ok(transfers.pc.post("/api/transfer/add-text", json={"text": "same"}))
	# when
	second = ok(transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": "same"}))
	# then
	assert second == {"status": "skipped_duplicate", "id": first["id"], "name": first["name"]}
	assert len(transfers.rows()) == 1


def test_given_bad_messages_when_sent_then_400_with_code(transfers: Transfers) -> None:
	for text, code in ((" \n\t ", "text required"), ("a\x00b", "invalid text"), ("a\x1bb", "invalid text")):
		for answer in (
			transfers.pc.post("/api/transfer/add-text", json={"text": text}),
			transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": text}),
		):
			assert (answer.status_code, answer.json()) == (400, {"detail": code}), repr(text)
	assert transfers.rows() == []


def test_given_unknown_or_ended_when_message_used_then_403_or_404(transfers: Transfers) -> None:
	# given
	file_row = transfers.upload(("a.txt", b"a"))[0]
	# then
	not_text = transfers.phone.get(f"/api/transfer/text?t={transfers.token}&file_id={file_row['id']}")
	assert (not_text.status_code, not_text.json()) == (404, {"detail": "file not found"})
	assert transfers.pc.get("/api/transfer/text").status_code == 404
	transfers.end()
	read = transfers.phone.get(f"/api/transfer/text?t={transfers.token}&file_id=x")
	sent = transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": "late"})
	added = transfers.pc.post("/api/transfer/add-text", json={"text": "late"})
	for answer in (read, sent, added):
		assert (answer.status_code, answer.json()) == (403, {"detail": "transfer session ended"})


def test_given_uploads_off_when_phone_sends_then_403_and_pc_still_adds(transfers: Transfers) -> None:
	# given
	state = ok(transfers.pc.post("/api/transfer/upload-policy", json={"policy": "pc_only"}))
	assert state["transfer_upload_policy"] == "pc_only"
	assert state["transfers_session"]["uploads_allowed"] is False
	# when
	sent = transfers.phone.post(f"/api/transfer?t={transfers.token}", files=uploads(("a.txt", b"a")))
	text = transfers.phone.post(f"/api/transfer/text?t={transfers.token}", json={"text": "hi"})
	transfers.add(transfers.source("pc.txt"))
	ok(transfers.pc.post("/api/transfer/add-text", json={"text": "from the PC"}))
	# then
	for answer in (sent, text):
		assert (answer.status_code, answer.json()) == (403, {"detail": "uploads_disabled"})
	assert len(transfers.rows()) == 2
	assert ok(transfers.phone.get(f"/api/transfer/session?t={transfers.token}"))["uploads_allowed"] is False


def test_given_unknown_policy_when_set_then_400(transfers: Transfers) -> None:
	for policy in ("nobody", None, 3):
		answer = transfers.pc.post("/api/transfer/upload-policy", json={"policy": policy})
		assert (answer.status_code, answer.json()) == (400, {"detail": "invalid policy"})


def test_given_session_ended_when_asked_then_inactive_and_staging_wiped(transfers: Transfers) -> None:
	# given
	transfers.auto_download(False)
	marker = b"only-in-staging-8c1f"
	original = transfers.source("original.txt", b"original stays")
	transfers.add(original)
	(result,) = transfers.upload(("up.txt", marker))
	ok(transfers.upload_folder("F", ("F/x.txt", marker)))
	transfers.wait_state("F.zip", "ready")
	assert server_files_holding(transfers.server, marker)
	# when
	go_home(transfers.server)
	# then
	answer = ok(transfers.phone.get(f"/api/transfer/session?t={transfers.token}"))
	assert answer == {"active": False, "uploads_allowed": False, "files": []}
	assert transfers.download(result["id"]).status_code == 404
	assert server_files_holding(transfers.server, marker) == []
	assert original.read_bytes() == b"original stays"


def test_given_new_session_when_entered_then_new_token_and_empty_list(transfers: Transfers) -> None:
	# given
	transfers.upload(("a.txt", b"a"))
	# when
	fresh = Transfers(transfers.server, transfers.folder)
	# then
	assert fresh.token != transfers.token
	assert fresh.rows() == []
	assert transfers.rows() == []


def test_given_uploads_of_one_name_at_once_when_done_then_all_names_differ(transfers: Transfers) -> None:
	# given
	def send(number: int) -> None:
		with client(transfers.server.lan_url) as phone:
			ok(phone.post(f"/api/transfer?t={transfers.token}", files=uploads(("same.txt", b"v%d" % number))))

	# when
	with ThreadPoolExecutor(max_workers=8) as pool:
		list(pool.map(send, range(16)))
	# then
	assert sorted(transfers.names()) == sorted(["same.txt", *(f"same ({n}).txt" for n in range(2, 17))])


@python_bug(
	"POST /api/transfer/add names an item outside the lock: two adds at once can both get one name", strict=False
)
def test_given_pc_adds_of_one_name_at_once_when_done_then_all_names_differ(transfers: Transfers) -> None:
	# given: large equal-length files, so that hashing them for the clash takes a while
	transfers.add(transfers.source("zero/same.bin", bytes(4_000_000)))
	sources = [transfers.source(f"{n}/same.bin", bytes([n]) * 4_000_000) for n in range(1, 9)]

	def add(path: object) -> None:
		with client(transfers.server.loopback_url) as pc:
			ok(pc.post("/api/transfer/add", json={"paths": [str(path)]}))

	# when
	with ThreadPoolExecutor(max_workers=8) as pool:
		list(pool.map(add, sources))
	# then
	names = transfers.names()
	assert len(names) == 9
	assert len(set(names)) == 9, names
