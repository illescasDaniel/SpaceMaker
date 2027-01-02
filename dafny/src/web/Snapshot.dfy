// The state as the pages read it, in the names of the Python program. What this port does not do is there with the values
// of something that is not going on.
module Web.Snapshot {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Buffers
	import Plus.Files
	import Plus.Format
	import Plus.Json
	import Adapters.Host
	import Application.Engine
	import Application.Library
	import Application.Transfers
	import opened Application.State
	import opened Domain.Jobs
	import opened Domain.Kept
	import Domain.Sharing
	import opened Answers

	function Object(fields: seq<(string, Json.Json)>): Json.Json { Json.Object(fields) }

	// ---------------------------------------------------------------- links

	// With a passcode, the link brings the login along: it is in the part that browsers do not send.
	function Link(app: App, host: string, port: nat, path: string): string {
		"http://" + host + ":" + Format.Nat(port) + path
		+ (match app.security.lock case Some(lock) => "#k=" + lock.link case None => "")
	}

	function UploadLink(app: App, host: string, port: nat): Option<string> {
		if app.uploadToken.Some? && app.photos.IsActive() then Some(Link(app, host, port, "/upload?t=" + app.uploadToken.value)) else None
	}

	function SharingLink(app: App, host: string, port: nat): string { Link(app, host, port, "/transfer?t=" + SharingToken(app)) }

	// ---------------------------------------------------------------- jobs

	function JobJson(job: Job): Json.Json {
		Object([("phase", Str(PhaseName(job.phase))), ("progress", Object([
			("completed", Number(job.completed)), ("total", Number(job.total)), ("percent", Number(job.Percent()))]))])
	}

	function Controls(job: Job, mayStart: bool): Json.Json {
		Object([("start", Flag(mayStart && !job.IsActive())), ("pause", Flag(job.phase.Running?)),
			("resume", Flag(job.phase.Paused?)), ("stop", Flag(job.IsActive()))])
	}

	function ScreenName(screen: Screen): string {
		match screen
		case Home => "home"
		case PhotoBackup => "photo_backup"
		case UsbPhotoBackup => "usb_photo_backup"
		case UsbFileTransfer => "usb_file_transfer"
		case Transfers => "transfers"
	}

	function ConnectionName(connection: Connection): string {
		match connection case Wifi => "wifi" case Adb => "adb" case Iphone => "afc"
	}

	// ---------------------------------------------------------------- items

	const Gigabyte := 1024 * 1024 * 1024
	const Megabyte := 1024 * 1024

	function About(bytes: nat): string {
		if bytes >= Gigabyte then Format.Decimal((bytes * 10 + Gigabyte / 2) / Gigabyte, 1) + " GB"
		else Format.Nat(if bytes < Megabyte then 1 else (bytes + Megabyte / 2) / Megabyte) + " MB"
	}

	function KindName(kind: Sharing.Kind): string {
		match kind case File => "file" case Message(_, _) => "text" case FolderZip(_, _, _, _, _) => "folder_zip"
	}

	function Failure(name: string): seq<(string, Json.Json)> { [("failure", Str(name))] }

	function WhyNoZip(failure: Sharing.Failure): (string, string) {
		match failure
		case ZipFailed => ("zip_failed", "A file in the folder could not be read")
		case NoSpace(needed) => ("no_space", "Not enough free disk space for the zip (needs about " + About(needed) + ")")
	}

	// What is wrong with an item. The reason is for the PC only.
	function StateOf(item: Sharing.Item, isThere: bool, building: Option<Sharing.Building>, forPc: bool): seq<(string, Json.Json)> {
		if item.IsPreparing() then
			var (done, total) := if building.Some? && building.value.id == item.id then (building.value.done, building.value.total) else (0, 0);
			[("state", Str("preparing")), ("progress", Object([("done", Number(done)), ("total", Number(total))]))]
		else if item.IsBroken() then
			var (name, detail) := WhyNoZip(item.kind.build.failure);
			[("state", Str("failed"))] + Failure(name) + (if forPc then [("failure_detail", Str(detail))] else [])
		else if !isThere then [("state", Str("unavailable"))] + Failure("source_missing")
		else [("state", Str("ready"))]
	}

	// Where something of the PC is: only the PC may know.
	function SourceOf(item: Sharing.Item, home: string): seq<(string, Json.Json)> {
		if !item.origin.Pc? then []
		else if item.kind.FolderZip? && item.kind.isShared then
			[("source_display", Str(Host.Display(item.kind.folder, home))),
				("file_count", Number(item.kind.files)), ("total_bytes", Number(item.kind.bytes))]
		else if !item.owned then [("source_display", Str(Host.Display(item.source, home)))]
		else []
	}

