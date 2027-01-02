// Examples of Domain.DevicePaths, with the results that the Python code gives.
module DevicePathsTests {
	import opened Std.Wrappers
	import Domain.DevicePaths

	method {:test} test_given_upload_paths_when_normalized_then_only_relative_ones_inside() {
		var cases := [("a/b.jpg", Some("a/b.jpg")), ("/a", Some("a")), ("\\a\\b", Some("a/b")), ("  a ", Some("a")),
			("a//b/", Some("a//b/")), ("", None), ("/", None), (".", None), ("..", None), ("a/../b", None), ("C:x", None),
			("C:\\x", None), ("1:x", None), ("a\0b", None), ("a/..b", Some("a/..b"))];
		for i := 0 to |cases| {
			var path := DevicePaths.UploadPath(cases[i].0);
			expect path == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_android_paths_when_stripping_the_storage_root_then_relative() {
		var cases := [("/storage/emulated/0/Download/a.pdf", "Download/a.pdf"), ("sdcard/WhatsApp/Media", "WhatsApp/Media"),
			("/SDCard/x", "x"), ("storage/self/primary", ""), ("/storage/emulated/1/x", "storage/emulated/1/x"), ("", ""),
			("  \\a\\\\b/ ", "a/b")];
		for i := 0 to |cases| {
			var path := DevicePaths.WithoutStorageRoot(cases[i].0);
			expect path == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_extras_when_normalized_then_flat_and_inside() {
		var cases := [("/storage/self/primary/WhatsApp", Some("WhatsApp")), ("a/./b//", Some("a/b")), ("/ a ", Some("a")),
			("sdcard", None), ("", None), (".", None), ("a/../b", None), ("c:/x", None)];
		for i := 0 to |cases| {
			var path := DevicePaths.ExtraPath(cases[i].0);
			expect path == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_extras_in_two_spellings_when_merged_then_the_first_stays() {
		var merged := DevicePaths.MergeExtras(["WhatsApp", ".."], ["/sdcard/whatsapp/", "b", "B"]);
		expect merged == ["WhatsApp", "b"];
	}

	method {:test} test_given_device_paths_when_placed_then_inside_of_the_destination() {
		expect DevicePaths.DocumentsPath("/sdcard/Download/a.pdf") == Some("Download/a.pdf");
		expect DevicePaths.DocumentsPath("/sdcard/Download/../a") == None;
		expect DevicePaths.LibraryPath("/sdcard/DCIM/a.jpg") == Some("sdcard/DCIM/a.jpg");
		expect DevicePaths.LibraryPath("/sdcard/../../a.jpg") == None;
		expect DevicePaths.LibraryPath("/") == None;
	}

	method {:test} test_given_an_extra_when_listing_candidates_then_each_storage_root() {
		var candidates := DevicePaths.ExtraCandidates("WhatsApp/Media/");
		expect candidates == ["/storage/self/primary/WhatsApp/Media", "/storage/emulated/0/WhatsApp/Media",
			"/sdcard/WhatsApp/Media", "/WhatsApp/Media"];
		var rooted := DevicePaths.ExtraCandidates("SDCard/x/");
		expect rooted == ["/SDCard/x"];
	}

	method {:test} test_given_paths_when_asking_for_media_then_by_extension() {
		var cases := [("a.JPG", true), ("a.b/c.m2ts", true), ("a.heic", true), ("jpg", false), ("a.jpg/b", false),
			("a.txt", false), ("a.", false), ("", false)];
		for i := 0 to |cases| {
			var media := DevicePaths.IsMedia(cases[i].0);
			expect media == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_paths_in_hidden_folders_when_asked_then_skipped() {
		var cases := [("/sdcard/DCIM/.thumbnails/a.jpg", true), ("a\\.exports", true), (".convert-staging/x", true),
			("/sdcard/.Thumbnails/a", false), ("a.thumbnails/b", false), ("", false)];
		for i := 0 to |cases| {
			var skipped := DevicePaths.IsSkipped(cases[i].0);
			expect skipped == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_source_folders_when_matching_then_any_segment_ignoring_case() {
		expect DevicePaths.InSourceFolders("/sdcard/DCIM/a.jpg", ["dcim"]);
		expect DevicePaths.InSourceFolders("x\\Movies\\a", ["pictures", "Movies"]);
		expect !DevicePaths.InSourceFolders("/sdcard/Download/a", ["download"]);
		expect !DevicePaths.InSourceFolders("/sdcard/DCIM2/a", ["dcim"]);
		expect !DevicePaths.InSourceFolders("/sdcard/DCIM/a", []);
	}

	method {:test} test_given_transfer_folders_when_matching_then_the_markers_too() {
		expect DevicePaths.InTransferFolders("/sdcard/Downloads/a", ["download"]);
		expect DevicePaths.InTransferFolders("/sdcard/Docs/a", ["documents"]);
		expect DevicePaths.InTransferFolders("/sdcard/Music/a", ["dcim", "music"]);
		expect !DevicePaths.InTransferFolders("/sdcard/Downloads/a", ["downloads"]);
		expect !DevicePaths.InTransferFolders("/sdcard/nope/a", ["nope"]);
		expect !DevicePaths.InTransferFolders("/sdcard/Download/a", []);
		expect DevicePaths.IsTransferFolder("Documents") && !DevicePaths.IsTransferFolder("docs");
		expect DevicePaths.IsSourceFolder("DCIM") && !DevicePaths.IsSourceFolder("music");
	}
}
