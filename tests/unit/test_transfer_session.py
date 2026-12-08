from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from spacemaker.adapters.outbound.filesystem.local import LocalFileSystem
from spacemaker.application.transfer_session import (
	EMPTY_TRANSFER_FOLDER_MESSAGE,
	EmptyTransferFolderError,
	SaveTransferItemToDocuments,
	StageTransferItem,
)
from spacemaker.domain.transfer_session import (
	TransferIngestDisposition,
	TransferItemKind,
	TransferOrigin,
	TransferSessionItem,
	allocate_transfer_display_name,
	folder_zip_display_name,
	next_suffixed_display_name,
)
from spacemaker.domain.transfer_zip import FolderFileListing, TransferItemState


class FakeFs:
	def exists(self, path: str) -> bool:
		return Path(path).is_file()

	def directory_exists(self, path: str) -> bool:
		return Path(path).is_dir()

	def file_size(self, path: str) -> int:
		return Path(path).stat().st_size

	def ensure_parent_directory(self, file_path: str) -> None:
		Path(file_path).parent.mkdir(parents=True, exist_ok=True)

	def copy_file(self, source: str, destination: str) -> None:
		self.ensure_parent_directory(destination)
		Path(destination).write_bytes(Path(source).read_bytes())

	def delete_file(self, path: str) -> None:
		Path(path).unlink(missing_ok=True)


class FakeHasher:
	def sha256_file(self, path: str) -> str:
		return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _item(
	*,
	file_id: str = "i0",
	display_name: str = "report.pdf",
	content_hash: str = "abc",
	origin: TransferOrigin = TransferOrigin.PHONE,
) -> TransferSessionItem:
	return TransferSessionItem(
		file_id=file_id,
		display_name=display_name,
		source_path=f"staged/{file_id}",
		owned=True,
		content_hash=content_hash,
		kind=TransferItemKind.FILE,
		origin=origin,
	)


def test_given_free_name_when_allocate_display_name_then_uses_requested():
	# given
	existing: list[TransferSessionItem] = []

	# when
	allocation = allocate_transfer_display_name("notes.txt", "hash1", existing)

	# then
	assert allocation.disposition is TransferIngestDisposition.ADDED
	assert allocation.display_name == "notes.txt"


def test_given_same_name_and_same_hash_when_allocate_display_name_then_skips_duplicate():
	# given
	existing = [_item(display_name="report.pdf", content_hash="H")]

	# when
	allocation = allocate_transfer_display_name("report.pdf", "H", existing)

	# then
	assert allocation.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert allocation.display_name == "report.pdf"


def test_given_same_name_and_different_hash_when_allocate_display_name_then_suffixes():
	# given
	existing = [_item(display_name="report.pdf", content_hash="H1")]

	# when
	allocation = allocate_transfer_display_name("report.pdf", "H2", existing)

	# then
	assert allocation.disposition is TransferIngestDisposition.ADDED
	assert allocation.display_name == "report (2).pdf"


def test_given_taken_suffixes_when_next_suffixed_display_name_then_picks_next_free():
	# given
	taken = {"report.pdf", "report (2).pdf"}

	# when
	name = next_suffixed_display_name("report.pdf", taken)

	# then
	assert name == "report (3).pdf"


def test_given_folder_name_when_folder_zip_display_name_then_appends_zip():
	# given / when / then
	assert folder_zip_display_name("vacation") == "vacation.zip"
	assert folder_zip_display_name("vacation.zip") == "vacation.zip"


def test_given_empty_session_when_stage_file_then_added_under_staging(tmp_path):
	# given
	fs = FakeFs()
	hasher = FakeHasher()
	use_case = StageTransferItem(fs, hasher)
	staging = tmp_path / "staging"
	temp = tmp_path / "upload.bin"
	temp.write_bytes(b"hello")

	# when
	outcome = use_case.stage_file(
		str(staging),
		file_id="f1",
		requested_name="notes.txt",
		temp_path=str(temp),
		origin=TransferOrigin.PHONE,
		existing=[],
	)

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	assert outcome.item is not None
	assert outcome.item.display_name == "notes.txt"
	assert outcome.item.origin is TransferOrigin.PHONE
	assert (staging / "f1").read_bytes() == b"hello"
	assert not temp.exists()