	function Row(item: Sharing.Item, isThere: bool, building: Option<Sharing.Building>, forPc: bool, home: string): Json.Json {
		Object([
			("id", Str(item.id)),
			("name", Str(item.name)),
			("kind", Str(KindName(item.kind))),
			("origin", Str(if item.origin.Pc? then "pc" else "phone")),
			("origin_label", Str(if item.origin.Pc? then "PC" else "Phone")),
			("download_name", Str(item.name))]
			+ StateOf(item, isThere, building, forPc)
			+ (if forPc then SourceOf(item, home) else [])
			+ (if item.kind.Message? then [("preview", Str(item.kind.preview)), ("truncated", Flag(item.kind.isCut))] else []))
	}

	method Rows(app: App, forPc: bool, home: string) returns (rows: Json.Json) {
		if app.sharing.session.None? { return Json.Array([]); }
		var items := app.sharing.session.value.items;
		var count := Buffers.Size(items);
		var made := new Buffers.Buffer<Json.Json>();
		for i: uint32 := 0 to count
			invariant made.Valid() && fresh(made.Own())
		{
			var isThere := Transfers.IsThere(items[i]);
			made.Put(Row(items[i], isThere, app.sharing.building, forPc, home));
		}
		var all := made.Contents();
		return Json.Array(all);
	}

	// ---------------------------------------------------------------- saves

	function SaveRow(save: Sharing.Save, isSaved: bool): Json.Json {
		var (state, done, total, failure) :=
			match save
			case Saving(done, total, _) => ("saving", done, total, Json.Null)
			case Saved(_, total) => ("saved", total, total, Json.Null)
			case SaveFailed(why, total) => ("failed", 0, total, FailureName(why))
			case Cancelled(_, total) => ("cancelled", 0, total, Json.Null)
			case _ => ("queued", 0, 0, Json.Null);
		Object([("state", Str(state)), ("bytes_done", Number(done)), ("bytes_total", Number(total)),
			("failure", failure), ("saved", Flag(isSaved))])
	}

	method Saves(app: App, folder: string) returns (saves: Json.Json) {
		var waiting := new Buffers.Buffer<Json.Json>();
		var rows := new Buffers.Buffer<(string, Json.Json)>();
		if app.sharing.session.Some? {
			var items := app.sharing.session.value.items;
			var count := Buffers.Size(items);
			for i: uint32 := 0 to count
				invariant waiting.Valid() && fresh(waiting.Own()) && rows.Valid() && fresh(rows.Own())
			{
				if Sharing.IsWaiting(items[i]) { waiting.Put(Str(items[i].id)); }
				if !items[i].save.NotSaved? && !items[i].save.Waiting? {
					var path := Transfers.SavedPath(items[i], folder);
					rows.Put((items[i].id, SaveRow(items[i].save, path.Some?)));
				}
			}
		}
		var allWaiting := waiting.Contents();
		var allRows := rows.Contents();
		return Object([("folder", Str(folder)), ("auto_download", Flag(app.preferences.autoSave)),
			("waiting", Json.Array(allWaiting)), ("items", Object(allRows))]);
	}

	// ---------------------------------------------------------------- the library

	datatype Counts = Counts(originals: nat, processed: nat, error: nat, invalid: nat, errorImages: nat, invalidImages: nat)

	// The same as in domain/media.py, without a dot.
	const ImageExtensions: seq<string> := ["arw", "avif", "cr2", "cr3", "dng", "heic", "heif", "jpeg", "jpg", "jxl", "nef", "nrw", "orf", "pef", "png", "raf", "rw2", "sr2", "srf", "srw", "tiff", "webp"]
	const SkippedFolders: seq<string> := [".thumbs", "thumbs", ".thumbnails"]

	method Count(library: string) returns (counts: Counts) {
		if library == "" { return Counts(0, 0, 0, 0, 0, 0); }
		var originals := Measure(Library.Originals(library));
		var processed := Measure(Library.Processed(library));
		var error := Measure(library + "/error");
		var invalid := Measure(library + "/invalid");
		return Counts(originals.files, processed.files, error.files, invalid.files, error.matching, invalid.matching);
	}

	// Nothing, when there is no such folder.
	method Measure(folder: string) returns (measured: Files.Measured) {
		var found := Files.Measure(folder, ImageExtensions, SkippedFolders);
		return found.GetOr(Files.Measured(0, 0, 0, 0));
	}

