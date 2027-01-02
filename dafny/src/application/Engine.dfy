// The cell with the state, and the threads that do what the state says: one at a time makes a zip, two at a time save a copy,
// one tells the pages. Each asks the state whether to go on, and says with a step what came of it.
module Application.Engine {
	import opened Std.Wrappers
	import Plus.Clock
	import Plus.Files
	import Plus.Http.WebSocket
	import Plus.Json
	import Plus.Log
	import Plus.Parallel
	import Plus.Shared
	import Adapters.Disk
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
	const Breath := 100                               // milliseconds between two messages to the pages

	// Lets one thread at a time do something that takes longer than a step: true while somebody does it.
	type Turn = Shared.Variable<bool>

	method Take(turn: Turn)
		decreases *
	{
		while true
			decreases *
		{
			var isTaken := turn.Update((isTaken: bool) => (true, isTaken));
			if !isTaken { return; }
			Clock.Sleep(5);
		}
	}

	method GiveBack(turn: Turn) { Shared.Write(turn, false); }

	class Engine {
		const cell: AppCell
		const writing: Turn             // of the preferences and the passcode
		const moving: Turn              // from one screen to another
		const rooms: WebSocket.Rooms
		const places: Host.Places
		const painter: Painter
		const log: Log.Log

		constructor (cell: AppCell, writing: Turn, moving: Turn, rooms: WebSocket.Rooms, places: Host.Places, painter: Painter, log: Log.Log) {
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

		// The state as it is now, for all pages.
		method Tell() {
			var app := Quietly((app: App) => (BeginTelling(app), app));
			var message := Message(app);
			rooms.Send(message);
		}

		method Message(app: App) returns (message: WebSocket.Frame) {
			var state := painter.Paint(app);
			return WebSocket.Text(Json.Write(Json.Object([("type", Json.String("state")), ("state", state)])));
		}

		// ------------------------------------------------ what is on disk as well: one change at a time, first on disk

		method ChangePreferences(step: Preferences -> Preferences) returns (r: Result<(), string>)
			decreases *
		{
			Take(writing);
			var app := Now();
			var preferences := step(app.preferences);
			r := Store.WritePreferences(places.data, preferences);
			if r.Success? { Set((app: App) => app.(preferences := preferences)); }
			GiveBack(writing);
		}

		// Forgets them, those of other versions too.
		method ClearPreferences() returns (r: Result<(), string>)
			decreases *
		{
			Take(writing);
			r := Store.ClearPreferences(places.data);
			if r.Success? { Set((app: App) => app.(preferences := DefaultPreferences)); }
			GiveBack(writing);
		}

		// Sets or removes the passcode. Whoever had a login has none any more, and all failed attempts are forgotten.
		method ChangeLock(lock: Option<Lock>) returns (r: Result<(), string>)
			decreases *
		{
			Take(writing);
			r := Store.WriteLock(places.data, lock);
			if r.Success? { Set((app: App) => app.(security := Security(lock, false, Passcode.Attempts([])))); }
			GiveBack(writing);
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
				engine.Tell();
				Clock.Sleep(Breath);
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

	class ZipTask extends Parallel.Task<()> {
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

		method IsWanted() returns (isWanted: bool) {
			var app := engine.Now();
			return Sharing.WantsZip(app.sharing, id);
		}

		// The folder is listed now, and not when it was added: what is in it may have changed.
		method Build() returns (build: Sharing.Build)
			ensures !build.Preparing?
			decreases *
		{
			var id := id;
			var target := Sharing.Scrap(staging, id).Path();
			var names, bytes := Disk.FilesBelow(folder);
			var total := |names|;
			if total == 0 { return Sharing.Broken(Sharing.ZipFailed); }
			engine.Set((app: App) => app.(sharing := Sharing.ZipListed(app.sharing, id, total, bytes)));
			var free := Disk.FreeSpace(staging);
			if free.Some? && free.value < bytes + Margin { return Sharing.Broken(Sharing.NoSpace(bytes + Margin)); }
			var _ := Files.Delete(target);          // of an attempt that failed
			var zip := Disk.CreateZip(target);
			if zip.Failure? { return Sharing.Broken(FailureOf(zip.error, bytes)); }
			var problem := AddAll(zip.value, names);
			var closed := Disk.CloseZip(zip.value, keep := problem.None?);
			if problem.Some? { return Sharing.Broken(FailureOf(problem.value, bytes)); }
			if closed.Failure? { return Sharing.Broken(FailureOf(closed.error, bytes)); }
			return Sharing.Built;
		}

		static function FailureOf(problem: Disk.Problem, bytes: nat): Sharing.Failure {
			if problem.NoRoom? then Sharing.NoSpace(bytes + Margin) else Sharing.ZipFailed
		}

		method AddAll(zip: Disk.Zip, names: seq<string>) returns (problem: Option<Disk.Problem>)
			decreases *
		{
			var id, total := id, |names|;
			var last := Milliseconds();
			for done := 0 to total {
				problem := AddOne(zip, names[done]);
				if problem.Some? { return; }
				var now := Milliseconds();
				if now >= last + Patience {
					last := now;
					engine.Set((app: App) => app.(sharing := Sharing.ZipProgress(app.sharing, id, done + 1, total)));
				}
			}
			return None;
		}

		method AddOne(zip: Disk.Zip, name: string) returns (problem: Option<Disk.Problem>)
			decreases *
		{
			var begun := Disk.AddToZip(zip, folder + "/" + name, name);
			if begun.Failure? { return Some(begun.error); }
			while true
				decreases *
			{
				var isWanted := IsWanted();
				if !isWanted { problem := Some(Disk.Other("not wanted any more")); break; }
				var copied := Disk.Step(begun.value);
				if copied.Failure? { problem := Some(copied.error); break; }
				if copied.value == 0 { problem := None; break; }
			}
			var closed := Disk.Close(begun.value, keep := true);
			if problem.None? && closed.Failure? { problem := Some(closed.error); }
		}
	}

	// ---------------------------------------------------------------- saves

	const MostNames := 10_000

	// Copies a file into a folder, under its name or the next one that is free. What is there is never replaced.
	// `engine` and `id`: whose progress this is.
	class SaveTask extends Parallel.Task<()> {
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
			var begun := OpenNew(source, folder, name);
			if begun.Failure? { return Sharing.SaveFailed(WhyNotSaved(begun.error), 0); }
			var (copying, path) := begun.value;
			var total := Disk.SizeOfSource(copying);
			var copied := Copy(copying, total);
			var closed := Disk.Close(copying, keep := copied == Success(true));
			match copied {
				case Failure(problem) => return Sharing.SaveFailed(WhyNotSaved(problem), total);
				case Success(false) => return Sharing.Cancelled(false, total);
				case Success(true) =>
					if closed.Failure? { return Sharing.SaveFailed(WhyNotSaved(closed.error), total); }
					return Sharing.Saved(path, total);
			}
		}

		// False: it was cancelled.
		method Copy(copying: Disk.Copying, total: nat) returns (r: Result<bool, Disk.Problem>)
			decreases *
		{
			var id := id;
			var done := 0;
			var last := 0;
			while true
				decreases *
			{
				var app := engine.Now();
				if !Sharing.WantsSave(app.sharing, id) { return Success(false); }
				var now := Milliseconds();
				if now >= last + Patience {
					last := now;
					engine.Set((app: App) => app.(sharing := Sharing.SaveProgress(app.sharing, id, done, total)));
				}
				var some :- Disk.Step(copying);
				if some == 0 { return Success(true); }
				done := done + some;
			}
		}
	}

	function WhyNotSaved(problem: Disk.Problem): Sharing.SaveFailure {
		match problem
		case NotAllowed => Sharing.NotWritable
		case NoRoom => Sharing.NoRoom
		case _ => Sharing.Unknown
	}

	// "name", then "name (2)", and so on.
	function NumberedName(name: string, attempt: nat): string {
		if attempt == 0 then name else var (stem, suffix) := Names.SplitName(name); Names.Numbered(stem, suffix, attempt + 1)
	}

	// Begins a copy under the first name that is free. Two that do this at the same time get two names.
	method OpenNew(source: string, folder: string, name: string) returns (r: Result<(Disk.Copying, string), Disk.Problem>) {
		var made := Files.CreateDirectory(folder);
		if made.Failure? { return Failure(if made.error.PermissionDenied? then Disk.NotAllowed else Disk.Other("the folder cannot be made")); }
		for attempt := 0 to MostNames {
			var path := folder + "/" + NumberedName(name, attempt);
			var copying := Disk.StartCopy(source, path);
			match copying {
				case Success(copying) => return Success((copying, path));
				case Failure(AlreadyThere) =>
				case Failure(problem) => return Failure(problem);
			}
		}
		return Failure(Disk.AlreadyThere);
	}
}
