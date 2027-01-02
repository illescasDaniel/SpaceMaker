// The routes whose bodies are as large as files, and the WebSocket over which the pages of the desktop see the state.
module Web.Streams {
	import opened Std.Wrappers
	import opened Plus.Http.Message
	import Plus.Files
	import Plus.Http.Forms
	import Plus.Http.Router
	import Plus.Http.Server
	import Plus.Http.Transfer
	import Plus.Http.WebSocket
	import Plus.Json
	import Plus.Utf8
	import Application.Engine
	import Application.Library
	import Application.Transfers
	import opened Application.Problems
	import opened Application.State
	import Domain.DevicePaths
	import Domain.Names
	import Domain.Sharing
	import Answers
	import Guard
	import Pages
	import Ranges

	const MostFileBytes := 0x10_0000_0000_0000    // 4 PiB: the disk is the limit
	const MostFieldBytes := 64 * 1024

	function All(uploads: PhotoUploads, sends: TransferUploads, downloads: Downloads, news: News): seq<Server.Live> {
		[Server.Streaming(POST, "/api/upload", uploads, Some(MostFileBytes)),
			Server.Streaming(POST, "/api/transfer", sends, Some(MostFileBytes)),
			Server.Streaming(GET, "/api/transfer/download", downloads),
			Server.Streaming(GET, "/api/transfer/download-all", downloads),
			Server.Sockets("/ws", news)]
	}

	// What all of them know. Server calls these handlers without the ordinary one before them, so each asks here first.
	datatype Guarded = Guarded(pages: Pages.Pages, port: nat) {
		function Refusal(app: App, request: Request): Option<Response> {
			match Guard.Refusal(app, pages, port, request)
			case None => None
			case Some(response) => Some(Guard.WithHeaders(request, response))
		}
	}

	function NameOf(part: Forms.Part): string {
		var name := part.fileName.GetOr("");
		if name == "" then "upload.bin" else name
	}

	function Uploaded(count: nat, files: Json.Json): Response {
		JsonResponse(200, Json.Object([("uploaded", Json.OfInt(count)), ("files", files)]))
	}

	// The reason is for the log; the phone gets a short one.
	method NotStored(engine: Engine.Engine, error: Transfer.Error) returns (response: Response) {
		if error.NotSaved? {
			engine.log.Error("an upload could not be stored: " + Files.Describe(error.fileError));
			return Answers.Detail(500, "the file could not be stored");
		}
		return Transfer.Refusal(error);
	}

	// ---------------------------------------------------------------- photos over Wi-Fi

	class PhotoUploads extends Server.StreamHandler {
		const engine: Engine.Engine
		const guard: Guarded
		constructor (engine: Engine.Engine, guard: Guarded) { this.engine, this.guard := engine, guard; }

		method Handle(request: Request, parameters: Router.Parameters, stream: Server.Stream) returns (response: Option<Response>)
			decreases *
		{
			var app := engine.Now();
			var refusal := guard.Refusal(app, request);
			if refusal.Some? { return refusal; }
			var token := request.Parameter("t").GetOr("");
			if !IsUploadToken(app, token) { return Some(Answers.Refusal(Ended(UploadsEnded))); }
			if !AcceptsUploads(app) { return Some(Answers.Refusal(NotNow(UploadsNotNow))); }
			var form := Transfer.FormReader.Open(request, stream);
			if form.Failure? { return Some(Transfer.Refusal(form.error)); }
			var received := ReceiveAll(form.value, token);
			match received {
				case Failure(refused) => return Some(refused);
				case Success(names) =>
					if |names| == 0 { return Some(Answers.Detail(400, "no files")); }
					var files := Json.EncodeItems(names, (name: string) => Json.Object([("file", Json.String(name)), ("status", Json.String("ok"))]));
					return Some(Uploaded(|names|, files));
			}
		}

		method ReceiveAll(form: Transfer.FormReader, token: string) returns (r: Result<seq<string>, Response>)
			requires form.Valid()
			modifies form
			decreases *
		{
			var names: seq<string> := [];
			while true
				invariant form.Valid()
				decreases *
			{
				var part := form.NextPart();
				if part.Failure? { return Failure(Transfer.Refusal(part.error)); }
				if part.value.None? { return Success(names); }
				if part.value.value.IsFile() {
					var name := NameOf(part.value.value);
					var refused := ReceiveOne(form, token, name);
					if refused.Some? { return Failure(refused.value); }
					names := names + [name];
				}
			}
		}

