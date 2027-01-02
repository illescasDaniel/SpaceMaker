// The library of photos: a folder with originals/ (as they came), processed/ (what the gallery shows), error/ and invalid/.
// Every photo is received beside these folders and then moved, so that nobody finds half of one. A photo in processed/ is
// never replaced by another one.
module Application.Library {
	import opened Std.Wrappers
	import Plus.Files
	import Plus.Hash
	import Plus.Path
	import Plus.Random
	import Adapters.Disk
	import Domain.DevicePaths
	import Domain.Jobs
	import Domain.Names
	import Engine

	const Folders: seq<string> := ["originals", "processed", "error", "invalid"]

	// Where a photo is until all of it is here.
	function Incoming(library: string): string { library + "/.spacemaker-incoming" }

	function Originals(library: string): string { library + "/originals" }

	function Processed(library: string): string { library + "/processed" }

	// Makes the folders, and gives the folder of an old version its new name.
	method Prepare(library: string) returns (r: Result<(), string>) {
		var root := Files.CreateDirectory(library);
		if root.Failure? { return Failure("the library folder cannot be used: " + library); }
		var legacy := library + "/converted";
		var isOld := Files.IsDirectory(legacy);
		if isOld {
			var isNew := Files.Exists(Processed(library));
			if isNew { MoveAll(legacy, Processed(library)); } else { var _ := Files.Move(legacy, Processed(library)); }
		}
		for i := 0 to |Folders| {
			var made := Files.CreateDirectory(library + "/" + Folders[i]);
			if made.Failure? { return Failure("the library folder cannot be used: " + library); }
		}
		return Success(());
	}

	method PrepareIncoming(library: string) returns (r: Result<string, string>) {
		var made := Files.CreateDirectory(Incoming(library));
		if made.Failure? { return Failure("the library folder cannot be used: " + library); }
		var token := Random.Uuid();
		return Success(Incoming(library) + "/" + token);
	}

	// What a run that broke off left behind.
	method CleanIncoming(folder: string) {
		var _ := Files.DeleteFolder(Incoming(folder));
	}

	// All files of a folder into another one. What cannot be moved stays where it is.
	method MoveAll(from: string, to: string) {
		var names, _ := Disk.FilesBelow(from);
		for i := 0 to |names| {
			if !DevicePaths.IsSkipped(names[i]) { var _ := MoveBeside(from + "/" + names[i], to, names[i]); }
		}
	}

	method MakeFolderOf(path: string) returns (isMade: bool) {
		var made := Files.CreateDirectory(Path.Parent(path).GetOr("/"));
		return made.Success?;
	}

	method HaveSameBytes(a: string, b: string) returns (same: bool) {
		var sizeA := Disk.SizeOf(a);
		var sizeB := Disk.SizeOf(b);
		if sizeA.None? || sizeA != sizeB { return false; }
		var hashA := Hash.Sha256OfFile(a);
		var hashB := Hash.Sha256OfFile(b);
		return hashA.Success? && hashB.Success? && hashA.value == hashB.value;
	}

	// Moves a file to folder/relative. When another file is there already: nothing more to do if it has the same bytes,
	// otherwise the next free name.
	method MoveBeside(source: string, folder: string, relative: string) returns (r: Result<(), Disk.Problem>) {
		var isMade := MakeFolderOf(folder + "/" + relative);
		if !isMade { return Failure(Disk.NotAllowed); }
		var place, leaf := Path.Parent(folder + "/" + relative).GetOr(folder), Names.LeafName(relative);
		for attempt := 0 to Engine.MostNames {
			var target := place + "/" + Engine.NumberedName(leaf, attempt);
			var moved := Disk.MoveNew(source, target);
			if moved != Failure(Disk.AlreadyThere) { return moved; }
			var isSame := HaveSameBytes(source, target);
			if isSame {
				var _ := Files.Delete(source);
				return Success(());
			}
		}
		return Failure(Disk.AlreadyThere);
	}

	// Without conversion, a photo of Easy mode is ready as it came.
	method PromoteAll(library: string) { MoveAll(Originals(library), Processed(library)); }

	// A photo of a phone that was received in full at `temporary`, which is gone after this.
	method Keep(library: string, relative: string, temporary: string, size: nat, isEasy: bool) returns (r: Result<(), Disk.Problem>)
		requires DevicePaths.StaysInside(relative)
	{
		var original := Originals(library) + "/" + relative;
		var known := Disk.SizeOf(original);
		var isHere := known.Some? && Jobs.IsHere(size, known.value);
		if isHere {
			r := Success(());
			if isEasy { r := MoveBeside(original, Processed(library), relative); }
		} else if isEasy {
			// What was here under this name was not complete.
			if known.Some? { var _ := Files.Delete(original); }
			r := MoveBeside(temporary, Processed(library), relative);
		} else {
			r := Replace(temporary, original);
		}
		if isHere || r.Failure? { var _ := Files.Delete(temporary); }
	}

	method Replace(source: string, target: string) returns (r: Result<(), Disk.Problem>) {
		var isMade := MakeFolderOf(target);
		if !isMade { return Failure(Disk.NotAllowed); }
		var moved := Files.Move(source, target);
		if moved.Failure? { return Failure(Disk.Other("the file cannot be moved")); }
		return Success(());
	}
}
