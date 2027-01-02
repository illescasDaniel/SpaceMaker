"""Wi-Fi photo backup: the phone page, uploads into the library (Easy mode), pause, resume and stop."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from api import browser_post, enter, files_under, go_home, ok, put_settings, snapshot, token_of, uploads
from servers import Server, client


@dataclass
class Backup:
	server: Server
	library: Path
	token: str

	def send(self, *files: tuple[str, bytes], token: str | None = None) -> httpx.Response:
		return self.server.phone.post(f"/api/upload?t={token or self.token}", files=uploads(*files))

	def send_as_browser(self, *files: tuple[str, bytes]) -> httpx.Response:
		return browser_post(self.server.phone, f"/api/upload?t={self.token}", *files)

	def session(self) -> dict[str, object]:
		return ok(self.server.phone.get(f"/api/upload/session?t={self.token}"))

	def processed(self) -> dict[str, bytes]:
		return files_under(self.library / "processed")


@pytest.fixture
def backup(server: Server, tmp_path: Path) -> Iterator[Backup]:
	library = tmp_path / "library"
	go_home(server)
	put_settings(server, library_root=str(library), connection_method="wifi")
	state = enter(server, "photo_backup")
	assert state["extract"]["phase"] == "running"
	yield Backup(server, library, token_of(state["wifi_upload"]["upload_url"]))
	go_home(server)


def test_given_photo_backup_when_entered_then_library_made_and_phone_page_served(backup: Backup) -> None:
	# given
	state = snapshot(backup.server)
	# when
	page = backup.server.phone.get(f"/upload?t={backup.token}")
	qr = backup.server.pc.get(state["wifi_upload"]["qr_url"])
	# then
	assert state["wifi_upload"]["active"] is True
	assert state["wifi_upload"]["upload_url"] == f"{backup.server.lan_url}/upload?t={backup.token}"
	assert (state["ui_mode"], state["connection_method"], state["transfer_mode"]) == ("easy", "wifi", "copy")
	assert (state["compress_media"]["enabled"], state["compress_media"]["control_enabled"]) == (False, False)
	assert state["extract_controls"] == {"start": False, "pause": True, "resume": False, "stop": True}
	assert {p.name for p in backup.library.iterdir()} >= {"originals", "processed"}
	assert page.status_code == 200
	assert "/api/upload" in page.text
	assert qr.headers["content-type"].startswith("image/svg+xml")
	assert backup.session() == {"active": True, "accepts_uploads": True, "phase": "running", "files_sent": 0}


def test_given_nested_and_non_ascii_names_when_uploaded_then_processed_keeps_paths(backup: Backup) -> None:
	# when
	answer = backup.send_as_browser(("DCIM/Camera/a.jpg", b"aaa"), ("año/写真 1.JPG", b"bb"), ("b\\c.mp4", b"c"))
	# then
	assert ok(answer) == {
		"uploaded": 3,
		"files": [{"file": name, "status": "ok"} for name in ("DCIM/Camera/a.jpg", "año/写真 1.JPG", "b\\c.mp4")],
	}
	assert backup.processed() == {"DCIM/Camera/a.jpg": b"aaa", "año/写真 1.JPG": b"bb", "b/c.mp4": b"c"}
	assert files_under(backup.library / "originals") == {}
	assert backup.session()["files_sent"] == 3
	state = snapshot(backup.server)
	assert state["extract"]["progress"] == {"completed": 3, "total": 3, "percent": 100}
	assert state["library_counts"]["processed"] == 3


def test_given_many_files_in_one_request_when_uploaded_then_all_arrive(backup: Backup) -> None:
	# when
	answer = backup.send(*((f"many/{n:03}.jpg", str(n).encode()) for n in range(60)))
	# then
	assert ok(answer)["uploaded"] == 60
	assert len(backup.processed()) == 60
	assert backup.session()["files_sent"] == 60


def test_given_uploads_at_once_when_done_then_every_file_counted(backup: Backup) -> None:
	# given
	def send(number: int) -> None:
		with client(backup.server.lan_url) as phone:
			ok(phone.post(f"/api/upload?t={backup.token}", files=uploads((f"p{number}.jpg", b"x" * 100_000))))

	# when
	with ThreadPoolExecutor(max_workers=8) as pool:
		list(pool.map(send, range(24)))
	# then
	assert len(backup.processed()) == 24
	assert backup.session()["files_sent"] == 24


def test_given_original_of_same_size_when_uploaded_then_kept_and_other_size_replaces(backup: Backup) -> None:
	# given: originals/ holds a file that was received before
	(backup.library / "originals" / "same.jpg").write_bytes(b"AAAA")
	# when
	ok(backup.send(("same.jpg", b"BBBB")))
	# then
	assert backup.processed()["same.jpg"] == b"AAAA"
	# given
	(backup.library / "originals" / "other.jpg").write_bytes(b"AAAA")
	# when
	ok(backup.send(("other.jpg", b"longer")))
	# then
	assert backup.processed()["other.jpg"] == b"longer"


def test_given_parent_path_when_uploaded_then_400_and_nothing_outside(backup: Backup) -> None:
	for name in ("../escape.jpg", "a/../../escape.jpg", "a\\..\\..\\escape.jpg"):
		# when
		answer = backup.send_as_browser((name, b"x"))
		# then
		assert (answer.status_code, answer.json()) == (400, {"detail": "invalid upload path"}), name
	assert list(backup.library.parent.rglob("escape.jpg")) == []
	assert backup.session()["files_sent"] == 0


def test_given_absolute_path_when_uploaded_then_it_stays_under_the_library(backup: Backup) -> None:
	# given
	outside = backup.library.parent / "absolute.jpg"
	# when
	answer = backup.send((str(outside), b"x"))
	# then
	assert answer.status_code in (200, 400)
	assert not outside.exists()
	if answer.status_code == 200:
		assert list(backup.processed()) == [str(outside).lstrip("/")]


def test_given_paused_when_uploaded_then_409_until_resumed(backup: Backup) -> None:
	# given
	paused = ok(backup.server.pc.post("/api/extract/pause"))
	assert paused["extract"]["phase"] == "paused"
	assert paused["extract_controls"] == {"start": False, "pause": False, "resume": True, "stop": True}
	assert paused["wifi_upload"]["active"] is True
	# when
	answer = backup.send(("a.jpg", b"x"))
	# then
	assert (answer.status_code, answer.json()) == (409, {"detail": "upload session paused or stopped"})
	assert backup.session() == {"active": True, "accepts_uploads": False, "phase": "paused", "files_sent": 0}
	assert ok(backup.server.pc.post("/api/extract/resume"))["extract"]["phase"] == "running"
	ok(backup.send(("a.jpg", b"x")))
	assert list(backup.processed()) == ["a.jpg"]


def test_given_stopped_when_phone_returns_then_ended_everywhere(backup: Backup) -> None:
	# given
	ok(backup.send(("a.jpg", b"x")))
	stopped = ok(backup.server.pc.post("/api/extract/stop"))
	assert stopped["extract"]["phase"] == "stopped"
	assert stopped["wifi_upload"] == {"active": False, "upload_url": "", "qr_url": ""}
	# when
	answer = backup.send(("b.jpg", b"x"))
	# then
	assert (answer.status_code, answer.json()) == (403, {"detail": "upload session ended"})
	assert backup.session() == {"active": False, "accepts_uploads": False, "phase": "ended", "files_sent": 0}
	page = backup.server.phone.get(f"/upload?t={backup.token}")
	assert page.text == backup.server.phone.get("/upload/ended").text
	assert backup.server.pc.get(f"/api/extract/upload-qr.svg?t={backup.token}").status_code == 404
	assert list(backup.processed()) == ["a.jpg"]


def test_given_stopped_when_started_again_then_new_token_and_old_one_dead(backup: Backup) -> None:
	# given
	ok(backup.server.pc.post("/api/extract/stop"))
	# when
	state = ok(backup.server.pc.post("/api/extract/start"))
	token = token_of(state["wifi_upload"]["upload_url"])
	# then
	assert token != backup.token
	assert state["extract"]["progress"]["completed"] == 0
	assert backup.send(("a.jpg", b"x")).status_code == 403
	ok(backup.send(("a.jpg", b"x"), token=token))


def test_given_home_when_phone_uploads_then_ended(backup: Backup) -> None:
	# when
	go_home(backup.server)
	# then
	assert backup.send(("a.jpg", b"x")).status_code == 403
	assert backup.session()["active"] is False
	assert snapshot(backup.server)["active_module"] == "home"


def test_given_no_library_when_entered_or_started_then_400(backup: Backup) -> None:
	# given
	go_home(backup.server)
	put_settings(backup.server, library_root="")
	# when
	entered = backup.server.pc.post("/api/module/enter", json={"module": "photo_backup"})
	started = backup.server.pc.post("/api/extract/start")
	relative = backup.server.pc.put("/api/settings", json={"library_root": "relative/folder"})
	# then
	for answer in (entered, started):
		assert (answer.status_code, answer.json()) == (400, {"detail": "choose a valid library folder"})
	assert relative.status_code == 400
