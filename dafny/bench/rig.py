"""What every measurement needs: a server under test with its process figures, the input files, and the samples."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import traceback
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import wire


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "contract"))

import servers  # noqa: E402  # ty: ignore[unresolved-import]


Json = dict[str, Any]
KINDS = ("python", "dafny")
NAMES = {"python": "Python", "dafny": "Dafny"}
KIB, MIB = 1 << 10, 1 << 20
_TICKS = os.sysconf("SC_CLK_TCK")


class BenchServer(servers.Server):
	"""The contract suite's server, asked every 2 ms whether it answers, so that its start can be timed."""

	started_in = 0.0

	def __init__(self, kind: str, root: Path) -> None:
		self.kind = kind
		super().__init__(root)

	def _environment(self) -> dict[str, str]:
		env = super()._environment()
		# Python users run from compiled files: let the warm-up write them, outside the repository.
		env.pop("PYTHONDONTWRITEBYTECODE", None)
		env["PYTHONPYCACHEPREFIX"] = str(self.root.parent / "pycache")
		return env

	def _command(self) -> list[str]:
		servers.KIND = self.kind
		return super()._command()

	def start(self) -> None:
		self._begun = time.perf_counter()
		super().start()

	def _wait_until_answers(self) -> None:
		assert self.process is not None
		while self.process.poll() is None and time.perf_counter() - self._begun < 30:
			conn = wire.Conn("127.0.0.1", self.port)
			try:
				if conn.request("GET", "/api/settings").status == 200:
					self.started_in = time.perf_counter() - self._begun
					return
			except OSError:
				time.sleep(0.002)
			finally:
				conn.close()
		self.stop()
		output = self.log.read_text(encoding="utf-8", errors="replace")[-4000:]
		raise RuntimeError(f"the {self.kind} server did not answer:\n{output}")

	# ------------------------------------------------ figures of the process and its children

	def _pids(self) -> list[int]:
		assert self.process is not None
		children: dict[int, list[int]] = {}
		for entry in Path("/proc").iterdir():
			if entry.name.isdigit():
				try:
					parent = int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])
				except OSError:
					continue
				children.setdefault(parent, []).append(int(entry.name))
		found = [self.process.pid]
		for pid in found:
			found += children.get(pid, [])
		return found

	def _status(self, key: str) -> float:
		"""A size from /proc/<pid>/status in MiB, summed over the processes."""
		total = 0
		for pid in self._pids():
			try:
				text = Path(f"/proc/{pid}/status").read_text()
			except OSError:
				continue
			total += next((int(line.split()[1]) for line in text.splitlines() if line.startswith(key + ":")), 0)
		return total / KIB

	def rss(self) -> float:
		return self._status("VmRSS")

	def peak(self) -> float:
		return self._status("VmHWM")

	def reset_peak(self) -> None:
		for pid in self._pids():
			try:
				Path(f"/proc/{pid}/clear_refs").write_text("5")
			except OSError:
				continue

	def cpu(self) -> float:
		ticks = 0
		for pid in self._pids():
			try:
				fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
			except OSError:
				continue
			ticks += sum(int(value) for value in fields[11:15])  # utime, stime, and those of children waited for
		return ticks / _TICKS


class Api:
	"""Requests as the desktop page (loopback) and as a phone (the LAN address) make them."""

	def __init__(self, server: BenchServer) -> None:
		self.server = server
		self.lan = servers.own_address()
		self.pc = wire.Conn("127.0.0.1", server.port)
		self.phone = wire.Conn(self.lan, server.port)

	def call(self, conn: wire.Conn, verb: str, path: str, body: object = None) -> Json:
		parts = [] if body is None else [json.dumps(body).encode()]
		headers = {} if body is None else {"Content-Type": "application/json"}
		return parsed(conn.request(verb, path, parts, headers), f"{verb} {path}")

	def get(self, path: str) -> Json:
		return self.call(self.pc, "GET", path)

	def post(self, path: str, body: object = None) -> Json:
		return self.call(self.pc, "POST", path, body)

	def put(self, path: str, body: object) -> Json:
		return self.call(self.pc, "PUT", path, body)

	def home(self) -> None:
		self.post("/api/module/home")

	def library(self, folder: Path) -> None:
		state = self.get("/api/settings")
		body = {key: state[key] for key in ("connection_method", "transfer_mode", "device_id")}
		self.put("/api/settings", body | {"library_root": str(folder)})

	def sharing(self, saves: Path) -> str:
		"""A new Transfers session; nothing is saved on the PC unless asked, so that each measurement is of one thing."""
		self.home()
		saves.mkdir(parents=True, exist_ok=True)
		self.put("/api/transfer/save-settings", {"folder": str(saves), "auto_download": False})
		self.post("/api/transfer/upload-policy", {"policy": "anyone_with_qr"})
		state = self.post("/api/module/enter", {"module": "transfers"})
		return token_of(state["transfers_session"]["page_url"])

	def backup(self, library: Path) -> str:
		"""A new Wi-Fi photo backup into ``library``."""
		self.home()
		self.library(library)
		state = self.post("/api/module/enter", {"module": "photo_backup"})
		return token_of(state["wifi_upload"]["upload_url"])

	def add(self, paths: Sequence[Path]) -> Json:
		return self.post("/api/transfer/add", {"paths": [str(path) for path in paths]})

	def rows(self, token: str) -> list[Json]:
		return self.get(f"/api/transfer/session?t={token}")["files"]

	def wait_ready(self, token: str, count: int) -> list[Json]:
		deadline = time.monotonic() + wire.TIMEOUT
		while True:
			rows = self.rows(token)
			failed = [row for row in rows if row["state"] not in ("ready", "preparing")]
			expect(not failed, f"rows in state {failed[:1]}")
			if len(rows) == count and all(row["state"] == "ready" for row in rows):
				return rows
			expect(time.monotonic() < deadline, f"{len(rows)} of {count} rows ready after {wire.TIMEOUT} s")
			time.sleep(0.005)


