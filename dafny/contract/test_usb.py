"""USB photo extract and USB file transfer over ADB, against the fake phone."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
from api import Json, enter, files_under, go_home, ok, put_settings, python_bug, snapshot, wait_for
from fake_adb import FakeAdb
from servers import Server, client


BIG = b"0123456789" * 30_000


@pytest.fixture(scope="module")
def fake(tmp_path_factory: pytest.TempPathFactory) -> Iterator[FakeAdb]:
	phone = FakeAdb(tmp_path_factory.mktemp("phone") / "sdcard")
	phone.start()
	yield phone
	phone.stop()


@dataclass
class Usb:
	server: Server
	phone: FakeAdb
	folder: Path

	@property
	def library(self) -> Path:
		return self.folder / "library"

	@property
	def destination(self) -> Path:
		return self.folder / "received"

	def put(self, relative: str, content: bytes = b"data") -> Path:
		path = self.phone.root / relative
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_bytes(content)
		return path

	def on_phone(self) -> set[str]:
		return set(files_under(self.phone.root))

	def setup_extract(self, *folders: str, mode: str = "copy", extras: tuple[str, ...] = ()) -> None:
		enter(self.server, "usb_photo_backup")
		put_settings(self.server, connection_method="adb", transfer_mode=mode)
		state = put_settings(self.server, device_id=self.phone.serial, source_folders=list(folders))
		assert state["device_id"] == self.phone.serial
		if extras:
			ok(self.server.pc.post("/api/extract/extras", json={"paths": list(extras)}))

	def setup_transfer(self, *folders: str, mode: str = "copy", extras: tuple[str, ...] = ()) -> None:
		enter(self.server, "usb_file_transfer")
		state = put_settings(
			self.server,
			device_id=self.phone.serial,
			transfer_mode=mode,
			transfer_folders=list(folders),
			usb_transfer_destination=str(self.destination),
		)
		assert state["usb_transfer_destination"] == str(self.destination)
		if extras:
			ok(self.server.pc.post("/api/usb-transfer/extras", json={"paths": list(extras)}))

	def start(self, job: str) -> Json:
		url = "/api/extract/start" if job == "extract" else "/api/usb-transfer/start"
		return ok(self.server.pc.post(url))

	def wait(self, job: str, *phases: str) -> Json:
		def probe() -> Json | None:
			state = snapshot(self.server)
			return state if state[job]["phase"] in phases else None

		return wait_for(probe, f"{job} to be {phases}")

	def run(self, job: str) -> Json:
		self.start(job)
		return self.wait(job, "done", "error", "stopped")

	def extracted(self) -> dict[str, bytes]:
		return files_under(self.library / "originals")

	def received(self) -> dict[str, bytes]:
		return files_under(self.destination)

	def post_in_thread(self, pool: ThreadPoolExecutor, url: str) -> Future[int]:
		def post() -> int:
			with client(self.server.loopback_url) as pc:
				return pc.post(url).status_code

		return pool.submit(post)


@pytest.fixture
def usb(server: Server, fake: FakeAdb, tmp_path: Path) -> Iterator[Usb]:
	shutil.rmtree(fake.root)
	fake.root.mkdir()
	fake.reset()
	case = Usb(server, fake, tmp_path)
	go_home(server)
	put_settings(server, library_root=str(case.library), connection_method="wifi")
	yield case
	fake.drop_connections()
	go_home(server)


def test_given_phone_when_devices_listed_then_model_label_and_unauthorized_left_out(usb: Usb) -> None:
	# when
	listed = ok(usb.server.pc.get("/api/devices?connection_method=adb"))
	# then
	assert listed == [{"device_id": usb.phone.serial, "label": usb.phone.model}]
	usb.phone.state = "unauthorized"
	assert ok(usb.server.pc.get("/api/devices?connection_method=adb")) == []
	assert ok(usb.server.pc.get("/api/devices?connection_method=wifi")) == []


def test_given_selected_device_when_snapshot_then_id_label_and_controls(usb: Usb) -> None:
	# given
	usb.setup_extract("movies")
	# when
	state = snapshot(usb.server)
	# then
	assert (state["device_id"], state["device_label"]) == (usb.phone.serial, usb.phone.model)
	assert (state["ui_mode"], state["connection_method"], state["source_folders"]) == ("advanced", "adb", ["movies"])
	assert state["extract_controls"] == {"start": True, "pause": False, "resume": False, "stop": False}


def test_given_unknown_device_or_no_source_when_started_then_400(usb: Usb) -> None:
	# given
	enter(usb.server, "usb_photo_backup")
	put_settings(usb.server, connection_method="adb")
	state = put_settings(usb.server, device_id="not-a-phone")
	assert state["device_id"] == ""
	# then
	no_device = usb.server.pc.post("/api/extract/start")
	assert (no_device.status_code, no_device.json()) == (400, {"detail": "select a device"})
	put_settings(usb.server, device_id=usb.phone.serial)
	nothing = usb.server.pc.post("/api/extract/start")
	assert (nothing.status_code, nothing.json()) == (
		400,
		{"detail": "select at least one source folder or added item"},
	)
	usb.setup_transfer()
	assert usb.server.pc.post("/api/usb-transfer/start").status_code == 400
	put_settings(usb.server, connection_method="wifi")
	assert usb.server.pc.post("/api/usb-transfer/start").status_code == 400


def test_given_media_when_extracted_as_copy_then_originals_keep_paths_and_phone_keeps_files(usb: Usb) -> None:
	# given
	usb.put("Movies/a.mp4", BIG)
	usb.put("Movies/sub dir/año 'b'.mov", b"b")
	usb.put("Movies/.thumbnails/t.mp4", b"thumb")
	usb.put("Movies/notes.txt", b"not media")
	usb.setup_extract("movies")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"] == {"phase": "done", "progress": {"completed": 2, "total": 2, "percent": 100}}
	assert usb.extracted() == {"sdcard/Movies/a.mp4": BIG, "sdcard/Movies/sub dir/año 'b'.mov": b"b"}
	assert len(usb.on_phone()) == 4
	assert state["library_counts"]["originals"] == 2
	assert files_under(usb.library / "processed") == {}


def test_given_local_copy_of_same_size_when_extracted_then_skipped_and_other_size_replaced(usb: Usb) -> None:
	# given
	usb.put("Movies/same.mp4", b"phone")
	usb.put("Movies/other.mp4", b"phone")
	local = usb.library / "originals" / "sdcard" / "Movies"
	local.mkdir(parents=True)
	(local / "same.mp4").write_bytes(b"local")
	(local / "other.mp4").write_bytes(b"lo")
	usb.setup_extract("movies")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["progress"]["completed"] == 2
	assert usb.extracted() == {"sdcard/Movies/same.mp4": b"local", "sdcard/Movies/other.mp4": b"phone"}


def test_given_move_when_extracted_then_deleted_only_after_a_verified_copy(usb: Usb) -> None:
	# given
	usb.put("Movies/a.mp4", BIG)
	usb.put("Movies/empty.mp4", b"")
	usb.put("Movies/.thumbnails/t.mp4", b"thumb")
	usb.setup_extract("movies", mode="move")
	# when
	state = usb.run("extract")
	# then: a file of unknown or no size stays on the phone
	assert state["extract"]["phase"] == "done"
	assert usb.extracted()["sdcard/Movies/a.mp4"] == BIG
	assert usb.on_phone() == {"Movies/empty.mp4", "Movies/.thumbnails/t.mp4"}


def test_given_move_when_copy_comes_short_then_device_file_kept_and_error_says_so(usb: Usb) -> None:
	# given
	usb.put("Movies/a.mp4", BIG)
	usb.phone.truncate_after = 1000
	usb.setup_extract("movies", mode="move")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["phase"] == "error"
	assert "a.mp4" in state["last_error"]
	assert "kept" in state["last_error"]
	assert usb.on_phone() == {"Movies/a.mp4"}
	assert usb.extracted() == {}


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_given_cut_transfer_when_running_then_error_and_device_file_kept(usb: Usb, mode: str) -> None:
	# given
	usb.put("Movies/a.mp4", b"first")
	usb.put("Movies/b.mp4", BIG)
	usb.phone.cut_after, usb.phone.fault_path = 100_000, "b.mp4"
	usb.setup_extract("movies", mode=mode)
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["phase"] == "error"
	assert state["last_error"]
	assert state["extract"]["progress"]["completed"] == 1
	assert "Movies/b.mp4" in usb.on_phone()
	assert state["extract_controls"]["start"] is True


@python_bug("a cut pull leaves the partial file in originals/ under the photo's name")
def test_given_cut_transfer_when_failed_then_no_partial_file(usb: Usb) -> None:
	# given
	usb.put("Movies/b.mp4", BIG)
	usb.phone.cut_after = 100_000
	usb.setup_extract("movies")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["phase"] == "error"
	assert usb.extracted() == {}


def test_given_cut_transfer_when_started_again_then_whole_file(usb: Usb) -> None:
	# given
	usb.put("Movies/b.mp4", BIG)
	usb.phone.cut_after = 100_000
	usb.setup_extract("movies")
	assert usb.run("extract")["extract"]["phase"] == "error"
	usb.phone.cut_after = None
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["phase"] == "done"
	assert state["last_error"] == ""
	assert usb.extracted() == {"sdcard/Movies/b.mp4": BIG}


@python_bug("/sdcard and /storage/emulated/0 are listed as two places, so every DCIM and Pictures file is pulled twice")
def test_given_dcim_when_extracted_then_each_photo_once(usb: Usb) -> None:
	# given
	usb.put("DCIM/Camera/a.jpg")
	usb.put("Pictures/b.png")
	usb.setup_extract("dcim", "pictures")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["progress"]["total"] == 2
	assert len(usb.extracted()) == 2


def test_given_dcim_when_extracted_then_each_photo_arrives(usb: Usb) -> None:
	# given
	usb.put("DCIM/Camera/a.jpg", b"a")
	usb.put("Pictures/b.png", b"b")
	usb.setup_extract("dcim", "pictures")
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["phase"] == "done"
	assert usb.extracted()["sdcard/DCIM/Camera/a.jpg"] == b"a"
	assert usb.extracted()["sdcard/Pictures/b.png"] == b"b"


def test_given_extras_when_extracted_then_media_of_the_folder_and_the_file(usb: Usb) -> None:
	# given
	usb.put("WhatsApp/Media/w.jpg", b"w")
	usb.put("WhatsApp/Media/doc.pdf", b"not media")
	usb.put("Other/one.heic", b"h")
	usb.setup_extract(extras=("WhatsApp/Media", "Other/one.heic", "Missing/dir"))
	state = snapshot(usb.server)
	assert state["extract_extra_paths"] == ["WhatsApp/Media", "Other/one.heic", "Missing/dir"]
	# when
	state = usb.run("extract")
	# then
	assert state["extract"]["progress"]["total"] == 2
	assert sorted(Path(name).name for name in usb.extracted()) == ["one.heic", "w.jpg"]
	assert ok(usb.server.pc.delete("/api/extract/extras"))["extract_extra_paths"] == []


def test_given_unsafe_extras_when_set_then_dropped_and_duplicates_merged(usb: Usb) -> None:
	# given
	usb.setup_transfer()
	# when
	state = ok(
		usb.server.pc.post(
			"/api/usb-transfer/extras",
			json={"paths": ["../etc", "/sdcard/WhatsApp", "whatsapp", "", "a/../b", "sdcard"]},
		)
	)
	# then
	assert state["transfer_extra_paths"] == ["WhatsApp"]
	assert state["usb_transfer_actions"]["start"] is True
	cleared = ok(usb.server.pc.delete("/api/usb-transfer/extras"))
	assert cleared["transfer_extra_paths"] == []
	assert cleared["usb_transfer_actions"]["start"] is False


def test_given_running_extract_when_paused_then_current_file_finishes_and_resume_does_the_rest(usb: Usb) -> None:
	# given
	for name in ("a", "b", "c"):
		usb.put(f"Movies/{name}.mp4", BIG)
	usb.setup_extract("movies")
	usb.phone.hold()
	usb.start("extract")
	wait_for(lambda: usb.phone.received, "the first transfer")
	# when
	ok(usb.server.pc.post("/api/extract/pause"))
	usb.phone.release()
	state = usb.wait("extract", "paused")
	# then
	assert state["extract"]["progress"] == {"completed": 1, "total": 3, "percent": 33}
	assert len(usb.phone.received) == 1
	usb.phone.release_all()
	ok(usb.server.pc.post("/api/extract/resume"))
	assert usb.wait("extract", "done")["extract"]["progress"]["completed"] == 3
	assert len(usb.extracted()) == 3


def test_given_running_extract_when_stopped_then_no_new_file_starts(usb: Usb) -> None:
	# given
	for name in ("a", "b", "c"):
		usb.put(f"Movies/{name}.mp4", BIG)
	usb.setup_extract("movies", mode="move")
	usb.phone.hold()
	usb.start("extract")
	wait_for(lambda: usb.phone.received, "the first transfer")
	# when
	with ThreadPoolExecutor(max_workers=1) as pool:
		stop = usb.post_in_thread(pool, "/api/extract/stop")
		wait_for(lambda: snapshot(usb.server)["extract_stopping"], "stopping")
		usb.phone.release()
		assert stop.result(timeout=10) == 200
	# then
	state = usb.wait("extract", "stopped")
	assert state["extract"]["progress"]["completed"] == 1
	assert state["extract_stopping"] is False
	assert len(usb.phone.received) == 1
	assert usb.on_phone() == {"Movies/b.mp4", "Movies/c.mp4"}


def test_given_paused_extract_when_stopped_then_stopped(usb: Usb) -> None:
	# given
	for name in ("a", "b"):
		usb.put(f"Movies/{name}.mp4", BIG)
	usb.setup_extract("movies")
	usb.phone.hold()
	usb.start("extract")
	wait_for(lambda: usb.phone.received, "the first transfer")
	ok(usb.server.pc.post("/api/extract/pause"))
	usb.phone.release_all()
	usb.wait("extract", "paused")
	# when
	state = ok(usb.server.pc.post("/api/extract/stop"))
	# then
	assert state["extract"]["phase"] == "stopped"
	assert len(usb.extracted()) == 1


def test_given_phone_stops_answering_when_extracting_then_server_answers_and_cable_pull_ends_job(usb: Usb) -> None:
	# given
	usb.put("Movies/a.mp4", BIG)
	usb.setup_extract("movies", mode="move")
	usb.phone.hold()
	usb.start("extract")
	wait_for(lambda: usb.phone.received, "the transfer")
	usb.phone.silent = True
	# when
	state = snapshot(usb.server)
	# then
	assert state["extract"]["phase"] == "running"
	usb.phone.drop_connections()
	state = usb.wait("extract", "error")
	assert state["last_error"]
	assert usb.on_phone() == {"Movies/a.mp4"}


def test_given_folders_when_transferred_as_copy_then_any_file_type_under_destination(usb: Usb) -> None:
	# given
	usb.put("Download/a.pdf", b"pdf")
	usb.put("Download/sub/año.zip", b"zip")
	usb.put("Documents/n.txt", b"n")
	usb.put("Download/.thumbnails/t.jpg", b"t")
	usb.put("Music/not-selected.mp3", b"m")
	usb.setup_transfer("download", "documents")
	# when
	state = usb.run("usb_transfer")
	# then
	assert state["usb_transfer"]["phase"] == "done"
	assert usb.received() == {"Download/a.pdf": b"pdf", "Download/sub/año.zip": b"zip", "Documents/n.txt": b"n"}
	assert len(usb.on_phone()) == 5
	assert state["usb_transfer_show_open_folder"] is True


@python_bug("each preset file is counted twice, and Move then fails on the second name of a file it just deleted")
def test_given_folders_when_moved_then_done_and_each_file_counted_once(usb: Usb) -> None:
	# given
	usb.put("Download/a.pdf", b"pdf")
	usb.put("Documents/n.txt", b"n")
	usb.setup_transfer("download", "documents", mode="move")
	# when
	state = usb.run("usb_transfer")
	# then
	assert state["usb_transfer"] == {"phase": "done", "progress": {"completed": 2, "total": 2, "percent": 100}}
	assert usb.on_phone() == set()


def test_given_extras_when_moved_then_files_received_and_gone_from_phone(usb: Usb) -> None:
	# given
	usb.put("WhatsApp/Media/w.jpg", b"w")
	usb.put("WhatsApp/Media/doc.pdf", BIG)
	usb.put("WhatsApp/Media/.thumbnails/t.jpg", b"t")
	usb.setup_transfer(extras=("WhatsApp/Media",), mode="move")
	# when
	state = usb.run("usb_transfer")
	# then
	assert state["usb_transfer"] == {"phase": "done", "progress": {"completed": 2, "total": 2, "percent": 100}}
	assert usb.received() == {"WhatsApp/Media/w.jpg": b"w", "WhatsApp/Media/doc.pdf": BIG}
	assert usb.on_phone() == {"WhatsApp/Media/.thumbnails/t.jpg"}


def test_given_local_copy_of_same_size_when_transferred_then_skipped(usb: Usb) -> None:
	# given
	usb.put("Stuff/a.bin", b"phone")
	(usb.destination / "Stuff").mkdir(parents=True)
	(usb.destination / "Stuff" / "a.bin").write_bytes(b"local")
	usb.setup_transfer(extras=("Stuff",))
	# when
	state = usb.run("usb_transfer")
	# then
	assert state["usb_transfer"]["progress"]["completed"] == 1
	assert usb.received() == {"Stuff/a.bin": b"local"}
	assert usb.phone.received == []


@pytest.mark.parametrize("fault", ["cut_after", "truncate_after"])
def test_given_move_when_transfer_breaks_then_device_file_kept_and_error(usb: Usb, fault: str) -> None:
	# given
	usb.put("Stuff/b.bin", BIG)
	setattr(usb.phone, fault, 1000)
	usb.setup_transfer(extras=("Stuff",), mode="move")
	# when
	state = usb.run("usb_transfer")
	# then
	assert state["usb_transfer"]["phase"] == "error"
	assert state["last_error"]
	assert usb.on_phone() == {"Stuff/b.bin"}


def test_given_running_transfer_when_paused_resumed_and_stopped_then_phases_follow(usb: Usb) -> None:
	# given
	for name in ("a", "b", "c", "d"):
		usb.put(f"Stuff/{name}.bin", BIG)
	usb.setup_transfer(extras=("Stuff",))
	usb.phone.hold()
	started = usb.start("usb_transfer")
	assert started["usb_transfer"]["phase"] == "running"
	wait_for(lambda: usb.phone.received, "the first transfer")
	# when
	ok(usb.server.pc.post("/api/usb-transfer/pause"))
	usb.phone.release()
	paused = usb.wait("usb_transfer", "paused")
	# then
	assert paused["usb_transfer_actions"] == {"start": False, "pause": False, "resume": True, "stop": True}
	assert paused["usb_transfer"]["progress"]["completed"] == 1
	ok(usb.server.pc.post("/api/usb-transfer/resume"))
	wait_for(lambda: len(usb.phone.received) == 2, "the second transfer")
	with ThreadPoolExecutor(max_workers=1) as pool:
		stop = usb.post_in_thread(pool, "/api/usb-transfer/stop")
		wait_for(lambda: stop.running(), "the stop request")
		# The stop request does not answer before the current file ends.
		with pytest.raises(TimeoutError):
			stop.result(timeout=0.3)
		usb.phone.release()
		assert stop.result(timeout=10) == 200
	state = usb.wait("usb_transfer", "stopped")
	assert state["usb_transfer"]["progress"]["completed"] == 2
	assert len(usb.phone.received) == 2
	assert state["usb_transfer_actions"]["start"] is True


def test_given_running_job_when_settings_change_then_destination_and_device_stay(usb: Usb) -> None:
	# given
	usb.put("Stuff/a.bin", BIG)
	usb.setup_transfer(extras=("Stuff",))
	usb.phone.hold()
	usb.start("usb_transfer")
	# when
	state = put_settings(usb.server, usb_transfer_destination=str(usb.folder / "elsewhere"), device_id="")
	# then
	assert state["usb_transfer_destination"] == str(usb.destination)
	assert state["device_id"] == usb.phone.serial
	usb.phone.release_all()
	usb.wait("usb_transfer", "done")


def test_given_destination_when_not_absolute_then_400_and_empty_restores_default(usb: Usb) -> None:
	# given
	usb.setup_transfer()
	# when
	state = snapshot(usb.server)
	relative = usb.server.pc.put(
		"/api/settings",
		json={"library_root": state["library_root"], "connection_method": "adb", "usb_transfer_destination": "a/b"},
	)
	# then
	assert relative.status_code == 400
	assert state["usb_transfer_destination_custom"] is True
	restored = put_settings(usb.server, usb_transfer_destination="")
	assert restored["usb_transfer_destination"] == str(usb.server.documents / "SpaceMaker")
	assert restored["usb_transfer_destination_custom"] is False


def test_given_usb_file_transfer_when_entered_then_clean_defaults(usb: Usb) -> None:
	# when
	state = enter(usb.server, "usb_file_transfer")
	# then
	assert (state["connection_method"], state["transfer_mode"], state["device_id"]) == ("adb", "copy", "")
	assert state["transfer_folders"] == state["transfer_extra_paths"] == []
	assert state["usb_transfer"] == {"phase": "idle", "progress": {"completed": 0, "total": 0, "percent": 0}}
	assert state["usb_transfer_iphone_limit"] is False


@python_bug("with no adb server /api/devices answers 500, not a 503 with a reason")
def test_given_no_adb_server_when_devices_listed_then_none_or_unavailable(usb: Usb) -> None:
	# given
	usb.phone.stop()
	try:
		# when
		answer = usb.server.pc.get("/api/devices?connection_method=adb")
	finally:
		usb.phone.restart()
	# then
	assert answer.status_code in (200, 503), answer.text
	if answer.status_code == 200:
		assert answer.json() == []
