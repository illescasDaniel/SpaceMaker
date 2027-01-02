// What the pages read: above all, that a phone learns nothing about the disk of the PC.
module SnapshotTests {
	import opened Std.Wrappers
	import opened Web.Snapshot
	import opened Application.State
	import opened Domain.Kept
	import Domain.Jobs
	import Domain.Passcode
	import Domain.Sharing
	import Plus.Files
	import Plus.Json
	import Plus.Path
	import Plus.Process
	import Plus.Text

	const Home := "/home/u"

	function Item(id: string, source: string, owned: bool, kind: Sharing.Kind, origin: Sharing.Origin): Sharing.Item {
		Sharing.Item(id, "name", source, owned, None, kind, origin, Sharing.NotSaved)
	}

	function ZipOf(build: Sharing.Build): Sharing.Item {
		Item("t2", "/home/u/.cache/s/t2", true, Sharing.FolderZip("/home/u/secret", true, 3, 5000, build), Sharing.Pc)
	}

	method {:test} test_given_items_of_the_pc_when_shown_to_a_phone_then_no_path_and_no_reason() {
		var items := [
			Item("t1", "/home/u/secret/a", false, Sharing.File, Sharing.Pc),
			ZipOf(Sharing.Preparing), ZipOf(Sharing.Built), ZipOf(Sharing.Broken(Sharing.ZipFailed)),
			ZipOf(Sharing.Broken(Sharing.NoSpace(5_000_000_000))),
			Item("t3", "/home/u/.cache/s/t3", true, Sharing.Message("hello", true), Sharing.Phone)];
		for i := 0 to |items| {
			var there := [true, false];
			for j := 0 to |there| {
				var text := Json.Write(Row(items[i], there[j], None, false, Home));
				var hidden := ["secret", "/home", "source_display", "failure_detail", "file_count", "total_bytes", "GB"];
				for k := 0 to |hidden| {
					expect !Text.Contains(text, hidden[k]), text;
				}
			}
		}
	}

	method {:test} test_given_a_shared_folder_when_shown_to_the_pc_then_where_and_how_large() {
		var text := Json.Write(Row(ZipOf(Sharing.Built), true, None, true, Home));
		expect text == "{\"id\":\"t2\",\"name\":\"name\",\"kind\":\"folder_zip\",\"origin\":\"pc\",\"origin_label\":\"PC\","
			+ "\"download_name\":\"name\",\"state\":\"ready\",\"source_display\":\"~/secret\",\"file_count\":3,\"total_bytes\":5000}", text;
	}

	method {:test} test_given_a_message_when_shown_then_preview_and_no_place_of_staging() {
		var item := Item("t3", "/home/u/.cache/s/t3", true, Sharing.Message("hello", true), Sharing.Pc);
		var text := Json.Write(Row(item, true, None, true, Home));
		expect Text.Contains(text, "\"kind\":\"text\"") && Text.Contains(text, "\"preview\":\"hello\",\"truncated\":true"), text;
		expect !Text.Contains(text, "source_display"), text;
	}

	method {:test} test_given_the_state_of_items_when_asked_then_preparing_failed_unavailable_or_ready() {
		var preparing := StateOf(ZipOf(Sharing.Preparing), false, Some(Sharing.Building("t2", 1, 3)), false);
		expect Json.Write(Json.Object(preparing)) == "{\"state\":\"preparing\",\"progress\":{\"done\":1,\"total\":3}}";
		var waiting := StateOf(ZipOf(Sharing.Preparing), false, Some(Sharing.Building("t9", 1, 3)), false);
		expect Json.Write(Json.Object(waiting)) == "{\"state\":\"preparing\",\"progress\":{\"done\":0,\"total\":0}}";
		var broken := StateOf(ZipOf(Sharing.Broken(Sharing.NoSpace(5_000_000_000))), false, None, true);
		expect Json.Write(Json.Object(broken)) == "{\"state\":\"failed\",\"failure\":\"no_space\","
			+ "\"failure_detail\":\"Not enough free disk space for the zip (needs about 4.7 GB)\"}";
		var gone := StateOf(ZipOf(Sharing.Built), false, None, false);
		expect Json.Write(Json.Object(gone)) == "{\"state\":\"unavailable\",\"failure\":\"source_missing\"}";
	}

