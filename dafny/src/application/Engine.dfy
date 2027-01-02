// The cell with the state, and the threads that do what the state says: one at a time makes a zip, two at a time save a copy,
// one tells the pages. Each asks the state whether to go on, and says with a step what came of it.
module Application.Engine {
	import opened Std.Wrappers
	import Plus.Clock
	import Plus.Archive
	import Plus.Files
	import Plus.Http.WebSocket
	import Plus.Json
	import Plus.Log
	import Plus.Parallel
	import Plus.Shared
	import Adapters.Host
	import Adapters.Store
	import Domain.Names
	import Domain.Passcode
	import Domain.Sharing
	import opened Domain.Kept
	import opened State

	type AppCell = cell: Shared.Cell<App> | forall app: App :: cell.Holds(app) <==> app.Valid() witness *

	// Shows the state as the pages want it.
	trait {:termination false} Painter extends object {
		method Paint(app: App) returns (json: Json.Json)
	}

	const Margin: nat := 64 * 1024 * 1024             // stays free on a disk when a zip is made
	const Patience := 250                             // milliseconds between two reports of progress

	class Engine {
		const cell: AppCell
		const writing: Shared.Lock             // of the preferences and the passcode
		const moving: Shared.Lock              // from one screen to another
		const rooms: WebSocket.Rooms
		const places: Host.Places
		const painter: Painter
		const log: Log.Log

		constructor (cell: AppCell, writing: Shared.Lock, moving: Shared.Lock, rooms: WebSocket.Rooms, places: Host.Places, painter: Painter, log: Log.Log) {
			this.cell, this.writing, this.moving := cell, writing, moving;
			this.rooms, this.places, this.painter, this.log := rooms, places, painter, log;
		}

		method Now() returns (app: App)
			ensures app.Valid()
		{
			app := cell.Read();
		}

		// A step that no page sees: nobody is told.
		method Quietly<R>(step: App -> (App, R)) returns (r: R)
			requires forall app: App :: app.Valid() ==> step(app).0.Valid()
			ensures exists app: App :: app.Valid() && r == step(app).1
		{
			r := cell.Update(step);
		}

		// Changes the state, tells the pages, and starts what can start now.
		method Change<R>(step: App -> (App, R)) returns (r: R)
			requires forall app: App :: app.Valid() ==> step(app).0.Valid()
		{
			hide *;
			var outcome := cell.Update((app: App) => After(step(app)));
			for i := 0 to |outcome.work| { Begin(outcome.work[i]); }
			if outcome.mustTell {
				var task := new TellTask(this);
				var _ := Parallel.Start(task);
			}
			return outcome.result;
		}

		method Begin(work: Sharing.Work) {
			match work {
				case MakeZip(id, staging, folder) =>
					var task := new ZipTask(this, id, staging, folder);
					var _ := Parallel.Start(task);
				case CopyOut(id, source, name) =>
					var task := new SaveTask(this, id, source, name);
					var _ := Parallel.Start(task);
			}
		}

		method Set(step: App -> App)
			requires forall app: App :: app.Valid() ==> step(app).Valid()
		{
			var _ := Change((app: App) => (step(app), ()));
		}

		// The state as it is now, for all pages. Without a page nothing is made: one that comes reads the state after it has
		// joined, so it misses nothing.
		method Tell() {
			var app := Quietly((app: App) => (BeginTelling(app), app));
			var pages := rooms.Count();
			if pages > 0 {
				var message := Message(app);
				rooms.Send(message);
			}
		}

		method Message(app: App) returns (message: WebSocket.Frame) {
			var state := painter.Paint(app);
			return WebSocket.Text(Json.Write(Json.Object([("type", Json.String("state")), ("state", state)])));
		}

		// ------------------------------------------------ what is on disk as well: one change at a time, first on disk

		method ChangePreferences(step: Preferences -> Preferences) returns (r: Result<(), string>) {
			writing.Take();
			var app := Now();
			var preferences := step(app.preferences);
			r := Store.WritePreferences(places.data, preferences);
			if r.Success? { Set((app: App) => app.(preferences := preferences)); }
			writing.GiveBack();
		}

		// Forgets them, those of other versions too.
		method ClearPreferences() returns (r: Result<(), string>) {
			writing.Take();
			r := Store.ClearPreferences(places.data);
			if r.Success? { Set((app: App) => app.(preferences := DefaultPreferences)); }
			writing.GiveBack();
		}

		// Sets or removes the passcode. Whoever had a login has none any more, and all failed attempts are forgotten.
		method ChangeLock(lock: Option<Lock>) returns (r: Result<(), string>) {
			writing.Take();
			r := Store.WriteLock(places.data, lock);
			if r.Success? { Set((app: App) => app.(security := Security(lock, false, Passcode.Attempts([])))); }
			writing.GiveBack();
		}

