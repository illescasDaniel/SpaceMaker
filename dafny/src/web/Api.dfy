// The routes that answer with one piece of JSON or one page. What is sent or received in pieces is in Web.Streams.
module Web.Api {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Plus.Http.Message
	import Plus.Files
	import Plus.Format
	import Plus.Http.Cookies
	import Plus.Http.Server
	import Plus.Json
	import Plus.Path
	import Plus.Text
	import Plus.Utf8
	import Adapters.Disk
	import Adapters.Host
	import Application.Access
	import Application.Engine
	import Application.Library
	import Application.Screens
	import Application.Transfers
	import opened Application.Problems
	import opened Application.State
	import Domain.DevicePaths
	import Domain.Jobs
	import Domain.Sharing
	import Answers
	import Guard
	import Pages
	import Snapshot

	// ---------------------------------------------------------------- reading a body

	function Strings(json: Json.Json): Result<seq<string>, Json.Error> { Json.AsList(json, Json.AsString) }

	// One text of the body, which has to be there.
	function TextOf(body: Json.Json, name: string): Result<string, Response> {
		match Json.Field(body, name, Json.AsString)
		case Success(text) => Success(text)
		case Failure(error) => Failure(Answers.Detail(422, Json.Describe(error)))
	}

	function PathsOf(body: Json.Json): Result<seq<string>, Response> {
		match Json.Field(body, "paths", Strings)
		case Success(paths) => Success(paths)
		case Failure(error) => Failure(Answers.Detail(422, Json.Describe(error)))
	}

	function ScreenOf(name: string): Option<Screen> {
		match name
		case "home" => Some(Home)
		case "photo_backup" => Some(PhotoBackup)
		case "usb_photo_backup" => Some(UsbPhotoBackup)
		case "usb_file_transfer" => Some(UsbFileTransfer)
		case "transfers" => Some(Transfers)
		case _ => None
	}

	function ConnectionOf(name: string): Option<Connection> {
		match name
		case "wifi" => Some(Wifi)
		case "adb" => Some(Adb)
		case "afc" => Some(Iphone)
		case _ => None
	}

	// The body of PUT /api/settings.
	function SettingsOf(body: Json.Json): Result<Screens.Request, string> {
		match SettingsFields(body)
		case Failure(error) => Failure(Json.Describe(error))
		case Success(fields) =>
			var (library, mode, connection, moves, phone) := fields.0;
			var (photoFolders, fileFolders, fileExtras, usbFolder) := fields.1;
			var method_ := ConnectionOf(connection.GetOr("wifi"));
			if method_.None? then Failure("unknown connection_method")
			else if mode !in [None, Some("easy"), Some("advanced")] then Failure("unknown ui_mode")
			else if moves !in [None, Some("copy"), Some("move")] then Failure("unknown transfer_mode")
			else Success(Screens.Request(library.GetOr(""), if mode.None? then None else Some(mode == Some("easy")), method_.value,
				moves == Some("move"), phone.GetOr(""), photoFolders, fileFolders, fileExtras, usbFolder))
	}

	type Texts = Option<string>
	type Lists = Option<seq<string>>

	function SettingsFields(body: Json.Json): Result<((Texts, Texts, Texts, Texts, Texts), (Lists, Lists, Lists, Texts)), Json.Error> {
		var library :- Json.OptionalField(body, "library_root", Json.AsString);
		var mode :- Json.OptionalField(body, "ui_mode", Json.AsString);
		var connection :- Json.OptionalField(body, "connection_method", Json.AsString);
		var moves :- Json.OptionalField(body, "transfer_mode", Json.AsString);
		var phone :- Json.OptionalField(body, "device_id", Json.AsString);
		var photoFolders :- Json.OptionalField(body, "source_folders", Strings);
		var fileFolders :- Json.OptionalField(body, "transfer_folders", Strings);
		var fileExtras :- Json.OptionalField(body, "transfer_extra_paths", Strings);
		var usbFolder :- Json.OptionalField(body, "usb_transfer_destination", Json.AsString);
		Success(((library, mode, connection, moves, phone), (photoFolders, fileFolders, fileExtras, usbFolder)))
	}

	// ---------------------------------------------------------------- the handler

	const TenYears := 10 * 365 * 24 * 3600

	class Handler extends Server.Handler {
		const engine: Engine.Engine
		const pages: Pages.Pages
		const port: nat
		const isOpen: bool              // whether the network can reach the port

		constructor (engine: Engine.Engine, pages: Pages.Pages, port: nat, isOpen: bool) {
			this.engine, this.pages, this.port, this.isOpen := engine, pages, port, isOpen;
		}