def test_given_existing_same_hash_when_stage_file_then_skips_and_deletes_temp(tmp_path):
	# given
	fs = FakeFs()
	hasher = FakeHasher()
	use_case = StageTransferItem(fs, hasher)
	staging = tmp_path / "staging"
	staging.mkdir()
	existing_path = staging / "old"
	existing_path.write_bytes(b"same")
	digest = hashlib.sha256(b"same").hexdigest()
	existing = [
		TransferSessionItem(
			file_id="old",
			display_name="report.pdf",
			source_path=str(existing_path),
			owned=True,
			content_hash=digest,
			kind=TransferItemKind.FILE,
			origin=TransferOrigin.PC,
		),
	]
	temp = tmp_path / "dup.bin"
	temp.write_bytes(b"same")

	# when
	outcome = use_case.stage_file(
		str(staging),
		file_id="f2",
		requested_name="report.pdf",
		temp_path=str(temp),
		origin=TransferOrigin.PHONE,
		existing=existing,
	)

	# then
	assert outcome.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert outcome.item is not None
	assert outcome.item.file_id == "old"
	assert not temp.exists()
	assert not (staging / "f2").exists()


def test_given_same_name_different_bytes_when_stage_file_then_stores_suffixed_name(tmp_path):
	# given
	fs = FakeFs()
	hasher = FakeHasher()
	use_case = StageTransferItem(fs, hasher)
	staging = tmp_path / "staging"
	staging.mkdir()
	existing_path = staging / "old"
	existing_path.write_bytes(b"first")
	existing = [
		TransferSessionItem(
			file_id="old",
			display_name="report.pdf",
			source_path=str(existing_path),
			owned=True,
			content_hash=hashlib.sha256(b"first").hexdigest(),
			kind=TransferItemKind.FILE,
			origin=TransferOrigin.PHONE,
		),
	]
	temp = tmp_path / "other.bin"
	temp.write_bytes(b"second")

	# when
	outcome = use_case.stage_file(
		str(staging),
		file_id="f2",
		requested_name="report.pdf",
		temp_path=str(temp),
		origin=TransferOrigin.PHONE,
		existing=existing,
	)

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	assert outcome.item is not None
	assert outcome.item.display_name == "report (2).pdf"
	assert (staging / "f2").read_bytes() == b"second"


class SpyHasher(FakeHasher):
	def __init__(self) -> None:
		self.hashed: list[str] = []

	def sha256_file(self, path: str) -> str:
		self.hashed.append(path)
		return super().sha256_file(path)


class SpyFs(FakeFs):
	def __init__(self) -> None:
		self.copies: list[tuple[str, str]] = []
		self.deleted: list[str] = []
		self.listed: list[str] = []

	def list_folder_regular_files(self, folder: str) -> FolderFileListing:
		self.listed.append(folder)
		return LocalFileSystem().list_folder_regular_files(folder)

	def copy_file(self, source: str, destination: str) -> None:
		self.copies.append((source, destination))
		super().copy_file(source, destination)

	def delete_file(self, path: str) -> None:
		self.deleted.append(path)
		super().delete_file(path)


def _pc_file(tmp_path: Path, folder: str, name: str, data: bytes) -> Path:
	path = tmp_path / folder / name
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_bytes(data)
	return path


