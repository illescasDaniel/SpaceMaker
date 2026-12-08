from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from spacemaker.adapters.inbound.web.leased_file_response import LeasedFileResponse
from spacemaker.bootstrap.services import AppServices
from spacemaker.domain.app_module import AppModule
from spacemaker.domain.download_all import DownloadAllBuildError
from spacemaker.domain.transfer_session import TransferOrigin


class _FakeBuilder:
	def __init__(self) -> None:
		self.fail = False

	def build(self, kind, items, destination) -> None:
		Path(destination).write_bytes(b"zip")
		if self.fail:
			raise DownloadAllBuildError("disk full")


def _services(tmp_path: Path) -> tuple[AppServices, _FakeBuilder]:
	services = AppServices(port=8765, bind_host="127.0.0.1")
	services._documents_receive_root = str(tmp_path / "Documents" / "SpaceMaker")
	services.transfer_staging_parent = tmp_path / "staging"
	services.enter_module(AppModule.TRANSFERS)
	builder = _FakeBuilder()
	services.download_all = builder  # type: ignore[assignment]
	temp = tmp_path / "incoming" / "a.txt"
	temp.parent.mkdir(parents=True)
	temp.write_bytes(b"a")
	services.handle_transfer_upload_file(
		services._transfer_session_token, requested_name="a.txt", temp_path=str(temp), origin=TransferOrigin.PHONE
	)
	return services, builder


def _zips(services: AppServices) -> list[Path]:
	return sorted(Path(services._transfer_staging_root).glob("*.zip"))


def test_given_leased_archive_when_second_build_then_first_stays_until_released(tmp_path) -> None:
	# given
	services, _ = _services(tmp_path)
	token = services._transfer_session_token
	first, release_first = services.transfer_download_all(token)
	# when
	second, release_second = services.transfer_download_all(token)
	# then
	assert first.is_file()
	assert second.is_file()
	assert services._transfer_archives.current == second
	assert first in services._transfer_archives.stale
	# when
	release_first()
	# then
	assert not first.exists()
	assert second.is_file()
	release_second()
	assert second.is_file()
	services.shutdown()


def test_given_failed_second_build_when_built_then_first_stays_current_and_partial_removed(tmp_path) -> None:
	# given
	services, builder = _services(tmp_path)
	token = services._transfer_session_token
	first, release_first = services.transfer_download_all(token)
	builder.fail = True
	# when
	with pytest.raises(DownloadAllBuildError):
		services.transfer_download_all(token)
	# then
	assert _zips(services) == [first]
	assert services._transfer_archives.current == first
	release_first()
	assert first.is_file()
	services.shutdown()


def test_given_lease_out_when_session_ends_then_staging_removed_and_late_release_is_noop(tmp_path) -> None:
	# given
	services, _ = _services(tmp_path)
	_, release = services.transfer_download_all(services._transfer_session_token)
	root = Path(services._transfer_staging_root)
	# when
	services.leave_module_for_home()
	# then
	assert not root.exists()
	release()
	release()
	services.shutdown()


def test_given_archive_leased_by_download_when_desktop_save_all_then_current_archive_stays(tmp_path) -> None:
	# given
	services, _ = _services(tmp_path)
	archive, release = services.transfer_download_all(services._transfer_session_token)
	# when
	services.save_transfer_all_to_documents()
	# then
	assert archive.is_file()
	release()
	assert not archive.exists()
	services.shutdown()


async def _receive() -> dict[str, str]:
	return {"type": "http.disconnect"}


def _scope(range_header: bytes | None = None) -> dict[str, object]:
	headers = [(b"range", range_header)] if range_header else []
	return {"type": "http", "method": "GET", "headers": headers, "path": "/x"}


def test_given_send_fails_after_start_when_leased_response_called_then_lease_released_once(tmp_path) -> None:
	# given
	services, _ = _services(tmp_path)
	path, release = services.transfer_download_all(services._transfer_session_token)
	services.transfer_download_all(services._transfer_session_token)[1]()
	assert path in services._transfer_archives.stale
	response = LeasedFileResponse(path, release)

	async def send(message) -> None:
		if message["type"] == "http.response.body":
			raise OSError("client gone")

	# when
	with pytest.raises(OSError):
		asyncio.run(response(_scope(), _receive, send))
	# then
	assert not path.exists()
	assert services._transfer_archives.leases.get(path, 0) == 0
	release()
	assert services._transfer_archives.stale == set()
	services.shutdown()


def test_given_malformed_range_when_leased_response_called_then_400_and_lease_released(tmp_path) -> None:
	# given
	services, _ = _services(tmp_path)
	path, release = services.transfer_download_all(services._transfer_session_token)
	services.transfer_download_all(services._transfer_session_token)[1]()
	response = LeasedFileResponse(path, release)
	sent: list[dict[str, object]] = []

	async def send(message) -> None:
		sent.append(message)

	# when
	asyncio.run(response(_scope(b"bytes=garbage"), _receive, send))
	# then
	assert sent[0]["status"] == 400
	assert not path.exists()
	assert services._transfer_archives.leases.get(path, 0) == 0
	release()
	services.shutdown()