		// The photo is received in full before it counts, so a phone that goes away in the middle holds nobody up.
		method ReceiveOne(form: Transfer.FormReader, token: string, name: string) returns (refusal: Option<Response>)
			requires form.Valid()
			modifies form
			ensures form.Valid()
			decreases *
		{
			var relative := DevicePaths.UploadPath(name);
			if relative.None? { return Some(Answers.Detail(400, "invalid upload path")); }
			var app := engine.Now();
			if !IsUploadToken(app, token) { return Some(Answers.Refusal(Ended(UploadsEnded))); }
			var incoming := Library.PrepareIncoming(app.settings.library);
			if incoming.Failure? { return Some(Answers.Detail(500, incoming.error)); }
			var temporary := incoming.value;
			var size := form.SaveTo(temporary, MostFileBytes);
			if size.Failure? {
				var response := NotStored(engine, size.error);
				return Some(response);
			}
			var begun := engine.Change((app: App) => UploadBegins(app, token));
			match begun {
				case Accepted(run, library, isEasy) =>
					var kept := Library.Keep(library, relative.value, temporary, size.value, isEasy);
					engine.Set((app: App) => UploadEnded(app, run, kept.Success?));
					if kept.Failure? { return Some(Answers.Detail(500, "the file could not be stored")); }
					return None;
				case UploadsOver | UploadsPaused =>
					var _ := Files.Delete(temporary);
					return Some(Answers.Refusal(if begun.UploadsOver? then Ended(UploadsEnded) else NotNow(UploadsNotNow)));
			}
		}
	}

	const UploadsEnded := "upload session ended"
	const UploadsNotNow := "upload session paused or stopped"

	// ---------------------------------------------------------------- files for the PC

	class TransferUploads extends Server.StreamHandler {
		const engine: Engine.Engine
		const guard: Guarded
		constructor (engine: Engine.Engine, guard: Guarded) { this.engine, this.guard := engine, guard; }

		method Handle(request: Request, parameters: Router.Parameters, stream: Server.Stream) returns (response: Option<Response>)
			decreases *
		{
			var app := engine.Now();
			var refusal := guard.Refusal(app, request);
			if refusal.Some? { return refusal; }
			var staging := Transfers.MaySend(engine, request.Parameter("t").GetOr(""));
			if staging.Failure? { return Some(Answers.Refusal(staging.error)); }
			var form := Transfer.FormReader.Open(request, stream);
			if form.Failure? { return Some(Transfer.Refusal(form.error)); }
			var items := ReceiveAll(form.value, staging.value);
			match items {
				case Failure(refused) => return Some(refused);
				case Success(items) =>
					if |items| == 0 { return Some(Answers.Detail(400, "no files")); }
					var files := Json.EncodeItems(items, (item: Sharing.Item) => Json.Object([("id", Json.String(item.id)), ("name", Json.String(item.name))]));
					return Some(Uploaded(|items|, files));
			}
		}

		// The fields come before the files, and say whether these are the files of one folder.
		method ReceiveAll(form: Transfer.FormReader, staging: string) returns (r: Result<seq<Sharing.Item>, Response>)
			requires form.Valid()
			modifies form
			decreases *
		{
			var items: seq<Sharing.Item> := [];
			var isFolder, folder := false, "";
			while true
				invariant form.Valid()
				decreases *
			{
				var next := form.NextPart();
				if next.Failure? { return Failure(Transfer.Refusal(next.error)); }
				if next.value.None? { return Success(items); }
				var part := next.value.value;
				if !part.IsFile() {
					var bytes := form.ReadAll(MostFieldBytes);
					if bytes.Failure? { return Failure(Transfer.Refusal(bytes.error)); }
					var text := Names.Strip(Utf8.DecodeAll(bytes.value));
					if part.name == "as_folder" { isFolder := text in ["1", "true", "yes"]; }
					if part.name == "folder_name" { folder := text; }
				} else if isFolder && folder != "" {
					var item := ReceiveFolder(form, staging, folder, part);
					if item.Failure? { return Failure(item.error); }
					return Success([item.value]);
				} else {
					var item := ReceiveFile(form, staging, NameOf(part));
					if item.Failure? { return Failure(item.error); }
					items := items + [item.value];
				}
			}
		}

		method ReceiveFile(form: Transfer.FormReader, staging: string, name: string) returns (r: Result<Sharing.Item, Response>)
			requires form.Valid()
			modifies form
			ensures form.Valid()
			decreases *
		{
			var id := Transfers.NewItemId(engine);
			var size := form.SaveTo(staging + "/" + id, MostFileBytes);
			if size.Failure? {
				var response := NotStaged(staging, size.error);
				return Failure(response);
			}
			var item := Transfers.Received(engine, staging, id, name);
			return item.MapFailure(Answers.Refusal);
		}

		// When the session ended meanwhile, its folder is gone, and that is no fault of the disk.
		method NotStaged(staging: string, error: Transfer.Error) returns (response: Response) {
			var app := engine.Now();
			if Staging(app) != Some(staging) { return Answers.Refusal(SessionEnded); }
			response := NotStored(engine, error);
		}

		// The rest of the form, as one folder. All of it or nothing.
		method ReceiveFolder(form: Transfer.FormReader, staging: string, folder: string, first: Forms.Part) returns (r: Result<Sharing.Item, Response>)
			requires form.Valid()
			modifies form
			decreases *
		{
			var id := Transfers.NewItemId(engine);
			var parts := Sharing.PartsOf(staging, id);
			var refused := ReceiveParts(form, staging, parts.Path(), folder, first);
			if refused.Some? {
				Transfers.Discard([parts]);
				return Failure(refused.value);
			}
			var item := Transfers.ReceivedFolder(engine, staging, id, folder);
			return item.MapFailure(Answers.Refusal);
		}

