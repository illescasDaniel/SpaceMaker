from __future__ import annotations

import errno
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from spacemaker.application.transfer_zip import PrepareTransferZip
from spacemaker.domain.gallery_batch import ArchiveEntry
from spacemaker.domain.transfer_session import TransferItemKind, TransferOrigin, TransferSessionItem
from spacemaker.domain.transfer_zip import (
	MIN_FREE_MARGIN_BYTES,
	TransferFailure,
	TransferItemState,
	TransferItemStateError,
	TransferZipProgress,
	ZipCancelledError,
)


class FakeClock:
	def __init__(self) -> None:
		self.now_s = 0.0

	def ms(self) -> int:
		return int(self.now_s * 1000)

	def seconds(self) -> float:
		return self.now_s

	def sleep(self, seconds: float) -> None:
		self.now_s += seconds


@dataclass
class FakeWriter:
	"""Writes a marker file; ``steps`` entries are reported through ``on_progress`` before it finishes."""

	error: BaseException | None = None
	cancel_after: int | None = None
	calls: list[str] = field(default_factory=list)

	def write_stored_zip(
		self,
		destination: str,
		entries: Sequence[ArchiveEntry],
		*,
		skip_missing: bool = False,
		on_progress: Callable[[int, int], None] | None = None,
		should_cancel: Callable[[], bool] | None = None,
	) -> int:
		self.calls.append(destination)
		total = len(entries)
		for index in range(total):
			if should_cancel is not None and should_cancel():
				raise ZipCancelledError
			if self.cancel_after is not None and index == self.cancel_after:
				raise ZipCancelledError
			if on_progress is not None:
				on_progress(index + 1, total)
		if self.error is not None:
			raise self.error
		Path(destination).write_bytes(b"zip")
		return total


class FakeDisk:
	def __init__(self, free: int) -> None:
		self.free = free
		self.paths: list[str] = []

	def free_bytes(self, path: str) -> int:
		self.paths.append(path)
		return self.free


class FakeSizes:
	"""The filesystem port as the zip jobs use it: sizes and deleting a (partial) file."""

	def __init__(self, size_each: int = 10, *, really_delete: bool = True) -> None:
		self.size_each = size_each
		self.really_delete = really_delete
		self.sized: list[str] = []
		self.deleted: list[str] = []

	def file_size(self, path: str) -> int:
		self.sized.append(path)
		return self.size_each

	def delete_file(self, path: str) -> None:
		self.deleted.append(path)
		if self.really_delete:
			Path(path).unlink(missing_ok=True)


@dataclass
class Harness:
	prepare: PrepareTransferZip
	clock: FakeClock
	writer: FakeWriter
	disk: FakeDisk
	started: list[Callable[[], None]]
	states: list[tuple[str, TransferItemState, TransferFailure | None]]
	progress: list[tuple[str, TransferZipProgress]]

	def run_next(self) -> None:
		self.started.pop(0)()


def _harness(
	tmp_path: Path,
	*,
	free: int = 10**12,
	writer: FakeWriter | None = None,
	filesystem: FakeSizes | None = None,
) -> Harness:
	clock = FakeClock()
	writer = writer or FakeWriter()
	disk = FakeDisk(free)
	started: list[Callable[[], None]] = []
	states: list[tuple[str, TransferItemState, TransferFailure | None]] = []
	progress: list[tuple[str, TransferZipProgress]] = []
	prepare = PrepareTransferZip(
		writer=writer,
		disk_space=disk,
		filesystem=filesystem or FakeSizes(),  # type: ignore[arg-type]
		clock_ms=clock.ms,
		sleep=clock.sleep,
		start=started.append,
		on_state=lambda file_id, state, failure: states.append((file_id, state, failure)),
		on_progress=lambda file_id, value: progress.append((file_id, value)),
	)
	return Harness(prepare, clock, writer, disk, started, states, progress)


def _item(file_id: str = "z1", destination: str = "/staging/z1") -> TransferSessionItem:
	return TransferSessionItem(
		file_id=file_id,
		display_name="vacation.zip",
		source_path=destination,
		owned=True,
		content_hash=None,
		kind=TransferItemKind.FOLDER_ZIP,
		origin=TransferOrigin.PC,
		state=TransferItemState.PREPARING,
	)


def _entries(count: int = 3) -> list[ArchiveEntry]:
	return [ArchiveEntry(f"/pc/vacation/{n}.jpg", f"{n}.jpg") for n in range(count)]


def test_given_started_job_when_progress_of_then_zero_of_total_before_the_thread_runs(tmp_path):
	# given
	h = _harness(tmp_path)

	# when
	h.prepare.start(_item(), _entries(3), str(tmp_path / "z1"))

	# then
	assert h.prepare.progress_of("z1") == TransferZipProgress(0, 3)
	assert h.prepare.progress_of("unknown") is None
	assert len(h.started) == 1


