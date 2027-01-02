// The C# side of the disk, in a folder of its own: copies, zips, moves and counts, with what is in the way.
module DiskTests {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Adapters.Disk
	import Plus.Archive
	import Plus.Files
	import Plus.Process
	import Plus.Utf8

	method Folder() returns (folder: string) {
		var made := Files.MakeTemporary();
		expect made.Success?;
		var resolved := RealPath(made.value);
		return resolved;
	}

	// Also makes the folders above it.
	method Write(path: string, text: string) {
		var made := Process.Run("sh", ["-c", "mkdir -p \"$(dirname \"$1\")\" && printf %s \"$2\" > \"$1\"", "sh", path, text], Process.Defaults);
		expect made.Success? && made.value.exitCode == 0, path;
	}

	method Link(target: string, link: string) {
		var made := Process.Run("ln", ["-s", target, link], Process.Defaults);
		expect made.Success? && made.value.exitCode == 0, link;
	}

	method Expect(path: string, text: string) {
		var read := Files.ReadText(path);
		expect read == Success(text), path;
	}

	// Copies all of it, three bytes at a time.
	method CopyAll(copying: Copying) returns (total: nat)
		decreases *
	{
		total := 0;
		while true
			decreases *
		{
			var step := Step(copying, 3);
			expect step.Success?;
			if step.value == 0 { return; }
			total := total + step.value;
		}
	}

	method {:test} test_given_a_file_when_copied_in_pieces_then_the_same_bytes()
		decreases *
	{
		var folder := Folder();
		Write(folder + "/a", "0123456789");
		var copying := StartCopy(folder + "/a", folder + "/b");
		expect copying.Success?;
		var size := SizeOfSource(copying.value);
		var total := CopyAll(copying.value);
		var closed := Close(copying.value, true);
		expect size == 10 && total == 10 && closed.Success?;
		Expect(folder + "/b", "0123456789");
	}

	method {:test} test_given_a_copy_when_given_up_then_the_new_file_is_gone() {
		var folder := Folder();
		Write(folder + "/a", "0123456789");
		var copying := StartCopy(folder + "/a", folder + "/b");
		expect copying.Success?;
		var step := Step(copying.value, 3);
		var closed := Close(copying.value, false);
		var isThere := Files.Exists(folder + "/b");
		expect step == Success(3) && closed.Success? && !isThere;
		Expect(folder + "/a", "0123456789");
	}

	method {:test} test_given_something_at_the_target_when_copying_then_already_there_and_untouched() {
		var folder := Folder();
		Write(folder + "/a", "new");
		Write(folder + "/file", "old");
		Link(folder + "/nowhere", folder + "/dangling");
		var targets := ["file", "dangling"];
		for i := 0 to |targets| {
			var copying := StartCopy(folder + "/a", folder + "/" + targets[i]);
			expect copying == Failure(AlreadyThere), targets[i];
		}
		Expect(folder + "/file", "old");
		var isMade := Files.Exists(folder + "/nowhere");
		expect !isMade;
		var same := StartCopy(folder + "/a", folder + "/a");
		expect same.Failure?;
		Expect(folder + "/a", "new");
	}

	method {:test} test_given_a_folder_at_the_target_when_copying_or_moving_then_already_there() {
		var folder := Folder();
		Write(folder + "/a", "new");
		Write(folder + "/taken/inside", "old");
		var copying := StartCopy(folder + "/a", folder + "/taken");
		var moved := MoveNew(folder + "/a", folder + "/taken");
		expect copying == Failure(AlreadyThere) && moved == Failure(AlreadyThere);
		Expect(folder + "/taken/inside", "old");
		Expect(folder + "/a", "new");
	}

	method {:test} test_given_no_source_when_copying_then_not_there_and_no_file_is_made() {
		var folder := Folder();
		var copying := StartCopy(folder + "/a", folder + "/b");
		var isThere := Files.Exists(folder + "/b");
		expect copying == Failure(NotThere) && !isThere;
	}

	method {:test} test_given_a_zip_when_read_back_then_its_names_and_bytes()
		decreases *
	{
		var folder := Folder();
		Write(folder + "/a", "first");
		Write(folder + "/b", "");
		var zip := CreateZip(folder + "/z.zip");
		expect zip.Success?;
		var sources := [("a", "d/ñ.txt"), ("b", "empty")];
		for i := 0 to |sources| {
			var copying := AddToZip(zip.value, folder + "/" + sources[i].0, sources[i].1);
			expect copying.Success?;
			var _ := CopyAll(copying.value);
			var closed := Close(copying.value, true);
			expect closed.Success?;
		}
		var closed := CloseZip(zip.value, true);
		expect closed.Success?;
		var bytes := Files.ReadBytes(folder + "/z.zip");
		expect bytes.Success?;
		var entries := Archive.Unpack(bytes.value);
		expect entries.Success? && |entries.value| == 2;
		var first, second := entries.value[0], entries.value[1];
		expect first.File? && first.name == "d/ñ.txt" && first.bytes == Utf8.Encode("first");
		expect second.File? && second.name == "empty" && second.bytes == [];
	}