		method ReceiveParts(form: Transfer.FormReader, staging: string, target: string, folder: string, first: Forms.Part) returns (refusal: Option<Response>)
			requires form.Valid()
			modifies form
			decreases *
		{
			var part := first;
			while true
				invariant form.Valid()
				decreases *
			{
				if part.IsFile() {
					var relative := PathInFolder(NameOf(part), folder);
					if relative.None? { return Some(Answers.Detail(400, InvalidPath)); }
					var path := target + "/" + relative.value;
					// Two files for one place: none of them is dropped silently.
					var isTaken := Files.Exists(path);
					if isTaken { return Some(Answers.Detail(400, InvalidPath)); }
					var isMade := Library.MakeFolderOf(path);
					if !isMade {
						var response := NotStaged(staging, Transfer.NotSaved(Files.NotADirectory(path)));
						return Some(response);
					}
					var size := form.SaveTo(path, MostFileBytes);
					if size.Failure? {
						var response := NotStaged(staging, size.error);
						return Some(response);
					}
				}
				var next := form.NextPart();
				if next.Failure? { return Some(Transfer.Refusal(next.error)); }
				if next.value.None? { return None; }
				part := next.value.value;
			}
		}

		const InvalidPath := "invalid folder path"
	}

	// Browsers name the files of a folder "Folder/sub/file". The zip has the name of the folder already.
	function PathInFolder(raw: string, folder: string): (path: Option<string>)
		ensures path.Some? ==> DevicePaths.StaysInside(path.value)
	{
		match DevicePaths.UploadPath(raw)
		case None => None
		case Some(path) =>
			if |path| > |folder| + 1 && path[..|folder| + 1] == folder + "/" then DevicePaths.UploadPath(path[|folder| + 1..]) else Some(path)
	}

	// ---------------------------------------------------------------- files for the phones

	// Waiting for a zip ends when the phone goes away.
	class Waiting extends Transfers.Patient {
		const stream: Server.Stream
		constructor (stream: Server.Stream) { this.stream := stream; }
		method Wait(milliseconds: nat) returns (isThere: bool) { isThere := stream.Wait(milliseconds); }
	}

	class Downloads extends Server.StreamHandler {
		const engine: Engine.Engine
		const guard: Guarded
		constructor (engine: Engine.Engine, guard: Guarded) { this.engine, this.guard := engine, guard; }

		method Handle(request: Request, parameters: Router.Parameters, stream: Server.Stream) returns (response: Option<Response>)
			decreases *
		{
			var app := engine.Now();
			var refusal := guard.Refusal(app, request);
			if refusal.Some? { return refusal; }
			var token := request.Parameter("t").GetOr("");
			var patient := new Waiting(stream);
			if request.path == "/api/transfer/download" {
				var id := request.Parameter("file_id").GetOr("");
				if id == "" { return Some(Answers.Refusal(Wrong(NoId))); }
				var item := Transfers.Get(engine, token, id, patient);
				if item.Failure? { return Some(Answers.Refusal(item.error)); }
				response := Ranges.Send(stream, request, item.value.source, HeadersFor(TypeOf(item.value.kind), item.value.name));
			} else {
				var zip := Transfers.DownloadAll(engine, token, patient);
				if zip.Failure? { return Some(Answers.Refusal(zip.error)); }
				response := Ranges.Send(stream, request, zip.value, HeadersFor("application/zip", Transfers.AllName));
				var _ := Files.Delete(zip.value);
			}
		}
	}

	function TypeOf(kind: Sharing.Kind): string {
		match kind
		case File => "application/octet-stream"
		case Message(_, _) => "text/plain; charset=utf-8"
		case FolderZip(_, _, _, _, _) => "application/zip"
	}

	function HeadersFor(kind: string, name: string): Headers {
		[("Content-Type", kind), ("Content-Disposition", Names.Disposition(name)), ("X-Content-Type-Options", "nosniff")]
	}

	// ---------------------------------------------------------------- news for the desktop

	class News extends Server.SocketHandler {
		const engine: Engine.Engine
		const guard: Guarded
		constructor (engine: Engine.Engine, guard: Guarded) { this.engine, this.guard := engine, guard; }

		method Refuse(request: Request, parameters: Router.Parameters) returns (refusal: Option<Response>)
			decreases *
		{
			var app := engine.Now();
			refusal := guard.Refusal(app, request);
			if refusal.None? && !Guard.IsDesktop(request) { refusal := Some(Answers.Detail(403, "desktop-only")); }
		}

		method Handle(request: Request, parameters: Router.Parameters, socket: WebSocket.Socket)
			decreases *
		{
			engine.rooms.Join(socket);      // before the first state is read, so that no change is missed
			var app := engine.Now();
			var message := engine.Message(app);
			var sent := socket.Send(message);
			var isOpen := sent.Success?;
			while isOpen
				decreases *
			{
				var received := socket.Receive();
				isOpen := received.Success?;
			}
		}
	}
}
