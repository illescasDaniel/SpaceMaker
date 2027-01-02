// What the pages on the PC do: go from one screen to another, change the settings, start and stop the jobs.
module Application.Screens {
	import opened Std.Wrappers
	import Plus.Clock
	import Plus.Files
	import Plus.Parallel
	import Plus.Path
	import Plus.Process
	import Plus.Text
	import Adapters.Adb
	import Adapters.Disk
	import Adapters.Host
	import Domain.DevicePaths
	import Domain.Jobs
	import Domain.Names
	import opened Domain.Kept
	import opened Engine
	import Library
	import opened Problems
	import opened State
	import Transfers
	import UsbJob

	const Glance := 20                    // milliseconds between two looks at the state
	const MostWaiting := 300_000          // milliseconds for the last file of a job that was stopped
	const NoLibrary := Wrong("choose a valid library folder")

	// ---------------------------------------------------------------- phones on a cable

	// The phones that are connected now. Starts the program that knows them when it is not running.
	method AskPhones(engine: Engine) returns (r: Result<seq<Phone>, Adb.Error>) {
		var devices := Adb.Devices(Adb.Local);
		if devices == Failure(Adb.NoServer) {
			var isOwn := Files.Exists(engine.places.tools + "/adb");
			var options := Process.Defaults.(timeoutMilliseconds := Some(15_000));
			var started := Process.Run(if isOwn then engine.places.tools + "/adb" else "adb", ["start-server"], options);
			if started.Success? { devices := Adb.Devices(Adb.Local); }
		}
		var found :- devices;
		return Success(seq(|found|, i requires 0 <= i < |found| => Phone(found[i].id, found[i].name)));
	}

	// For the page that lists them. The one that was chosen may be gone.
	method Phones(engine: Engine, connection: Connection) returns (r: Result<seq<Phone>, Problem>) {
		match connection {
			case Wifi => return Success([]);
			case Iphone => return Failure(NotSupported("iPhone (USB) extract is not available in this version"));
			case Adb =>
				var phones := AskPhones(engine);
				if phones.Failure? { return Failure(NoPhones(Adb.Describe(phones.error))); }
				engine.Set((app: App) => PhonesSeen(app, Adb, phones.value));
				return Success(phones.value);
		}
	}

	const UsualFolders: seq<string> := ["dcim", "documents", "download", "movies", "music", "pictures"]

	// Which of the usual folders a phone has. None: it does not say.
	method FoldersOn(id: string) returns (folders: Option<seq<string>>) {
		var listed := Adb.Shell(Adb.Local, id, "find /sdcard/ -maxdepth 1 -type d -print0 2>/dev/null");
		if listed.Failure? { return None; }
		var paths := Adb.Names(listed.value);
		if paths.None? { return None; }
		return Some(Names.Filter(UsualFolders, (folder: string) =>
			Names.Any(paths.value, (path: string) => DevicePaths.Marks(Path.FileName(path), folder))));
	}

	// ---------------------------------------------------------------- settings

	datatype Request = Request(
		library: string,
		isEasy: Option<bool>,
		connection: Connection,
		moves: bool,
		phone: string,                        // its id
		photoFolders: Option<seq<string>>,
		fileFolders: Option<seq<string>>,
		fileExtras: Option<seq<string>>,
		usbFolder: Option<string>)

	method ChangeSettings(engine: Engine, request: Request) returns (r: Result<(), Problem>)
		decreases *
	{
		var app := engine.Now();
		var library, phone, folders := app.settings.library, None, None;
		if !IsBusy(app) {
			library :- LibraryOf(engine, request.library);
			if request.usbFolder.Some? {
				var chosen :- Transfers.OwnFolder(engine, request.usbFolder.value, "destination must be an absolute path");
				if chosen != app.preferences.usbFolder {
					var changed := engine.ChangePreferences((p: Preferences) => p.(usbFolder := chosen));
					if changed.Failure? { return Failure(Broken(changed.error)); }
				}
			}
			phone := Find(engine, request.connection, Text.Trim(request.phone));
			if phone.Some? && app.settings.screen.UsbFileTransfer? {
				if app.settings.phone == phone && app.settings.foldersOnPhone.Some? { folders := app.settings.foldersOnPhone; }
				else { folders := FoldersOn(phone.value.id); }
			}
			if library != "" {
				var prepared := Library.Prepare(library);
				if prepared.Failure? { return Failure(Wrong(prepared.error)); }
			}
		}
		var wanted := Wanted(library, request.isEasy, request.connection, request.moves, phone, folders,
			request.photoFolders, request.fileFolders, request.fileExtras);
		engine.Set((app: App) => WithSettings(app, wanted));
		return Success(());
	}

