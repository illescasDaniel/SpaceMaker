from __future__ import annotations

import threading
from collections.abc import Callable

from spacemaker.application.transfer_auto_save import TransferAutoSave
from spacemaker.application.transfer_save_folder import TransferSaveFolder
from spacemaker.domain.transfer_save import (
	FolderNotWritableError,
	NoSpaceError,
	TransferCopyCancelledError,
	TransferSaveFailure,
	TransferSaveProgress,
	TransferSaveState,
)
from spacemaker.domain.transfer_session import TransferOrigin


ROOT = "/home/u/Documents/SpaceMaker"


class InMemoryPreferences:
	def __init__(self) -> None:
		self.auto_download: bool | None = None
		self.save_folder: str | None = None

	def get_transfer_auto_download(self) -> bool | None:
		return self.auto_download

	def set_transfer_auto_download(self, enabled: bool) -> None:
		self.auto_download = enabled

	def get_transfer_save_folder(self) -> str | None:
		return self.save_folder

	def set_transfer_save_folder(self, path: str | None) -> None:
		self.save_folder = path


class FakeFileSystem:
	def exists(self, path: str) -> bool:
		return True

	def directory_exists(self, path: str) -> bool:
		return True


class FakeOpener:
	def real_path(self, path: str) -> str:
		return path

	def open_file(self, path: str) -> None: ...

	def open_folder(self, path: str) -> None: ...


class FakeCopier:
	"""Records copies. ``failures`` maps a destination name to the error it raises."""

	def __init__(self) -> None:
		self.copies: list[tuple[str, str]] = []
		self.failures: dict[str, Exception] = {}
		self.cancel_after_chunks: dict[str, int] = {}
		self.files: set[str] = set()  # destinations written so far; a test removes one to model a deletion

	def copy(
		self,
		source: str,
		destination: str,
		*,
		chunk_bytes: int,
		on_progress: Callable[[int, int], None],
		should_cancel: Callable[[], bool],
	) -> None:
		self.copies.append((source, destination))
		name = destination.rsplit("/", 1)[-1]
		if name in self.failures:
			raise self.failures[name]
		on_progress(10, 20)
		on_progress(20, 20)
		self.files.add(destination)


class _GatedCopier(FakeCopier):
	"""Blocks inside ``copy`` until the test opens the gate, so a save can be observed while it runs."""

	def __init__(self) -> None:
		super().__init__()
		self.entered = threading.Event()
		self.gate = threading.Event()

	def copy(
		self,
		source: str,
		destination: str,
		*,
		chunk_bytes: int,
		on_progress: Callable[[int, int], None],
		should_cancel: Callable[[], bool],
	) -> None:
		self.entered.set()
		self.gate.wait(5)
		super().copy(source, destination, chunk_bytes=chunk_bytes, on_progress=on_progress, should_cancel=should_cancel)


class ManualRunner:
	"""Holds started jobs until the test runs them, so concurrency can be observed."""

	def __init__(self) -> None:
		self.pending: list[Callable[[], None]] = []

	def start(self, job: Callable[[], None]) -> None:
		self.pending.append(job)

	def run_all(self) -> None:
		while self.pending:
			self.pending.pop(0)()


def _service(
	*,
	copier: FakeCopier | None = None,
	prefs: InMemoryPreferences | None = None,
	runner: ManualRunner | None = None,
) -> tuple[TransferAutoSave, FakeCopier, list[TransferSaveProgress], TransferSaveFolder, ManualRunner]:
	copier = copier or FakeCopier()
	prefs = prefs or InMemoryPreferences()
	runner = runner or ManualRunner()
	folder = TransferSaveFolder(
		preferences=prefs,
		default_root=lambda: ROOT,
		filesystem=FakeFileSystem(),
		opener=FakeOpener(),
	)
	published: list[TransferSaveProgress] = []
	clock = {"ms": 0}
	service = TransferAutoSave(
		copier=copier,
		folder=folder,
		name_for=lambda folder_path, name: f"{folder_path}/{name}",
		exists=copier.files.__contains__,
		publish=published.append,
		clock_ms=lambda: clock["ms"],
		start=runner.start,
	)
	return service, copier, published, folder, runner