		// Where copies of what phones sent are saved.
		method SaveFolder() returns (folder: string) {
			var app := Now();
			return app.preferences.saveFolder.GetOr(places.receive);
		}
	}

	datatype Outcome<R> = Outcome(result: R, work: seq<Sharing.Work>, mustTell: bool)

	function After<R>(done: (App, R)): (r: (App, Outcome<R>))
		ensures done.0.Valid() ==> r.0.Valid()
	{
		var (sharing, work) := Sharing.Dispatch(done.0.sharing);
		var (app, mustTell) := Changed(done.0.(sharing := sharing));
		(app, Outcome(done.1, work, mustTell))
	}

	// ---------------------------------------------------------------- telling the pages

	class TellTask extends Parallel.Task<()> {
		const engine: Engine
		constructor (engine: Engine) { this.engine := engine; }

		method Do() returns (r: ())
			decreases *
		{
			var again := true;
			while again
				decreases *
			{
				var begun := Milliseconds();
				engine.Tell();
				var ended := Milliseconds();
				Clock.Sleep(Rest(if ended > begun then ended - begun else 0));
				again := engine.Quietly(EndTelling);
			}
			return ();
		}
	}


	// ---------------------------------------------------------------- progress, now and then

	// Milliseconds on a clock that only goes forward.
	method Milliseconds() returns (now: nat) {
		var ticks := Clock.Monotonic();
		return ticks.nanoseconds / 1_000_000;
	}

	// ---------------------------------------------------------------- zips

	class ZipTask extends Parallel.Task<()>, Watcher {
		const engine: Engine
		const id: string
		const staging: string
		const folder: string
		constructor (engine: Engine, id: string, staging: string, folder: string) {
			this.engine, this.id, this.staging, this.folder := engine, id, staging, folder;
		}

		method Do() returns (r: ())
			decreases *
		{
			var build := Build();
			var id, parts := id, Sharing.PartsOf(staging, id).Path();
			if build.Built? && folder == parts { var _ := Files.DeleteFolder(parts); }
			engine.Set((app: App) => app.(sharing := Sharing.ZipEnded(app.sharing, id, build, app.preferences.autoSave)));
			return ();
		}

		// The folder is looked at now, and not when it was added: what is in it may have changed.
		method Build() returns (build: Sharing.Build)
			ensures !build.Preparing?
			decreases *
		{
			var id := id;
			var target := Sharing.Scrap(staging, id).Path();
			var measured := Files.Measure(folder);
			var found := Files.Reachable(folder);
			if measured.Failure? || found.Failure? || measured.value.files == 0 { return Sharing.Broken(Sharing.ZipFailed); }
			var total, bytes := measured.value.files, measured.value.bytes;
			engine.Set((app: App) => app.(sharing := Sharing.ZipListed(app.sharing, id, total, bytes)));
			var free := Files.FreeSpace(staging);
			if free.Success? && free.value < bytes + Margin { return Sharing.Broken(Sharing.NoSpace(bytes + Margin)); }
			var _ := Files.Delete(target);          // of an attempt that failed
			var zip := Archive.CreateZip(target);
			if zip.Failure? { return Sharing.Broken(FailureOf(zip.error, bytes)); }
			var added := AddAll(zip.value, found.value.files, total);
			if added != Success(true) { zip.value.Discard(); }
			var closed := zip.value.Close();
			match added {
				case Failure(error) => return Sharing.Broken(FailureOf(error, bytes));
				case Success(false) => return Sharing.Broken(Sharing.ZipFailed);
				case Success(true) => return if closed.Failure? then Sharing.Broken(FailureOf(closed.error, bytes)) else Sharing.Built;
			}
		}

		static function FailureOf(error: Files.Error, bytes: nat): Sharing.Failure {
			if Files.IsFull(error) then Sharing.NoSpace(bytes + Margin) else Sharing.ZipFailed
		}

		// False: nobody wants the zip any more.
		method AddAll(zip: Archive.ZipWriter, names: seq<string>, total: nat) returns (r: Result<bool, Files.Error>)
			decreases *
		{
			var id := id;
			var last := Milliseconds();
			for i := 0 to |names| {
				var added := AddToZip(zip, folder + "/" + names[i], names[i], this);
				if added != Success(true) { return added; }
				var now := Milliseconds();
				if now >= last + Patience {
					last := now;
					var done := if i < total then i + 1 else total;
					engine.Set((app: App) => app.(sharing := Sharing.ZipProgress(app.sharing, id, done, total)));
				}
			}
			return Success(true);
		}

		method GoesOn() returns (goesOn: bool) {
			var app := engine.Now();
			return Sharing.WantsZip(app.sharing, id);
		}

		// The pages see how many files are done, and not how much of one.
		method Tell(done: nat) {}
	}

	// Who wants a copy that is being made: asked before each piece whether to go on, and told now and then how many bytes are done.
	trait {:termination false} Watcher extends object {
		method GoesOn() returns (goesOn: bool)
		method Tell(done: nat)
	}

