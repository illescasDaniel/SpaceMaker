"""The measurements, one function each. Every timed run starts from a new session and new folders."""

from __future__ import annotations

import json
import os
import statistics
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

import wire
from rig import KIB, MIB, Api, Bench, BenchServer, Json, expect, parsed
from websockets.sync.client import ClientConnection, connect


def _mbps(size: int, seconds: float) -> float:
	return size / 1e6 / seconds


def _timed(api: Api, action: Callable[[], object]) -> tuple[float, float]:
	"""Wall seconds and the server's CPU seconds."""
	cpu = api.server.cpu()
	start = time.perf_counter()
	action()
	elapsed = time.perf_counter() - start
	return elapsed, api.server.cpu() - cpu


def _percentile(values: list[float], percent: int) -> float:
	ordered = sorted(values)
	return ordered[min(len(ordered) - 1, round(percent / 100 * (len(ordered) - 1)))]


# ---------------------------------------------------------------- start


def start(bench: Bench) -> None:
	def run(api: Api) -> None:
		server = BenchServer(api.server.kind, bench.work / f"start-{api.server.kind}")
		try:
			server.start()
			time.sleep(1.0)
			bench.add("Start until /api/settings answers", "ms", server.kind, server.started_in * 1000)
			bench.add("Memory idle, RSS", "MB", server.kind, server.rss() * 1.048576)
			bench.add("Memory idle, peak RSS", "MB", server.kind, server.peak() * 1.048576)
		finally:
			server.stop()

	for kind in bench.rounds(bench.pick(5, 3)):
		bench.attempt(kind, "start", run)


# ---------------------------------------------------------------- GET /api/settings


def _settings(bench: Bench, label: str, setup: Callable[[Api], None]) -> None:
	ready: set[str] = set()

	def prepare(api: Api) -> None:
		setup(api)
		ready.add(api.server.kind)

	def run(api: Api) -> None:
		kind = api.server.kind
		times: list[float] = []
		size = 0
		for _ in range(20):
			size = api.pc.request("GET", "/api/settings").length
		deadline = time.perf_counter() + (0.4 if bench.quick else 0.7)
		while len(times) < 20 or (len(times) < 300 and time.perf_counter() < deadline):
			begun = time.perf_counter()
			response = api.pc.request("GET", "/api/settings")
			times.append((time.perf_counter() - begun) * 1000)
			expect(response.status == 200, f"GET /api/settings: {response.status}")
		bench.add(f"Settings, {label}: latency p50", "ms", kind, statistics.median(times))
		bench.add(f"Settings, {label}: latency p95", "ms", kind, _percentile(times, 95))
		rate = wire.load("127.0.0.1", api.server.port, "/api/settings", 8, 0.4 if bench.quick else 0.7)
		bench.add(f"Settings, {label}: 8 connections", "req/s", kind, rate, higher=True)
		bench.add(f"Settings, {label}: answer size", "KB", kind, size / 1000)

	for kind in bench.kinds:
		bench.attempt(kind, f"settings {label}: setup", prepare)
	for kind in bench.rounds(bench.pick(3, 1), warm_up=False):
		if kind in ready:
			bench.attempt(kind, f"settings {label}", run)


def settings(bench: Bench) -> None:
	def items(count: int) -> Callable[[Api], None]:
		def setup(api: Api) -> None:
			token = api.sharing(bench.work / f"saves-{api.server.kind}")
			if count:
				api.add(bench.inputs.tiny(f"items{count}", count))
				api.wait_ready(token, count)

		return setup

	def library(api: Api) -> None:
		api.home()
		api.library(bench.inputs.library(5000))
		counts = api.get("/api/settings")["library_counts"]
		expect(counts.get("processed") == 5000, f"library counts are {counts}")

	_settings(bench, "empty session", items(0))
	_settings(bench, "100 items", items(100))
	_settings(bench, "1000 items", items(1000))
	_settings(bench, "library of 5000", library)
	for kind in bench.kinds:
		bench.attempt(kind, "settings: cleanup", lambda api: (api.home(), api.library(bench.work / "no-library")))


# ---------------------------------------------------------------- photos over Wi-Fi