	const Deepest: nat := 100               // folders inside of folders that are looked into

	// Whether there is a file in a folder or below it, as Files.Measure counts them: links are not followed. It stops at the
	// first file, and reads no folder that it does not need: the folder with everything that a phone had is large.
	method HasFile(folder: string, depth: nat := Deepest) returns (has: bool)
		decreases depth
	{
		var listed := Files.List(folder);
		if listed.Failure? { return false; }
		var names := listed.value;
		var folders := new Buffers.Buffer<string>();
		for i := 0 to |names|
			invariant folders.Valid() && fresh(folders.Own())
		{
			var about := Files.About(folder + "/" + names[i]);
			if about.Success? && about.value.link.None? {
				if !about.value.isDirectory && !about.value.isOther { return true; }
				if about.value.isDirectory { folders.Put(folder + "/" + names[i]); }
			}
		}
		if depth == 0 { return false; }
		var inside := folders.Contents();
		for i := 0 to |inside| {
			has := HasFile(inside[i], depth - 1);
			if has { return true; }
		}
		return false;
	}

	function CountsJson(counts: Counts): Json.Json {
		Object([("originals", Number(counts.originals)), ("processed", Number(counts.processed)),
			("error", Number(counts.error)), ("invalid", Number(counts.invalid))])
	}

	function Gallery(processed: nat): Json.Json {
		if processed == 0 then
			Object([("phase", Str("not_started")), ("status_text", Str("Not started")), ("percent", Number(0)), ("enabled", Flag(false))])
		else
			Object([("phase", Str("completed")), ("percent", Number(100)), ("enabled", Flag(true)),
				("status_text", Str("Ready: " + Format.Nat(processed) + (if processed == 1 then " file" else " files")))])
	}

	// ---------------------------------------------------------------- all of it

	class Painter extends Engine.Painter {
		const places: Host.Places
		const port: nat
		const shellVersion: string

		constructor (places: Host.Places, port: nat, shellVersion: string) {
			this.places, this.port, this.shellVersion := places, port, shellVersion;
		}

		method Paint(app: App) returns (json: Json.Json) {
			var host := Host.Address();
			var counts := Count(app.settings.library);
			var items := Rows(app, true, places.home);
			var saves := Saves(app, app.preferences.saveFolder.GetOr(places.receive));
			var showsFolder := HasCopied(app);
			if !showsFolder { showsFolder := HasFile(UsbFolder(app)); }
			return Json.Object(
				SettingsPart(app) + JobsPart(app, counts) + SessionsPart(app, host, items, saves) + UsbPart(app, showsFolder) + StaticPart());
		}

		// Whether the last file transfer brought something.
		static predicate HasCopied(app: App) { (app.files.phase.Done? || app.files.phase.Stopped?) && app.files.completed > 0 }

		function UsbFolder(app: App): string { app.preferences.usbFolder.GetOr(places.receive) }

		function SettingsPart(app: App): seq<(string, Json.Json)> {
			var s := app.settings;
			var library := if s.library == "" then places.defaultLibrary else s.library;
			[("library_root", Str(s.library)),
				("library_root_display", Str(Host.DisplayFolder(library, places.home))),
				("active_module", Str(ScreenName(s.screen))),
				("ui_mode", Str(if s.isEasy then "easy" else "advanced")),
				("connection_method", Str(ConnectionName(s.connection))),
				("transfer_mode", Str(if s.moves then "move" else "copy")),
				("device_id", Str(if s.phone.Some? then s.phone.value.id else "")),
				("device_label", Str(if s.phone.Some? then s.phone.value.name else "")),
				("source_folders", Texts(s.photoFolders)),
				("extract_extra_paths", Texts(s.photoExtras)),
				("transfer_folders", Texts(s.fileFolders)),
				("transfer_extra_paths", Texts(s.fileExtras)),
				("last_error", Str(app.lastError))]
		}

