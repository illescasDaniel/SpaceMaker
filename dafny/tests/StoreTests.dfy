// preferences.json and network_passcode.json: files that the Python program writes and reads too.
module StoreTests {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Adapters.Store
	import opened Domain.Kept
	import Plus.Files
	import Plus.Process
	import Plus.Utf8

	method Folder() returns (folder: string) {
		var made := Files.MakeTemporary();
		expect made.Success?;
		return made.value;
	}

	method Write(path: string, text: string) {
		var written := Files.WriteText(path, text);
		expect written.Success?;
	}

	method Read(path: string) returns (text: string) {
		var read := Files.ReadText(path);
		expect read.Success?, path;
		return read.value;
	}

	const Chosen := Preferences(Some("/s"), Some("/u"), false, false)

	method {:test} test_given_no_file_when_read_then_the_defaults() {
		var folder := Folder();
		var preferences := ReadPreferences(folder + "/none");
		var lock, isDamaged := ReadLock(folder + "/none");
		expect preferences == DefaultPreferences && lock == None && !isDamaged;
	}

	method {:test} test_given_a_damaged_preferences_file_when_read_then_the_defaults() {
		var folder := Folder();
		var texts := ["", "{", "{}", "[]", "null", "\"x\"", "{\"transfer_save_folder\": 3, \"transfer_auto_download\": \"false\"}",
			"{\"usb_transfer_destination\": \"  \", \"transfer_upload_policy\": \"nobody\"}", "\0\0\0"];
		for i := 0 to |texts| {
			Write(folder + "/preferences.json", texts[i]);
			var preferences := ReadPreferences(folder);
			expect preferences == DefaultPreferences, texts[i];
		}
	}

	// As json_store.py writes it, with fields that this program does not know.
	method {:test} test_given_a_file_of_python_when_read_and_written_then_the_other_fields_stay() {
		var folder := Folder();
		Write(folder + "/preferences.json", "{\n\t\"compress_media\": true,\n\t\"transfer_save_folder\": \"/home/u/\\u00f1\",\n"
			+ "\t\"transfer_auto_download\": false,\n\t\"device_picker_views\": {\n\t\t\"/b\": 1,\n\t\t\"/a\": 2.5\n\t},\n"
			+ "\t\"transfer_upload_policy\": \"pc_only\"\n}\n");
		var read := ReadPreferences(folder);
		expect read == Preferences(Some("/home/u/ñ"), None, false, false);
		var written := WritePreferences(folder, Chosen.(saveFolder := None, autoSave := true));
		expect written.Success?;
		var text := Read(folder + "/preferences.json");
		expect text == "{\"compress_media\":true,\"device_picker_views\":{\"/b\":1,\"/a\":2.5},\"usb_transfer_destination\":\"/u\","
			+ "\"transfer_auto_download\":true,\"transfer_upload_policy\":\"pc_only\"}\n", text;
	}

	method {:test} test_given_preferences_when_written_into_a_new_folder_then_read_back() {
		var folder := Folder();
		var written := WritePreferences(folder + "/deep/data", Chosen);
		var read := ReadPreferences(folder + "/deep/data");
		expect written.Success? && read == Chosen;
		var names := Files.List(folder + "/deep/data");
		expect names == Success(["preferences.json"]);
		var cleared := ClearPreferences(folder + "/deep/data");
		var again := ClearPreferences(folder + "/deep/data");
		var after := ReadPreferences(folder + "/deep/data");
		expect cleared.Success? && again.Success? && after == DefaultPreferences;
	}

	method {:test} test_given_a_file_where_the_folder_should_be_when_writing_then_a_failure() {
		var folder := Folder();
		Write(folder + "/data", "x");
		var preferences := WritePreferences(folder + "/data", Chosen);
		var lock := WriteLock(folder + "/data", Some(LockOf([1], [2], [3])));
		expect preferences.Failure? && lock.Failure?;
	}

	function Bytes(n: nat, b: uint8): seq<uint8> { seq(n, i => b) }

	// 16 bytes of 1, and 32 of 2 and of 3, in base64 as Python writes them.
	const Salt := "AQEBAQEBAQEBAQEBAQEBAQ=="
	const Key := "AgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgI="
	const Secret := "AwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwM="

	function File(salt: string, hash: string, secret: string): string {
		"{\n\t\"hash\": \"" + hash + "\",\n\t\"salt\": \"" + salt + "\",\n\t\"secret\": \"" + secret + "\"\n}\n"
	}

	method {:test} test_given_a_passcode_of_python_when_read_then_its_bytes_and_written_as_read() {
		var folder := Folder();
		Write(folder + "/network_passcode.json", File(Salt, Key, Secret));
		var lock, isDamaged := ReadLock(folder);
		expect !isDamaged && lock == Some(LockOf(Bytes(16, 1), Bytes(32, 2), Bytes(32, 3)));
		expect lock.value.login != lock.value.link;
		var written := WriteLock(folder, lock);
		expect written.Success?;
		var text := Read(folder + "/network_passcode.json");
		expect text == "{\"hash\":\"" + Key + "\",\"salt\":\"" + Salt + "\",\"secret\":\"" + Secret + "\"}\n", text;
		var removed := WriteLock(folder, None);
		var isThere := Files.Exists(folder + "/network_passcode.json");
		var again := WriteLock(folder, None);
		expect removed.Success? && !isThere && again.Success?;
	}

	// passcode_store.py writes it with 0600. The data folder can be there already, open to everybody.
	method {:test} test_given_a_data_folder_of_others_when_the_passcode_is_written_then_only_the_owner_reads_it() {
		var folder := Folder();
		var opened_ := Process.Run("chmod", ["755", folder], Process.Defaults);
		var written := WriteLock(folder, Some(LockOf([1], [2], [3])));
		var mode := Process.Run("stat", ["-c", "%a", folder + "/network_passcode.json"], Process.Defaults);
		expect opened_.Success? && written.Success? && mode.Success?;
		expect mode.value.stdout == Utf8.Encode("600\n");
	}

	method {:test} test_given_a_damaged_passcode_file_when_read_then_said_until_the_user_acts() {
		var folder := Folder();
		var texts := ["", "{", "{}", "[]", "{\"salt\": \"" + Salt + "\"}", File(Key, Key, Secret), File(Salt, Salt, Secret),
			File(Salt, Key, "!!!"), File(Salt, Key, ""), "{\"salt\": 1, \"hash\": 2, \"secret\": 3}"];
		for i := 0 to |texts| {
			Write(folder + "/network_passcode.json", texts[i]);
			var lock, isDamaged := ReadLock(folder);
			var isThere := Files.Exists(folder + "/network_passcode.json");
			expect lock == None && isDamaged && isThere, texts[i];
		}
	}

	// Python uses a stored folder only when it is a whole path.
	method {:test} test_given_a_relative_folder_in_the_preferences_when_read_then_the_default() {
		var folder := Folder();
		var written := Files.WriteText(folder + "/preferences.json",
			"{\"transfer_save_folder\": \"saved\", \"usb_transfer_destination\": \"../x\"}");
		var preferences := ReadPreferences(folder);
		expect written.Success? && preferences == DefaultPreferences, preferences;
	}
}