def _states(published: list[TransferSaveProgress], file_id: str) -> list[TransferSaveState]:
	return [item.state for item in published if item.file_id == file_id]


def test_given_auto_download_on_when_phone_item_received_then_saved_to_folder() -> None:  # S1
	# given
	service, copier, published, _, runner = _service()
	# when
	service.enqueue_received("f1", "/staged/holiday.jpg", "holiday.jpg", TransferOrigin.PHONE)
	runner.run_all()
	# then
	assert copier.copies == [("/staged/holiday.jpg", f"{ROOT}/holiday.jpg")]
	assert _states(published, "f1")[-1] is TransferSaveState.SAVED
	assert service.saved_path("f1") == f"{ROOT}/holiday.jpg"


def test_given_auto_download_off_when_phone_item_received_then_nothing_written(  # S2
) -> None:
	# given
	prefs = InMemoryPreferences()
	prefs.auto_download = False
	service, copier, _, _, runner = _service(prefs=prefs)
	# when
	service.enqueue_received("f1", "/staged/a.pdf", "a.pdf", TransferOrigin.PHONE)
	runner.run_all()
	# then
	assert copier.copies == []
	assert service.waiting_ids() == ["f1"]


def test_given_pc_item_when_received_then_never_auto_saved(  # S3
) -> None:
	# given
	service, copier, _, _, runner = _service()
	# when
	service.enqueue_received("f2", "/staged/report.pdf", "report.pdf", TransferOrigin.PC)
	runner.run_all()
	# then
	assert copier.copies == []
	assert service.waiting_ids() == []


def test_given_pc_item_when_download_pressed_then_saved_to_folder(  # S3
) -> None:
	# given
	service, copier, _, _, runner = _service()
	service.enqueue_received("f2", "/staged/report.pdf", "report.pdf", TransferOrigin.PC)
	# when
	service.save("f2")
	runner.run_all()
	# then
	assert copier.copies == [("/staged/report.pdf", f"{ROOT}/report.pdf")]


def test_given_waiting_items_when_switch_on_then_save_waiting_saves_them(  # S4
) -> None:
	# given
	prefs = InMemoryPreferences()
	prefs.auto_download = False
	service, copier, _, folder, runner = _service(prefs=prefs)
	service.enqueue_received("f1", "/staged/a.pdf", "a.pdf", TransferOrigin.PHONE)
	service.enqueue_received("f9", "/staged/mine.pdf", "mine.pdf", TransferOrigin.PC)
	# when the user turns the switch on, the dialog asks only if items are waiting
	folder.set_auto_download(True)
	assert service.waiting_ids() == ["f1"]
	service.save_waiting()
	runner.run_all()
	# then
	assert copier.copies == [("/staged/a.pdf", f"{ROOT}/a.pdf")]
	assert service.waiting_ids() == []


def test_given_failed_copy_when_folder_not_writable_then_failed_f1_and_retry_saves(  # S6
) -> None:
	# given
	copier = FakeCopier()
	copier.failures["a.pdf"] = FolderNotWritableError("denied")
	service, _, published, _, runner = _service(copier=copier)
	service.save("f1", "/staged/a.pdf", "a.pdf")
	runner.run_all()
	# then
	failed = [item for item in published if item.file_id == "f1" and item.state is TransferSaveState.FAILED]
	assert failed[-1].failure is TransferSaveFailure.FOLDER_NOT_WRITABLE
	# when the folder is fixed and the user retries
	del copier.failures["a.pdf"]
	service.save("f1")
	runner.run_all()
	# then
	assert _states(published, "f1")[-1] is TransferSaveState.SAVED


