// The body of PUT /api/settings and of the other calls: what is missing, null or of the wrong kind.
module ApiTests {
	import opened Std.Wrappers
	import opened Web.Api
	import opened Application.State
	import Plus.Json
	import Application.Screens

	function Body(fields: seq<(string, Json.Json)>): Json.Json { Json.Object(fields) }

	const Missing := Screens.Request("", None, Wifi, false, "", None, None, None, None)

	method {:test} test_given_an_empty_body_when_read_then_the_defaults_of_python() {
		var read := SettingsOf(Body([]));
		expect read == Success(Missing);
	}

	method {:test} test_given_null_for_what_may_be_null_when_read_then_as_if_missing() {
		var names := ["ui_mode", "source_folders", "transfer_folders", "transfer_extra_paths", "usb_transfer_destination"];
		for i := 0 to |names| {
			var read := SettingsOf(Body([(names[i], Json.Null)]));
			expect read == Success(Missing), names[i];
		}
	}

	method {:test} test_given_all_fields_when_read_then_all_arrive() {
		var read := SettingsOf(Body([("library_root", Json.String("/l")), ("ui_mode", Json.String("advanced")),
			("connection_method", Json.String("adb")), ("transfer_mode", Json.String("move")), ("device_id", Json.String("s")),
			("source_folders", Json.Array([Json.String("dcim")])), ("transfer_folders", Json.Array([])),
			("transfer_extra_paths", Json.Array([Json.String("/sdcard/x")])), ("usb_transfer_destination", Json.String("")),
			("unknown", Json.Number(1, 0))]));
		expect read == Success(Screens.Request("/l", Some(false), Adb, true, "s", Some(["dcim"]), Some([]), Some(["/sdcard/x"]), Some("")));
	}

	method {:test} test_given_fields_of_the_wrong_kind_or_value_when_read_then_refused() {
		var one := Json.Number(1, 0);
		var cases := [("library_root", one), ("library_root", Json.Array([])), ("ui_mode", Json.String("Easy")),
			("ui_mode", Json.Bool(true)), ("connection_method", Json.String("usb")), ("connection_method", Json.String("")),
			("connection_method", Json.String("ADB")), ("transfer_mode", Json.String("delete")), ("transfer_mode", one),
			("device_id", one), ("source_folders", Json.String("dcim")), ("source_folders", Json.Array([one])),
			("transfer_folders", Json.Array([Json.Null])), ("transfer_extra_paths", Body([])), ("usb_transfer_destination", one)];
		for i := 0 to |cases| {
			var read := SettingsOf(Body([cases[i]]));
			expect read.Failure?, cases[i].0;
		}
	}

	method {:test} test_given_a_text_that_is_missing_or_no_text_when_read_then_422() {
		var bodies := [Body([]), Body([("file_id", Json.Null)]), Body([("file_id", Json.Number(3, 0))])];
		for i := 0 to |bodies| {
			var read := TextOf(bodies[i], "file_id");
			expect read.Failure? && read.error.status == 422;
		}
		expect TextOf(Body([("file_id", Json.String(""))]), "file_id") == Success("");
	}

	method {:test} test_given_paths_that_are_no_list_of_texts_when_read_then_422() {
		var bodies := [Body([]), Body([("paths", Json.Null)]), Body([("paths", Json.String("/a"))]),
			Body([("paths", Json.Array([Json.String("/a"), Json.Number(1, 0)]))])];
		for i := 0 to |bodies| {
			var read := PathsOf(bodies[i]);
			expect read.Failure? && read.error.status == 422;
		}
		expect PathsOf(Body([("paths", Json.Array([]))])) == Success([]);
	}
}