def test_given_job_when_it_runs_then_progress_throttled_and_ready_reported_once(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item(), _entries(3), str(tmp_path / "z1"))

	# when
	h.run_next()

	# then
	assert [value for _id, value in h.progress][-1] == TransferZipProgress(3, 3)
	assert len(h.progress) < 3  # the clock never moved: only the first and the last are published
	assert h.states == [("z1", TransferItemState.READY, None)]
	assert h.prepare.progress_of("z1") == TransferZipProgress(3, 3)


def test_given_two_jobs_when_started_then_only_one_runs_until_the_first_finishes(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item("z1"), _entries(1), str(tmp_path / "z1"))
	h.prepare.start(_item("z2"), _entries(1), str(tmp_path / "z2"))

	# when / then
	assert len(h.started) == 1
	h.run_next()
	assert len(h.started) == 1
	h.run_next()
	assert [file_id for file_id, _s, _f in h.states] == ["z1", "z2"]


def test_given_low_free_space_when_job_runs_then_no_space_and_writer_never_called(tmp_path):
	# given
	h = _harness(tmp_path, free=3 * 10 + MIN_FREE_MARGIN_BYTES - 1)
	h.prepare.start(_item(), _entries(3), str(tmp_path / "z1"))

	# when
	h.run_next()

	# then
	assert h.states == [("z1", TransferItemState.FAILED, TransferFailure.NO_SPACE)]
	assert h.writer.calls == []
	assert h.prepare.needed_bytes_of("z1") == 3 * 10 + MIN_FREE_MARGIN_BYTES


def test_given_exactly_enough_space_when_job_runs_then_ready(tmp_path):
	# given
	h = _harness(tmp_path, free=3 * 10 + MIN_FREE_MARGIN_BYTES)
	h.prepare.start(_item(), _entries(3), str(tmp_path / "z1"))

	# when
	h.run_next()

	# then
	assert h.states == [("z1", TransferItemState.READY, None)]


def test_given_writer_fails_when_job_runs_then_zip_failed_and_partial_removed(tmp_path):
	# given
	destination = tmp_path / "z1"
	destination.write_bytes(b"partial")
	h = _harness(tmp_path, writer=FakeWriter(error=PermissionError(errno.EACCES, "denied")))
	h.prepare.start(_item(), _entries(2), str(destination))

	# when
	h.run_next()

	# then
	assert h.states == [("z1", TransferItemState.FAILED, TransferFailure.ZIP_FAILED)]
	assert not destination.exists()


def test_given_disk_fills_mid_build_when_job_runs_then_no_space(tmp_path):
	# given
	h = _harness(tmp_path, writer=FakeWriter(error=OSError(errno.ENOSPC, "No space left")))
	h.prepare.start(_item(), _entries(2), str(tmp_path / "z1"))

	# when
	h.run_next()

	# then
	assert h.states == [("z1", TransferItemState.FAILED, TransferFailure.NO_SPACE)]


def test_given_failed_job_when_retry_then_runs_again_and_becomes_ready(tmp_path):
	# given
	writer = FakeWriter(error=OSError(errno.EIO, "io"))
	h = _harness(tmp_path, writer=writer)
	h.prepare.start(_item(), _entries(2), str(tmp_path / "z1"))
	h.run_next()
	writer.error = None

	# when
	h.prepare.retry("z1")
	h.run_next()

	# then
	assert [state for _id, state, _f in h.states] == [TransferItemState.FAILED, TransferItemState.READY]


def test_given_job_that_is_not_failed_when_retry_then_state_error(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item(), _entries(1), str(tmp_path / "z1"))

	# when / then
	with pytest.raises(TransferItemStateError):
		h.prepare.retry("z1")
	with pytest.raises(TransferItemStateError):
		h.prepare.retry("unknown")


def test_given_running_job_when_session_ended_then_cancelled_without_reporting_and_partial_removed(tmp_path):
	# given
	destination = tmp_path / "z1"
	h = _harness(tmp_path, writer=FakeWriter(cancel_after=1))
	h.prepare.start(_item(), _entries(3), str(destination))
	destination.write_bytes(b"partial")

	# when
	h.prepare.session_ended()
	h.run_next()

	# then
	assert h.states == []
	assert not destination.exists()
	assert h.prepare.progress_of("z1") is None


def test_given_queued_job_when_session_ended_then_it_never_starts_and_new_session_works(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item("z1"), _entries(1), str(tmp_path / "z1"))
	h.prepare.start(_item("z2"), _entries(1), str(tmp_path / "z2"))

	# when
	h.prepare.session_ended()
	h.run_next()  # the running one winds down
	h.prepare.session_started()
	h.prepare.start(_item("z3"), _entries(1), str(tmp_path / "z3"))
	h.run_next()

	# then
	assert h.writer.calls == [str(tmp_path / "z3")]
	assert h.states == [("z3", TransferItemState.READY, None)]


