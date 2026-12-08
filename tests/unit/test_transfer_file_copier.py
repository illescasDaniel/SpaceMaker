from __future__ import annotations

import errno
from pathlib import Path

import pytest

from spacemaker.adapters.outbound import transfer_file_copier as copier_module
from spacemaker.adapters.outbound.transfer_file_copier import ChunkedTransferFileCopier
from spacemaker.domain.transfer_save import (
	FolderNotWritableError,
	NoSpaceError,
	TransferCopyCancelledError,
)


def test_given_source_when_copy_then_bytes_equal_and_progress_reported(tmp_path: Path) -> None:
	# given
	source = tmp_path / "src.bin"
	source.write_bytes(b"x" * 2500)
	destination = tmp_path / "out" / "dst.bin"
	progress: list[tuple[int, int]] = []
	# when
	ChunkedTransferFileCopier().copy(
		str(source),
		str(destination),
		chunk_bytes=1000,
		on_progress=lambda done, total: progress.append((done, total)),
		should_cancel=lambda: False,
	)
	# then
	assert destination.read_bytes() == source.read_bytes()
	assert progress[-1] == (2500, 2500)


def test_given_cancel_when_copy_then_cancelled_and_partial_removed(tmp_path: Path) -> None:
	# given
	source = tmp_path / "src.bin"
	source.write_bytes(b"x" * 3000)
	destination = tmp_path / "dst.bin"
	calls = {"n": 0}

	def cancel_after_first_chunk() -> bool:
		calls["n"] += 1
		return calls["n"] > 1

	# when / then
	with pytest.raises(TransferCopyCancelledError):
		ChunkedTransferFileCopier().copy(
			str(source),
			str(destination),
			chunk_bytes=1000,
			on_progress=lambda done, total: None,
			should_cancel=cancel_after_first_chunk,
		)
	assert not destination.exists()


def test_given_no_space_when_copy_then_no_space_error_and_partial_removed(
	tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	# given (S7)
	source = tmp_path / "src.bin"
	source.write_bytes(b"x" * 100)
	destination = tmp_path / "dst.bin"

	def disk_full(handle: object, data: bytes) -> None:
		raise OSError(errno.ENOSPC, "No space left on device")

	monkeypatch.setattr(copier_module, "_write_chunk", disk_full)
	# when / then
	with pytest.raises(NoSpaceError):
		ChunkedTransferFileCopier().copy(
			str(source),
			str(destination),
			chunk_bytes=50,
			on_progress=lambda done, total: None,
			should_cancel=lambda: False,
		)
	assert not destination.exists()


def test_given_destination_not_writable_when_copy_then_folder_not_writable_error(
	tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	# given (S6)
	source = tmp_path / "src.bin"
	source.write_bytes(b"x")

	def denied(path: str) -> object:
		raise PermissionError(errno.EACCES, "Permission denied")

	monkeypatch.setattr(copier_module, "_open_destination", denied)
	# when / then
	with pytest.raises(FolderNotWritableError):
		ChunkedTransferFileCopier().copy(
			str(source),
			str(tmp_path / "dst.bin"),
			chunk_bytes=50,
			on_progress=lambda done, total: None,
			should_cancel=lambda: False,
		)
