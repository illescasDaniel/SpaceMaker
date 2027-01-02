// The list of a transfers session: what is added twice, how names are given, and what is still going on when things change.
module SharingTests {
	import opened Std.Wrappers
	import opened Domain.Sharing

	const Staging := "/stage"

	function Session(): Sharing { Begin(Nothing, "token", Staging) }

	function Upload(id: string, name: string): Draft
	{
		Draft(id, name, None, None, File, Phone)
	}

	function OnPc(id: string, name: string, path: string): Draft
	{
		Draft(id, name, Some(path), None, File, Pc)
	}

	function Text(id: string, hash: string): Draft
	{
		Draft(id, "Message " + id + ".txt", None, Some(hash), Message("hi", false), Phone)
	}

	function Folder(id: string, path: string): Draft
	{
		Draft(id, "d.zip", None, None, FolderZip(path, true, 1, 1, Preparing), Pc)
	}

	method Add(w: Sharing, draft: Draft, autoSave: bool) returns (r: Sharing)
		requires draft.Valid()
	{
		var (next, placed) := Place(w, draft, map[], autoSave);
		expect placed.Added?, draft.id;
		return next;
	}

	function SaveOf(w: Sharing, id: string): Save {
		var item := ItemOf(w, id);
		if item.Some? then item.value.save else NotSaved
	}

	function NameOf(w: Sharing, id: string): string {
		var item := ItemOf(w, id);
		if item.Some? then item.value.name else ""
	}

	method {:test} test_given_several_items_with_a_property_when_looking_then_the_first_and_none_when_there_is_none() {
		var w := Add(Session(), Upload("a", "a.jpg"), false);
		w := Add(w, Upload("b", "b.jpg"), false);
		w := Add(w, Upload("c", "c.jpg"), true);
		w := Add(w, Upload("d", "d.jpg"), true);
		expect w.session.Some?;
		var items := w.session.value.items;
		expect Find(items, (item: Item) => item.save.Queued?) == Some(2);
		expect Find(items, (item: Item) => item.id == "a") == Some(0);
		expect Find(items, (item: Item) => item.id == "d") == Some(3);
		expect Find(items, (item: Item) => item.id == "e") == None;
		expect Find([], (item: Item) => true) == None;
	}

	method {:test} test_given_no_session_when_adding_then_ended() {
		var (w, placed) := Place(Nothing, Upload("t1", "a"), map[], true);
		expect placed == Ended && w == Nothing;
	}

	method {:test} test_given_a_taken_name_when_adding_then_both_hashes_are_asked_for_and_the_name_is_numbered() {
		// given
		var w := Add(Session(), Upload("t1", "a.txt"), false);
		// when
		var draft := Upload("t2", "a.txt");
		var (_, first) := Place(w, draft, map[], false);
		draft := draft.(hash := Some("x"));
		var (_, second) := Place(w, draft, map[], false);
		var (next, third) := Place(w, draft, map["t1" := Some("y")], false);
		// then
		expect first == NeedsHash;
		expect second.NeedsHashOf? && second.item.id == "t1";
		expect third.Added? && third.item.name == "a (2).txt";
		expect NameOf(next, "t1") == "a.txt";
	}

	method {:test} test_given_the_same_name_and_bytes_when_adding_then_a_duplicate() {
		var w := Add(Session(), Upload("t1", "a.txt"), false);
		var (next, placed) := Place(w, Upload("t2", "a.txt").(hash := Some("x")), map["t1" := Some("x")], false);
		expect placed.Duplicate? && placed.item.id == "t1" && next == w;
	}

	method {:test} test_given_a_file_that_cannot_be_read_when_its_name_is_added_again_then_another_one() {
		var w := Add(Session(), Upload("t1", "a.txt"), false);
		var (_, placed) := Place(w, Upload("t2", "a.txt").(hash := Some("t2")), map["t1" := None], false);
		expect placed.Added? && placed.item.name == "a (2).txt";
	}

	method {:test} test_given_a_file_of_the_pc_when_shared_twice_then_once_but_an_upload_of_it_is_new() {
		var w := Add(Session(), OnPc("t1", "a", "/home/u/a"), true);
		var (_, again) := Place(w, OnPc("t2", "a", "/home/u/a"), map[], true);
		expect again.Duplicate?;
		var (_, other) := Place(w, Upload("t3", "b"), map[], true);
		expect other.Added?;
	}

