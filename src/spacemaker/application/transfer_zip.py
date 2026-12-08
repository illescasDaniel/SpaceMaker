"""Folder zips for Transfers: built once, in the background, one at a time.

Pure orchestration: the archive writer, the disk check, the clock and the way jobs run (threads) are
injected. The session owns the item list; this class reports a job's end through ``on_state`` and the
session replaces the item.
"""

from __future__ import annotations

import errno
import threading
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from spacemaker.domain.gallery_batch import ArchiveEntry
from spacemaker.domain.transfer_session import TransferSessionItem
from spacemaker.domain.transfer_zip import (
	MAX_CONCURRENT_ZIPS,
	MIN_FREE_MARGIN_BYTES,
	ZIP_PROGRESS_MIN_INTERVAL_MS,
	TransferFailure,
	TransferItemState,
	TransferItemStateError,
	TransferZipProgress,
	ZipCancelledError,
)
from spacemaker.ports.outbound.archive_writer import ArchiveWriterPort
from spacemaker.ports.outbound.disk_space import DiskSpacePort
from spacemaker.ports.outbound.filesystem import FileSystemPort


_WAIT_POLL_SECONDS = 0.05
_SESSION_END_JOIN_SECONDS = 5.0


@dataclass(slots=True)
class _Job:
	file_id: str
	entries: Sequence[ArchiveEntry]
	destination: str
	cleanup: Callable[[], None] | None
	state: TransferItemState = TransferItemState.PREPARING
	failure: TransferFailure | None = None
	cancel: bool = False
	running: bool = False
	progress: TransferZipProgress = field(default_factory=lambda: TransferZipProgress(0, 0))
	known_bytes: int | None = None  # the entries' total size when the caller counted it while listing
	needed_bytes: int = 0
	last_publish_ms: int | None = None


