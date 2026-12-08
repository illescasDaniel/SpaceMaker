"""SDD-002 amendment (2026-12-08): an item already saved in a session is not saved twice (routes)."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from spacemaker.bootstrap.services import create_app
from spacemaker.domain.app_module import AppModule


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
	docs = tmp_path / "Documents" / "SpaceMaker"
	services._documents_receive_root = str(docs)
	services.enter_module(AppModule.TRANSFERS)
	return app, services, docs


def _wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
	deadline = time.monotonic() + timeout
	while not predicate():
		assert time.monotonic() < deadline, "condition not reached"
		time.sleep(0.005)


def _phone_upload(app, services, name: str, content: bytes) -> str:
	token = services._transfer_session_token
	response = _lan(app).post(f"/api/transfer?t={token}", files=[("files", (name, content))])
	assert response.status_code == 200
	return response.json()["files"][0]["id"]


def _files(folder: Path) -> list[str]:
	return sorted(path.name for path in folder.iterdir())


def test_given_auto_saved_phone_item_when_download_pressed_then_same_path_and_one_file(tmp_path, monkeypatch) -> None:
	# given
	app, services, docs = _transfer_app(tmp_path, monkeypatch)
	pc = TestClient(app)
	file_id = _phone_upload(app, services, "notes.txt", b"keep")
	_wait_until(lambda: services.transfer_auto_save.saved_path(file_id) is not None)
	# when
	response = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert response.status_code == 200
	assert response.json()["saved_name"] == "notes.txt"
	assert response.json()["saved_path"] == str(docs / "notes.txt")
	assert _files(docs) == ["notes.txt"]
	services.shutdown()


def test_given_auto_download_off_when_download_pressed_twice_then_one_file(tmp_path, monkeypatch) -> None:
	# given
	app, services, docs = _transfer_app(tmp_path, monkeypatch)
	pc = TestClient(app)
	pc.put("/api/transfer/save-settings", json={"auto_download": False})
	file_id = _phone_upload(app, services, "notes.txt", b"keep")
	# when
	first = pc.post("/api/transfer/save", json={"file_id": file_id})
	second = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert first.json()["saved_path"] == second.json()["saved_path"] == str(docs / "notes.txt")
	assert _files(docs) == ["notes.txt"]
	services.shutdown()


def test_given_saved_file_deleted_when_download_pressed_then_new_copy_written(tmp_path, monkeypatch) -> None:
	# given
	app, services, docs = _transfer_app(tmp_path, monkeypatch)
	pc = TestClient(app)
	pc.put("/api/transfer/save-settings", json={"auto_download": False})
	file_id = _phone_upload(app, services, "notes.txt", b"keep")
	first = pc.post("/api/transfer/save", json={"file_id": file_id})
	Path(first.json()["saved_path"]).unlink()
	# when
	second = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert second.status_code == 200
	assert second.json()["saved_path"] == str(docs / "notes.txt")
	assert (docs / "notes.txt").read_bytes() == b"keep"
	assert _files(docs) == ["notes.txt"]
	services.shutdown()


def test_given_other_file_with_same_name_in_folder_when_download_pressed_then_suffix(tmp_path, monkeypatch) -> None:
	# given
	app, services, docs = _transfer_app(tmp_path, monkeypatch)
	pc = TestClient(app)
	pc.put("/api/transfer/save-settings", json={"auto_download": False})
	docs.mkdir(parents=True)
	(docs / "notes.txt").write_bytes(b"someone else's")
	file_id = _phone_upload(app, services, "notes.txt", b"keep")
	# when
	first = pc.post("/api/transfer/save", json={"file_id": file_id})
	second = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert first.json()["saved_name"] == second.json()["saved_name"] == "notes (2).txt"
	assert (docs / "notes.txt").read_bytes() == b"someone else's"
	assert _files(docs) == ["notes (2).txt", "notes.txt"]
	services.shutdown()


def test_given_saved_item_when_save_folder_changed_then_download_copies_into_new_folder(
	tmp_path, monkeypatch
) -> None:  # S5
	# given
	app, services, docs = _transfer_app(tmp_path, monkeypatch)
	pc = TestClient(app)
	file_id = _phone_upload(app, services, "notes.txt", b"keep")
	_wait_until(lambda: services.transfer_auto_save.saved_path(file_id) is not None)
	received = tmp_path / "Received"
	received.mkdir()
	pc.put("/api/transfer/save-settings", json={"folder": str(received)})
	# when
	response = pc.post("/api/transfer/save", json={"file_id": file_id})
	# then
	assert response.status_code == 200
	assert response.json()["saved_path"] == str(received / "notes.txt")
	assert (received / "notes.txt").read_bytes() == b"keep"
	assert (docs / "notes.txt").read_bytes() == b"keep"
	assert _files(docs) == ["notes.txt"]
	services.shutdown()