	method {:test} test_given_a_message_when_the_same_text_arrives_again_then_once() {
		var w := Add(Session(), Text("t1", "h"), false);
		var (_, again) := Place(w, Text("t2", "h"), map[], false);
		expect again.Duplicate?;
		var (_, other) := Place(w, Text("t3", "i"), map[], false);
		expect other.Added?;
	}

	method {:test} test_given_a_shared_folder_when_added_again_then_once_and_a_second_folder_gets_a_number() {
		var w := Add(Session(), Folder("t1", "/x/d"), false);
		var (_, again) := Place(w, Folder("t2", "/x/d"), map[], false);
		expect again.Duplicate?;
		var (_, other) := Place(w, Folder("t3", "/y/d"), map[], false);
		expect other.Added? && other.item.name == "d (2).zip";
	}

	method {:test} test_given_arrivals_when_auto_save_is_on_or_off_then_only_those_of_phones_are_saved() {
		var w := Add(Session(), OnPc("t1", "a", "/a"), true);
		w := Add(w, Upload("t2", "b"), true);
		w := Add(w, Upload("t3", "c"), false);
		expect SaveOf(w, "t1") == NotSaved;
		expect SaveOf(w, "t2") == Queued;
		expect SaveOf(w, "t3") == Waiting;
	}

	method {:test} test_given_a_folder_of_a_phone_when_the_zip_is_built_then_it_is_saved() {
		var draft := Draft("t1", "d.zip", None, None, FolderZip("/stage/t1.parts", false, 2, 2, Preparing), Phone);
		var w := Add(Session(), draft, true);
		expect SaveOf(w, "t1") == NotSaved;
		var (started, work) := Dispatch(w);
		expect work == [MakeZip("t1", Staging, "/stage/t1.parts")];
		var ended := ZipEnded(started, "t1", Built, true);
		expect SaveOf(ended, "t1") == Queued && ended.building == None;
	}

	method {:test} test_given_three_waiting_saves_when_dispatching_then_two_run_and_the_third_after_one_ends() {
		// given
		var w := Add(Session(), Upload("t1", "a"), true);
		w := Add(w, Upload("t2", "b"), true);
		w := Add(w, Upload("t3", "c"), true);
		// when
		var (first, work) := Dispatch(w);
		// then
		expect work == [CopyOut("t1", "/stage/t1", "a"), CopyOut("t2", "/stage/t2", "b")];
		var (same, none) := Dispatch(first);
		expect none == [] && same == first;
		var (_, rest) := Dispatch(SaveEnded(first, "t1", Saved("/save/a", 1)));
		expect rest == [CopyOut("t3", "/stage/t3", "c")];
	}

	method {:test} test_given_two_folders_when_dispatching_then_one_zip_at_a_time() {
		var w := Add(Session(), Folder("t1", "/x"), false);
		w := Add(w, Folder("t2", "/y"), false);
		var (first, work) := Dispatch(w);
		expect work == [MakeZip("t1", Staging, "/x")];
		var (_, none) := Dispatch(first);
		expect none == [];
		var (_, next) := Dispatch(ZipEnded(first, "t1", Broken(ZipFailed), false));
		expect next == [MakeZip("t2", Staging, "/y")];
	}

	method {:test} test_given_a_zip_of_another_item_when_it_ends_or_reports_then_ignored() {
		var w := Add(Session(), Folder("t1", "/x"), false);
		var (started, _) := Dispatch(w);
		expect ZipEnded(started, "t9", Built, false) == started;
		expect ZipProgress(started, "t9", 1, 2) == started;
		expect WantsZip(started, "t1") && !WantsZip(started, "t9");
	}

	method {:test} test_given_the_session_over_during_a_zip_when_a_new_one_begins_then_its_zip_waits_for_the_old_thread() {
		// given
		var added := Add(Session(), Folder("t1", "/x"), false);
		var (started, _) := Dispatch(added);
		var left := Leave(started);
		expect !WantsZip(left, "t1");
		// when
		var next := Add(Begin(left, "other", "/stage2"), Folder("t2", "/y"), false);
		var (_, none) := Dispatch(next);
		// then
		expect none == [];
		var (_, work) := Dispatch(ZipEnded(next, "t1", Broken(ZipFailed), false));
		expect work == [MakeZip("t2", "/stage2", "/y")];
	}