def _send_photos(api: Api, token: str, count: int, blob: bytes) -> None:
	def send(conn: wire.Conn, number: int) -> None:
		parts, headers = wire.multipart([(f"p{number:04}.jpg", blob)])
		response = conn.request("POST", f"/api/upload?t={token}", parts, headers)
		expect(response.status == 200, f"upload: {response.status} {response.body[:200]!r}")

	wire.at_once(count, 4, api.lan, api.server.port, send)


def wifi(bench: Bench) -> None:
	blob = os.urandom(50 * KIB)
	count = bench.pick(200, 100)

	def many(api: Api, together: bool) -> None:
		kind = api.server.kind
		number = 30 if bench.warming else count
		library = bench.folder("library")
		token = api.backup(library)

		def send() -> None:
			if not together:
				_send_photos(api, token, number, blob)
				return
			parts, headers = wire.multipart([(f"p{n:04}.jpg", blob) for n in range(number)])
			answer = parsed(api.phone.request("POST", f"/api/upload?t={token}", parts, headers), "upload")
			expect(answer["uploaded"] == number, f"uploaded {answer['uploaded']} of {number}")

		elapsed, cpu = _timed(api, send)
		arrived = sum(1 for _ in (library / "processed").iterdir())
		expect(arrived == number, f"{arrived} of {number} files are in processed/")
		label = f"Wi-Fi photos, {count} x 50 KB" + (" in one request" if together else ", 4 connections")
		bench.add(label, "files/s", kind, number / elapsed, higher=True)
		bench.add(f"{label}: server CPU", "s", kind, cpu)

	def one(api: Api) -> None:
		kind = api.server.kind
		source = bench.inputs.mid() if bench.warming else bench.inputs.big()
		library = bench.folder("library")
		token = api.backup(library)
		parts, headers = wire.multipart([("video.mp4", wire.FileSlice(source, source.stat().st_size))])
		bench.start_peak(kind)
		elapsed, cpu = _timed(
			api, lambda: parsed(api.phone.request("POST", f"/api/upload?t={token}", parts, headers), "upload")
		)
		stored = (library / "processed" / "video.mp4").stat().st_size
		expect(stored == source.stat().st_size, f"processed/video.mp4 has {stored} bytes")
		bench.add("Wi-Fi upload, one big file", "MB/s", kind, _mbps(stored, elapsed), higher=True)
		bench.add("Wi-Fi upload, one big file: server CPU", "s", kind, cpu)
		bench.add("Wi-Fi upload, one big file: peak RSS", "MB", kind, api.server.peak() * 1.048576)

	for what, action in (
		("wifi small files", lambda api: many(api, False)),
		("wifi one request", lambda api: many(api, True)),
		("wifi big file", one),
	):
		for kind in bench.rounds(bench.pick(3, 1)):
			bench.attempt(kind, what, action)
			bench.clean(kind)


# ---------------------------------------------------------------- transfers: from the phone


def _size_of(api: Api, token: str, file_id: str) -> int:
	"""Of the item as it is downloaded, asked with a range of one byte."""
	path = f"/api/transfer/download?t={token}&file_id={file_id}"
	response = api.phone.request("GET", path, headers={"Range": "bytes=0-0"})
	expect(response.status == 206, f"range of {file_id}: {response.status}")
	return int(response.headers["content-range"].rsplit("/", 1)[1])


