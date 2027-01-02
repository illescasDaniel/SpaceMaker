// The state as a whole: when the pages are told, which run an upload belongs to, ids, and the settings of folders.
module StateTests {
	import opened Std.Wrappers
	import opened Application.State
	import opened Domain.Jobs
	import opened Domain.Kept
	import Domain.Passcode
	import Domain.Names

	function Fresh0(): App { Initial("/lib", DefaultPreferences, Security(None, false, Passcode.Attempts([]))) }

	// The one thread that tells: what it does next, and the version that it painted last.
	datatype Teller = Idle | ToBegin | ToEnd

	// The state, the teller, and the versions: of the state, and the last one that the teller painted.
	datatype World = World(app: App, teller: Teller, version: nat, painted: nat)

	method Change(w: World) returns (r: World) {
		var (app, starts) := Changed(w.app);
		expect starts == w.teller.Idle?, "one teller at a time";
		return w.(app := app, teller := if starts then ToBegin else w.teller, version := w.version + 1);
	}

	function Advance(w: World): World
		requires !w.teller.Idle?
	{
		if w.teller.ToBegin? then w.(app := BeginTelling(w.app), teller := ToEnd, painted := w.version)
		else
			var (app, again) := EndTelling(w.app);
			w.(app := app, teller := if again then ToBegin else Teller.Idle)
	}

	// All orders of `steps` events, each a change or the next step of the teller. Whenever the teller has nothing left to
	// do, also after the last change, the pages have the latest version.
	method Explore(w: World, steps: nat)
		decreases steps
	{
		if w.teller.Idle? { expect w.painted == w.version, "a change was never told"; }
		if steps > 0 {
			var changed := Change(w);
			Explore(changed, steps - 1);
			if !w.teller.Idle? { Explore(Advance(w), steps - 1); }
		} else {
			// At most: end, begin, end.
			var rest := w;
			for i := 0 to 3 {
				if !rest.teller.Idle? { rest := Advance(rest); }
			}
			expect rest.teller.Idle? && rest.painted == rest.version, "a change was never told";
		}
	}

	method {:test} test_given_any_order_of_changes_and_telling_when_all_is_quiet_then_the_pages_have_the_latest() {
		Explore(World(Fresh0(), Teller.Idle, 0, 0), 11);
	}

	method {:test} test_given_the_time_a_message_took_when_resting_then_four_times_as_long_within_the_limits() {
		var cases := [(0, 100), (3, 100), (25, 100), (26, 104), (84, 336), (499, 1996), (500, 2000), (60_000, 2000)];
		for i := 0 to |cases| {
			var rest := Rest(cases[i].0);
			expect rest == cases[i].1, rest;
		}
	}

	// A Wi-Fi backup that runs, with the token "tok".
	function Receiving(): App { StartPhotos(Fresh0(), "tok").0 }

	method {:test} test_given_a_wrong_or_empty_token_when_an_upload_begins_then_over() {
		var app := Receiving();
		var tokens := ["", "to", "tok2", "TOK"];
		for i := 0 to |tokens| {
			var r := UploadBegins(app, tokens[i]);
			expect r == (app, UploadsOver), tokens[i];
		}
		var r := UploadBegins(Fresh0(), "");
		expect r.1 == UploadsOver;
	}

	method {:test} test_given_an_upload_when_the_backup_is_paused_then_paused_after_it_and_no_new_ones() {
		// given
		var (app, upload) := UploadBegins(Receiving(), "tok");
		expect upload.Accepted?;
		// when
		app := app.(photos := Pause(app.photos));
		// then
		var (same, refused) := UploadBegins(app, "tok");
		expect refused == UploadsPaused && same == app;
		app := UploadEnded(app, upload.run, true);
		expect app.photos.phase == Paused && app.photos.completed == 1 && app.photos.total == 1;
		app := app.(photos := Resume(app.photos));
		var (_, accepted) := UploadBegins(app, "tok");
		expect accepted.Accepted?;
	}

	method {:test} test_given_an_upload_when_stopped_then_it_still_counts_and_no_new_one_begins() {
		var (app, upload) := UploadBegins(Receiving(), "tok");
		expect upload.Accepted?;
		app := UploadEnded(StopPhotos(app), upload.run, true);
		expect app.photos.phase == Stopped && app.photos.completed == 1;
		var (_, next) := UploadBegins(app, "tok");
		expect next == UploadsOver;
	}