	method {:test} test_given_sizes_when_said_then_as_python_says_them() {
		var cases := [(0, "1 MB"), (1, "1 MB"), (1_048_576, "1 MB"), (3 * 1_048_576, "3 MB"), (1_073_741_823, "1024 MB"),
			(1_073_741_824, "1.0 GB"), (4_402_341_478, "4.1 GB")];
		for i := 0 to |cases| {
			var about := About(cases[i].0);
			expect about == cases[i].1, about;
		}
	}

	method {:test} test_given_phases_when_asking_the_buttons_then_only_what_would_do_something() {
		var cases := [(Jobs.Idle, true, (true, false, false, false)), (Jobs.Idle, false, (false, false, false, false)),
			(Jobs.Running, true, (false, true, false, true)), (Jobs.Paused, true, (false, false, true, true)),
			(Jobs.Done, true, (true, false, false, false)), (Jobs.Stopped, true, (true, false, false, false)),
			(Jobs.Failed, true, (true, false, false, false))];
		for i := 0 to |cases| {
			var (phase, mayStart, buttons) := cases[i];
			var controls := Controls(Jobs.Fresh.(phase := phase), mayStart);
			expect controls == Json.Object([("start", Json.Bool(buttons.0)), ("pause", Json.Bool(buttons.1)),
				("resume", Json.Bool(buttons.2)), ("stop", Json.Bool(buttons.3))]), Jobs.PhaseName(phase);
		}
	}

	const Bare := Initial("/lib", DefaultPreferences, Security(None, false, Passcode.Attempts([])))

	method {:test} test_given_a_passcode_when_links_are_made_then_the_login_is_in_the_fragment() {
		expect Link(Bare, "h", 80, "/upload?t=x") == "http://h:80/upload?t=x";
		var locked := Bare.(security := Security(Some(Lock([], [], [], "the-login", "the-link")), false, Passcode.Attempts([])));
		var link := Link(locked, "h", 80, "/upload?t=x");
		expect link == "http://h:80/upload?t=x#k=the-link", link;
	}

	method {:test} test_given_an_upload_link_when_the_backup_is_over_then_none() {
		var app := StartPhotos(Bare, "tok").0;
		expect UploadLink(app, "h", 80) == Some("http://h:80/upload?t=tok");
		expect UploadLink(app.(photos := Jobs.Pause(app.photos)), "h", 80).Some?;
		expect UploadLink(StopPhotos(app), "h", 80) == None;
		expect UploadLink(app.(photos := Jobs.Finish(app.photos, true)), "h", 80) == None;
	}

	method Make(folder: string) {
		var made := Files.CreateDirectory(folder);
		expect made.Success?, folder;
	}

	method {:test} test_given_a_folder_when_asked_for_a_file_then_one_at_any_depth_counts_and_folders_and_links_do_not() {
		var made := Files.MakeTemporary();
		expect made.Success?;
		var folder := made.value;
		var none := HasFile(folder + "/missing");
		var empty := HasFile(folder);
		Make(folder + "/a/b/c");
		Make(folder + "/z");
		var onlyFolders := HasFile(folder);
		var linked := Process.Run("ln", ["-s", "/etc/hostname", folder + "/a/link"], Process.Defaults);
		expect linked.Success?;
		var onlyLinks := HasFile(folder);
		expect !none && !empty && !onlyFolders && !onlyLinks;
		var written := Files.WriteText(folder + "/a/b/c/photo.jpg", "");
		expect written.Success?;
		var deep := HasFile(folder);
		var tooDeep := HasFile(folder, 2);
		var justDeepEnough := HasFile(folder, 3);
		expect deep && !tooDeep && justDeepEnough;
		written := Files.WriteText(folder + "/first.txt", "x");
		var atTheTop := HasFile(folder, 0);
		expect written.Success? && atTheTop;
	}

	method {:test} test_given_broken_photos_when_counting_then_images_are_told_from_the_rest() {
		var made := Files.MakeTemporary();
		expect made.Success?;
		var library := made.value;
		var names := ["/error/a.jpg", "/error/a.txt", "/invalid/b.PNG"];
		for i := 0 to |names| {
			var folder := Files.CreateDirectory(library + Path.Parent(names[i]).GetOr(""));
			var written := Files.WriteText(library + names[i], "");
			expect folder.Success? && written.Success?;
		}
		var counts := Count(library);
		expect counts == Counts(0, 0, 2, 1, 1, 1), counts;
	}
}