def transfer_upload(bench: Bench) -> None:
	def send(api: Api, sources: list[tuple[str, wire.FileSlice]]) -> tuple[float, float]:
		token = api.sharing(bench.folder("saves"))
		parts, headers = wire.multipart(sources)
		answers: list[Json] = []
		figures = _timed(
			api,
			lambda: answers.append(
				parsed(api.phone.request("POST", f"/api/transfer?t={token}", parts, headers), "upload")
			),
		)
		expect(len(answers[0]["files"]) == len(sources), f"{len(answers[0]['files'])} of {len(sources)} taken")
		rows = api.wait_ready(token, len(sources))
		sizes = sum(_size_of(api, token, row["id"]) for row in rows)
		expect(sizes == sum(part.size for _, part in sources), f"the items have {sizes} bytes")
		return figures

	def one(api: Api) -> None:
		kind = api.server.kind
		path = bench.inputs.mid() if bench.warming else bench.inputs.big()
		size = path.stat().st_size
		bench.start_peak(kind)
		elapsed, cpu = send(api, [("video.mp4", wire.FileSlice(path, size))])
		bench.add("Transfer from phone, one big file", "MB/s", kind, _mbps(size, elapsed), higher=True)
		bench.add("Transfer from phone, one big file: server CPU", "s", kind, cpu)
		bench.add("Transfer from phone, one big file: peak RSS", "MB", kind, api.server.peak() * 1.048576)

	def many(api: Api) -> None:
		kind = api.server.kind
		paths = bench.inputs.photos(30 if bench.warming else 300)
		elapsed, cpu = send(api, [(path.name, wire.FileSlice(path, 100 * KIB)) for path in paths])
		bench.add("Transfer from phone, 300 x 100 KB in one request", "s", kind, elapsed)
		bench.add("Transfer from phone, 300 x 100 KB: server CPU", "s", kind, cpu)

	for what, action in (("transfer upload big", one), ("transfer upload 300", many)):
		for kind in bench.rounds(bench.pick(3, 1)):
			bench.attempt(kind, what, action)
			bench.clean(kind)


# ---------------------------------------------------------------- transfers: from the PC


def _add(bench: Bench, api: Api, paths: list[Path], rows: int) -> tuple[float, float, str, list[Json]]:
	token = api.sharing(bench.folder("saves"))
	ready: list[Json] = []

	def run() -> None:
		api.add(paths)
		ready.extend(api.wait_ready(token, rows))

	elapsed, cpu = _timed(api, run)
	return elapsed, cpu, token, ready


def add(bench: Bench) -> None:
	def many(api: Api) -> None:
		elapsed, _, _, _ = _add(bench, api, bench.inputs.photos(300), 300)
		bench.add("PC adds 300 files at once", "ms", api.server.kind, elapsed * 1000)

	def one(api: Api) -> None:
		elapsed, _, _, _ = _add(bench, api, [bench.inputs.big()], 1)
		bench.add("PC adds one big file: row is there", "ms", api.server.kind, elapsed * 1000)

	for what, action in (("add 300 files", many), ("add big file", one)):
		for kind in bench.rounds(bench.pick(5, 2)):
			bench.attempt(kind, what, action)
			bench.clean(kind)


def zips(bench: Bench) -> None:
	def folder(api: Api, label: str, huge: bool) -> None:
		kind = api.server.kind
		if bench.warming:
			source = bench.inputs.many(100)
		else:
			source = bench.inputs.huge_folder() if huge else bench.inputs.many(2000)
		bench.start_peak(kind)
		elapsed, cpu, token, rows = _add(bench, api, [source], 1)
		size = _size_of(api, token, rows[0]["id"])
		expect(size > 0.9 * sum(p.stat().st_size for p in source.iterdir()), f"the zip has {size} bytes")
		bench.add(f"Zip of {label}: ready after", "s", kind, elapsed)
		bench.add(f"Zip of {label}: server CPU", "s", kind, cpu)
		bench.add(f"Zip of {label}: peak RSS", "MB", kind, api.server.peak() * 1.048576)

	for label, huge in (("2000 x 20 KB", False), ("one big file", True)):
		for kind in bench.rounds(bench.pick(3, 1)):
			bench.attempt(kind, f"zip of {label}", partial(folder, label=label, huge=huge))
			bench.clean(kind)