	// Writes what is left to read. False: the watcher said no.
	method PumpAll(reader: Files.ByteReader, writer: Files.Writer, watcher: Watcher) returns (r: Result<bool, Files.Error>)
		decreases *
	{
		var done := 0;
		var last := Milliseconds();
		while true
			decreases *
		{
			var goesOn := watcher.GoesOn();
			if !goesOn { return Success(false); }
			var some :- Files.Pump(reader, writer);
			if some == 0 { return Success(true); }
			done := done + some;
			var now := Milliseconds();
			if now >= last + Patience {
				last := now;
				watcher.Tell(done);
			}
		}
	}

	// Puts a file into a zip, as it is: photos and videos do not get smaller. Links are left out.
	method AddToZip(zip: Archive.ZipWriter, path: string, name: string, watcher: Watcher) returns (r: Result<bool, Files.Error>)
		decreases *
	{
		var about :- Files.About(path);
		if about.link.Some? { return Success(true); }
		var reader :- Files.OpenBytes(path);
		var entry := Archive.AddEntry(zip, name, Some(about.modified), compressed := false);
		if entry.Failure? {
			var _ := reader.Close();
			return Failure(entry.error);
		}
		r := PumpAll(reader, entry.value, watcher);
		var _ := reader.Close();
		var closed := entry.value.Close();
		if r.Success? && closed.Failure? { r := Failure(closed.error); }
	}

	// ---------------------------------------------------------------- saves

	const MostNames := 10_000

	// Copies a file into a folder, under its name or the next one that is free. What is there is never replaced.
	// `engine` and `id`: whose progress this is.
	class SaveTask extends Parallel.Task<()>, Watcher {
		const engine: Engine
		const id: string
		const source: string
		const name: string
		constructor (engine: Engine, id: string, source: string, name: string) {
			this.engine, this.id, this.source, this.name := engine, id, source, name;
		}

		method Do() returns (r: ())
			decreases *
		{
			var folder := engine.SaveFolder();
			var end := Save(folder);
			var id := id;
			engine.Set((app: App) => app.(sharing := Sharing.SaveEnded(app.sharing, id, end)));
			return ();
		}

		method Save(folder: string) returns (end: Sharing.Save)
			ensures end.Saved? || end.SaveFailed? || end.Cancelled?
			decreases *
		{
			var reader := Files.OpenBytes(source);
			if reader.Failure? { return Sharing.SaveFailed(WhyNotSaved(reader.error), 0); }
			var total := Files.Length(reader.value);
			var id := id;
			engine.Set((app: App) => app.(sharing := Sharing.SaveProgress(app.sharing, id, 0, total)));
			var begun := OpenNew(folder, name);
			if begun.Failure? {
				var _ := reader.value.Close();
				return Sharing.SaveFailed(WhyNotSaved(begun.error), total);
			}
			var (writer, path) := begun.value;
			var copied := PumpAll(reader.value, writer, this);
			var _ := reader.value.Close();
			var closed := writer.Close();
			if copied == Success(true) && closed.Success? { return Sharing.Saved(path, total); }
			var _ := Files.Delete(path);
			match copied {
				case Failure(error) => return Sharing.SaveFailed(WhyNotSaved(error), total);
				case Success(isWhole) =>
					return if isWhole && closed.Failure? then Sharing.SaveFailed(WhyNotSaved(closed.error), total) else Sharing.Cancelled(false, total);
			}
		}

		method GoesOn() returns (goesOn: bool) {
			var app := engine.Now();
			return Sharing.WantsSave(app.sharing, id);
		}

		method Tell(done: nat) {
			var id := id;
			engine.Set((app: App) => app.(sharing := Sharing.SaveAt(app.sharing, id, done)));
		}
	}

	function WhyNotSaved(error: Files.Error): Sharing.SaveFailure {
		if error.PermissionDenied? then Sharing.NotWritable
		else if Files.IsFull(error) then Sharing.NoRoom
		else Sharing.Unknown
	}

	// "name", then "name (2)", and so on.
	function NumberedName(name: string, attempt: nat): string {
		if attempt == 0 then name else var (stem, suffix) := Names.SplitName(name); Names.Numbered(stem, suffix, attempt + 1)
	}

	// A new file under the first name that is free. Two that do this at the same time get two names.
	method OpenNew(folder: string, name: string) returns (r: Result<(Files.Writer, string), Files.Error>) {
		var _ :- Files.CreateDirectory(folder);
		for attempt := 0 to MostNames {
			var path := folder + "/" + NumberedName(name, attempt);
			var writer := Files.OpenNew(path, onlyMine := false);
			if writer.Success? { return Success((writer.value, path)); }
			if !writer.error.AlreadyExists? { return Failure(writer.error); }
		}
		return Failure(Files.AlreadyExists(folder + "/" + name));
	}
}