def test_given_pc_file_when_stage_in_place_then_no_copy_no_hash_and_row_points_at_original(tmp_path):
	# given
	fs, hasher = SpyFs(), SpyHasher()
	use_case = StageTransferItem(fs, hasher)
	source = _pc_file(tmp_path, "docs", "report.pdf", b"pdf")

	# when
	outcome = use_case.stage_in_place(file_id="f1", source_path=str(source), origin=TransferOrigin.PC, existing=[])

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	item = outcome.item
	assert item is not None
	assert item.source_path == str(source.resolve())
	assert item.owned is False
	assert item.content_hash is None
	assert item.state is TransferItemState.READY
	assert item.display_name == "report.pdf"
	assert fs.copies == [] and fs.deleted == [] and hasher.hashed == []
	assert source.read_bytes() == b"pdf"


def test_given_same_path_added_twice_when_stage_in_place_then_skipped_and_original_kept(tmp_path):
	# given
	fs, hasher = SpyFs(), SpyHasher()
	use_case = StageTransferItem(fs, hasher)
	source = _pc_file(tmp_path, "docs", "report.pdf", b"pdf")
	first = use_case.stage_in_place(file_id="f1", source_path=str(source), origin=TransferOrigin.PC, existing=[])
	assert first.item is not None

	# when
	again = use_case.stage_in_place(
		file_id="f2", source_path=str(source), origin=TransferOrigin.PC, existing=[first.item]
	)

	# then
	assert again.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert again.item is first.item
	assert source.read_bytes() == b"pdf"
	assert fs.deleted == [] and hasher.hashed == []


def test_given_other_path_same_name_different_bytes_when_stage_in_place_then_suffixed(tmp_path):
	# given
	hasher = SpyHasher()
	use_case = StageTransferItem(SpyFs(), hasher)
	a = _pc_file(tmp_path, "a", "report.pdf", b"one")
	b = _pc_file(tmp_path, "b", "report.pdf", b"two")
	first = use_case.stage_in_place(file_id="f1", source_path=str(a), origin=TransferOrigin.PC, existing=[])
	assert first.item is not None

	# when
	second = use_case.stage_in_place(file_id="f2", source_path=str(b), origin=TransferOrigin.PC, existing=[first.item])

	# then
	assert second.disposition is TransferIngestDisposition.ADDED
	assert second.item is not None and second.item.display_name == "report (2).pdf"
	assert sorted(hasher.hashed) == sorted([str(a.resolve()), str(b.resolve())])


def test_given_other_path_same_name_same_bytes_when_stage_in_place_then_skipped_and_both_files_kept(tmp_path):
	# given
	fs = SpyFs()
	use_case = StageTransferItem(fs, SpyHasher())
	a = _pc_file(tmp_path, "a", "report.pdf", b"same")
	b = _pc_file(tmp_path, "b", "report.pdf", b"same")
	first = use_case.stage_in_place(file_id="f1", source_path=str(a), origin=TransferOrigin.PC, existing=[])
	assert first.item is not None

	# when
	second = use_case.stage_in_place(file_id="f2", source_path=str(b), origin=TransferOrigin.PC, existing=[first.item])

	# then
	assert second.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert a.exists() and b.exists()
	assert fs.deleted == []


def test_given_missing_file_when_stage_in_place_then_file_not_found(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())

	# when / then
	with pytest.raises(FileNotFoundError):
		use_case.stage_in_place(
			file_id="f1", source_path=str(tmp_path / "gone.bin"), origin=TransferOrigin.PC, existing=[]
		)