def download(bench: Bench) -> None:
	paths: dict[str, dict[str, str]] = {}

	def prepare(api: Api) -> None:
		token = api.sharing(bench.work / f"saves-{api.server.kind}")
		api.add([bench.inputs.big(), bench.inputs.mid()])
		rows = api.wait_ready(token, 2)
		paths[api.server.kind] = {
			name: f"/api/transfer/download?t={token}&file_id={row['id']}"
			for name, row in zip(("big", "mid"), rows, strict=True)
		}

	def fetch(conn: wire.Conn, path: str, size: int) -> None:
		response = conn.request("GET", path, keep=False)
		expect(
			response.status == 200 and response.length == size,
			f"download: {response.status}, {response.length} of {size} bytes",
		)

	def run(api: Api) -> None:
		kind = api.server.kind
		big, mid = bench.inputs.big().stat().st_size, bench.inputs.mid().stat().st_size
		if bench.warming:
			fetch(api.phone, paths[kind]["mid"], mid)
			return
		elapsed, cpu = _timed(api, lambda: fetch(api.phone, paths[kind]["big"], big))
		bench.add("Download, one big file", "MB/s", kind, _mbps(big, elapsed), higher=True)
		bench.add("Download, one big file: server CPU", "s", kind, cpu)
		elapsed, cpu = _timed(
			api,
			lambda: wire.at_once(8, 8, api.lan, api.server.port, lambda conn, _: fetch(conn, paths[kind]["mid"], mid)),
		)
		bench.add("Download, 8 at once (1/8 of big each): total", "MB/s", kind, _mbps(8 * mid, elapsed), higher=True)
		bench.add("Download, 8 at once: server CPU", "s", kind, cpu)
		times: list[float] = []
		middle = big // 2
		for _ in range(30):
			begun = time.perf_counter()
			part = api.phone.request("GET", paths[kind]["big"], headers={"Range": f"bytes={middle}-{middle + MIB - 1}"})
			times.append((time.perf_counter() - begun) * 1000)
			expect(part.status == 206 and part.length == MIB, f"range: {part.status}, {part.length} bytes")
		bench.add("Download, 1 MB range in the middle: p50", "ms", kind, statistics.median(times))

	for kind in bench.kinds:
		bench.attempt(kind, "download: setup", prepare)
	for kind in bench.rounds(bench.pick(3, 1)):
		if kind in paths:
			bench.attempt(kind, "download", run)
	for kind in bench.kinds:
		bench.clean(kind)

	def download_all(api: Api) -> None:
		kind = api.server.kind
		sources = bench.inputs.megabytes(20 if bench.warming else 200)
		token = api.sharing(bench.folder("saves"))
		api.add(sources)
		api.wait_ready(token, len(sources))
		responses: list[wire.Response] = []
		bench.start_peak(kind)
		elapsed, cpu = _timed(
			api,
			lambda: responses.append(api.phone.request("GET", f"/api/transfer/download-all?t={token}", keep=False)),
		)
		response = responses[0]
		expect(
			response.status == 200 and response.length > len(sources) * MIB,
			f"download-all: {response.status}, {response.length} bytes",
		)
		bench.add("Download all, 200 x 1 MB: first request to last byte", "s", kind, elapsed)
		bench.add("Download all: server CPU", "s", kind, cpu)
		bench.add("Download all: peak RSS", "MB", kind, api.server.peak() * 1.048576)

	for kind in bench.rounds(bench.pick(3, 1)):
		bench.attempt(kind, "download all", download_all)
		bench.clean(kind)


def save(bench: Bench) -> None:
	def run(api: Api) -> None:
		kind = api.server.kind
		source = bench.inputs.mid() if bench.warming else bench.inputs.big()
		saves = bench.folder("saves")
		token = api.sharing(saves)
		api.add([source])
		(row,) = api.wait_ready(token, 1)
		answers: list[Json] = []
		bench.start_peak(kind)
		elapsed, cpu = _timed(api, lambda: answers.append(api.post("/api/transfer/save", {"file_id": row["id"]})))
		saved = (saves / answers[0]["saved_name"]).stat().st_size
		expect(saved == source.stat().st_size, f"the saved file has {saved} bytes")
		bench.add("Save a big item to the PC folder", "s", kind, elapsed)
		bench.add("Save a big item: server CPU", "s", kind, cpu)
		bench.add("Save a big item: peak RSS", "MB", kind, api.server.peak() * 1.048576)

	for kind in bench.rounds(bench.pick(3, 1)):
		bench.attempt(kind, "save", run)
		bench.clean(kind)


# ---------------------------------------------------------------- pushes on /ws


