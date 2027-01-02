"""Starts the server under test in a private HOME, and gives clients that a server sees as this machine or as a phone."""

from __future__ import annotations

import os
import shlex
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx


REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "src" / "spacemaker" / "adapters" / "inbound" / "web" / "static"
KIND = os.environ.get("SPACEMAKER_SERVER", "python")
_START_SECONDS = 30.0


def own_address() -> str:
	"""This machine's non-loopback address: a connection to it looks like one from the LAN."""
	with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
		try:
			sock.connect(("8.8.8.8", 80))  # UDP: picks the route, sends nothing
			address = str(sock.getsockname()[0])
		except OSError:
			address = ""
	if not address or address.startswith("127."):
		addresses = [str(info[4][0]) for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
		address = next((a for a in addresses if not a.startswith("127.")), "")
	if not address:
		raise RuntimeError("the contract suite needs a network address other than loopback")
	return address


def _free_port() -> int:
	with socket.socket() as sock:
		sock.bind(("0.0.0.0", 0))
		return int(sock.getsockname()[1])


def _script(path: Path, body: str) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
	path.chmod(0o755)


def client(base_url: str) -> httpx.Client:
	# trust_env: a proxy from the environment must never carry these requests.
	return httpx.Client(base_url=base_url, trust_env=False, timeout=30.0)


@dataclass
class Server:
	root: Path
	port: int = field(default_factory=_free_port)
	process: subprocess.Popen[bytes] | None = None

	def __post_init__(self) -> None:
		self.home = self.root / "home"
		self.documents = self.home / "Documents"
		self.pictures = self.home / "Pictures"
		self.data = self.home / "data"
		self.cache = self.home / "cache"
		self.tmp = self.root / "tmp"
		self.bin = self.root / "bin"
		self.opened_log = self.root / "opened.log"
		self.log = self.root / "server.log"
		self.loopback_url = f"http://127.0.0.1:{self.port}"
		self.lan_url = f"http://{own_address()}:{self.port}"
		for folder in (self.documents, self.pictures, self.data, self.cache, self.tmp, self.bin):
			folder.mkdir(parents=True, exist_ok=True)
		self.pc = client(self.loopback_url)
		self.phone = client(self.lan_url)

	def _environment(self) -> dict[str, str]:
		dropped = ("SPACEMAKER_", "ADB", "ANDROID_")
		env = {
			name: value
			for name, value in os.environ.items()
			if not name.startswith(dropped) and not name.lower().endswith("_proxy")
		}
		env.update(
			HOME=str(self.home),
			XDG_DATA_HOME=str(self.data),
			XDG_CACHE_HOME=str(self.cache),
			XDG_CONFIG_HOME=str(self.home / "config"),
			XDG_DOCUMENTS_DIR=str(self.documents),
			XDG_PICTURES_DIR=str(self.pictures),
			TMPDIR=str(self.tmp),
			PATH=f"{self.bin}{os.pathsep}{env.get('PATH', '')}",
			PYTHONDONTWRITEBYTECODE="1",
		)
		return env

	def _command(self) -> list[str]:
		address = ["--host", "0.0.0.0", "--port", str(self.port)]
		if KIND == "python":
			return [sys.executable, "-m", "spacemaker.desktop", "--server-only", *address]
		if KIND != "dafny":
			raise RuntimeError(f"SPACEMAKER_SERVER must be python or dafny, not {KIND!r}")
		executable = os.environ.get("SPACEMAKER_DAFNY", str(REPO / "dafny" / "bin" / "spacemaker"))
		return [executable, *address, "--static", str(STATIC)]

	def start(self) -> None:
		# The phone is a fake ADB server, so `adb` itself only has to exist: on PATH, and where SpaceMaker installs tools.
		for adb in (self.bin / "adb", self.data / "spacemaker" / "tools" / "adb"):
			_script(adb, "exit 0")
		# "Open folder" must not start a file manager; tests read what would have been opened.
		_script(self.bin / "xdg-open", f'echo "$@" >> {shlex.quote(str(self.opened_log))}')
		with self.log.open("ab") as log:
			self.process = subprocess.Popen(
				self._command(), cwd=REPO, env=self._environment(), stdout=log, stderr=subprocess.STDOUT
			)
		self._wait_until_answers()

	def _wait_until_answers(self) -> None:
		assert self.process is not None
		deadline = time.monotonic() + _START_SECONDS
		while time.monotonic() < deadline and self.process.poll() is None:
			try:
				if self.pc.get("/api/settings").status_code == 200:
					return
			except httpx.TransportError:
				pass
			time.sleep(0.05)
		self.stop()
		output = self.log.read_text(encoding="utf-8", errors="replace")[-4000:]
		raise RuntimeError(f"the {KIND} server did not answer on port {self.port}:\n{output}")

	def stop(self) -> None:
		self.pc.close()
		self.phone.close()
		if self.process is None:
			return
		self.process.terminate()
		try:
			self.process.wait(timeout=5)
		except subprocess.TimeoutExpired:
			self.process.kill()
			self.process.wait()
		self.process = None