class PrepareTransferZip:
	def __init__(
		self,
		*,
		writer: ArchiveWriterPort,
		disk_space: DiskSpacePort,
		filesystem: FileSystemPort,
		clock_ms: Callable[[], int],
		sleep: Callable[[float], None],
		start: Callable[[Callable[[], None]], None],
		on_state: Callable[[str, TransferItemState, TransferFailure | None], None],
		on_progress: Callable[[str, TransferZipProgress], None],
	) -> None:
		self._writer = writer
		self._disk_space = disk_space
		self._filesystem = filesystem
		self._clock_ms = clock_ms
		self._sleep = sleep
		self._start = start
		self._on_state = on_state
		self._on_progress = on_progress
		self._lock = threading.Lock()
		self._jobs: dict[str, _Job] = {}
		self._queue: deque[str] = deque()
		self._closed = False

	# --- intake -----------------------------------------------------------------

	def start(
		self,
		item: TransferSessionItem,
		entries: Sequence[ArchiveEntry],
		destination: str,
		*,
		cleanup: Callable[[], None] | None = None,
		total_bytes: int | None = None,
	) -> None:
		"""Queue the build of ``entries`` into ``destination``. ``cleanup`` runs when the zip is ready or
		the job is discarded (it removes inputs the session copied for this build). ``total_bytes`` is the
		entries' combined size when already known (it saves a stat per file before the build)."""
		job = _Job(
			file_id=item.file_id,
			entries=entries,
			destination=destination,
			cleanup=cleanup,
			known_bytes=total_bytes,
			progress=TransferZipProgress(0, len(entries)),
		)
		with self._lock:
			if self._closed:
				return
			self._jobs[item.file_id] = job
			self._queue.append(item.file_id)
		self._pump()

	def retry(
		self, file_id: str, entries: Sequence[ArchiveEntry] | None = None, *, total_bytes: int | None = None
	) -> None:
		"""Build a failed zip again (manual only). ``entries`` (and their ``total_bytes``, when known) replace
		the stored list when given."""
		with self._lock:
			job = self._jobs.get(file_id)
			if job is None or job.state is not TransferItemState.FAILED or self._closed:
				raise TransferItemStateError("only a failed zip can be tried again")
			if entries is not None:
				job.entries = entries
				job.known_bytes = total_bytes
			job.state = TransferItemState.PREPARING
			job.failure = None
			job.cancel = False
			job.progress = TransferZipProgress(0, len(job.entries))
			job.last_publish_ms = None
			self._queue.append(file_id)
		self._pump()

	def discard(self, file_id: str) -> None:
		"""Forget a job (Remove). A running build is cancelled; its input cleanup runs."""
		with self._lock:
			job = self._jobs.pop(file_id, None)
			if job is None:
				return
			job.cancel = True
			if file_id in self._queue:
				self._queue.remove(file_id)
		if job.cleanup is not None:
			job.cleanup()

	# --- queries ----------------------------------------------------------------

	def progress_of(self, file_id: str) -> TransferZipProgress | None:
		with self._lock:
			job = self._jobs.get(file_id)
			return job.progress if job is not None else None

	def needed_bytes_of(self, file_id: str) -> int | None:
		"""Bytes the zip needs free (size plus margin) once the space check ran; ``None`` before."""
		with self._lock:
			job = self._jobs.get(file_id)
			return job.needed_bytes if job is not None and job.needed_bytes else None

	def wait_ready(self, file_id: str, timeout_s: float) -> TransferItemState:
		"""Hold until the job leaves PREPARING or ``timeout_s`` passes (then PREPARING). No job: READY."""
		deadline_ms = self._clock_ms() + int(timeout_s * 1000)
		while True:
			with self._lock:
				job = self._jobs.get(file_id)
				state = job.state if job is not None else TransferItemState.READY
			if state is not TransferItemState.PREPARING:
				return state
			if self._clock_ms() >= deadline_ms:
				return TransferItemState.PREPARING
			self._sleep(_WAIT_POLL_SECONDS)

	def wait_all_ready(self, file_ids: Sequence[str], timeout_s: float) -> bool:
		"""Hold until none of ``file_ids`` is PREPARING, within ONE deadline of ``timeout_s`` for all of them.
		False when the deadline passed with one still preparing."""
		deadline_ms = self._clock_ms() + int(timeout_s * 1000)
		for file_id in file_ids:
			remaining_s = max(0.0, (deadline_ms - self._clock_ms()) / 1000)
			if self.wait_ready(file_id, remaining_s) is TransferItemState.PREPARING:
				return False
		return True

	# --- session ----------------------------------------------------------------

	def session_started(self) -> None:
		with self._lock:
			self._closed = False

	def session_ended(self) -> None:
		"""Cancel every job and wait (bounded) for a running one to remove its partial file, so the
		staging folder can be deleted afterwards. Nothing is reported for cancelled jobs."""
		with self._lock:
			self._closed = True
			self._queue.clear()
			jobs = list(self._jobs.values())
			for job in jobs:
				job.cancel = True
		for job in jobs:
			if not job.running:
				self._filesystem.delete_file(job.destination)
		waited = 0.0
		while waited < _SESSION_END_JOIN_SECONDS:
			with self._lock:
				if not any(job.running for job in jobs):
					break
			self._sleep(_WAIT_POLL_SECONDS)
			waited += _WAIT_POLL_SECONDS
		with self._lock:
			self._jobs.clear()

	# --- internals --------------------------------------------------------------

	def _pump(self) -> None:
		to_start: list[_Job] = []
		with self._lock:
			running = sum(1 for job in self._jobs.values() if job.running)
			while not self._closed and running < MAX_CONCURRENT_ZIPS and self._queue:
				file_id = self._queue.popleft()
				job = self._jobs.get(file_id)
				if job is None:
					continue
				job.running = True
				running += 1
				to_start.append(job)
		for job in to_start:
			self._start(lambda job=job: self._run(job))

	def _run(self, job: _Job) -> None:
		outcome: tuple[TransferItemState, TransferFailure | None] | None
		try:
			outcome = self._build(job)
		except ZipCancelledError:
			outcome = None
		except OSError as exc:
			failure = TransferFailure.NO_SPACE if exc.errno == errno.ENOSPC else TransferFailure.ZIP_FAILED
			outcome = (TransferItemState.FAILED, failure)
		except Exception:
			outcome = (TransferItemState.FAILED, TransferFailure.ZIP_FAILED)
		if outcome is None or outcome[0] is not TransferItemState.READY:
			self._filesystem.delete_file(job.destination)
		with self._lock:
			cancelled = job.cancel
		if outcome is not None and not cancelled:
			state, failure = outcome
			if state is TransferItemState.READY and job.cleanup is not None:
				job.cleanup()
			self._on_state(job.file_id, state, failure)
			with self._lock:
				job.state = state
				job.failure = failure
		with self._lock:
			job.running = False
		self._pump()

	def _build(self, job: _Job) -> tuple[TransferItemState, TransferFailure | None] | None:
		if job.cancel:
			raise ZipCancelledError
		if job.known_bytes is not None:
			content_bytes = job.known_bytes
		else:
			content_bytes = sum(self._filesystem.file_size(entry.source_path) for entry in job.entries)
		needed = content_bytes + MIN_FREE_MARGIN_BYTES
		job.needed_bytes = needed
		if self._disk_space.free_bytes(job.destination) < needed:
			return TransferItemState.FAILED, TransferFailure.NO_SPACE
		self._writer.write_stored_zip(
			job.destination,
			job.entries,
			on_progress=lambda done, total: self._progress(job, done, total),
			should_cancel=lambda: job.cancel,
		)
		return TransferItemState.READY, None

	def _progress(self, job: _Job, done: int, total: int) -> None:
		now = self._clock_ms()
		with self._lock:
			job.progress = TransferZipProgress(done, total)
			last = job.last_publish_ms
			if done < total and last is not None and now - last < ZIP_PROGRESS_MIN_INTERVAL_MS:
				return
			job.last_publish_ms = now
		self._on_progress(job.file_id, TransferZipProgress(done, total))