def parsed(response: wire.Response, what: str) -> Json:
	expect(response.status == 200, f"{what}: {response.status} {response.body[:300]!r}")
	return json.loads(response.body)


def expect(condition: object, message: str) -> None:
	if not condition:
		raise RuntimeError(message)


def token_of(url: str) -> str:
	return parse_qs(urlsplit(url).query)["t"][0]


# ---------------------------------------------------------------- input files


class Inputs:
	"""Random files, made once; what a scenario does not ask for is not made."""

	def __init__(self, folder: Path, big: int) -> None:
		self.folder = folder
		self.big_size = big

	def _files(self, name: str, count: int, size: int, suffix: str = ".bin") -> list[Path]:
		folder = self.folder / name
		paths = [folder / f"{number:05}{suffix}" for number in range(count)]
		if not folder.exists():
			folder.mkdir(parents=True)
			for path in paths:
				with path.open("wb") as handle:
					for done in range(0, size, MIB):
						handle.write(os.urandom(min(MIB, size - done)))
		return paths

	def big(self) -> Path:
		return self._files("big", 1, self.big_size)[0]

	def mid(self) -> Path:
		return self._files("mid", 1, self.big_size // 8)[0]

	def megabytes(self, count: int) -> list[Path]:
		return self._files(f"mib{count}", count, MIB)

	def photos(self, count: int) -> list[Path]:
		return self._files(f"photos{count}", count, 100 * KIB, ".jpg")

	def tiny(self, name: str, count: int) -> list[Path]:
		return self._files(name, count, KIB, ".jpg")

	def many(self, count: int) -> Path:
		return self._files(f"many{count}", count, 20 * KIB)[0].parent

	def huge_folder(self) -> Path:
		folder = self.folder / "onefile"
		if not folder.exists():
			folder.mkdir()
			os.link(self.big(), folder / "big.bin")
		return folder

	def library(self, count: int) -> Path:
		root = self.folder / "library"
		if not root.exists():
			for number in range(count):
				path = root / "processed" / f"{number % 50:02}" / f"{number:05}.jpg"
				path.parent.mkdir(parents=True, exist_ok=True)
				path.write_bytes(os.urandom(KIB))
		return root


# ---------------------------------------------------------------- samples


@dataclass
class Metric:
	group: str
	label: str
	unit: str
	higher_is_better: bool
	samples: dict[str, list[float]] = field(default_factory=dict)


@dataclass
class Bench:
	kinds: tuple[str, ...]
	quick: bool
	work: Path
	inputs: Inputs
	apis: dict[str, Api]
	metrics: dict[str, Metric] = field(default_factory=dict)
	failures: list[str] = field(default_factory=list)
	peaks: dict[str, float] = field(default_factory=dict)
	group: str = ""
	warming: bool = False
	_folders: int = 0

	def pick(self, full: int, quick: int) -> int:
		return quick if self.quick else full

	def add(self, label: str, unit: str, kind: str, value: float, *, higher: bool = False) -> None:
		if self.warming:
			return
		metric = self.metrics.setdefault(label, Metric(self.group, label, unit, higher))
		metric.samples.setdefault(kind, []).append(value)

	def rounds(self, count: int, *, warm_up: bool = True) -> Iterator[str]:
		"""The servers in turn, ``count`` times after one round that does not count; who goes first alternates.
		A failure in the caller's block is not seen here, so the caller wraps it in ``attempt``."""
		for number in range(-1 if warm_up else 0, count):
			self.warming = number < 0
			yield from self.kinds if number % 2 == 0 else reversed(self.kinds)
		self.warming = False

	def attempt(self, kind: str, what: str, action: Callable[[Api], object]) -> None:
		api = self.apis[kind]
		try:
			action(api)
		except Exception as error:  # noqa: BLE001 - one failed measurement must not end the run
			warm = " (warm-up)" if self.warming else ""
			self.failures.append(f"{NAMES[kind]}: {what}{warm}: {type(error).__name__}: {error}"[:600])
			traceback.print_exc()
		finally:
			self.settle(kind)

	def settle(self, kind: str) -> None:
		api = self.apis[kind]
		api.pc.close()
		api.phone.close()
		self.peaks[kind] = max(self.peaks.get(kind, 0.0), api.server.peak())

	def folder(self, name: str) -> Path:
		self._folders += 1
		return self.work / "run" / f"{name}-{self._folders}"

	def clean(self, kind: str) -> None:
		"""Ends the server's session, removes what this run wrote, and lets the disk catch up."""
		self.attempt(kind, "going home", lambda api: api.home())
		shutil.rmtree(self.work / "run", ignore_errors=True)
		os.sync()

	def start_peak(self, kind: str) -> None:
		self.settle(kind)
		self.apis[kind].server.reset_peak()