	method {:test} test_given_a_zip_when_given_up_or_the_path_is_taken_then_nothing_is_left_or_replaced() {
		var folder := Folder();
		var zip := CreateZip(folder + "/z.zip");
		expect zip.Success?;
		var missing := AddToZip(zip.value, folder + "/nothing", "x");
		expect missing == Failure(NotThere);
		var closed := CloseZip(zip.value, false);
		var isThere := Files.Exists(folder + "/z.zip");
		expect !isThere;
		Write(folder + "/taken", "old");
		var second := CreateZip(folder + "/taken");
		expect second == Failure(AlreadyThere);
		Expect(folder + "/taken", "old");
	}

	method {:test} test_given_something_at_the_target_when_moving_then_both_stay() {
		var folder := Folder();
		Write(folder + "/a", "new");
		Write(folder + "/b", "old");
		Link(folder + "/nowhere", folder + "/dangling");
		var targets := ["b", "dangling", "a"];
		for i := 0 to 2 {
			var moved := MoveNew(folder + "/a", folder + "/" + targets[i]);
			expect moved == Failure(AlreadyThere), targets[i];
		}
		Expect(folder + "/a", "new");
		Expect(folder + "/b", "old");
		var free := MoveNew(folder + "/a", folder + "/c");
		expect free.Success?;
		Expect(folder + "/c", "new");
		var gone := MoveNew(folder + "/a", folder + "/d");
		expect gone == Failure(NotThere);
	}

	// x, .hidden, sub/y, sub/.thumbnails/t.jpg, and links to a file and to folders.
	method Tree() returns (folder: string) {
		var outer := Folder();
		folder := outer + "/tree";
		Write(outer + "/outside/o", "outside");
		Write(folder + "/x.JPG", "1");
		Write(folder + "/.hidden", "22");
		Write(folder + "/sub/y.jpg", "333");
		Write(folder + "/sub/.thumbnails/t.jpg", "4444");
		Link(outer + "/outside", folder + "/to-folder");
		Link(outer + "/outside/o", folder + "/to-file");
		Link(folder, folder + "/sub/loop");
	}

	method {:test} test_given_hidden_files_and_links_when_listing_then_files_before_subfolders_and_no_links() {
		var folder := Tree();
		var names, bytes := FilesBelow(folder);
		expect names == [".hidden", "x.JPG", "sub/y.jpg", "sub/.thumbnails/t.jpg"], if |names| > 0 then names[0] else "none";
		expect bytes == 10;
		var none, zero := FilesBelow(folder + "/missing");
		expect none == [] && zero == 0;
	}

	// As Python counts a library: a link to a file is a file, a link to a folder is not gone into.
	method {:test} test_given_a_tree_when_counting_then_skipped_folders_and_links_to_folders_do_not_count() {
		var folder := Tree();
		var all, some := CountBelow(folder, [], []);
		expect all == 5 && some == 0;
		var fewer, _ := CountBelow(folder, [], [".thumbnails"]);
		expect fewer == 4;
		var none, _ := CountBelow(folder + "/missing", [], []);
		expect none == 0;
	}

	method {:test} test_given_paths_when_asking_the_size_then_only_of_files() {
		var folder := Folder();
		Write(folder + "/a", "123");
		Link(folder + "/a", folder + "/link");
		var cases := [("/a", Some(3)), ("/link", Some(3)), ("", None), ("/missing", None)];
		for i := 0 to |cases| {
			var size := SizeOf(folder + cases[i].0);
			expect size == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_paths_with_links_and_dots_when_resolved_then_where_they_lead() {
		var folder := Folder();
		Write(folder + "/real/a", "");
		Link(folder + "/real", folder + "/link");
		var cases := [("/link/a", "/real/a"), ("/link/new/b", "/real/new/b"), ("/link/../real/a", "/real/a"),
			("/missing/../real", "/real"), ("/real/", "/real")];
		for i := 0 to |cases| {
			var resolved := RealPath(folder + cases[i].0);
			expect resolved == folder + cases[i].1, cases[i].0 + " gave " + resolved;
		}
	}

	method {:test} test_given_a_file_or_nothing_when_asking_to_write_there_then_no() {
		var folder := Folder();
		Write(folder + "/a", "");
		var here := CanWriteTo(folder);
		var file := CanWriteTo(folder + "/a");
		var missing := CanWriteTo(folder + "/missing");
		expect here && !file && !missing;
	}
}
