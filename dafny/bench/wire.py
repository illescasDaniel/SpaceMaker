"""A client that is cheaper than the servers it measures: raw sockets, sendfile for what it sends, and one fixed
buffer for what it receives and does not keep. Also the trivial server that shows how fast this client can go."""

from __future__ import annotations

import contextlib
import multiprocessing
import os
import select
import selectors
import socket
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.context import ForkProcess
from pathlib import Path


BUFFER = 1 << 20
TIMEOUT = 300.0


@dataclass(frozen=True)
class FileSlice:
	path: Path
	size: int


Part = bytes | FileSlice


@dataclass
class Response:
	status: int
	headers: dict[str, str]
	body: bytes
	length: int  # of the body, also when it was not kept


def multipart(
	files: Iterable[tuple[str, bytes | FileSlice]], fields: Sequence[tuple[str, str]] = ()
) -> tuple[list[Part], dict[str, str]]:
	"""A form as a browser sends it. Names given here need no escaping."""
	boundary = f"----bench{os.urandom(16).hex()}"
	parts: list[Part] = []
	pending = bytearray()
	for name, value in fields:
		pending += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
	for name, content in files:
		pending += (
			f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
			"Content-Type: application/octet-stream\r\n\r\n"
		).encode()
		if isinstance(content, FileSlice):
			parts += [bytes(pending), content]
			pending = bytearray()
		else:
			pending += content
		pending += b"\r\n"
	pending += f"--{boundary}--\r\n".encode()
	parts.append(bytes(pending))
	return parts, {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def head_of(verb: str, path: str, host: str, headers: dict[str, str], length: int) -> bytes:
	lines = [f"{verb} {path} HTTP/1.1", f"Host: {host}", *(f"{name}: {value}" for name, value in headers.items())]
	if length or verb in ("POST", "PUT"):
		lines.append(f"Content-Length: {length}")
	return ("\r\n".join(lines) + "\r\n\r\n").encode()


def parse_head(head: bytes) -> tuple[int, dict[str, str]]:
	first, *lines = head.decode("latin-1").split("\r\n")
	headers = {name.lower(): value.strip() for name, _, value in (line.partition(":") for line in lines if line)}
	return int(first.split()[1]), headers


class Conn:
	"""One connection that stays open, opened again when the server closes it."""

	def __init__(self, host: str, port: int) -> None:
		self.host, self.port = host, port
		self._socket: socket.socket | None = None
		self._pending = bytearray()
		self._scratch = memoryview(bytearray(BUFFER))

	def close(self) -> None:
		if self._socket is not None:
			self._socket.close()
		self._socket = None
		self._pending = bytearray()

	def _open(self) -> socket.socket:
		# Nothing is due on an idle connection, so one that can be read was closed by the server (Python: after 5 s).
		if self._socket is not None and select.select([self._socket], [], [], 0)[0]:
			self.close()
		if self._socket is None:
			self._socket = socket.create_connection((self.host, self.port), timeout=TIMEOUT)
			self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
		return self._socket

	def request(
		self,
		verb: str,
		path: str,
		parts: Sequence[Part] = (),
		headers: dict[str, str] | None = None,
		keep: bool = True,
	) -> Response:
		reused = self._socket is not None
		try:
			return self._request(verb, path, parts, headers or {}, keep)
		except ConnectionError:
			self.close()
			if not reused or verb != "GET":
				raise
			return self._request(verb, path, parts, headers or {}, keep)

	def _request(self, verb: str, path: str, parts: Sequence[Part], headers: dict[str, str], keep: bool) -> Response:
		sock = self._open()
		length = sum(part.size if isinstance(part, FileSlice) else len(part) for part in parts)
		head = head_of(verb, path, f"{self.host}:{self.port}", headers, length)
		try:
			if all(isinstance(part, bytes) for part in parts) and length < BUFFER:
				sock.sendall(head + b"".join(part for part in parts if isinstance(part, bytes)))
			else:
				sock.sendall(head)
				for part in parts:
					if isinstance(part, FileSlice):
						with part.path.open("rb") as handle:
							sock.sendfile(handle, 0, part.size)
					else:
						sock.sendall(part)
		except (BrokenPipeError, ConnectionResetError):
			pass  # The server may have answered before the whole body was sent: read what it said.
		return self._receive(sock, keep)

	def _more(self, sock: socket.socket) -> None:
		count = sock.recv_into(self._scratch)
		if not count:
			raise ConnectionError("the server closed the connection")
		self._pending += self._scratch[:count]

	def _line(self, sock: socket.socket, end: bytes) -> bytes:
		while (at := self._pending.find(end)) < 0:
			self._more(sock)
		line = bytes(self._pending[:at])
		del self._pending[: at + len(end)]
		return line

	def _take(self, sock: socket.socket, count: int, body: bytearray | None) -> None:
		have = min(count, len(self._pending))
		if body is not None:
			body += self._pending[:have]
		del self._pending[:have]
		count -= have
		while count:
			got = sock.recv_into(self._scratch, min(count, BUFFER))
			if not got:
				raise ConnectionError(f"the body ended {count} bytes early")
			if body is not None:
				body += self._scratch[:got]
			count -= got

	def _receive(self, sock: socket.socket, keep: bool) -> Response:
		status, headers = parse_head(self._line(sock, b"\r\n\r\n"))
		body = bytearray()
		kept = body if keep or status >= 400 else None
		length = 0
		closing = headers.get("connection", "").lower() == "close"
		if headers.get("transfer-encoding", "").lower() == "chunked":
			while size := int(self._line(sock, b"\r\n").split(b";")[0], 16):
				self._take(sock, size, kept)
				self._line(sock, b"\r\n")
				length += size
			self._line(sock, b"\r\n")
		elif "content-length" in headers:
			length = int(headers["content-length"])
			self._take(sock, length, kept)
		elif closing:
			while count := sock.recv_into(self._scratch):
				length += count
				if kept is not None:
					kept += self._scratch[:count]
		if closing:
			self.close()
		return Response(status, headers, bytes(body), length)


def load(host: str, port: int, path: str, connections: int, seconds: float) -> float:
	"""Requests per second that ``connections`` open connections get, each with one request at a time, in one thread.

	Runs for ``seconds``, and longer for a server so slow that few answers came by then."""
	request = head_of("GET", path, f"{host}:{port}", {}, 0)
	selector = selectors.DefaultSelector()
	scratch = memoryview(bytearray(BUFFER))

	@dataclass
	class State:
		head: bytearray
		left: int = -1  # of the body; -1 while the head is not complete
		closing: bool = False

	def open_one() -> None:
		sock = socket.create_connection((host, port), timeout=TIMEOUT)
		sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
		sock.sendall(request)
		selector.register(sock, selectors.EVENT_READ, State(bytearray()))

	for _ in range(connections):
		open_one()
	done = 0
	start = time.perf_counter()
	while (now := time.perf_counter()) - start < seconds or (done < 2 * connections and now - start < 20):
		for key, _ in selector.select(timeout=1.0):
			sock = key.fileobj
			assert isinstance(sock, socket.socket)
			state: State = key.data
			count = sock.recv_into(scratch)
			if not count:
				raise ConnectionError("the server closed a connection in the middle of an answer")
			if state.left < 0:
				state.head += scratch[:count]
				at = state.head.find(b"\r\n\r\n")
				if at < 0:
					continue
				status, headers = parse_head(bytes(state.head[:at]))
				if status != 200:
					raise RuntimeError(f"GET {path} answered {status}")
				state.closing = headers.get("connection", "").lower() == "close"
				state.left = int(headers["content-length"]) - (len(state.head) - at - 4)
			else:
				state.left -= count
			if state.left > 0:
				continue
			done += 1
			if state.closing:
				selector.unregister(sock)
				sock.close()
				open_one()
			else:
				state.head, state.left = bytearray(), -1
				sock.sendall(request)
	for key in list(selector.get_map().values()):
		assert isinstance(key.fileobj, socket.socket)
		key.fileobj.close()
	selector.close()
	return done / (now - start)


def at_once(count: int, connections: int, host: str, port: int, send: object) -> None:
	"""Calls ``send(conn, number)`` for every number below ``count``, over ``connections`` connections."""
	assert callable(send)
	numbers = iter(range(count))
	lock = threading.Lock()
	errors: list[BaseException] = []

	def work() -> None:
		conn = Conn(host, port)
		try:
			while not errors:
				with lock:
					number = next(numbers, None)
				if number is None:
					return
				send(conn, number)
		except BaseException as error:  # noqa: BLE001 - raised again in the caller's thread
			errors.append(error)
		finally:
			conn.close()

	threads = [threading.Thread(target=work) for _ in range(connections)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join()
	if errors:
		raise errors[0]


def _serve_trivially(pipe: Connection, source: Path) -> None:
	"""GET /big sends ``source``, any other GET 2 KiB; a POST is read and thrown away."""
	listener = socket.create_server(("127.0.0.1", 0), backlog=64)
	pipe.send(listener.getsockname()[1])
	small = b"HTTP/1.1 200 OK\r\nContent-Length: 2048\r\n\r\n" + b"x" * 2048

	def answer(sock: socket.socket) -> None:
		with contextlib.suppress(ConnectionError):  # the load generator hangs up in the middle of answers
			answer_all(sock)

	def answer_all(sock: socket.socket) -> None:
		sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
		scratch = memoryview(bytearray(BUFFER))
		pending = bytearray()
		with sock:
			while True:
				while (at := pending.find(b"\r\n\r\n")) < 0:
					count = sock.recv_into(scratch)
					if not count:
						return
					pending += scratch[:count]
				head = bytes(pending[:at]).decode("latin-1")
				del pending[: at + 4]
				lines = head.lower().split("\r\n")
				left = next((int(line.split(":")[1]) for line in lines if line.startswith("content-length:")), 0)
				have = min(left, len(pending))
				del pending[:have]
				left -= have
				while left:
					count = sock.recv_into(scratch, min(left, BUFFER))
					if not count:
						return
					left -= count
				if head.startswith("GET /big "):
					size = source.stat().st_size
					sock.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {size}\r\n\r\n".encode())
					with source.open("rb") as handle:
						sock.sendfile(handle)
				else:
					sock.sendall(small)

	while True:
		client, _ = listener.accept()
		threading.Thread(target=answer, args=(client,), daemon=True).start()


class TrivialServer:
	def __init__(self, source: Path) -> None:
		context = multiprocessing.get_context("fork")
		ours, theirs = context.Pipe()
		self.process: ForkProcess = context.Process(target=_serve_trivially, args=(theirs, source), daemon=True)
		self.process.start()
		self.port = int(ours.recv())

	def stop(self) -> None:
		self.process.terminate()
		self.process.join()
