from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from spacemaker.domain.gallery_batch import ArchiveEntry
from spacemaker.domain.gallery_index import FileStat
from spacemaker.domain.library import (
	LEGACY_CONVERTED_FOLDER_NAME,
	LIBRARY_FOLDERS,
	LibraryFolder,
)
from spacemaker.domain.library_paths import SKIPPED_LIBRARY_DIR_NAMES, skip_library_relative_path
from spacemaker.domain.transfer_zip import FolderFileListing


class LocalFileSystem:
	def ensure_library_folders(self, library_root: str) -> None:
		root = Path(library_root)
		root.mkdir(parents=True, exist_ok=True)
		self._migrate_legacy_converted(root)
		for folder in LIBRARY_FOLDERS:
			(root / folder.value).mkdir(parents=True, exist_ok=True)

	def _migrate_legacy_converted(self, root: Path) -> None:
		legacy = root / LEGACY_CONVERTED_FOLDER_NAME
		processed = root / LibraryFolder.PROCESSED.value
		if not legacy.is_dir():
			return
		if not processed.exists():
			legacy.rename(processed)
			return
		for path in legacy.rglob("*"):
			if not path.is_file():
				continue
			rel = path.relative_to(legacy)
			dest = processed / rel
			dest.parent.mkdir(parents=True, exist_ok=True)
			if dest.exists():
				path.unlink(missing_ok=True)
			else:
				shutil.move(str(path), str(dest))
		shutil.rmtree(legacy, ignore_errors=True)

	def file_size(self, path: str) -> int:
		return Path(path).stat().st_size

	def file_stat(self, path: str) -> FileStat:
		stat = Path(path).stat()
		return FileStat(mtime=stat.st_mtime, size=stat.st_size)

	def exists(self, path: str) -> bool:
		return Path(path).is_file()

	def directory_exists(self, path: str) -> bool:
		return Path(path).is_dir()

	def move_file(self, source: str, destination: str) -> None:
		self.ensure_parent_directory(destination)
		shutil.move(source, destination)

	def copy_file(self, source: str, destination: str) -> None:
		self.ensure_parent_directory(destination)
		shutil.copy2(source, destination)

	def files_have_same_content(self, first: str, second: str) -> bool:
		a, b = Path(first), Path(second)
		try:
			if a.stat().st_size != b.stat().st_size:
				return False
			with a.open("rb") as fa, b.open("rb") as fb:
				while True:
					chunk_a = fa.read(1024 * 1024)
					if chunk_a != fb.read(1024 * 1024):
						return False
					if not chunk_a:
						return True
		except OSError:
			return False

	def ensure_parent_directory(self, file_path: str) -> None:
		Path(file_path).parent.mkdir(parents=True, exist_ok=True)

	def write_text_file(self, path: str, text: str) -> None:
		target = Path(path)
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_bytes(text.encode("utf-8"))

	def make_temp_file(self, suffix: str) -> str:
		fd, path = tempfile.mkstemp(prefix="spacemaker-preview-", suffix=suffix)
		os.close(fd)
		return path

	def delete_file(self, path: str) -> None:
		Path(path).unlink(missing_ok=True)

	def delete_directory(self, path: str) -> None:
		target = Path(path)
		if target.is_dir():
			shutil.rmtree(target, ignore_errors=True)
		elif target.is_file():
			target.unlink(missing_ok=True)

	def list_files_recursive(self, folder: str) -> list[str]:
		base = Path(folder)
		if not base.is_dir():
			return []
		out: list[str] = []
		for dirpath, dirnames, filenames in os.walk(base):
			dirnames[:] = [name for name in dirnames if name not in SKIPPED_LIBRARY_DIR_NAMES]
			for name in filenames:
				full = Path(dirpath) / name
				rel = str(full.relative_to(base)).replace("\\", "/")
				if skip_library_relative_path(rel):
					continue
				out.append(rel)
		return sorted(out)

	def list_files_in_library_folder(self, library_root: str, folder: LibraryFolder) -> list[str]:
		prefix = Path(self.library_path(library_root, folder, ""))
		if not prefix.is_dir():
			return []
		out: list[str] = []
		for path in prefix.rglob("*"):
			if not path.is_file():
				continue
			rel = str(path.relative_to(prefix)).replace("\\", "/")
			if skip_library_relative_path(rel):
				continue
			out.append(rel)
		return sorted(out)

	def count_files_in_folder(self, library_root: str, folder: LibraryFolder) -> int:
		return len(self.list_files_in_library_folder(library_root, folder))

	def library_path(self, library_root: str, folder: LibraryFolder, relative: str) -> str:
		base = Path(library_root) / folder.value
		if not relative:
			return str(base)
		return str(base / relative)

	def list_folder_regular_files(self, folder: str) -> FolderFileListing:
		entries: list[ArchiveEntry] = []
		total_bytes = 0
		# Depth-first, a folder's files before its subfolders; ``prefix`` is the entry-name path of ``directory``.
		pending: list[tuple[str, str]] = [(folder, "")]
		while pending:
			directory, prefix = pending.pop()
			try:
				with os.scandir(directory) as scanner:
					children = sorted(scanner, key=lambda child: child.name)
			except OSError:
				continue
			subfolders: list[tuple[str, str]] = []
			for child in children:
				try:
					# ``DirEntry`` knows its type from the directory read: only a regular file costs one stat.
					if child.is_symlink():
						continue
					if child.is_dir(follow_symlinks=False):
						subfolders.append((child.path, f"{prefix}{child.name}/"))
					elif child.is_file(follow_symlinks=False):
						total_bytes += child.stat(follow_symlinks=False).st_size
						entries.append(ArchiveEntry(child.path, f"{prefix}{child.name}"))
				except OSError:
					continue  # vanished while listing
			pending.extend(reversed(subfolders))
		return FolderFileListing(tuple(entries), total_bytes)