def test_given_non_empty_folder_when_stage_folder_as_zip_then_preparing_placeholder_in_staging(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())
	folder = tmp_path / "vacation"
	_pc_file(tmp_path, "vacation", "a.txt", b"a")
	_pc_file(tmp_path, "vacation/sub", "b.txt", b"b")
	staging = tmp_path / "staging"

	# when
	outcome = use_case.stage_folder_as_zip(
		str(staging), file_id="z1", folder_path=str(folder), origin=TransferOrigin.PC, existing=[]
	)

	# then
	assert outcome.disposition is TransferIngestDisposition.ADDED
	item = outcome.item
	assert item is not None
	assert item.display_name == "vacation.zip"
	assert item.kind is TransferItemKind.FOLDER_ZIP
	assert item.state is TransferItemState.PREPARING
	assert item.owned is True
	assert item.source_path == str(staging / "z1")
	assert item.folder_path == str(folder.resolve())
	assert not (staging / "z1").exists()
	assert item.file_count == 2 and item.total_bytes == 2
	assert outcome.listing is not None
	assert [entry.entry_name for entry in outcome.listing.entries] == ["a.txt", "sub/b.txt"]


def test_given_same_folder_twice_when_stage_folder_as_zip_then_one_row(tmp_path):
	# given
	fs = SpyFs()
	use_case = StageTransferItem(fs, SpyHasher())
	folder = tmp_path / "vacation"
	_pc_file(tmp_path, "vacation", "a.txt", b"a")
	first = use_case.stage_folder_as_zip(
		str(tmp_path / "s"), file_id="z1", folder_path=str(folder), origin=TransferOrigin.PC, existing=[]
	)
	assert first.item is not None

	# when
	again = use_case.stage_folder_as_zip(
		str(tmp_path / "s"), file_id="z2", folder_path=str(folder), origin=TransferOrigin.PC, existing=[first.item]
	)

	# then the folder is not listed a second time
	assert again.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert again.item is first.item
	assert len(fs.listed) == 1


def test_given_two_folders_named_alike_when_stage_folder_as_zip_then_second_zip_suffixed(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())
	_pc_file(tmp_path, "a/vacation", "a.txt", b"a")
	_pc_file(tmp_path, "b/vacation", "a.txt", b"a")  # identical bytes: zips are never hash-deduped
	first = use_case.stage_folder_as_zip(
		str(tmp_path / "s"),
		file_id="z1",
		folder_path=str(tmp_path / "a/vacation"),
		origin=TransferOrigin.PC,
		existing=[],
	)
	assert first.item is not None

	# when
	second = use_case.stage_folder_as_zip(
		str(tmp_path / "s"),
		file_id="z2",
		folder_path=str(tmp_path / "b/vacation"),
		origin=TransferOrigin.PC,
		existing=[first.item],
	)

	# then
	assert second.disposition is TransferIngestDisposition.ADDED
	assert second.item is not None and second.item.display_name == "vacation (2).zip"


def test_given_empty_folder_when_stage_folder_as_zip_then_raises(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())
	empty = tmp_path / "empty"
	(empty / "nothing").mkdir(parents=True)

	# when / then
	with pytest.raises(EmptyTransferFolderError, match=EMPTY_TRANSFER_FOLDER_MESSAGE):
		use_case.stage_folder_as_zip(
			str(tmp_path / "staging"), file_id="z1", folder_path=str(empty), origin=TransferOrigin.PC, existing=[]
		)


def test_given_folder_with_only_a_symlink_when_stage_folder_as_zip_then_counts_as_empty(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())
	outside = _pc_file(tmp_path, "outside", "secret.txt", b"s")
	folder = tmp_path / "shared"
	folder.mkdir()
	(folder / "link.txt").symlink_to(outside)

	# when / then
	with pytest.raises(EmptyTransferFolderError):
		use_case.stage_folder_as_zip(
			str(tmp_path / "staging"), file_id="z1", folder_path=str(folder), origin=TransferOrigin.PC, existing=[]
		)


def test_given_upload_zip_placeholder_when_staged_then_preparing_owned_and_suffixed_on_clash(tmp_path):
	# given
	use_case = StageTransferItem(SpyFs(), SpyHasher())
	first = use_case.stage_zip_placeholder(
		str(tmp_path / "s"), file_id="z1", requested_name="trip.zip", origin=TransferOrigin.PHONE, existing=[]
	)
	assert first.item is not None

	# when
	second = use_case.stage_zip_placeholder(
		str(tmp_path / "s"),
		file_id="z2",
		requested_name="trip.zip",
		origin=TransferOrigin.PHONE,
		existing=[first.item],
	)

	# then
	assert first.item.state is TransferItemState.PREPARING and first.item.folder_path is None
	assert second.item is not None and second.item.display_name == "trip (2).zip"