class _Listener:
	"""A page with ``/ws`` open: when each message came, how long it was, and the last one."""

	def __init__(self, port: int) -> None:
		self.socket: ClientConnection = connect(f"ws://127.0.0.1:{port}/ws", proxy=None, max_size=None, open_timeout=10)
		self.socket.recv(timeout=10)  # the state as it is now
		self.times: list[float] = []
		self.bytes = 0
		self.last = ""
		self.stopping = threading.Event()
		self.thread = threading.Thread(target=self._read)
		self.thread.start()

	def _read(self) -> None:
		while True:
			try:
				message = self.socket.recv(timeout=1.0)
			except TimeoutError:
				if self.stopping.is_set():
					return
				continue
			self.times.append(time.perf_counter())
			text = message if isinstance(message, str) else message.decode()
			self.bytes += len(text.encode())
			self.last = text

	def stop(self) -> None:
		"""Waits until the pushes have been quiet for a second."""
		self.stopping.set()
		self.thread.join()
		self.socket.close()


def pushes(bench: Bench) -> None:
	blob = os.urandom(50 * KIB)
	count = bench.pick(200, 50)

	def run(api: Api, flow: str) -> None:
		kind = api.server.kind
		if flow == "Wi-Fi photos":
			token = api.backup(bench.folder("library"))
			path = f"/api/upload?t={token}"
		else:
			token = api.sharing(bench.folder("saves"))
			path = f"/api/transfer?t={token}"

		def send(conn: wire.Conn, number: int) -> None:
			parts, headers = wire.multipart([(f"p{number:04}.jpg", blob)])
			response = conn.request("POST", path, parts, headers)
			expect(response.status == 200, f"upload: {response.status}")

		listener = _Listener(api.server.port)
		try:
			begun = time.perf_counter()
			wire.at_once(count, 4, api.lan, api.server.port, send)
			ended = time.perf_counter()
		finally:
			listener.stop()
		expect(listener.times, "no message arrived")
		state = json.loads(listener.last)["state"]
		seen = (
			state["extract"]["progress"]["completed"]
			if flow == "Wi-Fi photos"
			else state["transfers_session"]["item_count"]
		)
		expect(seen == count, f"the last pushed state has {seen} of {count} files")
		moments = [begun, *listener.times]
		label = f"/ws during {count} {flow}"
		bench.add(f"{label}: messages", "", kind, len(listener.times))
		bench.add(f"{label}: received", "MB", kind, listener.bytes / 1e6)
		bench.add(
			f"{label}: longest gap", "ms", kind, max(b - a for a, b in zip(moments, moments[1:], strict=False)) * 1000
		)
		bench.add(f"{label}: upload took", "s", kind, ended - begun)
		bench.add(f"{label}: last push after the last answer", "ms", kind, max(0.0, listener.times[-1] - ended) * 1000)

	for flow in ("Wi-Fi photos", "phone transfers"):
		for kind in bench.rounds(bench.pick(2, 1), warm_up=False):
			bench.attempt(kind, f"/ws during {flow}", partial(run, flow=flow))
			bench.clean(kind)


# ---------------------------------------------------------------- the passcode


def unlock(bench: Bench) -> None:
	def run(api: Api) -> None:
		begun = time.perf_counter()
		response = api.phone.request(
			"POST", "/api/unlock", [b'{"passcode": "2468"}'], {"Content-Type": "application/json"}
		)
		elapsed = time.perf_counter() - begun
		expect(
			response.status == 200 and "set-cookie" in response.headers,
			f"unlock: {response.status} {response.body[:200]!r}",
		)
		bench.add("Unlock with the passcode (scrypt): latency", "ms", api.server.kind, elapsed * 1000)

	for kind in bench.kinds:
		bench.attempt(kind, "set the passcode", lambda api: api.put("/api/network-passcode", {"passcode": "2468"}))
	for kind in bench.rounds(bench.pick(15, 7)):
		bench.attempt(kind, "unlock", run)
	for kind in bench.kinds:
		bench.attempt(
			kind,
			"clear the passcode",
			lambda api: parsed(api.pc.request("DELETE", "/api/network-passcode"), "DELETE passcode"),
		)


SCENARIOS: dict[str, Callable[[Bench], None]] = {
	"start": start,
	"settings": settings,
	"wifi": wifi,
	"transfer-upload": transfer_upload,
	"add": add,
	"zip": zips,
	"download": download,
	"save": save,
	"ws": pushes,
	"unlock": unlock,
}
