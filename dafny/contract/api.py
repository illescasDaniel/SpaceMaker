"""What the tests do with a server: read the state, wait for it, and open sessions. Everything is over HTTP."""

from __future__ import annotations

import io
import os
import re
import shutil
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

import httpx
import pytest
from servers import KIND, Server


Json = dict[str, Any]
Files = list[tuple[str, tuple[str, bytes]]]


def python_bug(reason: str, *, strict: bool = True) -> pytest.MarkDecorator:
	"""The test states the sensible behaviour; the Python server does otherwise."""
	return pytest.mark.xfail(KIND == "python", reason=reason, strict=strict)


def ok(response: httpx.Response) -> Json:
	assert response.status_code == 200, f"{response.request.url}: {response.status_code} {response.text[:500]}"
	return response.json()


def snapshot(server: Server) -> Json:
	return ok(server.pc.get("/api/settings"))


def wait_for(probe: Callable[[], Any], what: str, timeout: float = 15.0) -> Any:
	"""The first truthy value of ``probe``."""
	deadline = time.monotonic() + timeout
	while True:
		value = probe()
		if value:
			return value
		assert time.monotonic() < deadline, f"timed out waiting for {what}"
		time.sleep(0.01)


def token_of(url: str) -> str:
	return parse_qs(urlsplit(url).query)["t"][0]


def go_home(server: Server) -> None:
	ok(server.pc.post("/api/module/home"))


def enter(server: Server, module: str) -> Json:
	return ok(server.pc.post("/api/module/enter", json={"module": module}))


def put_settings(server: Server, **changes: object) -> Json:
	"""A settings request as the UI sends it: the current library and connection, plus ``changes``."""
	state = snapshot(server)
	body = {key: state[key] for key in ("library_root", "connection_method", "transfer_mode", "device_id")}
	body.update(changes)
	return ok(server.pc.put("/api/settings", json=body))


def uploads(*files: tuple[str, bytes]) -> Files:
	return [("files", (name, content)) for name, content in files]


def browser_post(phone: httpx.Client, url: str, *files: tuple[str, bytes]) -> httpx.Response:
	"""An upload with the bytes that a browser sends. Browsers escape only ``"``, CR and LF in a file name (WHATWG);
	httpx also escapes ``\\``, which no client of these servers does."""
	boundary = f"----spacemaker{os.urandom(16).hex()}"
	body = bytearray()
	for name, content in files:
		escaped = name.replace("\r", "%0D").replace("\n", "%0A").replace('"', "%22")
		body += (
			f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{escaped}"\r\n'
			"Content-Type: application/octet-stream\r\n\r\n"
		).encode()
		body += content + b"\r\n"
	body += f"--{boundary}--\r\n".encode()
	return phone.post(url, content=bytes(body), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})


def files_under(folder: Path) -> dict[str, bytes]:
	"""Relative path to content, of every file below ``folder``."""
	return {
		path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()
	}


def zip_entries(content: bytes) -> dict[str, bytes]:
	with zipfile.ZipFile(io.BytesIO(content)) as archive:
		assert archive.testzip() is None
		return {info.filename: archive.read(info) for info in archive.infolist() if not info.is_dir()}


def disposition_name(response: httpx.Response) -> str:
	"""The file name that a browser would use for this download."""
	header = response.headers["content-disposition"]
	assert header.startswith("attachment;"), header
	encoded = re.search(r"filename\*=UTF-8''([^;]+)", header)
	if encoded:
		return unquote(encoded.group(1))
	plain = re.search(r'filename="([^"]*)"', header)
	assert plain, header
	return plain.group(1)


def sparse_file(path: Path, size: int) -> Path:
	path.parent.mkdir(parents=True, exist_ok=True)
	with path.open("wb") as handle:
		handle.truncate(size)
	return path


def need_free_space(path: Path, size: int) -> None:
	if shutil.disk_usage(path).free < size * 2:
		pytest.skip(f"needs {size * 2 >> 30} GiB of free disk")


class Transfers:
	"""A fresh Transfers session with its own save folder."""

	def __init__(self, server: Server, folder: Path) -> None:
		self.server = server
		self.pc = server.pc
		self.phone = server.phone
		self.folder = folder
		self.saves = folder / "saves"
		self.sources = folder / "sources"
		self.saves.mkdir(parents=True, exist_ok=True)
		self.sources.mkdir(parents=True, exist_ok=True)
		go_home(server)
		ok(self.pc.put("/api/transfer/save-settings", json={"folder": str(self.saves), "auto_download": True}))
		ok(self.pc.post("/api/transfer/upload-policy", json={"policy": "anyone_with_qr"}))
		session = enter(server, "transfers")["transfers_session"]
		assert session["active"] is True
		self.token = token_of(session["page_url"])

	def source(self, relative: str, content: bytes = b"data") -> Path:
		path = self.sources / relative
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_bytes(content)
		return path

	def add(self, *paths: Path) -> Json:
		return ok(self.pc.post("/api/transfer/add", json={"paths": [str(path) for path in paths]}))

	def upload(self, *files: tuple[str, bytes]) -> list[Json]:
		return ok(self.phone.post(f"/api/transfer?t={self.token}", files=uploads(*files)))["files"]

	def upload_folder(self, name: str, *files: tuple[str, bytes]) -> httpx.Response:
		return self.phone.post(
			f"/api/transfer?t={self.token}", data={"as_folder": "1", "folder_name": name}, files=uploads(*files)
		)

	def auto_download(self, enabled: bool) -> None:
		ok(self.pc.put("/api/transfer/save-settings", json={"auto_download": enabled}))

	def rows(self) -> list[Json]:
		return ok(self.pc.get(f"/api/transfer/session?t={self.token}"))["files"]

	def names(self) -> list[str]:
		return [row["name"] for row in self.rows()]

	def row(self, file_id: str) -> Json:
		return next(row for row in self.rows() if row["id"] == file_id)

	def wait_state(self, name: str, state: str) -> Json:
		def probe() -> Json | None:
			return next((row for row in self.rows() if row["name"] == name and row["state"] == state), None)

		return wait_for(probe, f"{name} to be {state}")

	def download(self, file_id: str, **headers: str) -> httpx.Response:
		return self.phone.get(f"/api/transfer/download?t={self.token}&file_id={quote(file_id)}", headers=headers)

	def save_of(self, file_id: str) -> Json | None:
		return snapshot(self.server)["transfer_save"]["items"].get(file_id)

	def wait_save(self, file_id: str, state: str) -> Json:
		def probe() -> Json | None:
			item = self.save_of(file_id)
			return item if item and item["state"] == state else None

		return wait_for(probe, f"save of {file_id} to be {state}")

	def end(self) -> None:
		go_home(self.server)


def server_files_holding(server: Server, marker: bytes) -> list[str]:
	"""Small files in the server's HOME and temporary folder that have ``marker`` in them."""
	found: list[str] = []
	for folder, _, names in os.walk(server.root):
		for name in names:
			path = Path(folder) / name
			try:
				if path.stat().st_size < 1 << 20 and marker in path.read_bytes():
					found.append(str(path))
			except OSError:
				continue
	return found