def test_given_preparing_job_when_wait_ready_times_out_then_still_preparing_without_real_sleep(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item(), _entries(2), str(tmp_path / "z1"))

	# when
	state = h.prepare.wait_ready("z1", 120)

	# then
	assert state is TransferItemState.PREPARING
	assert h.clock.now_s >= 120


def test_given_job_finishing_during_the_wait_when_wait_ready_then_returns_ready(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item(), _entries(2), str(tmp_path / "z1"))
	real_sleep = h.clock.sleep

	def sleep_then_finish(seconds: float) -> None:
		real_sleep(seconds)
		if h.clock.now_s >= 30 and h.started:
			h.run_next()

	h.prepare._sleep = sleep_then_finish  # type: ignore[method-assign]

	# when
	state = h.prepare.wait_ready("z1", 120)

	# then
	assert state is TransferItemState.READY
	assert 30 <= h.clock.now_s < 31


def test_given_failed_job_when_wait_ready_then_returns_failed_at_once(tmp_path):
	# given
	h = _harness(tmp_path, writer=FakeWriter(error=OSError(errno.EIO, "io")))
	h.prepare.start(_item(), _entries(1), str(tmp_path / "z1"))
	h.run_next()

	# when
	state = h.prepare.wait_ready("z1", 120)

	# then
	assert state is TransferItemState.FAILED
	assert h.clock.now_s == 0


def test_given_cleanup_when_job_ready_then_cleanup_runs_once_and_not_before(tmp_path):
	# given
	h = _harness(tmp_path)
	cleaned: list[str] = []
	h.prepare.start(_item(), _entries(1), str(tmp_path / "z1"), cleanup=lambda: cleaned.append("x"))
	assert cleaned == []

	# when
	h.run_next()

	# then
	assert cleaned == ["x"]


def test_given_failed_job_when_discard_then_cleanup_runs_and_job_forgotten(tmp_path):
	# given
	h = _harness(tmp_path, writer=FakeWriter(error=OSError(errno.EIO, "io")))
	cleaned: list[str] = []
	h.prepare.start(_item(), _entries(1), str(tmp_path / "z1"), cleanup=lambda: cleaned.append("x"))
	h.run_next()

	# when
	h.prepare.discard("z1")

	# then
	assert cleaned == ["x"]
	assert h.prepare.progress_of("z1") is None


def test_given_known_total_bytes_when_job_runs_then_sizes_are_not_read_again(tmp_path):
	# given
	fs = FakeSizes()
	h = _harness(tmp_path, free=1000 + MIN_FREE_MARGIN_BYTES - 1, filesystem=fs)
	h.prepare.start(_item(), _entries(3), str(tmp_path / "z1"), total_bytes=1000)

	# when
	h.run_next()

	# then
	assert fs.sized == []
	assert h.states == [("z1", TransferItemState.FAILED, TransferFailure.NO_SPACE)]
	assert h.prepare.needed_bytes_of("z1") == 1000 + MIN_FREE_MARGIN_BYTES


def test_given_queued_and_running_jobs_when_session_ended_then_partials_are_deleted_through_the_filesystem_port(
	tmp_path,
):
	# given paths that do not exist on disk: only the port can have been asked to delete them
	fs = FakeSizes(really_delete=False)
	h = _harness(tmp_path, writer=FakeWriter(cancel_after=0), filesystem=fs)
	h.prepare.start(_item("z1"), _entries(2), "/staging/z1")
	h.prepare.start(_item("z2"), _entries(2), "/staging/z2")

	# when the session ends while z1 runs and z2 waits, and z1 then winds down
	h.prepare.session_ended()
	h.run_next()

	# then
	assert sorted(fs.deleted) == ["/staging/z1", "/staging/z2"]


def test_given_two_preparing_jobs_when_first_ready_at_100s_and_second_never_then_one_deadline_of_120s(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item("z1"), _entries(2), str(tmp_path / "z1"))
	h.prepare.start(_item("z2"), _entries(2), str(tmp_path / "z2"))
	real_sleep = h.clock.sleep
	first_run = {"done": False}

	def sleep_then_finish_first(seconds: float) -> None:
		real_sleep(seconds)
		if h.clock.now_s >= 100 and not first_run["done"]:
			first_run["done"] = True
			h.run_next()

	h.prepare._sleep = sleep_then_finish_first  # type: ignore[method-assign]

	# when
	all_ready = h.prepare.wait_all_ready(["z1", "z2"], 120)

	# then
	assert first_run["done"]
	assert all_ready is False
	assert 120 <= h.clock.now_s < 121


def test_given_every_job_finishing_in_time_when_wait_all_ready_then_true(tmp_path):
	# given
	h = _harness(tmp_path)
	h.prepare.start(_item("z1"), _entries(1), str(tmp_path / "z1"))
	h.run_next()

	# when
	all_ready = h.prepare.wait_all_ready(["z1", "unknown"], 120)

	# then
	assert all_ready is True
	assert h.clock.now_s == 0