	method {:test} test_given_the_session_over_during_two_saves_when_a_new_one_begins_then_saves_wait_for_a_place() {
		// given
		var w := Add(Session(), Upload("t1", "a"), true);
		w := Add(w, Upload("t2", "b"), true);
		var (started, _) := Dispatch(w);
		var left := Leave(started);
		// then what was begun goes on
		expect WantsSave(left, "t1");
		var next := Add(Begin(left, "other", "/stage2"), Upload("t3", "c"), true);
		var (_, none) := Dispatch(next);
		expect none == [];
		var (_, work) := Dispatch(SaveEnded(next, "t1", Saved("/save/a", 1)));
		expect work == [CopyOut("t3", "/stage2/t3", "c")];
	}

	method {:test} test_given_a_running_save_when_cancelled_then_its_thread_stops_and_progress_keeps_the_cancel() {
		var added := Add(Session(), Upload("t1", "a"), true);
		var (w, _) := Dispatch(added);
		var cancelled := Cancel(w, "t1");
		expect !WantsSave(cancelled, "t1");
		var reported := SaveProgress(cancelled, "t1", 5, 10);
		expect SaveOf(reported, "t1") == Saving(5, 10, true);
		expect QueueSave(reported, "t1", true) == reported;
		var ended := SaveEnded(reported, "t1", Save.Cancelled(false, 10));
		expect SaveOf(ended, "t1") == Save.Cancelled(false, 10) && ended.saving == 0;
	}

	method {:test} test_given_queued_saves_when_auto_save_is_switched_off_then_they_wait_and_come_back() {
		var w := Add(Session(), Upload("t1", "a"), true);
		var off := SwitchOff(w);
		expect SaveOf(off, "t1") == Save.Cancelled(true, 0);
		var (_, none) := Dispatch(off);
		expect none == [];
		expect SaveOf(QueueWaiting(off), "t1") == Queued;
	}

	method {:test} test_given_a_queued_save_when_cancelled_then_it_does_not_come_back_with_the_waiting_ones() {
		var added := Add(Session(), Upload("t1", "a"), true);
		var w := Cancel(added, "t1");
		expect SaveOf(QueueWaiting(w), "t1") == Save.Cancelled(false, 0);
		expect SaveOf(QueueSave(w, "t1", false), "t1") == Queued;
	}

	method {:test} test_given_a_saved_item_when_saved_again_then_only_if_asked_to_again() {
		var added := Add(Session(), Upload("t1", "a"), true);
		var (w, _) := Dispatch(added);
		var saved := SaveEnded(w, "t1", Saved("/save/a", 1));
		expect QueueSave(saved, "t1", false) == saved;
		expect SaveOf(QueueSave(saved, "t1", true), "t1") == Queued;
	}

	method {:test} test_given_a_broken_zip_when_retried_then_prepared_again_and_others_are_left_alone() {
		var w := Add(Session(), Folder("t1", "/x"), false);
		w := Add(w, Upload("t2", "b"), false);
		var (started, _) := Dispatch(w);
		var broken := ZipEnded(started, "t1", Broken(NoSpace(7)), false);
		expect QueueSave(broken, "t1", true) == broken;
		var again := Retry(broken, "t1");
		var item := ItemOf(again, "t1");
		expect item.Some? && item.value.IsPreparing();
		expect Retry(broken, "t2") == broken;
		expect Retry(again, "t1") == again;
	}

	method {:test} test_given_a_removed_item_when_its_name_comes_again_then_the_name_is_free() {
		var added := Add(Session(), Upload("t1", "a"), false);
		var w := Remove(added, "t1");
		expect ItemOf(w, "t1") == None;
		expect Remove(w, "t1") == w;
		var (_, placed) := Place(w, Upload("t2", "a"), map[], false);
		expect placed.Added? && placed.item.name == "a";
	}

	method {:test} test_given_items_when_asking_for_their_scraps_then_never_a_file_of_the_user() {
		var w := Add(Session(), OnPc("t1", "a", "/home/u/a"), false);
		w := Add(w, Folder("t2", "/home/u/d"), false);
		w := Add(w, Draft("t3", "e.zip", None, None, FolderZip("/stage/t3.parts", false, 1, 1, Preparing), Phone), false);
		var cases := [("t1", []), ("t2", [Scrap(Staging, "t2")]), ("t3", [Scrap(Staging, "t3"), Scrap(Staging, "t3.parts")])];
		for i := 0 to |cases| {
			var item := ItemOf(w, cases[i].0);
			expect item.Some? && ScrapsOf(Staging, item.value) == cases[i].1, cases[i].0;
		}
	}
}
