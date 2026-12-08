from __future__ import annotations

import io
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from spacemaker.bootstrap.services import create_app
from spacemaker.domain.app_module import AppModule
from spacemaker.domain.transfer_session import TransferIngestDisposition, TransferOrigin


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


def _rows(client: TestClient, token: str) -> list[dict[str, object]]:
	return client.get(f"/api/transfer/session?t={token}").json()["files"]


def test_given_phone_with_token_when_post_text_then_added_and_polled_as_text_row(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	# when
	response = phone.post(f"/api/transfer/text?t={token}", json={"text": "hello phone"})
	# then
	assert response.status_code == 200
	body = response.json()
	assert body["status"] == "added"
	assert re.fullmatch(r"Message \d\d-\d\d\.txt", body["name"])
	rows = _rows(phone, token)
	assert len(rows) == 1
	assert rows[0]["id"] == body["id"]
	assert rows[0]["kind"] == "text"
	assert rows[0]["origin"] == "phone"
	assert rows[0]["preview"] == "hello phone"
	assert rows[0]["truncated"] is False


def test_given_loopback_when_post_add_text_then_added_as_pc_row(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	# when
	response = TestClient(app).post("/api/transfer/add-text", json={"text": "from pc"})
	# then
	assert response.status_code == 200
	assert response.json()["status"] == "added"
	rows = services.transfer_manifest(services._transfer_session_token)
	assert [(r["kind"], r["origin"]) for r in rows] == [("text", "pc")]


def test_given_lan_client_when_post_add_text_then_403_and_nothing_added(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	# when
	response = _lan(app).post(f"/api/transfer/add-text?t={token}", json={"text": "sneaky"})
	# then
	assert response.status_code == 403
	assert services.transfer_manifest(token) == []


@pytest.mark.parametrize("route", ["/api/transfer/text?t={t}", "/api/transfer/add-text"])
def test_given_whitespace_text_when_post_then_400_text_required(tmp_path, monkeypatch, route) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	client = _lan(app) if "{t}" in route else TestClient(app)
	# when
	response = client.post(route.format(t=token), json={"text": " \n\t "})
	# then
	assert response.status_code == 400
	assert response.json()["detail"] == "text required"
	assert services.transfer_manifest(token) == []


def test_given_text_with_nul_when_post_then_400_invalid_text(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	# when
	response = _lan(app).post(f"/api/transfer/text?t={token}", json={"text": "a\x00b"})
	# then
	assert response.status_code == 400
	assert response.json()["detail"] == "invalid text"
	assert services.transfer_manifest(token) == []


_SURROGATE_BODY = '{"text": "a\\ud800b"}'


@pytest.mark.parametrize("route", ["/api/transfer/text?t={t}", "/api/transfer/add-text"])
def test_given_unpaired_surrogate_when_post_then_400_invalid_text_and_nothing_stored(
	tmp_path, monkeypatch, route
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	client = _lan(app) if "{t}" in route else TestClient(app)
	staged_before = list(Path(services._transfer_staging_root).rglob("*"))
	# when
	response = client.post(route.format(t=token), content=_SURROGATE_BODY, headers={"content-type": "application/json"})
	# then
	assert response.status_code == 400
	assert response.json()["detail"] == "invalid text"
	assert services.transfer_manifest(token) == []
	assert list(Path(services._transfer_staging_root).rglob("*")) == staged_before


def test_given_twenty_threads_posting_different_texts_in_same_minute_when_concurrent_then_names_distinct(
	tmp_path, monkeypatch
) -> None:
	# given
	_app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	frozen = datetime(2026, 12, 2, 10, 30)
	fake_datetime = type("FakeDatetime", (), {"now": staticmethod(lambda: frozen)})
	monkeypatch.setattr("spacemaker.bootstrap.services.lan_sessions.datetime", fake_datetime)

	def post(index: int) -> None:
		services.add_transfer_text(f"text {index}", TransferOrigin.PHONE)

	# when
	with ThreadPoolExecutor(max_workers=20) as pool:
		list(pool.map(post, range(20)))
	# then
	names = [str(row["name"]) for row in services.transfer_manifest(token)]
	assert len(names) == 20
	assert len(set(names)) == 20


def test_given_ended_session_when_phone_posts_text_then_403_session_ended(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	services.leave_module_for_home()
	# when
	response = _lan(app).post(f"/api/transfer/text?t={token}", json={"text": "late"})
	# then
	assert response.status_code == 403
	assert response.json()["detail"] == "transfer session ended"


def test_given_ended_session_when_pc_posts_add_text_then_403_session_ended(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	services.leave_module_for_home()
	# when
	response = TestClient(app).post("/api/transfer/add-text", json={"text": "late"})
	# then
	assert response.status_code == 403
	assert response.json()["detail"] == "transfer session ended"


def test_given_same_text_from_phone_and_pc_when_posted_then_second_is_duplicate_with_first_id(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	first = _lan(app).post(f"/api/transfer/text?t={token}", json={"text": "same"}).json()
	# when
	second = TestClient(app).post("/api/transfer/add-text", json={"text": "same"})
	# then
	assert second.status_code == 200
	assert second.json()["status"] == "skipped_duplicate"
	assert second.json()["id"] == first["id"]
	assert len(services.transfer_manifest(token)) == 1


def test_given_one_megabyte_text_when_posted_then_preview_truncated_and_full_text_readable(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	text = ("lorem ipsum \xe9\n" * 90000)[: 1024 * 1024]
	# when
	response = phone.post(f"/api/transfer/text?t={token}", json={"text": text})
	# then
	assert response.status_code == 200
	row = _rows(phone, token)[0]
	assert len(row["preview"]) <= 200
	assert row["truncated"] is True
	full = phone.get(f"/api/transfer/text?t={token}&file_id={response.json()['id']}")
	assert full.status_code == 200
	assert full.content.decode("utf-8") == text
	assert full.headers["content-type"] == "text/plain; charset=utf-8"
	assert full.headers["x-content-type-options"] == "nosniff"


def test_given_text_row_when_download_then_bytes_text_plain_and_txt_name(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	sent = phone.post(f"/api/transfer/text?t={token}", json={"text": "dl me \xfc"}).json()
	# when
	response = phone.get(f"/api/transfer/download?t={token}&file_id={sent['id']}")
	# then
	assert response.status_code == 200
	assert response.content == "dl me \xfc".encode()
	assert response.headers["content-type"] == "text/plain; charset=utf-8"
	assert response.headers["x-content-type-options"] == "nosniff"
	assert sent["name"] in response.headers["content-disposition"]
	assert sent["name"].endswith(".txt")


def test_given_text_row_when_download_all_then_zip_contains_text_file(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	sent = phone.post(f"/api/transfer/text?t={token}", json={"text": "zipped"}).json()
	# when
	response = phone.get(f"/api/transfer/download-all?t={token}")
	# then
	assert response.status_code == 200
	with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
		assert archive.read(sent["name"]) == b"zipped"


def test_given_staged_text_when_session_ends_then_staged_files_removed(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	_lan(app).post(f"/api/transfer/text?t={token}", json={"text": "bye"})
	staging = Path(services._transfer_staging_root)
	assert list(staging.rglob("*"))
	# when
	services.leave_module_for_home()
	# then
	assert not staging.exists()


def test_given_twenty_threads_posting_same_text_when_concurrent_then_exactly_one_row(tmp_path, monkeypatch) -> None:
	# given
	_app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token

	def post(_index: int) -> TransferIngestDisposition:
		return services.add_transfer_text("racing text", TransferOrigin.PHONE).disposition

	# when
	with ThreadPoolExecutor(max_workers=20) as pool:
		dispositions = list(pool.map(post, range(20)))
	# then
	assert dispositions.count(TransferIngestDisposition.ADDED) == 1
	assert len(services.transfer_manifest(token)) == 1
	assert len(list(Path(services._transfer_staging_root).rglob("*"))) == 1


def test_given_lan_client_when_get_text_without_token_then_403(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	sent = _lan(app).post(f"/api/transfer/text?t={token}", json={"text": "secret"}).json()
	# when
	response = _lan(app).get(f"/api/transfer/text?file_id={sent['id']}")
	# then
	assert response.status_code == 403


def test_given_loopback_when_get_text_without_token_then_200(tmp_path, monkeypatch) -> None:
	# given
	app, _services = _transfer_app(tmp_path, monkeypatch)
	sent = TestClient(app).post("/api/transfer/add-text", json={"text": "pc text"}).json()
	# when
	response = TestClient(app).get(f"/api/transfer/text?file_id={sent['id']}")
	# then
	assert response.status_code == 200
	assert response.text == "pc text"


def test_given_unknown_or_missing_id_when_get_text_then_404(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	# when
	unknown = phone.get(f"/api/transfer/text?t={token}&file_id=nope")
	missing = phone.get(f"/api/transfer/text?t={token}")
	# then
	assert unknown.status_code == 404
	assert missing.status_code == 404
	assert missing.json()["detail"] == "file not found"


def test_given_file_row_when_get_text_then_404(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	temp = tmp_path / "in" / "a.bin"
	temp.parent.mkdir(parents=True)
	temp.write_bytes(b"x")
	item = services.handle_transfer_upload_file(
		token, requested_name="a.bin", temp_path=str(temp), origin=TransferOrigin.PHONE
	)
	assert item is not None
	# when
	response = _lan(app).get(f"/api/transfer/text?t={token}&file_id={item.file_id}")
	# then
	assert response.status_code == 404


def test_given_session_ends_between_stage_and_commit_when_add_text_then_permission_error_and_no_orphan(
	tmp_path, monkeypatch
) -> None:
	# given
	_app, services = _transfer_app(tmp_path, monkeypatch)
	staging = Path(services._transfer_staging_root)
	original = services.stage_text_message.stage

	def stage_then_end(*args, **kwargs):  # type: ignore[no-untyped-def]
		outcome = original(*args, **kwargs)
		with services._wifi_token_lock:
			services._transfer_session_token = ""
		return outcome

	services.stage_text_message.stage = stage_then_end  # type: ignore[method-assign]
	# when / then
	with pytest.raises(PermissionError, match="transfer session ended"):
		services.add_transfer_text("racing end", TransferOrigin.PHONE)
	assert not list(staging.rglob("*"))


def test_given_text_with_mixed_newlines_when_get_text_then_exact_string_and_staged_bytes_match(
	tmp_path, monkeypatch
) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	text = "a\r\nb\rc\nd\te é中"
	file_id = phone.post(f"/api/transfer/text?t={token}", json={"text": text}).json()["id"]
	# when
	response = phone.get(f"/api/transfer/text?t={token}&file_id={file_id}")
	# then
	assert response.status_code == 200
	assert response.content.decode("utf-8") == text
	item = next(i for i in services._transfer_items if i.file_id == file_id)
	assert Path(item.source_path).read_bytes() == text.encode("utf-8")


def test_given_long_and_short_texts_when_polling_session_then_truncated_is_json_boolean(tmp_path, monkeypatch) -> None:
	# given
	app, services = _transfer_app(tmp_path, monkeypatch)
	token = services._transfer_session_token
	phone = _lan(app)
	long_id = phone.post(f"/api/transfer/text?t={token}", json={"text": "x" * 500}).json()["id"]
	short_id = phone.post(f"/api/transfer/text?t={token}", json={"text": "short"}).json()["id"]
	# when
	rows = {row["id"]: row for row in _rows(phone, token)}
	# then
	assert rows[long_id]["truncated"] is True
	assert rows[short_id]["truncated"] is False