	method {:test} test_given_an_upload_of_the_last_run_when_it_ends_in_the_next_then_not_counted() {
		// given
		var (app, old_) := UploadBegins(Receiving(), "tok");
		expect old_.Accepted?;
		var (again, isStarted) := StartPhotos(StopPhotos(app), "new");
		expect isStarted;
		var (next, mine) := UploadBegins(again, "new");
		expect mine.Accepted? && mine.run != old_.run;
		// when
		var after := UploadEnded(next, old_.run, true);
		// then
		expect after == next;
		var (_, stale) := UploadBegins(next, "tok");
		expect stale == UploadsOver;
	}

	method {:test} test_given_a_running_backup_when_started_again_then_refused_and_the_token_stays() {
		var (app, isStarted) := StartPhotos(Receiving(), "new");
		expect !isStarted && app.uploadToken == Some("tok");
	}

	method {:test} test_given_many_ids_when_made_then_all_different_and_usable_as_names() {
		var app := Fresh0().(nextId := 8);
		var seen: set<string> := {};
		for i := 0 to 200 {
			var (next, id) := NewId(app);
			expect id !in seen, id;
			seen := seen + {id};
			app := next;
		}
		expect "t8" in seen && "t10" in seen;
	}

	function Want(connection: Connection): Wanted { Wanted("/lib", None, connection, false, None, None, None, None, None) }

	method {:test} test_given_folder_names_in_capitals_when_set_then_lower_case() {
		var app := WithSettings(Fresh0(), Want(Adb).(photoFolders := Some(["DCIM", "Pictures"]), fileFolders := Some(["Download"])));
		expect app.settings.photoFolders == ["dcim", "pictures"] && app.settings.fileFolders == ["download"];
	}

	method {:test} test_given_extras_when_the_library_or_the_connection_changes_then_they_are_dropped() {
		var app := WithPhotoExtras(WithSettings(Fresh0(), Want(Adb)), ["/sdcard/A"]);
		expect app.settings.photoExtras != [];
		expect WithSettings(app, Want(Adb)).settings.photoExtras == app.settings.photoExtras;
		expect WithSettings(app, Want(Adb).(library := "/other")).settings.photoExtras == [];
		expect WithSettings(app, Want(Wifi)).settings.photoExtras == [];
	}

	method {:test} test_given_wifi_when_move_and_a_phone_are_wanted_then_neither() {
		var app := WithSettings(Fresh0(), Want(Wifi).(moves := true, phone := Some(Phone("s", "S"))));
		expect !app.settings.moves && app.settings.phone == None;
	}

	method {:test} test_given_a_running_job_when_settings_are_changed_then_only_the_mode() {
		var app := Receiving();
		var changed := WithSettings(app, Want(Adb).(library := "/other", isEasy := Some(false)));
		expect changed.settings == app.settings.(isEasy := false);
	}

	method {:test} test_given_a_chosen_phone_when_phones_are_seen_then_renamed_or_gone() {
		var app := WithSettings(Fresh0(), Want(Adb).(phone := Some(Phone("s", "Old"))));
		expect PhonesSeen(app, Adb, [Phone("x", "X"), Phone("s", "New")]).settings.phone == Some(Phone("s", "New"));
		expect PhonesSeen(app, Adb, []).settings.phone == None;
		expect PhonesSeen(app, Iphone, []) == app;
	}

	method {:test} test_given_a_file_transfer_that_still_works_when_its_screen_is_entered_then_the_job_stays() {
		var app := WithSettings(Fresh0(), Want(Adb).(phone := Some(Phone("s", "S")), fileFolders := Some(["Download"])));
		var (started, errand) := StartFiles(app, "/t");
		expect errand.Some? && errand.value.folders == ["download"];
		var left := Enter(started.(files := Stop(started.files)), UsbFileTransfer);
		expect left.files.working && left.files.phase == Stopped;
		expect left.settings.fileFolders == [] && left.settings.phone == None;
		var ended := JobEnded(left, Files, "no phone");
		expect ended.lastError == "no phone" && ended.files.phase == Failed && ended.files.CanStart();
		expect Enter(ended, UsbFileTransfer).files == Job(Phase.Idle, 0, 0, 0, false, false);
	}
}
