// preferences.json and network_passcode.json in the data folder. They are the files of the Python program, so both can be
// used one after the other: what this one does not know in them stays as it is.
module Adapters.Store {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Base64
	import Plus.Files
	import Plus.Hash
	import Plus.Hex
	import Plus.Json
	import Plus.Path
	import Plus.Text
	import Plus.Utf8
	import opened Domain.Kept

	type Fields = seq<(string, Json.Json)>

	// The fields of a file; none when there is no file. Failure: it is there, but is not what it should be.
	method ReadObject(path: string) returns (r: Result<Fields, string>) {
		var text := Files.ReadText(path);
		if text.Failure? {
			return if text.error.NotFound? then Success([]) else Failure(Files.Describe(text.error));
		}
		var json := Json.Parse(text.value);
		if json.Failure? || !json.value.Object? { return Failure(path + " is damaged"); }
		return Success(json.value.fields);
	}

	method WriteObject(folder: string, name: string, fields: Fields) returns (r: Result<(), string>) {
		var made := Files.CreatePrivate(folder);
		if made.Failure? { return Failure(Files.Describe(made.error)); }
		var written := Files.Replace(folder + "/" + name, Utf8.Encode(Json.Write(Json.Object(fields)) + "\n"));
		return if written.Failure? then Failure(Files.Describe(written.error)) else Success(());
	}

	// ---------------------------------------------------------------- preferences

	const PreferencesFile := "preferences.json"
	const UsbFolder := "usb_transfer_destination"
	const SaveFolder := "transfer_save_folder"
	const AutoSave := "transfer_auto_download"
	const UploadPolicy := "transfer_upload_policy"
	const OnlyThePc := "pc_only"
	const Everybody := "anyone_with_qr"

	function TextAt(fields: Fields, name: string): Option<string> {
		match Json.Get(fields, name)
		case Some(String(text)) => if Text.Trim(text) == "" then None else Some(Text.Trim(text))
		case _ => None
	}

	// Only a whole path says which folder it is.
	function FolderAt(fields: Fields, name: string): Option<string> {
		var folder := TextAt(fields, name);
		if folder.Some? && Path.IsAbsolute(folder.value) then folder else None
	}

	function PreferencesOf(fields: Fields): Preferences {
		Preferences(FolderAt(fields, SaveFolder), FolderAt(fields, UsbFolder),
			Json.Get(fields, AutoSave) != Some(Json.Bool(false)),
			TextAt(fields, UploadPolicy) != Some(OnlyThePc))
	}

	function Without(fields: Fields, names: seq<string>): Fields {
		if |fields| == 0 then [] else (if fields[0].0 in names then [] else [fields[0]]) + Without(fields[1..], names)
	}

	function FieldsOf(preferences: Preferences): Fields {
		(match preferences.saveFolder case Some(folder) => [(SaveFolder, Json.String(folder))] case None => [])
		+ (match preferences.usbFolder case Some(folder) => [(UsbFolder, Json.String(folder))] case None => [])
		+ [(AutoSave, Json.Bool(preferences.autoSave)),
			(UploadPolicy, Json.String(if preferences.phonesMayUpload then Everybody else OnlyThePc))]
	}

	method ReadPreferences(data: string) returns (preferences: Preferences) {
		var fields := ReadObject(data + "/" + PreferencesFile);
		return if fields.Success? then PreferencesOf(fields.value) else DefaultPreferences;
	}

	method WritePreferences(data: string, preferences: Preferences) returns (r: Result<(), string>) {
		var before := ReadObject(data + "/" + PreferencesFile);
		var others := Without(if before.Success? then before.value else [], [SaveFolder, UsbFolder, AutoSave, UploadPolicy]);
		r := WriteObject(data, PreferencesFile, others + FieldsOf(preferences));
	}

	method ClearPreferences(data: string) returns (r: Result<(), string>) {
		r := DeleteFile(data + "/" + PreferencesFile);
	}

	method DeleteFile(path: string) returns (r: Result<(), string>) {
		var deleted := Files.Delete(path);
		return if deleted.Failure? && !deleted.error.NotFound? then Failure(Files.Describe(deleted.error)) else Success(());
	}

	// ---------------------------------------------------------------- the passcode

	const LockFile := "network_passcode.json"
	const SaltLength := 16
	const KeyLength := 32

	function Derived(secret: seq<uint8>, purpose: string): string {
		Hex.OfBytes(Hash.HmacSha256(secret, Utf8.Encode(purpose)))
	}

	function LockOf(salt: seq<uint8>, hash: seq<uint8>, secret: seq<uint8>): Lock {
		Lock(salt, hash, secret, Derived(secret, "login"), Derived(secret, "qr"))
	}

	function BytesAt(fields: Fields, name: string, length: nat): Option<seq<uint8>> {
		match Json.Get(fields, name)
		case Some(String(text)) =>
			var bytes := Base64.ToBytes(text);
			if bytes.Success? && |bytes.value| == length then Some(bytes.value) else None
		case _ => None
	}

	// Without a usable file there is no passcode. When there is a file all the same, the user has to know.
	method ReadLock(data: string) returns (lock: Option<Lock>, wasDamaged: bool) {
		var isThere := Files.Exists(data + "/" + LockFile);
		if !isThere { return None, false; }
		var fields := ReadObject(data + "/" + LockFile);
		if fields.Success? {
			var salt := BytesAt(fields.value, "salt", SaltLength);
			var hash := BytesAt(fields.value, "hash", KeyLength);
			var secret := BytesAt(fields.value, "secret", KeyLength);
			if salt.Some? && hash.Some? && secret.Some? { return Some(LockOf(salt.value, hash.value, secret.value)), false; }
		}
		return None, true;
	}

	method WriteLock(data: string, lock: Option<Lock>) returns (r: Result<(), string>) {
		match lock
		case None => r := DeleteFile(data + "/" + LockFile);
		case Some(lock) =>
			r := WriteObject(data, LockFile, [
				("hash", Json.String(Base64.OfBytes(lock.hash))),
				("salt", Json.String(Base64.OfBytes(lock.salt))),
				("secret", Json.String(Base64.OfBytes(lock.secret)))]);
	}
}