		method Handle(request: Request) returns (response: Response)
			decreases *
		{
			var app := engine.Now();
			var refusal := Guard.Refusal(app, pages, port, request);
			if refusal.Some? { response := refusal.value; }
			else {
				match request.verb {
					case GET | HEAD => response := Get(app, request);
					case POST => response := Post(request);
					case PUT => response := Put(request);
					case DELETE => response := Delete(request);
					case _ => response := Answers.Detail(405, "Method Not Allowed");
				}
			}
			response := Guard.WithHeaders(request, response);
		}

		// ------------------------------------------------ GET

		method Get(app: App, request: Request) returns (response: Response)
			decreases *
		{
			var isDesktop := Guard.IsDesktop(request);
			var token := request.Parameter("t").GetOr("");
			match request.path {
				case "/" => return if isDesktop then pages.desktop else pages.Page("mobile_remote.html");
				case "/upload" => return pages.Page(if IsUploadToken(app, token) then "upload.html" else "upload-ended.html");
				case "/upload/ended" => return pages.Page("upload-ended.html");
				case "/transfer" => return pages.Page(if IsSharing(app, token) then "transfer.html" else "upload-ended.html");
				case "/favicon.ico" => return pages.Page("favicon.png");
				case "/api/settings" => response := State();
				case "/api/server-info" => response := ServerInfo(app);
				case "/api/defaults" => response := Defaults();
				case "/api/library/counts" =>
					var counts := Snapshot.Count(app.settings.library);
					return JsonResponse(200, Snapshot.CountsJson(counts));
				case "/api/gallery/qr.svg" =>
					var host := Disk.LanAddress();
					response := Answers.QrCode(Snapshot.Link(app, host, port, "/gallery"));
				case "/api/extract/upload-qr.svg" =>
					if !IsUploadToken(app, token) { return Answers.Detail(404, "upload session not active"); }
					var host := Disk.LanAddress();
					response := Answers.QrCode(Snapshot.Link(app, host, port, "/upload?t=" + token));
				case "/api/transfer/qr.svg" =>
					if !IsSharing(app, token) { return Answers.Detail(404, "transfer session not active"); }
					var host := Disk.LanAddress();
					response := Answers.QrCode(Snapshot.SharingLink(app, host, port));
				case "/api/upload/session" => return UploadSession(app, token);
				case "/api/transfer/session" => response := TransferSession(app, token, isDesktop);
				case "/api/transfer/text" => response := Message(app, request, token);
				case "/api/devices" => response := Devices(request);
				case "/api/network-passcode" => return PasscodeStatus(app);
				case "/json/version" =>
					return JsonResponse(200, Json.Object([("Browser", Json.String("SpaceMaker")), ("Protocol-Version", Json.String("1.3"))]));
				case "/json/list" => return JsonResponse(200, Json.Array([]));
				case path =>
					if Text.StartsWith(path, "/api/legal/") { return Legal(path[|"/api/legal/"|..]); }
					if path == "/gallery" || Text.StartsWith(path, "/gallery/item/") { return pages.desktop; }
					return pages.File(path);
			}
		}

		method State() returns (response: Response) {
			var app := engine.Now();
			var state := engine.painter.Paint(app);
			return JsonResponse(200, state);
		}

		method StateOr(r: Result<(), Problem>) returns (response: Response) {
			if r.Failure? { return Answers.Refusal(r.error); }
			response := State();
		}

		method ServerInfo(app: App) returns (response: Response) {
			var host := Disk.LanAddress();
			var isReachable := isOpen && host != "127.0.0.1";
			return JsonResponse(200, Json.Object([
				("host", Json.String(host)), ("port", Json.OfInt(port)),
				("gallery_url", Json.String(Snapshot.Link(app, host, port, "/gallery"))),
				("qr_url", Json.String("/api/gallery/qr.svg")),
				("lan_listening", Json.Bool(isOpen)), ("lan_reachable", Json.Bool(isReachable)),
				// Nobody asks the firewall here. The pages show nothing for a message that is empty.
				("firewall", Json.Object([("backend", Json.String("unknown")), ("active", Json.Bool(false)), ("port_open", Json.Null),
					("lan_connect_ok", Json.Null), ("message", Json.String(""))]))]));
		}

		method Defaults() returns (response: Response) {
			return JsonResponse(200, Json.Object([
				("default_library_root", Json.String(engine.places.defaultLibrary)),
				("pictures_directory", Json.String(engine.places.pictures)),
				("documents_receive_root", Json.String(engine.places.receive))]));
		}