def test_given_disk_full_when_copy_then_failed_no_space(  # S7
) -> None:
	# given
	copier = FakeCopier()
	copier.failures["big.iso"] = NoSpaceError("full")
	service, _, published, _, runner = _service(copier=copier)
	# when
	service.save("f3", "/staged/big.iso", "big.iso")
	runner.run_all()
	# then
	failed = [item for item in published if item.file_id == "f3" and item.state is TransferSaveState.FAILED]
	assert failed[-1].failure is TransferSaveFailure.NO_SPACE


def test_given_running_save_when_cancel_then_cancelled_state(  # S10
) -> None:
	# given
	copier = FakeCopier()
	copier.failures["a.bin"] = TransferCopyCancelledError()
	service, _, published, _, runner = _service(copier=copier)
	service.save("f4", "/staged/a.bin", "a.bin")
	# when
	service.cancel("f4")
	runner.run_all()
	# then
	assert _states(published, "f4")[-1] is TransferSaveState.CANCELLED


def test_given_three_saves_when_started_then_two_run_and_third_waits(  # S12
) -> None:
	# given
	service, copier, published, _, runner = _service()
	# when
	service.save("a", "/staged/1.bin", "1.bin")
	service.save("b", "/staged/2.bin", "2.bin")
	service.save("c", "/staged/3.bin", "3.bin")
	# then: two jobs started, the third is still queued
	assert len(runner.pending) == 2
	assert _states(published, "c")[-1] is TransferSaveState.QUEUED
	runner.run_all()
	assert _states(published, "c")[-1] is TransferSaveState.SAVED


def test_given_queued_items_when_switch_off_then_queued_stop_and_return_to_waiting(  # S11
) -> None:
	# given
	service, copier, published, folder, runner = _service()
	service.save("a", "/staged/1.bin", "1.bin")
	service.save("b", "/staged/2.bin", "2.bin")
	service.save("c", "/staged/3.bin", "3.bin")
	# when
	folder.set_auto_download(False)
	service.switch_off()
	runner.run_all()
	# then: the third (queued) item did not start; it is waiting again
	assert all(path != f"{ROOT}/3.bin" for _, path in copier.copies)
	assert _states(published, "c")[-1] is TransferSaveState.CANCELLED
	assert "c" in service.waiting_ids()


def test_given_session_ended_when_save_running_then_it_finishes_and_no_new_save_starts(  # S9
) -> None:
	# given
	service, copier, published, _, runner = _service()
	service.save("a", "/staged/1.bin", "1.bin")
	service.save("b", "/staged/2.bin", "2.bin")
	service.save("c", "/staged/3.bin", "3.bin")
	# when
	service.session_ended()
	runner.run_all()
	# then
	assert _states(published, "a")[-1] is TransferSaveState.SAVED
	assert _states(published, "c")[-1] is TransferSaveState.CANCELLED
	service.enqueue_received("d", "/staged/4.bin", "4.bin", TransferOrigin.PHONE)
	assert runner.pending == []


def test_given_name_in_folder_when_saved_then_uses_name_from_name_for() -> None:  # S14
	# given
	service, copier, _, _, runner = _service()
	# when (the naming helper decides the unique name)
	service.save("a", "/staged/holiday.jpg", "holiday (2).jpg")
	runner.run_all()
	# then
	assert copier.copies[-1][1] == f"{ROOT}/holiday (2).jpg"


def test_given_waiting_item_when_session_ends_then_waiting_list_is_cleared() -> None:  # S2, S9
	# given
	prefs = InMemoryPreferences()
	prefs.auto_download = False
	service, copier, _, _, runner = _service(prefs=prefs)
	service.enqueue_received("f1", "/staged/a.pdf", "a.pdf", TransferOrigin.PHONE)
	# when
	service.session_ended()
	service.session_started()
	# then
	assert service.waiting_ids() == []
	service.save_waiting()
	runner.run_all()
	assert copier.copies == []


