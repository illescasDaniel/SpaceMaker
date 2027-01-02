// Examples of Domain.Names, with the results that the Python code gives, and where it differs, why.
module NamesTests {
	import opened Std.Wrappers
	import Domain.Names
	import Plus.Format

	// Each pair is (input, expected).
	method {:test} test_given_raw_names_when_cleaned_then_only_single_segments_remain() {
		// given
		var cases := [("  a.txt \n", Some("a.txt")), ("\U{3000}b\U{A0}", Some("b")), ("", None), ("   ", None), (".", None),
			("..", None), ("a/b", None), ("a\\b", None), ("a\0b", None), ("...", Some("..."))];
		for i := 0 to |cases| {
			// when
			var clean := Names.CleanName(cases[i].0);
			// then
			expect clean == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_upload_names_when_taking_the_leaf_then_folders_are_dropped() {
		var cases := [("a.jpg", "a.jpg"), ("x/y/a.jpg", "a.jpg"), ("C:\\x\\a.jpg", "a.jpg"), ("a/b/", "b"), ("a/.", "a"),
			("", "upload.bin"), ("..", "upload.bin"), ("a/..", "upload.bin"), ("/", "upload.bin"), ("a\0", "upload.bin")];
		for i := 0 to |cases| {
			var leaf := Names.LeafName(cases[i].0);
			expect leaf == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_file_names_when_split_then_the_suffix_is_as_in_python() {
		var cases := [("a.pdf", ("a", ".pdf")), (".bashrc", (".bashrc", "")), ("a.tar.gz", ("a.tar", ".gz")),
			("a.", ("a.", "")), ("..a", (".", ".a")), ("a..", ("a..", "")), ("a", ("a", "")),
			("d.d/a", ("d.d/a", "")), ("d/.x", ("d/.x", "")), ("d/a.b", ("d/a", ".b"))];
		for i := 0 to |cases| {
			var parts := Names.SplitName(cases[i].0);
			expect parts == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_taken_names_when_asking_the_next_free_then_the_lowest_number() {
		// given
		var taken := {"a.txt", "a (2).txt", "a (4).txt", "b"};
		var cases := [("c.txt", "c.txt"), ("a.txt", "a (3).txt"), ("b", "b (2)")];
		for i := 0 to |cases| {
			// when
			var next := Names.NextFree(cases[i].0, taken);
			// then
			expect next == cases[i].1, next;
		}
	}

	method {:test} test_given_equal_names_when_made_unique_then_numbered_in_order() {
		var unique := Names.UniqueNames(["r.pdf", "r.pdf", "r (2).pdf", "r.pdf"]);
		expect unique == ["r.pdf", "r (2).pdf", "r (2) (2).pdf", "r (3).pdf"];
	}

	// Python's split of the name would drop the folder of the second one.
	method {:test} test_given_equal_entries_in_a_folder_when_made_unique_then_they_stay_in_it() {
		var unique := Names.UniqueNames(["d/r.pdf", "d/r.pdf"]);
		expect unique == ["d/r.pdf", "d/r (2).pdf"];
	}

	method {:test} test_given_ten_thousand_names_when_made_unique_then_all_stay() {
		// given
		var names := seq(10000, i => "IMG_" + Format.Nat(if i < 0 then 0 else i) + ".jpg");
		// when
		var unique := Names.UniqueNames(names);
		// then
		expect unique == names;
	}

	method {:test} test_given_folders_when_naming_the_zip_then_one_zip_suffix() {
		var cases := [("/home/u/Photos", Some("Photos.zip")), ("C:\\x\\Trip\\", Some("Trip.zip")), ("a/b.ZIP", Some("b.ZIP")),
			("a/ b /.", Some("b.zip")), ("/", None), ("", None), ("a/..", None), ("a/  ", None)];
		for i := 0 to |cases| {
			var zip := Names.FolderZipName(cases[i].0);
			expect zip == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_entry_names_when_sanitized_then_safe_and_relative() {
		var cases := [("a/b.txt", "a/b.txt"), ("a\\b", "a/b"), ("/a//./b/", "a/b"), ("C:\\a\\b", "a/b"),
			("a/../../etc/passwd", "passwd"), ("../x", "x"), ("", "file"), ("..", "file"), (" a / b ", "a/b"), ("C:..", "file"),
			// Python keeps the drive letter in these, against its own contract
			(" C:/x", "x"), ("/C:/x", "x"), ("C:C:x", "x"), ("c:", "file")];
		for i := 0 to |cases| {
			var entry := Names.EntryName(cases[i].0);
			expect entry == cases[i].1, cases[i].0 + " gave " + entry;
		}
	}

	method {:test} test_given_message_texts_when_checked_then_the_code_of_python() {
		var cases := [("hi", None), ("a\tb\r\nc", None), ("", Some("text required")), (" \n\U{1C}", Some("text required")),
			("a\0", Some("invalid text")), ("a\U{85}b", Some("invalid text")), ("a\U{7F}", Some("invalid text"))];
		for i := 0 to |cases| {
			var problem := Names.MessageProblem(cases[i].0);
			expect problem == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_long_text_when_previewed_then_200_characters() {
		var long := seq(201, i => 'ñ');
		expect Names.Preview(long) == (long[..200], true);
		expect Names.Preview(long[..200]) == (long[..200], false);
	}

	method {:test} test_given_a_time_when_naming_the_message_then_two_digits_each() {
		expect Names.MessageName(9, 5) == "Message 09-05.txt";
		expect Names.MessageName(23, 59) == "Message 23-59.txt";
	}

	method {:test} test_given_names_when_building_the_header_then_as_python_does() {
		var cases := [
			("a b.txt", "attachment; filename=\"a b.txt\""),
			("ñ.txt", "attachment; filename=\"_.txt\"; filename*=UTF-8''%C3%B1.txt"),
			("a\"\\\r\nb", "attachment; filename=\"ab\""),
			("why?.txt", "attachment; filename=\"why_.txt\"; filename*=UTF-8''why%3F.txt"),
			("", "attachment; filename=\"download\""),
			("\n", "attachment; filename=\"download\""),
			("€ 1~.a", "attachment; filename=\"_ 1~.a\"; filename*=UTF-8''%E2%82%AC%201~.a")];
		for i := 0 to |cases| {
			var header := Names.Disposition(cases[i].0);
			expect header == cases[i].1, header;
		}
	}
}
