"""A stand-in for `adb server` with one phone whose storage is a folder, with faults to order.

It speaks the host protocol as far as SpaceMaker needs it. Run as a program for benchmarks:
`python fake_adb.py --root DIR --port 5037`.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import re
import shlex
import struct
import sys
import threading
from pathlib import Path


# The three names of the phone's user storage.
_ALIAS = re.compile(r"/(?:sdcard|storage/emulated/0|storage/self/primary)(?=[/'\"\s);&|]|$)")
_CHUNK = 64 * 1024
_POLL_SECONDS = 0.01


class FakeAdb:
	def __init__(self, root: Path, *, serial: str = "FAKE0001", model: str = "Fake Phone", port: int = 5037) -> None:
		self.root = root.resolve()
		if shlex.quote(str(self.root)) != str(self.root):
			raise ValueError(f"the phone folder needs a path without spaces or shell characters: {self.root}")
		self.root.mkdir(parents=True, exist_ok=True)
		self.serial = serial
		self.model = model
		self.port = port
		self._loop = asyncio.new_event_loop()
		self._thread: threading.Thread | None = None
		self._server: asyncio.Server | None = None
		self._writers: set[asyncio.StreamWriter] = set()
		self._permits = threading.Semaphore(0)
		self.reset()

	def reset(self) -> None:
		"""No faults, nothing held, nothing recorded."""
		self.state = "device"
		self.cut_after: int | None = None  # drop the connection after this many bytes of a file
		self.truncate_after: int | None = None  # send only this many bytes, and say that the file is done
		self.fault_path = ""  # faults apply only to files whose path has this in it
		self.delay_seconds = 0.0  # before each piece of a file
		self.silent = False  # accept requests and never answer
		self.holding = False  # a file transfer stops halfway until release()
		self.commands: list[str] = []
		self.received: list[str] = []  # device paths whose transfer started

	# --- control, from the test's thread ------------------------------------------

	def hold(self) -> None:
		self._permits = threading.Semaphore(0)
		self.holding = True

	def release(self, files: int = 1) -> None:
		self._permits.release(files)

	def release_all(self) -> None:
		self.holding = False

	def drop_connections(self) -> None:
		"""Like pulling the cable: every open connection closes; the next one is answered normally."""
		self.silent = False
		self.holding = False
		asyncio.run_coroutine_threadsafe(self._close_all(), self._loop).result(timeout=5)

	def start(self) -> None:
		self._thread = threading.Thread(target=self._loop.run_forever, name="fake-adb", daemon=True)
		self._thread.start()
		asyncio.run_coroutine_threadsafe(self._listen(), self._loop).result(timeout=5)

	def restart(self) -> None:
		self._loop = asyncio.new_event_loop()
		self.start()

	def stop(self) -> None:
		if self._thread is None:
			return
		asyncio.run_coroutine_threadsafe(self._shut_down(), self._loop).result(timeout=5)
		self._loop.call_soon_threadsafe(self._loop.stop)
		self._thread.join(timeout=5)
		self._thread = None

	async def _listen(self) -> None:
		try:
			self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
		except OSError as exc:
			raise RuntimeError(
				f"cannot listen on 127.0.0.1:{self.port}: {exc}. Stop the real adb server (`adb kill-server`) "
				"or the other fake."
			) from exc

	async def _close_all(self) -> None:
		for writer in list(self._writers):
			writer.close()

	async def _shut_down(self) -> None:
		if self._server is not None:
			self._server.close()
		await self._close_all()
		tasks = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
		for task in tasks:
			task.cancel()
		await asyncio.gather(*tasks, return_exceptions=True)

	# --- the protocol ---------------------------------------------------------------

	async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
		self._writers.add(writer)
		try:
			await self._requests(reader, writer)
		except (ConnectionError, asyncio.IncompleteReadError):
			pass
		finally:
			self._writers.discard(writer)
			writer.close()

	async def _requests(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
		selected = False
		while True:
			length = int(await reader.readexactly(4), 16)
			request = (await reader.readexactly(length)).decode("utf-8", errors="surrogateescape")
			if self.silent:
				await reader.read()  # until the client gives up or drop_connections()
				return
			if not selected and request.startswith("host"):
				selected = await self._host(request, writer)
				if selected:
					continue
				return
			if not selected:
				await self._fail(writer, "no device selected")
				return
			if request == "sync:":
				await self._okay(writer)
				await self._sync(reader, writer)
				return
			if request.startswith(("shell:", "exec:")):
				await self._okay(writer)
				await self._shell(writer, request.split(":", 1)[1])
				return
			if request.startswith("shell,") and ":" in request:
				await self._okay(writer)
				await self._shell_v2(writer, request.split(":", 1)[1])
				return
			await self._fail(writer, f"unknown service {request!r}")
			return

	async def _okay(self, writer: asyncio.StreamWriter, payload: str | None = None) -> None:
		writer.write(b"OKAY")
		if payload is not None:
			data = payload.encode()
			writer.write(f"{len(data):04x}".encode() + data)
		await writer.drain()

	async def _fail(self, writer: asyncio.StreamWriter, message: str) -> None:
		data = message.encode()
		writer.write(b"FAIL" + f"{len(data):04x}".encode() + data)
		await writer.drain()

	async def _host(self, request: str, writer: asyncio.StreamWriter) -> bool:
		"""Answers one `host` request; True when it selected the phone and a device service follows."""
		if request == "host:version":
			await self._okay(writer, f"{41:04x}")
		elif request == "host:devices":
			await self._okay(writer, f"{self.serial}\t{self.state}\n")
		elif request == "host:devices-l":
			model = self.model.replace(" ", "_")
			await self._okay(writer, f"{self.serial}\t{self.state} model:{model} transport_id:1\n")
		elif request in {"host:features", f"host-serial:{self.serial}:features"}:
			await self._okay(writer, "shell_v2,cmd")
		elif request == f"host-serial:{self.serial}:get-state":
			await self._okay(writer, self.state)
		elif request in {f"host:transport:{self.serial}", "host:transport-any"}:
			return await self._transport(writer, b"")
		elif request in {f"host:tport:serial:{self.serial}", "host:tport:any"}:
			return await self._transport(writer, struct.pack("<Q", 1))
		else:
			await self._fail(writer, f"device not found or unknown request: {request}")
		return False

	async def _transport(self, writer: asyncio.StreamWriter, transport_id: bytes) -> bool:
		if self.state != "device":
			await self._fail(writer, f"device {self.state}")
			return False
		writer.write(b"OKAY" + transport_id)
		await writer.drain()
		return True

	# --- shell ------------------------------------------------------------------------

	async def _run(self, command: str, *, merge: bool) -> tuple[bytes, bytes, int]:
		"""Runs a device command on the phone folder: storage names become the folder, and back in the output."""
		self.commands.append(command)
		aliases = _ALIAS.findall(command)
		local = _ALIAS.sub(lambda _: str(self.root), command)
		getprop = f'getprop() {{ case "$1" in ro.product.model) echo {shlex.quote(self.model)};; *) echo;; esac; }}\n'
		process = await asyncio.create_subprocess_exec(
			"sh",
			"-c",
			getprop + local,
			stdin=asyncio.subprocess.DEVNULL,
			stdout=asyncio.subprocess.PIPE,
			stderr=asyncio.subprocess.STDOUT if merge else asyncio.subprocess.PIPE,
			cwd=self.root,
		)
		out, err = await process.communicate()
		if aliases:
			here, there = str(self.root).encode(), aliases[0].encode()
			out = out.replace(here, there)
			err = (err or b"").replace(here, there)
		return out, err or b"", process.returncode or 0

	async def _shell(self, writer: asyncio.StreamWriter, command: str) -> None:
		out, _, _ = await self._run(command, merge=True)
		writer.write(out)
		await writer.drain()

	async def _shell_v2(self, writer: asyncio.StreamWriter, command: str) -> None:
		out, err, code = await self._run(command, merge=False)
		for kind, data in ((1, out), (2, err), (3, bytes([code & 0xFF]))):
			if data:
				writer.write(struct.pack("<BI", kind, len(data)) + data)
		await writer.drain()

	# --- sync -------------------------------------------------------------------------

	def _local(self, device_path: str) -> Path | None:
		match = _ALIAS.match(device_path)
		if match is None:
			return None  # outside the user storage, the phone has nothing
		return Path(str(self.root) + device_path[match.end() :])

	def _stat(self, path: Path | None) -> tuple[int, int, int]:
		if path is None:
			return 0, 0, 0
		try:
			found = os.stat(path)
		except OSError:
			return 0, 0, 0
		return found.st_mode, found.st_size & 0xFFFFFFFF, int(found.st_mtime)

	async def _sync(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
		while True:
			kind, length = struct.unpack("<4sI", await reader.readexactly(8))
			if kind == b"QUIT":
				return
			device_path = (await reader.readexactly(length)).decode("utf-8", errors="surrogateescape")
			if self.silent:
				await reader.read()
				return
			if kind == b"STAT":
				writer.write(b"STAT" + struct.pack("<III", *self._stat(self._local(device_path))))
			elif kind == b"LIST":
				self._list(writer, self._local(device_path))
			elif kind == b"RECV":
				await self._receive(writer, device_path)
			else:
				self._sync_fail(writer, "unsupported")
			await writer.drain()

	def _list(self, writer: asyncio.StreamWriter, folder: Path | None) -> None:
		if folder is not None and folder.is_dir():
			for name in sorted(os.listdir(folder)):
				data = os.fsencode(name)
				writer.write(b"DENT" + struct.pack("<IIII", *self._stat(folder / name), len(data)) + data)
		writer.write(b"DONE" + bytes(16))

	def _sync_fail(self, writer: asyncio.StreamWriter, message: str) -> None:
		data = message.encode()
		writer.write(b"FAIL" + struct.pack("<I", len(data)) + data)

	async def _receive(self, writer: asyncio.StreamWriter, device_path: str) -> None:
		path = self._local(device_path)
		if path is None or not path.is_file():
			self._sync_fail(writer, "No such file or directory")
			return
		self.received.append(device_path)
		size = path.stat().st_size
		faulty = self.fault_path in device_path
		cut = self.cut_after if faulty and self.cut_after is not None and self.cut_after < size else None
		end = size if cut is None else cut
		if faulty and self.truncate_after is not None:
			end = min(end, self.truncate_after)
		permits, held = self._permits, self.holding
		sent = 0
		with path.open("rb") as source:
			while sent < end:
				if self.delay_seconds:
					await asyncio.sleep(self.delay_seconds)
				half = (size + 1) // 2 if held and sent == 0 else _CHUNK
				data = source.read(min(_CHUNK, half, end - sent))
				if not data:
					break
				writer.write(b"DATA" + struct.pack("<I", len(data)) + data)
				await writer.drain()
				if held and sent == 0:
					while self.holding and not permits.acquire(blocking=False):
						await asyncio.sleep(_POLL_SECONDS)
				sent += len(data)
		if cut is not None:
			writer.close()
			raise ConnectionResetError("transfer cut")
		writer.write(b"DONE" + bytes(4))


def main() -> None:
	parser = argparse.ArgumentParser(description="A fake adb server whose phone storage is a folder.")
	parser.add_argument("--root", type=Path, required=True, help="the phone's user storage (/sdcard)")
	parser.add_argument("--port", type=int, default=5037)
	parser.add_argument("--serial", default="FAKE0001")
	parser.add_argument("--delay-ms", type=float, default=0.0, help="wait before each 64 KiB of a file")
	parser.add_argument("--cut-after", type=int, help="drop the connection after this many bytes of each file")
	args = parser.parse_args()
	phone = FakeAdb(args.root, serial=args.serial, port=args.port)
	phone.delay_seconds = args.delay_ms / 1000
	phone.cut_after = args.cut_after
	try:
		phone.start()
	except RuntimeError as exc:
		sys.exit(str(exc))
	print(f"fake adb on 127.0.0.1:{args.port}, phone {args.serial} = {phone.root}", flush=True)
	with contextlib.suppress(KeyboardInterrupt):
		threading.Event().wait()
	phone.stop()


if __name__ == "__main__":
	main()