def test_given_name_taken_mid_save_when_copy_then_next_free_name_is_used() -> None:  # S14
	# given
	copier = FakeCopier()
	copier.failures["a.bin"] = FileExistsError("taken by another save")
	names = iter(["/x/a.bin", "/x/a (2).bin"])
	runner = ManualRunner()
	folder = TransferSaveFolder(
		preferences=InMemoryPreferences(),
		default_root=lambda: ROOT,
		filesystem=FakeFileSystem(),
		opener=FakeOpener(),
	)
	published: list[TransferSaveProgress] = []
	service = TransferAutoSave(
		copier=copier,
		folder=folder,
		name_for=lambda _folder_path, _name: next(names),
		exists=lambda _path: False,
		publish=published.append,
		clock_ms=lambda: 0,
		start=runner.start,
	)
	# when
	service.save("a", "/staged/1.bin", "a.bin")
	runner.run_all()
	# then
	assert [dest for _, dest in copier.copies] == ["/x/a.bin", "/x/a (2).bin"]
	assert _states(published, "a")[-1] is TransferSaveState.SAVED


# --- an item already saved is not saved again (SDD-002 amendment, 2026-12-08) -------------


def test_given_auto_saved_item_when_explicit_save_then_same_path_and_no_new_copy() -> None:
	# given
	service, copier, published, _, runner = _service()
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	runner.run_all()
	states_before = len(published)
	# when
	saved = service.save_and_wait("f1", "/staged/notes.txt", "notes.txt", timeout_s=1)
	runner.run_all()
	# then
	assert saved == f"{ROOT}/notes.txt"
	assert copier.copies == [("/staged/notes.txt", f"{ROOT}/notes.txt")]
	assert len(published) == states_before


def test_given_explicit_save_finished_when_explicit_save_again_then_same_path_and_one_copy() -> None:
	# given
	service, copier, _, _, runner = _service()
	service.save("f1", "/staged/report.pdf", "report.pdf")
	runner.run_all()
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert service.saved_path("f1") == f"{ROOT}/report.pdf"
	assert len(copier.copies) == 1


def test_given_pc_item_saved_when_downloaded_again_then_same_path_and_one_copy() -> None:  # S3, S14
	# given
	service, copier, _, _, runner = _service()
	service.enqueue_received("f1", "/home/u/a/report.pdf", "report.pdf", TransferOrigin.PC)
	first = _save_and_run(service, runner, "f1")
	# when
	second = _save_and_run(service, runner, "f1")
	# then
	assert first == second == f"{ROOT}/report.pdf"
	assert len(copier.copies) == 1


def test_given_saved_file_deleted_when_explicit_save_then_new_copy_is_written() -> None:
	# given
	service, copier, _, _, runner = _service()
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	runner.run_all()
	copier.files.discard(f"{ROOT}/notes.txt")
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert len(copier.copies) == 2
	assert service.saved_path("f1") == f"{ROOT}/notes.txt"
	assert copier.files == {f"{ROOT}/notes.txt"}


def test_given_saved_file_deleted_when_new_save_fails_then_stale_path_is_not_reported() -> None:
	# given
	service, copier, _, _, runner = _service()
	service.save("f1", "/staged/a.bin", "a.bin")
	runner.run_all()
	copier.files.clear()
	copier.failures["a.bin"] = FolderNotWritableError()
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert service.saved_path("f1") is None


def test_given_other_item_with_same_name_when_saved_then_it_is_still_copied() -> None:  # S14
	# given
	service, copier, _, _, runner = _service()
	names = iter([f"{ROOT}/report.pdf", f"{ROOT}/report (2).pdf"])
	service._name_for = lambda _folder_path, _name: next(names)
	service.enqueue_received("f1", "/staged/1/report.pdf", "report.pdf", TransferOrigin.PHONE)
	runner.run_all()
	# when
	service.enqueue_received("f2", "/staged/2/report.pdf", "report.pdf", TransferOrigin.PHONE)
	runner.run_all()
	# then
	assert service.saved_path("f1") == f"{ROOT}/report.pdf"
	assert service.saved_path("f2") == f"{ROOT}/report (2).pdf"
	assert len(copier.copies) == 2


