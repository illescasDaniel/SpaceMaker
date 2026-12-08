from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from spacemaker.bootstrap.services import create_app
from spacemaker.domain.transfer_save import TransferSaveFailedError, TransferSaveFailure


pytestmark = pytest.mark.integration


def test_given_relative_save_folder_when_put_settings_then_400() -> None:
	# given
	client = TestClient(create_app())
	# when
	response = client.put("/api/transfer/save-settings", json={"folder": "Documents/x"})
	# then
	assert response.status_code == 400


def test_given_switch_off_when_put_settings_then_snapshot_reports_off() -> None:
	# given
	client = TestClient(create_app())
	# when
	client.put("/api/transfer/save-settings", json={"auto_download": False})
	snap = client.get("/api/settings").json()
	# then
	assert snap["transfer_save"]["auto_download"] is False
	# restore the default so later tests see the usual state
	client.put("/api/transfer/save-settings", json={"auto_download": True})


def test_given_unknown_item_when_open_file_then_409_with_f3() -> None:
	# given
	client = TestClient(create_app())
	# when
	response = client.post("/api/transfer/open-file", json={"file_id": "nope"})
	# then
	assert response.status_code == 409
	assert response.json()["detail"]["failure"] == "F3"


def test_given_manual_save_fails_when_download_then_409_with_failure_id(monkeypatch: pytest.MonkeyPatch) -> None:
	# given
	app = create_app()
	client = TestClient(app)
	services = app.state.services

	def fail(file_id: str, *args: object, **kwargs: object) -> dict[str, str]:
		raise TransferSaveFailedError(TransferSaveFailure.FOLDER_NOT_WRITABLE)

	monkeypatch.setattr(services, "save_transfer_item_to_documents", fail)
	# when
	response = client.post("/api/transfer/save", json={"file_id": "nope"})
	# then
	assert response.status_code == 409
	assert response.json()["detail"]["failure"] == "F1"


class _RecordingOpener:
	def __init__(self) -> None:
		self.opened_folders: list[str] = []

	def real_path(self, path: str) -> str:
		return path

	def open_file(self, path: str) -> None: ...

	def open_folder(self, path: str) -> None:
		self.opened_folders.append(path)


def _app_with_docs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, docs: Path) -> tuple[TestClient, _RecordingOpener]:
	monkeypatch.setenv("HOME", str(tmp_path))
	app = create_app()
	services = app.state.services
	services._documents_receive_root = str(docs)
	opener = _RecordingOpener()
	monkeypatch.setattr(services.transfer_save_folder, "_opener", opener)
	return TestClient(app), opener


def test_given_existing_save_folder_when_post_open_folder_then_200_and_folder_opened(
	tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	# given
	docs = tmp_path / "Documents" / "SpaceMaker"
	docs.mkdir(parents=True)
	client, opener = _app_with_docs(tmp_path, monkeypatch, docs)
	# when
	response = client.post("/api/transfer/open-folder")
	# then
	assert response.status_code == 200
	assert opener.opened_folders == [str(docs)]


def test_given_missing_save_folder_when_post_open_folder_then_404_with_f8(
	tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	# given
	client, opener = _app_with_docs(tmp_path, monkeypatch, tmp_path / "does-not-exist")
	# when
	response = client.post("/api/transfer/open-folder")
	# then
	assert response.status_code == 404
	assert response.json()["detail"]["failure"] == "F8"
	assert opener.opened_folders == []