	// The folder that the user means: the library itself, also when they chose a folder inside of it.
	method LibraryOf(engine: Engine, typed: string) returns (r: Result<string, Problem>) {
		if Text.Trim(typed) == "" { return Success(""); }
		var path := Host.Resolve(typed, engine.places.home);
		if path.None? { return Failure(Wrong("library_root must be an absolute path")); }
		var isPart := Text.ToLowerAscii(Path.FileName(path.value)) in Library.Folders;
		return Success(if isPart then Path.Parent(path.value).GetOr(path.value) else path.value);
	}

	method Find(engine: Engine, connection: Connection, id: string) returns (phone: Option<Phone>) {
		if id == "" || !connection.Adb? { return None; }
		var phones := AskPhones(engine);
		return if phones.Success? then WithId(phones.value, id) else None;
	}

	// ---------------------------------------------------------------- jobs

	// Waits until a job that was stopped has finished its last file.
	method WaitForEnd(engine: Engine, which: Which)
		decreases *
	{
		var begun := Milliseconds();
		while true
			decreases *
		{
			var app := engine.Now();
			var now := Milliseconds();
			if (!JobOf(app, which).working && JobOf(app, which).inFlight == 0) || now > begun + MostWaiting { return; }
			Clock.Sleep(Glance);
		}
	}

	method StopJob(engine: Engine, which: Which)
		decreases *
	{
		engine.Set((app: App) => if which.Photos? then StopPhotos(app) else app.(files := Jobs.Stop(app.files)));
		WaitForEnd(engine, which);
	}

	method PauseJob(engine: Engine, which: Which) {
		engine.Set((app: App) => WithJob(app, which, Jobs.Pause(JobOf(app, which))));
	}

	method ResumeJob(engine: Engine, which: Which) {
		engine.Set((app: App) => WithJob(app, which, Jobs.Resume(JobOf(app, which))));
	}

	method StartThePhotos(engine: Engine) returns (r: Result<(), Problem>)
		decreases *
	{
		var app := engine.Now();
		var s := app.settings;
		if s.library == "" { return Failure(NoLibrary); }
		if s.connection.Iphone? { return Failure(NotSupported("iPhone (USB) extract is not available in this version")); }
		if s.connection.Adb? {
			if s.phone.None? { return Failure(Wrong("select a device")); }
			if |s.photoFolders| == 0 && |s.photoExtras| == 0 { return Failure(Wrong("select at least one source folder or added item")); }
		}
		var prepared := Library.Prepare(s.library);
		if prepared.Failure? { return Failure(Wrong(prepared.error)); }
		if s.isEasy { Library.PromoteAll(s.library); }
		var token := Transfers.NewToken();
		var errand := engine.Change((app: App) =>
			var (next, isStarted) := StartPhotos(app, token);
			(next, if isStarted && !app.settings.connection.Wifi? then PhotosErrand(next) else None));
		if errand.Some? { Run(engine, errand.value); }
		return Success(());
	}

	method Run(engine: Engine, errand: Errand) {
		var task := new UsbJob.Task(engine, errand);
		var _ := Parallel.Start(task);
	}

	method UsbFolder(engine: Engine) returns (folder: string) {
		var app := engine.Now();
		return app.preferences.usbFolder.GetOr(engine.places.receive);
	}

	method StartTheFiles(engine: Engine) returns (r: Result<(), Problem>) {
		var app := engine.Now();
		var s := app.settings;
		if s.connection.Wifi? { return Failure(Wrong("USB file transfer requires ADB or iPhone USB")); }
		if s.connection.Iphone? { return Failure(NotSupported("iPhone (USB) transfer is not available in this version")); }
		if s.phone.None? { return Failure(Wrong("select a device")); }
		if |s.fileFolders| == 0 && |s.fileExtras| == 0 { return Failure(Wrong("select at least one folder or Browse source")); }
		var target := UsbFolder(engine);
		var errand := engine.Change((app: App) => StartFiles(app, target));
		if errand.None? { return Success(()); }
		var made := Files.CreateDirectory(target);
		var canWrite := Disk.CanWriteTo(target);
		if made.Failure? || !canWrite {
			engine.Set((app: App) => JobEnded(app, State.Files, "Cannot use destination folder: " + target));
		} else {
			Run(engine, errand.value);
		}
		return Success(());
	}

	// ---------------------------------------------------------------- from one screen to another

	// What was going on ends first: nobody uploads to a page that the PC has left.
	method Go(engine: Engine, screen: Screen) returns (r: Result<(), Problem>)
		decreases *
	{
		var app := engine.Now();
		if (screen.PhotoBackup? || screen.UsbPhotoBackup?) && app.settings.library == "" { return Failure(NoLibrary); }
		Take(engine.moving);
		Transfers.Leave(engine);
		if !screen.UsbFileTransfer? { StopJob(engine, State.Files); }
		StopJob(engine, Photos);
		engine.Set((app: App) => Enter(app, screen));
		r := Success(());
		if screen.PhotoBackup? { r := StartThePhotos(engine); }
		if screen.Transfers? { r := Transfers.Begin(engine); }
		GiveBack(engine.moving);
	}
}