def test_given_session_restarted_when_item_saved_before_then_its_saved_path_is_forgotten() -> None:
	# given
	service, _, _, _, runner = _service()
	service.enqueue_received("f1", "/staged/a.bin", "a.bin", TransferOrigin.PHONE)
	runner.run_all()
	# when
	service.session_ended()
	service.session_started()
	# then
	assert service.saved_path("f1") is None


def _save_and_run(service: TransferAutoSave, runner: ManualRunner, file_id: str) -> str:
	service.save(file_id)
	runner.run_all()
	saved = service.saved_path(file_id)
	assert saved is not None
	return saved


def test_given_item_saved_when_save_folder_changed_then_explicit_save_copies_into_new_folder() -> None:  # S5
	# given
	service, copier, _, folder, runner = _service()
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	runner.run_all()
	folder.set_folder("/home/u/Received")
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert service.saved_path("f1") == "/home/u/Received/notes.txt"
	assert copier.files == {f"{ROOT}/notes.txt", "/home/u/Received/notes.txt"}


def test_given_item_saved_in_sibling_folder_with_shared_prefix_when_saved_then_new_copy() -> None:  # S5
	# given
	service, copier, _, folder, runner = _service()
	folder.set_folder("/home/u/Recv")
	service.save("f1", "/staged/a.bin", "a.bin")
	runner.run_all()
	folder.set_folder("/home/u/Recv2")
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert service.saved_path("f1") == "/home/u/Recv2/a.bin"
	assert len(copier.copies) == 2


# --- races between an auto-save finishing and an explicit save (review G12) -------------------


def test_given_auto_save_finishing_between_check_and_enqueue_when_explicit_save_then_one_copy() -> None:
	# given
	service, copier, _, _, runner = _service()
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	original = service._already_saved

	def finish_after_check(file_id: str) -> str | None:
		result = original(file_id)
		runner.run_all()
		return result

	service._already_saved = finish_after_check  # type: ignore[method-assign]
	# when
	service.save("f1")
	runner.run_all()
	# then
	assert len(copier.copies) == 1
	assert service.saved_path("f1") == f"{ROOT}/notes.txt"


def test_given_save_queued_when_save_and_wait_then_one_path_and_one_copy() -> None:
	# given
	service, copier, _, _, runner = _service()
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	results: list[str] = []
	waiter = threading.Thread(
		target=lambda: results.append(service.save_and_wait("f1", "/staged/notes.txt", "notes.txt", timeout_s=5))
	)
	# when
	waiter.start()
	runner.run_all()
	waiter.join(timeout=5)
	# then
	assert results == [f"{ROOT}/notes.txt"]
	assert len(copier.copies) == 1


def test_given_save_running_when_save_and_wait_then_one_path_and_one_copy() -> None:
	# given
	copier = _GatedCopier()
	service, _, _, _, runner = _service(copier=copier)
	service.enqueue_received("f1", "/staged/notes.txt", "notes.txt", TransferOrigin.PHONE)
	job = threading.Thread(target=runner.run_all)
	job.start()
	assert copier.entered.wait(5)
	results: list[str] = []
	waiter = threading.Thread(
		target=lambda: results.append(service.save_and_wait("f1", "/staged/notes.txt", "notes.txt", timeout_s=5))
	)
	# when
	waiter.start()
	copier.gate.set()
	job.join(timeout=5)
	waiter.join(timeout=5)
	# then
	assert results == [f"{ROOT}/notes.txt"]
	assert len(copier.copies) == 1
