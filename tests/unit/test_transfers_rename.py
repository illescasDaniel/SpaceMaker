from pathlib import Path


_ROOT = Path(__file__).resolve().parents[2]
_SCAN_DIRS = (_ROOT / "src" / "spacemaker", _ROOT / "web" / "src")
_SKIP_DIR = Path("src") / "spacemaker" / "adapters" / "inbound" / "web" / "static" / "js" / "vendor"
_OLD_NAMES = ("transfer_files", "TRANSFER_FILES", "view-transfer-files", "transfer-files")


def _find_old_names(
	scanned: list[Path] | None = None, scan_dirs: tuple[Path, ...] = _SCAN_DIRS, root: Path = _ROOT
) -> list[str]:
	hits: list[str] = []
	for base in scan_dirs:
		for path in sorted(base.rglob("*")):
			if not path.is_file() or "__pycache__" in path.parts:
				continue
			if (_ROOT / _SKIP_DIR) in path.parents:
				continue
			try:
				text = path.read_text(encoding="utf-8")
			except (UnicodeDecodeError, OSError):
				continue
			if scanned is not None:
				scanned.append(path)
			for number, line in enumerate(text.splitlines(), start=1):
				if any(name in line for name in _OLD_NAMES):
					hits.append(f"{path.relative_to(root)}:{number}")
	return hits


def test_given_sources_when_scanned_then_no_transfer_files_names_remain() -> None:
	# given
	scanned: list[Path] = []

	# when
	hits = _find_old_names(scanned)

	# then
	assert scanned
	assert _ROOT / "src" / "spacemaker" / "domain" / "app_module.py" in scanned
	assert hits == []


def test_given_old_name_in_scanned_file_when_scanned_then_reported(tmp_path: Path) -> None:
	# given
	source = tmp_path / "module.py"
	source.write_text("x = 'transfer_files'\n", encoding="utf-8")

	# when
	hits = _find_old_names(scan_dirs=(tmp_path,), root=tmp_path)

	# then
	assert hits == ["module.py:1"]
