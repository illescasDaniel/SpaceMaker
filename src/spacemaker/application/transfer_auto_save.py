"""Auto-download and manual saves of transfer items into the save folder, with progress and cancel.

Pure orchestration: the copy, the clock and the way jobs run (threads) are injected.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from spacemaker.application.transfer_save_folder import TransferSaveFolder
from spacemaker.domain.transfer_save import (
	COPY_CHUNK_BYTES,
	MAX_CONCURRENT_SAVES,
	PROGRESS_MIN_INTERVAL_MS,
	FolderNotWritableError,
	NoSpaceError,
	TransferCopyCancelledError,
	TransferSaveFailedError,
	TransferSaveFailure,
	TransferSaveProgress,
	TransferSaveState,
	is_auto_save_candidate,
	is_inside_folder,
)
from spacemaker.domain.transfer_session import TransferOrigin
from spacemaker.ports.outbound.transfer_file_copier import TransferFileCopier


_MAX_NAME_ATTEMPTS = 50

_TERMINAL_STATES = frozenset({TransferSaveState.SAVED, TransferSaveState.FAILED, TransferSaveState.CANCELLED})


@dataclass(frozen=True, slots=True)
class _Request:
	source: str
	display_name: str


@dataclass(slots=True)
class _Job:
	file_id: str
	request: _Request
	total: int = 0
	cancel_requested: bool = False


class TransferAutoSave:
	def __init__(
		self,
		*,
		copier: TransferFileCopier,
		folder: TransferSaveFolder,
		name_for: Callable[[str, str], str],
		exists: Callable[[str], bool],
		publish: Callable[[TransferSaveProgress], None],
		clock_ms: Callable[[], int],
		start: Callable[[Callable[[], None]], None],
	) -> None:
		self._copier = copier
		self._folder = folder
		self._name_for = name_for
		self._exists = exists
		self._publish = publish
		self._clock_ms = clock_ms
		self._start = start
		self._lock = threading.Lock()
		self._requests: dict[str, _Request] = {}
		self._pending: dict[str, None] = {}
		self._queue: deque[str] = deque()
		self._running: dict[str, _Job] = {}
		self._saved: dict[str, str] = {}
		self._last_publish_ms: dict[str, int] = {}
		self._events: dict[str, threading.Event] = {}
		self._latest: dict[str, TransferSaveProgress] = {}
		self._closed = False

	# --- intake -----------------------------------------------------------------

	def enqueue_received(self, file_id: str, source: str, display_name: str, origin: TransferOrigin) -> None:
		"""An item arrived. Items from this PC never auto-save; others save when the switch is on,
		and wait otherwise (S1, S2, S3)."""
		with self._lock:
			self._requests[file_id] = _Request(source, display_name)
		if not is_auto_save_candidate(origin):
			return
		if self._folder.auto_download_enabled():
			self._enqueue(file_id)
		else:
			with self._lock:
				self._pending[file_id] = None

	def save(self, file_id: str, source: str | None = None, display_name: str | None = None) -> None:
		"""Manual Download, retry, or a save from the dialog. The request is kept from the first call."""
		with self._lock:
			if source is not None and display_name is not None:
				self._requests[file_id] = _Request(source, display_name)
			if file_id not in self._requests:
				raise ValueError("unknown transfer item")
		self._enqueue(file_id)

	def save_and_wait(
		self,
		file_id: str,
		source: str,
		display_name: str,
		timeout_s: float | None = None,
	) -> str:
		"""Desktop Download: queue the save, wait for it to finish, return the saved path.

		Raises ``TransferSaveFailedError`` with the failure ID when the save does not complete.
		"""
		self.save(file_id, source, display_name)
		with self._lock:
			event = self._events.get(file_id)
		if event is not None:
			event.wait(timeout_s)
		saved = self.saved_path(file_id)
		if saved is None:
			latest = self.progress_of(file_id)
			raise TransferSaveFailedError(latest.failure if latest else None)
		return saved

	def progress_of(self, file_id: str) -> TransferSaveProgress | None:
		with self._lock:
			return self._latest.get(file_id)

	def progress_snapshot(self) -> dict[str, TransferSaveProgress]:
		with self._lock:
			return dict(self._latest)

	def save_waiting(self) -> None:
		"""Yes in the switch-on dialog: save every waiting item now (S4)."""
		for file_id in self.waiting_ids():
			self._enqueue(file_id)

	def waiting_ids(self) -> list[str]:
		with self._lock:
			return list(self._pending)

	# --- control ----------------------------------------------------------------

	def cancel(self, file_id: str) -> None:
		"""Stop a queued or running save (S10). A running copy removes its partial file."""
		was_queued = False
		with self._lock:
			if file_id in self._queue:
				self._queue.remove(file_id)
				was_queued = True
			elif file_id in self._running:
				self._running[file_id].cancel_requested = True
		if was_queued:
			self._emit(file_id, TransferSaveState.CANCELLED, 0, 0)

	def switch_off(self) -> None:
		"""The switch went off: queued items stop and wait again; running saves finish (S11)."""
		with self._lock:
			moved = list(self._queue)
			self._queue.clear()
			for file_id in moved:
				self._pending[file_id] = None
		for file_id in moved:
			self._emit(file_id, TransferSaveState.CANCELLED, 0, 0)

	def session_started(self) -> None:
		with self._lock:
			self._closed = False
			self._saved.clear()

	def session_ended(self) -> None:
		"""The transfer session ended: running saves finish, nothing new starts (S9)."""
		with self._lock:
			self._closed = True
			self._saved.clear()
			moved = list(self._queue)
			self._queue.clear()
			for file_id in list(self._pending) + moved:
				if file_id not in self._running:
					self._pending.pop(file_id, None)
					self._requests.pop(file_id, None)
		for file_id in moved:
			self._emit(file_id, TransferSaveState.CANCELLED, 0, 0)

	def saved_path(self, file_id: str) -> str | None:
		with self._lock:
			return self._saved.get(file_id)

	def saved_path_if_current(self, file_id: str) -> str | None:
		"""The saved path of an item whose file is still on disk inside the current save folder, else ``None``.
		The page's "Saved" state uses this too, so it disappears when the file is deleted or the folder changes."""
		return self._already_saved(file_id)

	# --- internals --------------------------------------------------------------

	def _already_saved(self, file_id: str) -> str | None:
		"""The path of an earlier save of this item that is still on disk and inside the current save folder;
		``None`` when there is none, it was deleted or moved, or the folder changed since (S5). A stale entry is
		dropped so a failed re-save does not report the old path."""
		with self._lock:
			saved = self._saved.get(file_id)
		if saved is None:
			return None
		if self._exists(saved) and is_inside_folder(saved, self._folder.folder()):
			return saved
		with self._lock:
			if self._saved.get(file_id) == saved:
				del self._saved[file_id]
		return None

	def _enqueue(self, file_id: str) -> None:
		"""Queue a save unless the item is already queued, running, or saved with its file still there."""
		if self._already_saved(file_id) is not None:
			return
		with self._lock:
			# A save may have finished since the check above (its file was just written, so no I/O is needed).
			if file_id in self._saved:
				return
			if self._closed or file_id in self._queue or file_id in self._running:
				return
			self._pending.pop(file_id, None)
			self._queue.append(file_id)
			self._events[file_id] = threading.Event()
		self._emit(file_id, TransferSaveState.QUEUED, 0, 0)
		self._pump()

	def _pump(self) -> None:
		to_start: list[_Job] = []
		with self._lock:
			while not self._closed and len(self._running) < MAX_CONCURRENT_SAVES and self._queue:
				file_id = self._queue.popleft()
				job = _Job(file_id=file_id, request=self._requests[file_id])
				self._running[file_id] = job
				to_start.append(job)
		for job in to_start:
			self._start(lambda job=job: self._run(job))

	def _copy_to_free_name(self, job: _Job) -> str:
		"""Copy to a free name. Another save may take the name between reserving and opening, so retry
		with the next free name (the copier never overwrites)."""
		for _ in range(_MAX_NAME_ATTEMPTS):
			destination = self._name_for(self._folder.folder(), job.request.display_name)
			try:
				self._copier.copy(
					job.request.source,
					destination,
					chunk_bytes=COPY_CHUNK_BYTES,
					on_progress=lambda done, total: self._progress(job, done, total),
					should_cancel=lambda: job.cancel_requested,
				)
			except FileExistsError:
				continue
			return destination
		raise FileExistsError(job.request.display_name)

	def _run(self, job: _Job) -> None:
		file_id = job.file_id
		try:
			destination = self._copy_to_free_name(job)
			with self._lock:
				self._saved[file_id] = destination
			self._emit(file_id, TransferSaveState.SAVED, job.total, job.total)
		except TransferCopyCancelledError:
			self._emit(file_id, TransferSaveState.CANCELLED, 0, job.total)
		except NoSpaceError:
			self._emit(file_id, TransferSaveState.FAILED, 0, job.total, TransferSaveFailure.NO_SPACE)
		except FolderNotWritableError:
			self._emit(file_id, TransferSaveState.FAILED, 0, job.total, TransferSaveFailure.FOLDER_NOT_WRITABLE)
		except OSError:
			self._emit(file_id, TransferSaveState.FAILED, 0, job.total)
		finally:
			with self._lock:
				self._running.pop(file_id, None)
			self._pump()

	def _progress(self, job: _Job, done: int, total: int) -> None:
		job.total = total
		now = self._clock_ms()
		with self._lock:
			last = self._last_publish_ms.get(job.file_id)
		if done < total and last is not None and now - last < PROGRESS_MIN_INTERVAL_MS:
			return
		self._emit(job.file_id, TransferSaveState.SAVING, done, total)

	def _emit(
		self,
		file_id: str,
		state: TransferSaveState,
		done: int,
		total: int,
		failure: TransferSaveFailure | None = None,
	) -> None:
		progress = TransferSaveProgress(
			file_id=file_id,
			state=state,
			bytes_done=done,
			bytes_total=total,
			failure=failure,
		)
		with self._lock:
			self._last_publish_ms[file_id] = self._clock_ms()
			self._latest[file_id] = progress
			event = self._events.get(file_id)
		self._publish(progress)
		if state in _TERMINAL_STATES and event is not None:
			event.set()