		function JobsPart(app: App, counts: Counts): seq<(string, Json.Json)> {
			var s := app.settings;
			var hasPhone := s.phone.Some? && (|s.photoFolders| > 0 || |s.photoExtras| > 0);
			[("extract", JobJson(app.photos)),
				("extract_stopping", Flag(app.photos.IsStopping())),
				("extract_controls", Controls(app.photos, s.library != "" && (s.connection.Wifi? || hasPhone))),
				("usb_transfer", JobJson(app.files)),
				("usb_transfer_actions", Controls(app.files, s.phone.Some? && (|s.fileFolders| > 0 || |s.fileExtras| > 0))),
				("convert", JobJson(Fresh)),
				("convert_controls", Object([("start", Flag(false)), ("stop", Flag(false))])),
				("can_start_convert", Flag(false)),
				("originals_count", Number(counts.originals)),
				("library_counts", CountsJson(counts)),
				("image_import_issues", Object([("errors", Number(counts.errorImages)), ("invalid", Number(counts.invalidImages))])),
				("visualize", Gallery(counts.processed))]
		}

		function SessionsPart(app: App, host: string, items: Json.Json, saves: Json.Json): seq<(string, Json.Json)> {
			var upload := UploadLink(app, host, port);
			[("wifi_upload", Object([("active", Flag(upload.Some?)), ("upload_url", Str(upload.GetOr(""))),
					("qr_url", Str(if upload.Some? then "/api/extract/upload-qr.svg?t=" + app.uploadToken.GetOr("") else ""))])),
				("transfers_session", SessionJson(app, host, items)),
				("transfer_save", saves),
				("transfer_upload_policy", Str(if app.preferences.phonesMayUpload then "anyone_with_qr" else "pc_only"))]
		}

		function SessionJson(app: App, host: string, items: Json.Json): Json.Json {
			if app.sharing.session.None? then
				Object([("active", Flag(false)), ("page_url", Str("")), ("qr_url", Str("")), ("item_count", Number(0)), ("items", items)])
			else
				Object([("active", Flag(true)),
					("page_url", Str(SharingLink(app, host, port))),
					("qr_url", Str("/api/transfer/qr.svg?t=" + SharingToken(app))),
					("item_count", Number(|app.sharing.session.value.items|)),
					("uploads_allowed", Flag(app.preferences.phonesMayUpload)),
					("items", items)])
		}

		// `showsFolder`: something was copied, or there are files in the folder from before.
		function UsbPart(app: App, showsFolder: bool): seq<(string, Json.Json)> {
			var s, folder := app.settings, UsbFolder(app);
			var canBrowse := s.screen.UsbFileTransfer? && !s.connection.Wifi? && s.phone.Some?;
			var available := if canBrowse && s.foldersOnPhone.Some? then Texts(s.foldersOnPhone.value) else Json.Null;
			[("documents_receive_root", Str(places.receive)),
				("documents_receive_root_display", Str(Host.DisplayFolder(places.receive, places.home))),
				("usb_transfer_destination", Str(folder)),
				("usb_transfer_destination_display", Str(Host.Display(folder, places.home))),
				("usb_transfer_destination_default", Str(Host.Display(places.receive, places.home))),
				("usb_transfer_destination_custom", Flag(folder != places.receive)),
				("usb_transfer_show_open_folder", Flag(showsFolder)),
				("usb_transfer_iphone_limit", Flag(s.connection.Iphone?)),
				("usb_transfer_available_folders", available),
				("usb_transfer_browse", Object([("picker_available", Flag(canBrowse)), ("available_folders", available),
					("hint", Str(if s.screen.UsbFileTransfer? && !canBrowse then "Add more needs a connected, authorized device." else ""))]))]
		}

		// Converting, and the tools for it, are not in this port: they ask for nothing.
		function StaticPart(): seq<(string, Json.Json)> {
			[("video_friendly_export_available", Flag(false)),
				("video_friendly_export_needs_cpu", Flag(false)),
				("compress_media", Object([("enabled", Flag(false)), ("control_enabled", Flag(false)), ("tools_available", Flag(false))])),
				("managed_tools", Object([("tools_dir", Str(places.tools)), ("all_ready", Flag(true)), ("downloads_pending", Flag(false)),
					("setup_pending", Flag(false)), ("show_iphone_usb_hint", Flag(false)), ("summary_status", Str("ok")), ("summary_line", Str("")),
					("details_expanded", Flag(false)), ("package_manager_command", Json.Null), ("install_all_command", Json.Null),
					("tools", Json.Array([]))])),
				("managed_tools_dir", Str(places.tools)),
				("tools_ready", Flag(true)),
				("tools_downloads_pending", Flag(false)),
				("tools_setup_pending", Flag(false)),
				("missing_tools", Json.Array([])),
				("ui_shell_version", Str(shellVersion)),
				("app_version", Str("1.7.0")),
				("app_author", Str("Daniel Illescas Romero")),
				("app_contact", Str("contact@daniel-ir.eu"))]
		}
	}
}