		function Legal(name: string): Response {
			if name !in pages.legal then Answers.Detail(404, "unknown legal document")
			else JsonResponse(200, Json.Object([("id", Json.String(name)), ("markdown", Json.String(pages.legal[name]))]))
		}

		function UploadSession(app: App, token: string): Response {
			var isActive := IsUploadToken(app, token);
			JsonResponse(200, Json.Object([("active", Json.Bool(isActive)),
				("accepts_uploads", Json.Bool(isActive && AcceptsUploads(app))),
				("phase", Json.String(if isActive then Jobs.PhaseName(app.photos.phase) else "ended")),
				("files_sent", Json.OfInt(if isActive then app.photos.completed else 0))]))
		}

		method TransferSession(app: App, token: string, isDesktop: bool) returns (response: Response) {
			if !IsSharing(app, token) {
				return JsonResponse(200, Json.Object([("active", Json.Bool(false)), ("uploads_allowed", Json.Bool(false)), ("files", Json.Array([]))]));
			}
			var rows := Snapshot.Rows(app, isDesktop, engine.places.home);
			return JsonResponse(200, Json.Object([("active", Json.Bool(true)), ("uploads_allowed", Json.Bool(app.preferences.phonesMayUpload)),
				("files", rows)]));
		}

		method Message(app: App, request: Request, token: string) returns (response: Response) {
			if !Guard.IsDesktop(request) && !IsSharing(app, token) { return Answers.Refusal(SessionEnded); }
			var text := Transfers.ReadText(engine, request.Parameter("file_id").GetOr(""));
			if text.Failure? { return Answers.Refusal(text.error); }
			return BytesResponse(200, "text/plain; charset=utf-8", text.value).WithHeader("X-Content-Type-Options", "nosniff");
		}

		method Devices(request: Request) returns (response: Response) {
			var connection := ConnectionOf(request.Parameter("connection_method").GetOr("wifi"));
			if connection.None? { return Answers.Detail(422, "unknown connection_method"); }
			var phones := Screens.Phones(engine, connection.value);
			if phones.Failure? { return Answers.Refusal(phones.error); }
			return JsonResponse(200, Json.EncodeItems(phones.value, (phone: Phone) =>
				Json.Object([("device_id", Json.String(phone.id)), ("label", Json.String(phone.name))])));
		}

		function PasscodeStatus(app: App): Response {
			JsonResponse(200, Json.Object([("enabled", Json.Bool(app.security.lock.Some?)), ("corrupt_warning", Json.Bool(app.security.wasDamaged))]))
		}

		// ------------------------------------------------ POST without a body

		method Post(request: Request) returns (response: Response)
			decreases *
		{
			match request.path {
				case "/api/module/home" =>
					var r := Screens.Go(engine, Home);
					response := StateOr(r);
				case "/api/easy/bootstrap" =>
					var r := Screens.StartThePhotos(engine);
					response := StateOr(r);
				case "/api/preferences/clear" =>
					var r := engine.ClearPreferences();
					response := StateOr(r.MapFailure((text: string) => Broken(text)));
				case "/api/browser-cache/clear" => return JsonResponse(200, Json.Object([("cleared", Json.Bool(true))]));
				case "/api/library/reset" => return Answers.Detail(501, "the library cannot be reset in this version");
				case "/api/extract/start" =>
					var r := Screens.StartThePhotos(engine);
					response := StateOr(r);
				case "/api/extract/pause" => Screens.PauseJob(engine, Photos); response := State();
				case "/api/extract/resume" => Screens.ResumeJob(engine, Photos); response := State();
				case "/api/extract/stop" => Screens.StopJob(engine, Photos); response := State();
				case "/api/usb-transfer/start" =>
					var r := Screens.StartTheFiles(engine);
					response := StateOr(r);
				case "/api/usb-transfer/pause" => Screens.PauseJob(engine, Which.Files); response := State();
				case "/api/usb-transfer/resume" => Screens.ResumeJob(engine, Which.Files); response := State();
				case "/api/usb-transfer/stop" => Screens.StopJob(engine, Which.Files); response := State();
				case "/api/usb-transfer/open-folder" =>
					var folder := Screens.UsbFolder(engine);
					response := Show(folder, engine.places.documents);
				case "/api/documents/open-folder" => response := Show(engine.places.receive, engine.places.documents);
				case "/api/transfer/save-all" =>
					var path := Transfers.SaveAll(engine);
					return SavedAt(path);
				case "/api/transfer/open-folder" =>
					var r := Transfers.OpenSaveFolder(engine);
					return Answers.DoneOr(r);
				case "/api/transfer/save-waiting" =>
					Transfers.SaveWaiting(engine);
					return Answers.Done;
				case _ => response := PostBody(request);
			}
		}

