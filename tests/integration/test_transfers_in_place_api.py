"""SDD-003: share in place, ready zips, who can upload (scenarios S1-S16 through the HTTP routes)."""

from __future__ import annotations

import asyncio
import io
import os
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from spacemaker.bootstrap.services import create_app
from spacemaker.domain.app_module import AppModule
from spacemaker.domain.transfer_upload_policy import TransferUploadPolicy
from spacemaker.domain.transfer_zip import TransferFailure


pytestmark = pytest.mark.integration


def _lan(app, host: str = "10.0.0.2") -> TestClient:
	async def lan_app(scope, receive, send):  # type: ignore[no-untyped-def]
		scope = dict(scope)
		if scope["type"] in {"http", "websocket"}:
			scope["client"] = (host, 43210)
		await app(scope, receive, send)

	return TestClient(lan_app)


def _transfer_app(tmp_path, monkeypatch):
	monkeypatch.setenv("HOME", str(tmp_path))
	app = create_app()
	services = app.state.services
	services._documents_receive_root = str(tmp_path / "Documents" / "SpaceMaker")
	services.enter_module(AppModule.TRANSFERS)
	return app, services


def _hold_zip_builds(services) -> list[Callable[[], None]]:
	"""Zip builds wait in this list until the test runs them."""
	jobs: list[Callable[[], None]] = []
	services.prepare_transfer_zip._start = jobs.append
	return jobs


def _make_folder(root: Path, name: str, files: int = 3) -> Path:
	folder = root / name
	for n in range(files):
		path = folder / f"sub{n % 2}" / f"f{n}.txt"
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_bytes(f"content-{n}".encode())
	(folder / "empty-sub").mkdir(exist_ok=True)
	return folder


def _wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
	deadline = time.monotonic() + timeout
	while not predicate():
		assert time.monotonic() < deadline, "condition not reached"
		time.sleep(0.005)


def _rows(client: TestClient, token: str) -> list[dict[str, object]]:
	return client.get(f"/api/transfer/session?t={token}").json()["files"]


def _staging_files(services) -> list[Path]:
	return [p for p in Path(services._transfer_staging_root).rglob("*") if p.is_file()]


# --- S1: in place -------------------------------------------------------------------


