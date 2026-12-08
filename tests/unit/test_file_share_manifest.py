from spacemaker.application.file_share_manifest import count_shareable_files_in_root


def test_given_empty_folder_when_count_shareable_files_then_zero(tmp_path):
	empty = tmp_path / "empty"
	empty.mkdir()
	assert count_shareable_files_in_root(empty) == 0


def test_given_nested_empty_subfolder_when_count_shareable_files_then_counts_sibling_files(tmp_path):
	root = tmp_path / "root"
	root.mkdir()
	(root / "empty-sub").mkdir()
	(root / "data.txt").write_text("x", encoding="utf-8")
	assert count_shareable_files_in_root(root) == 1