		method Show(folder: string, otherwise: string) returns (response: Response) {
			var isThere := Files.IsDirectory(folder);
			var isShown := Host.Open(if isThere then folder else otherwise);
			return if isShown then Answers.Done else Answers.Detail(500, "Could not open the folder");
		}

		function SavedAt(path: Result<string, Problem>): Response {
			match path
			case Failure(problem) => Answers.Refusal(problem)
			case Success(path) => JsonResponse(200, Json.Object([("saved_path", Json.String(path)),
				("saved_name", Json.String(Path.FileName(path))),
				("saved_path_display", Json.String(Host.Display(path, engine.places.home)))]))
		}

		// ------------------------------------------------ POST with a body

		method PostBody(request: Request) returns (response: Response)
			decreases *
		{
			var read := request.BodyJson(Json.AsObject);
			var body := Json.Object(read.GetOr([]));
			if read.Failure? && !IsPostPath(request.path) { return Answers.Detail(404, "Not Found"); }
			if read.Failure? { return Answers.Detail(422, "the body is not a JSON object"); }
			match request.path {
				case "/api/unlock" => response := Unlock(request.client, body);
				case "/api/module/enter" =>
					var name := TextOf(body, "module");
					if name.Failure? { return name.error; }
					var screen := ScreenOf(name.value);
					if screen.None? { return Answers.Detail(422, "unknown module"); }
					var r := Screens.Go(engine, screen.value);
					response := StateOr(r);
				case "/api/extract/extras" =>
					var paths := PathsOf(body);
					if paths.Failure? { return paths.error; }
					engine.Set((app: App) => WithPhotoExtras(app, paths.value));
					response := State();
				case "/api/usb-transfer/extras" =>
					var paths := PathsOf(body);
					if paths.Failure? { return paths.error; }
					engine.Set((app: App) => WithFileExtras(app, paths.value));
					response := State();
				case "/api/library/open-folder" => response := ShowBucket(body);
				case "/api/transfer/add" =>
					var paths := PathsOf(body);
					if paths.Failure? { return paths.error; }
					var r := Transfers.AddPaths(engine, paths.value);
					response := StateOr(r);
				case "/api/transfer/upload-policy" =>
					var policy := TextOf(body, "policy");
					if policy.Failure? || policy.value !in ["pc_only", "anyone_with_qr"] { return Answers.Detail(400, "invalid policy"); }
					var r := Transfers.SetPolicy(engine, policy.value == "anyone_with_qr");
					response := StateOr(r);
				case "/api/transfer/text" =>
					var allowed := Transfers.MaySend(engine, request.Parameter("t").GetOr(""));
					if allowed.Failure? { return Answers.Refusal(allowed.error); }
					response := AddText(body, Sharing.Phone);
				case "/api/transfer/add-text" => response := AddText(body, Sharing.Pc);
				case _ => response := PostItem(request.path, body);
			}
		}

		// So that a wrong path is a 404, whatever its body is.
		static predicate IsPostPath(path: string) {
			path in ["/api/unlock", "/api/module/enter", "/api/extract/extras", "/api/usb-transfer/extras", "/api/library/open-folder",
				"/api/transfer/add", "/api/transfer/upload-policy", "/api/transfer/text", "/api/transfer/add-text",
				"/api/transfer/save", "/api/transfer/retry", "/api/transfer/remove", "/api/transfer/open-file", "/api/transfer/cancel-save"]
		}

		// Those that are about one item of the transfers.
		method PostItem(path: string, body: Json.Json) returns (response: Response)
			decreases *
		{
			if !IsPostPath(path) { return Answers.Detail(404, "Not Found"); }
			var id := TextOf(body, "file_id");
			if id.Failure? { return id.error; }
			if id.value == "" { return Answers.Refusal(Wrong(NoId)); }
			match path {
				case "/api/transfer/save" =>
					var saved := Transfers.Save(engine, id.value);
					return SavedAt(saved);
				case "/api/transfer/retry" =>
					var r := Transfers.Retry(engine, id.value);
					response := StateOr(r);
				case "/api/transfer/remove" =>
					var r := Transfers.Remove(engine, id.value);
					response := StateOr(r);
				case "/api/transfer/open-file" =>
					var r := Transfers.OpenSaved(engine, id.value);
					return Answers.DoneOr(r);
				case "/api/transfer/cancel-save" =>
					Transfers.Cancel(engine, id.value);
					return Answers.Done;
				case _ => return Answers.Detail(404, "Not Found");
			}
		}