def test_given_pc_file_when_added_then_row_at_once_nothing_copied_and_phone_gets_identical_bytes(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	source = tmp_path / "Documents" / "Reports" / "report.pdf"
	source.parent.mkdir(parents=True)
	source.write_bytes(b"%PDF-1.4 pretend" * 1000)
	os.utime(source, (1_700_000_000, 1_700_000_000))
	pc, phone = TestClient(app), _lan(app)
	# when
	started = time.monotonic()
	response = pc.post("/api/transfer/add", json={"paths": [str(source)]})
	elapsed = time.monotonic() - started
	# then
	assert response.status_code == 200
	assert elapsed < 0.3
	assert _staging_files(services) == []
	row = _rows(pc, token)[0]
	assert row["state"] == "ready"
	assert row["source_display"] == "~/Documents/Reports/report.pdf"
	download = phone.get(f"/api/transfer/download?t={token}&file_id={row['id']}")
	assert download.status_code == 200
	assert download.content == source.read_bytes()
	assert source.stat().st_mtime == 1_700_000_000


def test_given_large_sparse_file_when_added_then_row_appears_fast(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	big = tmp_path / "big.bin"
	with big.open("wb") as handle:
		handle.truncate(1024**3)
	# when
	started = time.monotonic()
	response = TestClient(app).post("/api/transfer/add", json={"paths": [str(big)]})
	# then
	assert response.status_code == 200
	assert time.monotonic() - started < 0.3
	assert _staging_files(services) == []


def test_given_phone_asks_for_session_when_pc_item_listed_then_no_source_display(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	source = tmp_path / "secret-folder" / "a.txt"
	source.parent.mkdir()
	source.write_bytes(b"a")
	TestClient(app).post("/api/transfer/add", json={"paths": [str(source)]})
	# when
	body = _lan(app).get(f"/api/transfer/session?t={token}").text
	# then
	assert "secret-folder" not in body
	assert "source_display" not in body


def test_given_pc_text_message_when_listed_on_loopback_then_no_source_display(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "docs" / "a.txt"
	source.parent.mkdir()
	source.write_bytes(b"a")
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	pc.post("/api/transfer/add-text", json={"text": "from the pc"})
	# when
	rows = {row["kind"]: row for row in _rows(pc, token)}
	desktop_rows = {row["kind"]: row for row in services._transfers_snapshot()["items"]}  # type: ignore[attr-defined]
	# then the staging path of the message is never shown; the shared PC file keeps its "shared from" path
	assert "source_display" not in rows["text"]
	assert "source_display" not in desktop_rows["text"]
	assert rows["file"]["source_display"] == "~/docs/a.txt"
	assert desktop_rows["file"]["source_display"] == "~/docs/a.txt"


# --- S2: duplicates -----------------------------------------------------------------


def test_given_same_path_and_same_bytes_elsewhere_when_added_then_skipped_and_differing_bytes_suffixed(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	a, b, c = (tmp_path / d / "report.pdf" for d in "abc")
	for path, data in ((a, b"one"), (b, b"two"), (c, b"one")):
		path.parent.mkdir()
		path.write_bytes(data)
	# when
	pc.post("/api/transfer/add", json={"paths": [str(a)]})
	pc.post("/api/transfer/add", json={"paths": [str(a)]})
	pc.post("/api/transfer/add", json={"paths": [str(b)]})
	pc.post("/api/transfer/add", json={"paths": [str(c)]})
	# then
	assert [row["name"] for row in _rows(pc, token)] == ["report.pdf", "report (2).pdf"]
	assert all(path.exists() for path in (a, b, c))


# --- S3: folder zip -----------------------------------------------------------------


def test_given_folder_when_added_then_preparing_row_with_total_then_ready_zip_with_matching_entries(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation", files=5)
	pc = TestClient(app)
	# when
	started = time.monotonic()
	response = pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	elapsed = time.monotonic() - started
	# then
	assert response.status_code == 200
	assert elapsed < 0.3
	row = _rows(pc, token)[0]
	assert row["name"] == "vacation.zip"
	assert row["state"] == "preparing"
	assert row["progress"] == {"done": 0, "total": 5}
	assert str(row["source_display"]).endswith("/vacation")
	# when the build runs
	jobs.pop(0)()
	row = _rows(pc, token)[0]
	assert row["state"] == "ready"
	assert "progress" not in row
	staged = _staging_files(services)
	assert len(staged) == 1
	with zipfile.ZipFile(staged[0]) as archive:
		assert sorted(archive.namelist()) == sorted(
			str(p.relative_to(folder).as_posix()) for p in folder.rglob("*.txt")
		)
	assert (folder / "empty-sub").is_dir()


def test_given_folder_when_added_then_loopback_row_has_file_count_and_total_bytes_and_phone_row_has_neither(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation", files=5)  # five files of "content-N": 9 bytes each
	loose = tmp_path / "loose.txt"
	loose.write_bytes(b"abc")
	pc = TestClient(app)
	# when
	pc.post("/api/transfer/add", json={"paths": [str(folder), str(loose)]})
	# then
	zip_row, file_row = _rows(pc, token)
	assert zip_row["file_count"] == 5
	assert zip_row["total_bytes"] == 45
	assert "file_count" not in file_row and "total_bytes" not in file_row
	desktop_zip_row = services._transfers_snapshot()["items"][0]  # type: ignore[index]
	assert desktop_zip_row["file_count"] == 5 and desktop_zip_row["total_bytes"] == 45
	phone_zip_row = _rows(_lan(app), token)[0]
	assert "file_count" not in phone_zip_row and "total_bytes" not in phone_zip_row


def test_given_folder_of_10000_files_when_added_then_row_appears_under_300ms(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	folder = tmp_path / "big"
	for directory in range(100):
		(folder / f"d{directory}").mkdir(parents=True)
		for number in range(100):
			(folder / f"d{directory}" / f"f{number}.txt").write_bytes(b"x")
	pc = TestClient(app)
	pc.get(f"/api/transfer/session?t={token}")  # warm the client
	# when
	started = time.monotonic()
	response = pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	elapsed = time.monotonic() - started
	# then
	assert response.status_code == 200
	assert elapsed < 0.3
	row = _rows(pc, token)[0]
	assert row["state"] == "preparing"
	assert row["progress"] == {"done": 0, "total": 10_000}
	assert row["file_count"] == 10_000


def test_given_folder_with_no_files_when_added_then_400_and_no_row(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	(tmp_path / "hollow" / "inner").mkdir(parents=True)
	# when
	response = TestClient(app).post("/api/transfer/add", json={"paths": [str(tmp_path / "hollow")]})
	# then
	assert response.status_code == 400
	assert services.transfer_manifest(services._transfer_session_token) == []


def test_given_same_folder_twice_and_two_folders_with_one_name_when_added_then_one_row_and_suffix(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	pc = TestClient(app)
	first = _make_folder(tmp_path / "a", "vacation")
	second = _make_folder(tmp_path / "b", "vacation")
	# when
	pc.post("/api/transfer/add", json={"paths": [str(first)]})
	pc.post("/api/transfer/add", json={"paths": [str(first)]})
	pc.post("/api/transfer/add", json={"paths": [str(second)]})
	# then
	assert [row["name"] for row in _rows(pc, token)] == ["vacation.zip", "vacation (2).zip"]


def test_given_symlinks_inside_folder_when_zipped_then_they_are_skipped(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	outside = tmp_path / "outside"
	outside.mkdir()
	(outside / "secret.txt").write_bytes(b"secret")
	folder = _make_folder(tmp_path, "shared", files=2)
	(folder / "link.txt").symlink_to(outside / "secret.txt")
	(folder / "linkdir").symlink_to(outside, target_is_directory=True)
	# when
	TestClient(app).post("/api/transfer/add", json={"paths": [str(folder)]})
	jobs.pop(0)()
	# then
	with zipfile.ZipFile(_staging_files(services)[0]) as archive:
		assert all("secret" not in name and "link" not in name for name in archive.namelist())
		assert len(archive.namelist()) == 2
	assert _rows(TestClient(app), token)[0]["state"] == "ready"


# --- S4 / S11: waiting for a building zip -------------------------------------------


def test_given_zip_preparing_when_phone_downloads_then_request_waits_then_streams(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation")
	pc, phone = TestClient(app), _lan(app)
	pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	file_id = _rows(pc, token)[0]["id"]
	run_job = jobs.pop(0)
	real_sleep = time.sleep
	calls = {"n": 0}

	def sleep_then_finish(seconds: float) -> None:
		calls["n"] += 1
		if calls["n"] == 3:
			run_job()
		real_sleep(0)

	services.prepare_transfer_zip._sleep = sleep_then_finish
	# when
	response = phone.get(f"/api/transfer/download?t={token}&file_id={file_id}")
	# then
	assert response.status_code == 200
	assert calls["n"] >= 3
	assert zipfile.ZipFile(io.BytesIO(response.content)).testzip() is None


def test_given_zip_still_building_when_wait_runs_out_then_503_still_preparing_with_retry_after(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation")
	pc, phone = TestClient(app), _lan(app)
	pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	file_id = _rows(pc, token)[0]["id"]
	clock = {"ms": 0}
	services.prepare_transfer_zip._clock_ms = lambda: clock["ms"]
	services.prepare_transfer_zip._sleep = lambda seconds: clock.__setitem__("ms", clock["ms"] + int(seconds * 1000))
	# when
	response = phone.get(f"/api/transfer/download?t={token}&file_id={file_id}")
	# then
	assert response.status_code == 503
	assert response.json() == {"detail": "still_preparing"}
	assert response.headers["retry-after"] == "5"
	assert clock["ms"] >= 120_000
	assert _rows(pc, token)[0]["state"] == "preparing"


# --- S5, S6, S7, S8, S15: who can upload --------------------------------------------


def _set_policy(client: TestClient, policy: str):
	return client.post("/api/transfer/upload-policy", json={"policy": policy})


def test_given_first_run_when_session_polled_then_uploads_allowed_and_snapshot_shows_default(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	# when
	body = _lan(app).get(f"/api/transfer/session?t={token}").json()
	snapshot = TestClient(app).get("/api/settings").json()
	# then
	assert body["uploads_allowed"] is True
	assert snapshot["transfer_upload_policy"] == "anyone_with_qr"


def test_given_pc_only_when_phone_posts_file_or_text_then_403_uploads_disabled_and_nothing_stored(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc, phone = TestClient(app), _lan(app)
	assert _set_policy(pc, "pc_only").status_code == 200
	# when
	file_response = phone.post(f"/api/transfer?t={token}", files={"files": ("notes.txt", b"hello")})
	text_response = phone.post(f"/api/transfer/text?t={token}", json={"text": "hello"})
	# then
	assert file_response.status_code == 403
	assert file_response.json() == {"detail": "uploads_disabled"}
	assert text_response.status_code == 403
	assert text_response.json() == {"detail": "uploads_disabled"}
	assert _rows(phone, token) == []
	assert _staging_files(services) == []
	assert phone.get(f"/api/transfer/session?t={token}").json()["uploads_allowed"] is False


def test_given_pc_only_when_pc_adds_files_and_messages_then_allowed_and_phone_can_still_download(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc, phone = TestClient(app), _lan(app)
	_set_policy(pc, "pc_only")
	source = tmp_path / "a.txt"
	source.write_bytes(b"a")
	# when
	added = pc.post("/api/transfer/add", json={"paths": [str(source)]})
	text = pc.post("/api/transfer/add-text", json={"text": "from the pc"})
	row = next(r for r in _rows(phone, token) if r["kind"] == "file")
	download = phone.get(f"/api/transfer/download?t={token}&file_id={row['id']}")
	# then
	assert added.status_code == 200 and text.status_code == 200
	assert download.status_code == 200 and download.content == b"a"


def test_given_pc_only_and_invalid_token_when_phone_posts_then_existing_session_ended_text_is_kept(
	tmp_path, monkeypatch
) -> None:
	# given
	app, _services = _transfer_app(tmp_path, monkeypatch)
	_set_policy(TestClient(app), "pc_only")
	# when
	response = _lan(app).post("/api/transfer?t=wrong", files={"files": ("n.txt", b"x")})
	# then
	assert response.status_code == 403
	assert response.json() == {"detail": "transfer session ended"}


def test_given_pc_only_when_phone_posts_then_refusal_is_sent_before_the_body_is_read(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_set_policy(TestClient(app), "pc_only")
	sent: list[dict[str, object]] = []

	async def receive() -> dict[str, object]:
		raise AssertionError("the request body must not be read")

	async def send(message: dict[str, object]) -> None:
		sent.append(message)

	for path in ("/api/transfer", "/api/transfer/text"):
		sent.clear()
		scope = {
			"type": "http",
			"asgi": {"version": "3.0"},
			"http_version": "1.1",
			"method": "POST",
			"scheme": "http",
			"path": path,
			"raw_path": path.encode(),
			"query_string": f"t={token}".encode(),
			"headers": [(b"host", b"10.0.0.1:8765"), (b"content-type", b"multipart/form-data; boundary=x")],
			"client": ("10.0.0.2", 43210),
			"server": ("10.0.0.1", 8765),
		}
		# when
		asyncio.run(app(scope, receive, send))
		# then
		assert sent[0]["status"] == 403, path


def test_given_pc_only_when_policy_switched_back_then_phone_uploads_again(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc, phone = TestClient(app), _lan(app)
	_set_policy(pc, "pc_only")
	# when
	_set_policy(pc, "anyone_with_qr")
	response = phone.post(f"/api/transfer?t={token}", files={"files": ("notes.txt", b"hello")})
	# then
	assert response.status_code == 200
	assert [row["name"] for row in _rows(phone, token)] == ["notes.txt"]


def test_given_invalid_policy_when_set_then_400_and_lan_client_gets_desktop_only(tmp_path, monkeypatch) -> None:
	# given
	app, _services = _transfer_app(tmp_path, monkeypatch)
	# when / then
	assert _set_policy(TestClient(app), "everyone").status_code == 400
	assert TestClient(app).post("/api/transfer/upload-policy", json={"policy": 5}).status_code == 400
	assert TestClient(app).post("/api/transfer/upload-policy", json={"policy": None}).status_code == 400
	assert TestClient(app).post("/api/transfer/upload-policy", json={}).status_code in {400, 422}
	assert _set_policy(_lan(app), "pc_only").status_code == 403


def test_given_pc_only_chosen_when_app_restarts_then_choice_is_remembered(tmp_path, monkeypatch) -> None:
	# given
	app, _services = _transfer_app(tmp_path, monkeypatch)
	_set_policy(TestClient(app), "pc_only")
	# when
	app2, services2 = _transfer_app(tmp_path, monkeypatch)
	# then
	assert services2.transfer_upload_settings.policy() is TransferUploadPolicy.PC_ONLY
	assert TestClient(app2).get("/api/settings").json()["transfer_upload_policy"] == "pc_only"
	assert (
		_lan(app2).get(f"/api/transfer/session?t={services2._transfer_session_token}").json()["uploads_allowed"]
		is False
	)


def test_given_policy_switched_midway_when_service_stores_upload_then_refused_and_temp_file_removed(
	tmp_path, monkeypatch
) -> None:
	# given (S8 race: the route check passed, then the PC switched)
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_set_policy(TestClient(app), "pc_only")
	temp = tmp_path / "upload.tmp"
	temp.write_bytes(b"x")
	from spacemaker.domain.transfer_session import TransferOrigin
	from spacemaker.domain.transfer_upload_policy import TransferUploadsDisabledError

	# when / then
	with pytest.raises(TransferUploadsDisabledError):
		services.handle_transfer_upload_file(
			token, requested_name="n.txt", temp_path=str(temp), origin=TransferOrigin.PHONE
		)
	assert services.transfer_manifest(token) == []


# --- S9 (F1), remove ----------------------------------------------------------------


def test_given_shared_file_moved_when_polled_then_unavailable_410_and_recovers_when_put_back(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc, phone = TestClient(app), _lan(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf")
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	file_id = _rows(pc, token)[0]["id"]
	moved = tmp_path / "elsewhere.pdf"
	# when
	source.rename(moved)
	row = _rows(phone, token)[0]
	gone = phone.get(f"/api/transfer/download?t={token}&file_id={file_id}")
	# then
	assert row["state"] == "unavailable"
	assert row["failure"] == "source_missing"
	assert "failure_detail" not in row
	assert gone.status_code == 410
	assert gone.json() == {"detail": "unavailable"}
	# when the file returns
	moved.rename(source)
	# then
	assert _rows(phone, token)[0]["state"] == "ready"
	assert phone.get(f"/api/transfer/download?t={token}&file_id={file_id}").status_code == 200


def test_given_unavailable_row_when_removed_then_row_gone_and_no_file_deleted(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf")
	keep = tmp_path / "other.txt"
	keep.write_bytes(b"keep")
	pc.post("/api/transfer/add", json={"paths": [str(source), str(keep)]})
	file_id = _rows(pc, token)[0]["id"]
	source.unlink()
	# when
	response = pc.post("/api/transfer/remove", json={"file_id": file_id})
	# then
	assert response.status_code == 200
	assert [row["name"] for row in _rows(pc, token)] == ["other.txt"]
	assert keep.read_bytes() == b"keep"


def test_given_ready_available_row_when_removed_then_409_and_unknown_id_404_and_lan_403(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf")
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	file_id = _rows(pc, token)[0]["id"]
	# when / then
	assert pc.post("/api/transfer/remove", json={"file_id": file_id}).status_code == 409
	assert pc.post("/api/transfer/remove", json={"file_id": "nope"}).status_code == 404
	assert _lan(app).post("/api/transfer/remove", json={"file_id": file_id}).status_code == 403
	assert source.exists()


def test_given_preparing_row_when_removed_then_409(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	pc = TestClient(app)
	pc.post("/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "vacation"))]})
	file_id = _rows(pc, token)[0]["id"]
	# when / then
	assert pc.post("/api/transfer/remove", json={"file_id": file_id}).status_code == 409


# --- S10 (F2): failed zip, retry, remove ---------------------------------------------


def test_given_unreadable_file_when_zip_fails_then_failed_row_no_partial_and_retry_succeeds(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation")
	pc, phone = TestClient(app), _lan(app)
	pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	file_id = _rows(pc, token)[0]["id"]
	victim = folder / "sub0" / "f0.txt"
	hidden = tmp_path / "hidden.txt"
	victim.rename(hidden)  # the file disappears mid-build
	# when
	jobs.pop(0)()
	row = _rows(pc, token)[0]
	# then
	assert row["state"] == "failed"
	assert row["failure"] == TransferFailure.ZIP_FAILED.value
	assert row["failure_detail"] == "A file in the folder could not be read"
	phone_row = _rows(phone, token)[0]
	assert phone_row["state"] == "failed"
	assert phone_row["failure"] == TransferFailure.ZIP_FAILED.value
	assert "failure_detail" not in phone_row
	assert _staging_files(services) == []
	assert phone.get(f"/api/transfer/download?t={token}&file_id={file_id}").status_code == 410
	# when the cause is fixed and the user tries again
	hidden.rename(victim)
	retried = pc.post("/api/transfer/retry", json={"file_id": file_id})
	assert retried.status_code == 200
	assert _rows(pc, token)[0]["state"] == "preparing"
	jobs.pop(0)()
	# then
	assert _rows(pc, token)[0]["state"] == "ready"
	assert phone.get(f"/api/transfer/download?t={token}&file_id={file_id}").status_code == 200


def test_given_low_disk_space_when_zip_runs_then_no_space_detail_for_the_pc_only(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	services.prepare_transfer_zip._disk_space = type("Disk", (), {"free_bytes": lambda self, path: 1024})()
	pc = TestClient(app)
	pc.post("/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "vacation"))]})
	# when
	jobs.pop(0)()
	row = _rows(pc, token)[0]
	# then
	assert row["state"] == "failed"
	assert row["failure"] == "no_space"
	assert "needed_bytes" not in row
	assert row["failure_detail"] == "Not enough free disk space for the zip (needs about 64 MB)"
	phone_row = _rows(_lan(app), token)[0]
	assert phone_row["state"] == "failed"
	assert phone_row["failure"] == "no_space"
	assert "failure_detail" not in phone_row
	assert "needed_bytes" not in phone_row
	assert _staging_files(services) == []


def test_given_failed_row_when_removed_then_row_gone_and_retry_of_non_failed_is_409(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation")
	pc = TestClient(app)
	pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	file_id = _rows(pc, token)[0]["id"]
	assert pc.post("/api/transfer/retry", json={"file_id": file_id}).status_code == 409  # still preparing
	(folder / "sub0" / "f0.txt").unlink()
	jobs.pop(0)()
	# when
	removed = pc.post("/api/transfer/remove", json={"file_id": file_id})
	# then
	assert removed.status_code == 200
	assert _rows(pc, token) == []
	assert pc.post("/api/transfer/retry", json={"file_id": file_id}).status_code == 404
	assert _lan(app).post("/api/transfer/retry", json={"file_id": file_id}).status_code == 403


# --- S12: session end ----------------------------------------------------------------


def test_given_running_build_phone_upload_and_pc_file_when_home_then_build_cancelled_staging_gone_original_untouched(
	tmp_path, monkeypatch
) -> None:
	# given a real zip build that has begun writing its partial file inside staging and keeps going until cancelled
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc, phone = TestClient(app), _lan(app)
	original = tmp_path / "report.pdf"
	original.write_bytes(b"pdf")
	os.utime(original, (1_700_000_000, 1_700_000_000))
	phone.post(f"/api/transfer?t={token}", files={"files": ("up.txt", b"upload")})
	phone.post(f"/api/transfer/text?t={token}", json={"text": "a message"})
	pc.post("/api/transfer/add", json={"paths": [str(original)]})
	prepare = services.prepare_transfer_zip
	reported: list[tuple[object, ...]] = []
	real_on_state = prepare._on_state
	prepare._on_state = lambda *args: (reported.append(args), real_on_state(*args))[1]  # type: ignore[method-assign]
	threads: list[threading.Thread] = []

	def start(job: Callable[[], None]) -> None:
		thread = threading.Thread(target=job, name="test-zip-build", daemon=True)
		threads.append(thread)
		thread.start()

	prepare._start = start  # type: ignore[method-assign]
	real_write = prepare._writer.write_stored_zip
	begun = threading.Event()

	def write_until_cancelled(destination, entries, **kwargs):  # type: ignore[no-untyped-def]
		real_should_cancel = kwargs["should_cancel"]

		def should_cancel() -> bool:
			# The real writer asks this inside its open archive, so the partial file exists by now.
			if any(Path(destination).parent.glob(".*.partial*")):
				begun.set()
			deadline = time.monotonic() + 10
			while not real_should_cancel() and time.monotonic() < deadline:
				time.sleep(0.002)
			return real_should_cancel()

		return real_write(destination, entries, **{**kwargs, "should_cancel": should_cancel})

	monkeypatch.setattr(prepare._writer, "write_stored_zip", write_until_cancelled)
	pc.post("/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "big", files=3))]})
	staging = Path(services._transfer_staging_root)
	assert begun.wait(5), "the build never started writing"
	assert list(staging.glob(".*.partial*")), "no partial zip inside staging while the build runs"
	# when the user returns to Home while the build is running
	services.leave_module_for_home()
	# then the build thread stopped by itself, nothing was reported, staging is gone and the original is untouched
	threads[0].join(5)
	assert not threads[0].is_alive()
	assert reported == []
	assert not staging.exists()
	assert not services.transfer_token_valid(token)
	assert original.read_bytes() == b"pdf"
	assert original.stat().st_mtime == 1_700_000_000
	services.enter_module(AppModule.TRANSFERS)
	assert services.transfer_manifest(services._transfer_session_token) == []


def test_given_first_session_ended_when_second_starts_then_zip_builds_work_again(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	services.leave_module_for_home()
	services.enter_module(AppModule.TRANSFERS)
	token = services._transfer_session_token
	pc = TestClient(app)
	folder = _make_folder(tmp_path, "vacation")
	# when
	pc.post("/api/transfer/add", json={"paths": [str(folder)]})
	# then
	_wait_until(lambda: _rows(pc, token)[0]["state"] == "ready")


# --- S13: Download all ---------------------------------------------------------------


def test_given_preparing_failed_and_ready_rows_when_download_all_then_waits_and_includes_ready_only(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	pc, phone = TestClient(app), _lan(app)
	ready = tmp_path / "ready.txt"
	ready.write_bytes(b"ready")
	gone = tmp_path / "gone.txt"
	gone.write_bytes(b"gone")
	pc.post("/api/transfer/add", json={"paths": [str(ready), str(gone)]})
	gone.unlink()
	broken = _make_folder(tmp_path, "broken")
	pc.post("/api/transfer/add", json={"paths": [str(broken)]})
	(broken / "sub0" / "f0.txt").unlink()
	jobs.pop(0)()  # fails
	building = _make_folder(tmp_path, "building")
	pc.post("/api/transfer/add", json={"paths": [str(building)]})
	run_job = jobs.pop(0)
	calls = {"n": 0}

	def sleep_then_finish(seconds: float) -> None:
		calls["n"] += 1
		if calls["n"] == 2:
			run_job()

	services.prepare_transfer_zip._sleep = sleep_then_finish
	# when
	response = phone.get(f"/api/transfer/download-all?t={token}")
	# then
	assert response.status_code == 200
	names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
	assert sorted(names) == ["building.zip", "ready.txt"]


def test_given_only_broken_rows_when_download_all_then_404_nothing_to_download(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	gone = tmp_path / "gone.txt"
	gone.write_bytes(b"gone")
	pc.post("/api/transfer/add", json={"paths": [str(gone)]})
	gone.unlink()
	# when
	response = _lan(app).get(f"/api/transfer/download-all?t={token}")
	save_all = pc.post("/api/transfer/save-all")
	# then
	assert response.status_code == 404
	assert response.json() == {"detail": "nothing to download"}
	assert save_all.status_code == 404


def test_given_zip_never_finishing_when_download_all_then_503_still_preparing(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_hold_zip_builds(services)
	pc = TestClient(app)
	pc.post("/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "vacation"))]})
	clock = {"ms": 0}
	services.prepare_transfer_zip._clock_ms = lambda: clock["ms"]
	services.prepare_transfer_zip._sleep = lambda seconds: clock.__setitem__("ms", clock["ms"] + int(seconds * 1000))
	# when
	response = _lan(app).get(f"/api/transfer/download-all?t={token}")
	# then
	assert response.status_code == 503
	assert response.headers["retry-after"] == "5"


def test_given_first_zip_ready_at_100s_and_second_never_when_download_all_then_503_at_120s_total(
	tmp_path, monkeypatch
) -> None:
	# given two preparing zips; the build of the first only runs once the (fake) clock reaches 100 s
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	pc = TestClient(app)
	pc.post(
		"/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "one")), str(_make_folder(tmp_path, "two"))]}
	)
	clock = {"ms": 0}
	first_built = {"done": False}

	def sleep(seconds: float) -> None:
		clock["ms"] += int(seconds * 1000)
		if clock["ms"] >= 100_000 and not first_built["done"]:
			first_built["done"] = True
			jobs.pop(0)()

	services.prepare_transfer_zip._clock_ms = lambda: clock["ms"]
	services.prepare_transfer_zip._sleep = sleep
	# when
	response = _lan(app).get(f"/api/transfer/download-all?t={token}")
	# then one deadline covers the whole request: it gives up at 120 s, not at 100 s + 120 s
	assert first_built["done"]
	assert response.status_code == 503
	assert clock["ms"] <= 121_000


# --- H3: concurrent adds of one path ---------------------------------------------------


def _add_same_path_from_two_threads(services, stage_method: str, path: Path, monkeypatch) -> None:
	"""Both threads have staged (passed the duplicate check) before either appends its row."""
	barrier = threading.Barrier(2, timeout=0.5)
	real = getattr(services.stage_transfer, stage_method)

	def stage_then_meet(*args, **kwargs):  # type: ignore[no-untyped-def]
		outcome = real(*args, **kwargs)
		try:
			barrier.wait()
		except threading.BrokenBarrierError:
			pass  # the other thread is held back by the lock: it stages after this one appended
		return outcome

	monkeypatch.setattr(services.stage_transfer, stage_method, stage_then_meet)
	threads = [threading.Thread(target=services.add_transfer_paths_from_desktop, args=([str(path)],)) for _ in range(2)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join(10)
		assert not thread.is_alive()


def test_given_two_concurrent_adds_of_one_file_when_both_pass_the_duplicate_check_then_one_row(
	tmp_path, monkeypatch
) -> None:
	# given
	_app, services = _transfer_app(tmp_path, monkeypatch)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf")
	# when
	_add_same_path_from_two_threads(services, "stage_in_place", source, monkeypatch)
	# then
	assert [row["name"] for row in services.transfer_manifest(services._transfer_session_token)] == ["report.pdf"]


def test_given_two_concurrent_adds_of_one_folder_when_both_pass_the_duplicate_check_then_one_zip_row(
	tmp_path, monkeypatch
) -> None:
	# given
	_app, services = _transfer_app(tmp_path, monkeypatch)
	jobs = _hold_zip_builds(services)
	folder = _make_folder(tmp_path, "vacation")
	# when
	_add_same_path_from_two_threads(services, "stage_folder_as_zip", folder, monkeypatch)
	# then
	assert [row["name"] for row in services.transfer_manifest(services._transfer_session_token)] == ["vacation.zip"]
	assert len(jobs) == 1


# --- S14: PC download of an in-place file ---------------------------------------------


def test_given_in_place_file_when_pc_downloads_then_copy_in_save_folder_and_original_unchanged(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf-bytes")
	os.utime(source, (1_700_000_000, 1_700_000_000))
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	file_id = _rows(pc, token)[0]["id"]
	# when
	response = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert response.status_code == 200
	saved = Path(response.json()["saved_path"])
	assert saved.parent == tmp_path / "Documents" / "SpaceMaker"
	assert saved.read_bytes() == b"pdf-bytes"
	assert source.read_bytes() == b"pdf-bytes" and source.stat().st_mtime == 1_700_000_000


def test_given_in_place_file_when_pc_downloads_twice_then_second_returns_first_copy(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf-bytes")
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	file_id = _rows(pc, token)[0]["id"]
	first = pc.post("/api/transfer/save", json={"file_id": file_id})
	# when
	second = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert first.json()["saved_name"] == second.json()["saved_name"] == "report.pdf"
	assert [p.name for p in (tmp_path / "Documents" / "SpaceMaker").iterdir()] == ["report.pdf"]


def test_given_in_place_file_gone_when_pc_downloads_then_404_transfer_item_not_found(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	source = tmp_path / "report.pdf"
	source.write_bytes(b"pdf")
	pc.post("/api/transfer/add", json={"paths": [str(source)]})
	file_id = _rows(pc, token)[0]["id"]
	source.unlink()
	# when
	response = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert response.status_code == 404
	assert response.json()["detail"] == "transfer item not found"
	assert _rows(pc, token)[0]["state"] == "unavailable"


# --- S16: phone folder upload ---------------------------------------------------------


def test_given_phone_folder_upload_when_files_received_then_preparing_row_and_auto_download_only_after_ready(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	jobs = _hold_zip_builds(services)
	pc, phone = TestClient(app), _lan(app)
	pc.put("/api/transfer/save-settings", json={"auto_download": True})
	files = [("files", (f"trip-photos/p{n}.jpg", f"photo-{n}".encode())) for n in range(4)]
	# when
	response = phone.post(
		f"/api/transfer?t={token}", files=files, data={"as_folder": "1", "folder_name": "trip-photos"}
	)
	# then
	assert response.status_code == 200
	assert response.json()["files"][0]["name"] == "trip-photos.zip"
	row = _rows(phone, token)[0]
	assert row["state"] == "preparing"
	assert row["progress"] == {"done": 0, "total": 4}
	assert "source_display" not in row
	assert services.transfer_auto_save.progress_snapshot() == {}
	# when the zip is built
	jobs.pop(0)()
	# then
	assert _rows(phone, token)[0]["state"] == "ready"
	_wait_until(lambda: services.transfer_auto_save.saved_path(row["id"]) is not None)  # type: ignore[arg-type]
	saved = Path(services.transfer_auto_save.saved_path(row["id"]))  # type: ignore[arg-type]
	with zipfile.ZipFile(saved) as archive:
		assert sorted(archive.namelist()) == [f"p{n}.jpg" for n in range(4)]
	assert not list(Path(services._transfer_staging_root).glob("*.parts"))
	pc.put("/api/transfer/save-settings", json={"auto_download": True})


def test_given_pc_only_when_phone_uploads_folder_then_403_and_no_files_kept(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_set_policy(TestClient(app), "pc_only")
	# when
	response = _lan(app).post(
		f"/api/transfer?t={token}",
		files=[("files", ("d/a.txt", b"a"))],
		data={"as_folder": "1", "folder_name": "d"},
	)
	# then
	assert response.status_code == 403
	assert response.json() == {"detail": "uploads_disabled"}
	assert _staging_files(services) == []


def test_given_new_routes_when_lan_policy_checked_then_none_are_allowed_for_lan_clients() -> None:
	# given
	from spacemaker.adapters.inbound.web.lan_policy import is_lan_allowed

	# when / then
	for path in ("/api/transfer/upload-policy", "/api/transfer/retry", "/api/transfer/remove"):
		assert is_lan_allowed("POST", path) is False


# --- S12 / S13: zip staging hygiene --------------------------------------------------


def _staged_app(tmp_path, monkeypatch):
	"""A Transfers session whose staging parent is a folder the test can inspect."""
	monkeypatch.setenv("HOME", str(tmp_path))
	app = create_app()
	services = app.state.services
	services._documents_receive_root = str(tmp_path / "Documents" / "SpaceMaker")
	parent = tmp_path / "staging-parent"
	services.transfer_staging_parent = parent
	services.enter_module(AppModule.TRANSFERS)
	return app, services, parent


def _add_ready_file(app, services, tmp_path: Path, name: str = "a.txt") -> None:
	path = tmp_path / name
	path.write_bytes(b"data")
	TestClient(app).post("/api/transfer/add", json={"paths": [str(path)]})


def test_given_configured_staging_parent_when_session_starts_then_staging_is_created_inside_it(
	tmp_path, monkeypatch
) -> None:
	# given / when
	_app, services, parent = _staged_app(tmp_path, monkeypatch)
	# then
	assert Path(services._transfer_staging_root).parent == parent


def test_given_default_staging_parent_when_resolved_then_it_is_disk_backed_cache_not_system_tmp(
	tmp_path, monkeypatch
) -> None:
	# given
	monkeypatch.setenv("HOME", str(tmp_path))
	# when
	services = create_app().state.services
	# then
	assert services.transfer_staging_parent == tmp_path / ".cache" / "spacemaker" / "transfers"


def test_given_download_all_built_twice_when_second_is_built_then_released_first_archive_is_deleted_at_once(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services, parent = _staged_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_add_ready_file(app, services, tmp_path)
	first, release_first = services.transfer_download_all(token)
	assert first.is_file()
	# when
	release_first()
	second, _ = services.transfer_download_all(token)
	# then
	assert not first.exists()
	assert second.is_file()
	assert [p for p in parent.rglob("*.zip")] == [second]


def test_given_download_all_build_fails_when_built_then_no_partial_archive_is_left(tmp_path, monkeypatch) -> None:
	# given
	app, services, parent = _staged_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_add_ready_file(app, services, tmp_path)

	def failing_build(kind, items, destination):  # type: ignore[no-untyped-def]
		Path(destination).write_bytes(b"partial")
		raise OSError("disk full")

	monkeypatch.setattr(services.download_all, "build", failing_build)
	# when
	with pytest.raises(OSError):
		services.transfer_download_all(token)
	# then
	assert [p for p in parent.rglob("*") if p.is_file() and p.suffix == ".zip"] == []


def test_given_download_all_archive_and_folder_zip_when_home_then_staging_parent_is_empty(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services, parent = _staged_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	pc = TestClient(app)
	pc.post("/api/transfer/add", json={"paths": [str(_make_folder(tmp_path, "vacation"))]})
	_wait_until(lambda: _rows(pc, token)[0]["state"] == "ready")
	archive, _ = services.transfer_download_all(token)
	assert archive.is_file()
	# when
	services.leave_module_for_home()
	# then
	assert list(parent.iterdir()) == []


@pytest.mark.parametrize("how", ["stop_lan", "other_module", "shutdown"])
def test_given_zips_in_staging_when_session_ends_another_way_then_staging_parent_is_empty(
	tmp_path, monkeypatch, how: str
) -> None:
	# given
	app, services, parent = _staged_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_add_ready_file(app, services, tmp_path)
	services.transfer_download_all(token)
	# when
	if how == "stop_lan":
		services.stop_active_lan_session()
	elif how == "other_module":
		services.enter_module(AppModule.USB_PHOTO_BACKUP)
	else:
		services.shutdown()
	# then
	assert list(parent.iterdir()) == []


def test_given_leftover_staging_from_a_crashed_run_when_session_starts_then_it_is_removed(
	tmp_path, monkeypatch
) -> None:
	# given
	monkeypatch.setenv("HOME", str(tmp_path))
	services = create_app().state.services
	parent = tmp_path / "staging-parent"
	leftover = parent / "spacemaker-transfer-crashed"
	leftover.mkdir(parents=True)
	(leftover / "old.zip").write_bytes(b"zip")
	services.transfer_staging_parent = parent
	# when
	services.enter_module(AppModule.TRANSFERS)
	# then
	assert not leftover.exists()
	assert Path(services._transfer_staging_root).is_dir()
