// Copies or moves the files of a phone on a cable: photos into the library, any files into a folder.
module Application.UsbJob {
	import opened Std.Wrappers
	import Plus.Buffers
	import Plus.Files
	import Plus.Format
	import Plus.Parallel
	import Plus.Path
	import Adapters.Adb
	import Domain.DevicePaths
	import Domain.Jobs
	import opened Engine
	import Library
	import opened State

	// A file of the phone. size 0: not known.
	datatype Found = Found(path: string, size: nat)

	// The same folder has several names on a phone, such as /sdcard and /storage/emulated/0. Listed is the first.
	function PresetRoots(which: Which, folders: seq<string>): seq<string> {
		var roots := if which.Photos? then Adb.MediaRoots else Adb.FileRoots;
		Filtered(roots, (root: string) => "/sdcard/" <= root && IsChosen(which, root, folders))
	}

	function Filtered(xs: seq<string>, p: string -> bool): seq<string> {
		if |xs| == 0 then [] else (if p(xs[0]) then [xs[0]] else []) + Filtered(xs[1..], p)
	}

	predicate IsChosen(which: Which, path: string, folders: seq<string>) {
		if which.Photos? then DevicePaths.InSourceFolders(path, folders) else DevicePaths.InTransferFolders(path, folders)
	}

	predicate IsWanted(which: Which, path: string) {
		!DevicePaths.IsSkipped(path) && (which.Files? || DevicePaths.IsMedia(path))
	}

	// Where a file goes, below the folder of the errand.
	function PlaceOf(which: Which, path: string): (r: Option<string>)
		ensures r.Some? ==> DevicePaths.StaysInside(r.value)
	{
		if which.Photos? then DevicePaths.LibraryPath(path) else DevicePaths.DocumentsPath(path)
	}

	class Task extends Parallel.Task<()> {
		const engine: Engine
		const errand: Errand
		constructor (engine: Engine, errand: Errand) { this.engine, this.errand := engine, errand; }

		method Do() returns (r: ())
			decreases *
		{
			var outcome := Work();
			Library.CleanIncoming(errand.target);
			var which := errand.which;
			engine.Set((app: App) => JobEnded(app, which, if outcome.Failure? then outcome.error else ""));
			return ();
		}

		method Work() returns (r: Result<(), string>)
			decreases *
		{
			if errand.which.Photos? { var _ :- Library.Prepare(errand.target); }
			var listed := List();
			if listed.Failure? { return Failure(Adb.Describe(listed.error)); }
			var files, which := listed.value, errand.which;
			var total := |files|;
			engine.Set((app: App) => WithJob(app, which, Jobs.Found(JobOf(app, which), total)));
			for i := 0 to total {
				var goesOn := WaitForTurn();
				if !goesOn { return Success(()); }
				var counts :- Bring(files[i]);
				engine.Set((app: App) => WithJob(app, which, Jobs.FileDone(JobOf(app, which), counts)));
			}
			return Success(());
		}

		static const LongWait := 60_000           // milliseconds; then it looks again

		// Waits while the job is paused. False: it was stopped.
		method WaitForTurn() returns (goesOn: bool)
			decreases *
		{
			var which := errand.which;
			while true
				decreases *
			{
				var turn := engine.Quietly((app: App) => NextFile(app, which));
				if turn.Go? { return true; }
				if turn.End? { return false; }
				var _, _ := engine.cell.WaitUntil((app: App) => !Jobs.Next(JobOf(app, which)).1.Wait?, LongWait);
			}
		}

		// Each file once, under the first name that it was found with.
		method List() returns (r: Result<seq<Found>, Adb.Error>) {
			var which := errand.which;
			var presets :- Adb.SizesBelow(Adb.Local, errand.phone.id, PresetRoots(which, errand.folders));
			var extras :- Adb.FilesOfExtras(Adb.Local, errand.phone.id, errand.extras, DevicePaths.ExtraCandidates);
			var files := new Buffers.Buffer<Found>();
			var seen := {};
			for i := 0 to |presets|
				invariant files.Valid() && fresh(files.Own())
			{
				var (path, size) := presets[i];
				if IsWanted(which, path) {
					files.Put(Found(path, size));
					if |extras| > 0 { seen := seen + {DevicePaths.WithoutStorageRoot(path)}; }
				}
			}
			for i := 0 to |extras|
				invariant files.Valid() && fresh(files.Own())
			{
				var (path, size) := extras[i];
				var place := DevicePaths.WithoutStorageRoot(path);
				if IsWanted(which, path) && place !in seen {
					files.Put(Found(path, size));
					seen := seen + {place};          // an extra can be there twice: as a file, and in its folder
				}
			}
			var all := files.Contents();
			return Success(all);
		}

		method SizeOnPhone(file: Found) returns (size: nat) {
			if file.size > 0 { return file.size; }
			var asked := Adb.SizeOf(Adb.Local, errand.phone.id, file.path);
			return if asked.Success? then asked.value else 0;
		}

		// Brings one file here. False: there is no place for a file with this name.
		method Bring(file: Found) returns (r: Result<bool, string>) {
			var place := PlaceOf(errand.which, file.path);
			if place.None? { return Success(false); }
			var folder := if errand.which.Photos? then Library.Originals(errand.target) else errand.target;
			var target := folder + "/" + place.value;
			var here := Files.Size(target);
			if here.Success? {
				var onPhone := SizeOnPhone(file);
				if Jobs.IsHere(onPhone, here.value) { return Success(true); }
			}
			var temporary :- Library.PrepareIncoming(errand.target);
			var pulled := Adb.Pull(Adb.Local, errand.phone.id, file.path, temporary);
			if pulled.Failure? { return Failure(file.path + ": " + Adb.Describe(pulled.error)); }
			r := Receive(file, temporary, pulled.value, target);
			if r.Failure? { var _ := Files.Delete(temporary); }
		}

		// Gives a file that is here its name, and deletes it on the phone when it is to move. That only happens when the size
		// that the phone tells now is what arrived here.
		method Receive(file: Found, temporary: string, arrived: nat, target: string) returns (r: Result<bool, string>) {
			var onPhone := 0;
			if errand.moves {
				onPhone := SizeOnPhone(Found(file.path, 0));
				if onPhone > 0 && !Jobs.MayDeleteSource(onPhone, arrived) {
					return Failure(file.path + ": copied " + Format.Nat(arrived) + " of " + Format.Nat(onPhone)
						+ " bytes; device file kept (Move aborted)");
				}
			}
			var moved := Library.Replace(temporary, target);
			if moved.Failure? { return Failure(target + ": " + Files.Describe(moved.error)); }
			if errand.moves && Jobs.MayDeleteSource(onPhone, arrived) {
				var deleted := Adb.Delete(Adb.Local, errand.phone.id, file.path);
				if deleted.Failure? {
					return Failure(file.path + ": copied, but not deleted on the device: " + Adb.Describe(deleted.error));
				}
			}
			return Success(true);
		}
	}
}