		method Unlock(client: string, body: Json.Json) returns (response: Response) {
			var token, passcode := Json.OptionalField(body, "token", Json.AsString), Json.OptionalField(body, "passcode", Json.AsString);
			if token.Failure? || passcode.Failure? { return Answers.Detail(422, "passcode and token are texts"); }
			var guess := if token.value.GetOr("") != "" then Access.ByLink(token.value.value) else Access.ByPasscode(passcode.value.GetOr(""));
			var outcome := Access.Unlock(engine, client, guess);
			match outcome {
				case Unlocked(None) => return Answers.Done;
				case Unlocked(Some(login)) =>
					return Cookies.SetCookie(Answers.Done,
						Cookies.Cookie(Guard.LoginCookie, login, secure := false, sameSite := Cookies.Strict).For(TenYears));
				case NotRight => return Answers.Detail(401, "wrong-passcode");
				case LockedOut(seconds) =>
					return JsonResponse(429, Json.Object([("detail", Json.String("locked-out")), ("retry_after_seconds", Json.OfInt(seconds))]))
						.WithHeader("Retry-After", Format.Nat(seconds));
			}
		}

		method ShowBucket(body: Json.Json) returns (response: Response) {
			var bucket := TextOf(body, "bucket");
			if bucket.Failure? { return bucket.error; }
			var name := Text.ToLowerAscii(Text.Trim(bucket.value));
			if name !in ["error", "invalid"] { return Answers.Detail(400, "unknown bucket"); }
			var app := engine.Now();
			if app.settings.library == "" { return Answers.Detail(400, "library not configured"); }
			var folder := app.settings.library + "/" + name;
			var _ := Files.CreateDirectory(folder);
			response := Show(folder, folder);
		}

		method AddText(body: Json.Json, origin: Sharing.Origin) returns (response: Response)
			decreases *
		{
			var text := TextOf(body, "text");
			if text.Failure? { return text.error; }
			var added := Transfers.AddText(engine, text.value, origin);
			if added.Failure? { return Answers.Refusal(added.error); }
			var (item, isNew) := added.value;
			return JsonResponse(200, Json.Object([("status", Json.String(if isNew then "added" else "skipped_duplicate")),
				("id", Json.String(item.id)), ("name", Json.String(item.name))]));
		}

		// ------------------------------------------------ PUT and DELETE

		method Put(request: Request) returns (response: Response)
			decreases *
		{
			if request.path !in ["/api/settings", "/api/network-passcode", "/api/transfer/save-settings"] {
				return Answers.Detail(404, "Not Found");
			}
			var read := request.BodyJson(Json.AsObject);
			if read.Failure? { return Answers.Detail(422, "the body is not a JSON object"); }
			var body := Json.Object(read.value);
			match request.path {
				case "/api/settings" =>
					var wanted := SettingsOf(body);
					if wanted.Failure? { return Answers.Detail(422, wanted.error); }
					var r := Screens.ChangeSettings(engine, wanted.value);
					response := StateOr(r);
				case "/api/network-passcode" =>
					var passcode := TextOf(body, "passcode");
					if passcode.Failure? { return passcode.error; }
					var r := Access.SetPasscode(engine, passcode.value);
					response := PasscodeOr(r);
				case _ =>
					var folder, autoSave := Json.OptionalField(body, "folder", Json.AsString), Json.OptionalField(body, "auto_download", Json.AsBool);
					if folder.Failure? || autoSave.Failure? { return Answers.Detail(422, "folder is a text, auto_download true or false"); }
					var r := Transfers.ChangeSaving(engine, folder.value, autoSave.value);
					return Answers.DoneOr(r);
			}
		}

		method PasscodeOr(r: Result<(), Problem>) returns (response: Response) {
			if r.Failure? { return Answers.Refusal(r.error); }
			var app := engine.Now();
			return PasscodeStatus(app);
		}

		method Delete(request: Request) returns (response: Response)
			decreases *
		{
			match request.path {
				case "/api/extract/extras" =>
					engine.Set((app: App) => WithPhotoExtras(app, []));
					response := State();
				case "/api/usb-transfer/extras" =>
					engine.Set((app: App) => WithFileExtras(app, []));
					response := State();
				case "/api/network-passcode" =>
					var r := Access.ClearPasscode(engine);
					response := PasscodeOr(r);
				case _ => return Answers.Detail(404, "Not Found");
			}
		}
	}
}