def test_given_uploaded_file_with_free_name_when_stage_file_then_not_hashed_until_a_collision(tmp_path):
	# given
	hasher = SpyHasher()
	use_case = StageTransferItem(SpyFs(), hasher)
	temp = tmp_path / "upload.bin"
	temp.write_bytes(b"hello")

	# when
	outcome = use_case.stage_file(
		str(tmp_path / "staging"),
		file_id="f1",
		requested_name="notes.txt",
		temp_path=str(temp),
		origin=TransferOrigin.PHONE,
		existing=[],
	)

	# then
	assert outcome.item is not None and outcome.item.owned is True and outcome.item.content_hash is None
	assert hasher.hashed == []


def test_given_in_place_pc_file_when_phone_uploads_same_bytes_and_name_then_skipped_and_original_kept(tmp_path):
	# given
	fs = SpyFs()
	use_case = StageTransferItem(fs, SpyHasher())
	source = _pc_file(tmp_path, "docs", "report.pdf", b"same")
	first = use_case.stage_in_place(file_id="f1", source_path=str(source), origin=TransferOrigin.PC, existing=[])
	assert first.item is not None
	temp = tmp_path / "upload.bin"
	temp.write_bytes(b"same")

	# when
	outcome = use_case.stage_file(
		str(tmp_path / "staging"),
		file_id="f2",
		requested_name="report.pdf",
		temp_path=str(temp),
		origin=TransferOrigin.PHONE,
		existing=[first.item],
	)

	# then
	assert outcome.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE
	assert not temp.exists()
	assert source.read_bytes() == b"same"
	assert fs.deleted == [str(temp)]


def test_given_staged_file_when_save_to_documents_then_copies_with_display_name(tmp_path):
	# given
	fs = FakeFs()
	staged = tmp_path / "staged.bin"
	staged.write_bytes(b"hello-transfer")
	docs = tmp_path / "Documents" / "SpaceMaker"
	use_case = SaveTransferItemToDocuments(fs)

	# when
	saved = use_case.save(
		source_path=str(staged),
		display_name="notes.txt",
		documents_root=str(docs),
	)

	# then
	assert saved.saved_name == "notes.txt"
	assert Path(saved.saved_path).read_bytes() == b"hello-transfer"
	assert staged.is_file()


def test_given_name_collision_when_save_to_documents_then_suffixes(tmp_path):
	# given
	fs = FakeFs()
	staged = tmp_path / "staged.bin"
	staged.write_bytes(b"new-bytes")
	docs = tmp_path / "Documents" / "SpaceMaker"
	docs.mkdir(parents=True)
	(docs / "report.pdf").write_bytes(b"old")
	use_case = SaveTransferItemToDocuments(fs)

	# when
	saved = use_case.save(
		source_path=str(staged),
		display_name="report.pdf",
		documents_root=str(docs),
	)

	# then
	assert saved.saved_name == "report (2).pdf"
	assert (docs / "report.pdf").read_bytes() == b"old"
	assert Path(saved.saved_path).read_bytes() == b"new-bytes"


def test_given_missing_staged_file_when_save_to_documents_then_raises(tmp_path):
	# given
	fs = FakeFs()
	use_case = SaveTransferItemToDocuments(fs)

	# when / then
	try:
		use_case.save(
			source_path=str(tmp_path / "missing.bin"),
			display_name="notes.txt",
			documents_root=str(tmp_path / "docs"),
		)
		raised = False
	except FileNotFoundError:
		raised = True
	assert raised
