// What dafny-plus 0.4.1 cannot do with files yet: copy them in pieces, write a large zip, never replace what is there, and say
// how much room there is. Externs in DiskExterns.cs. They catch every exception and say what happened in a `Problem`.
module Adapters.Disk {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Files

	datatype Problem = NotThere | AlreadyThere | NotAllowed | NoRoom | Other(message: string)

	function Describe(problem: Problem): string {
		match problem
		case NotThere => "the file or folder does not exist"
		case AlreadyThere => "a file with this name exists already"
		case NotAllowed => "permission denied"
		case NoRoom => "not enough free disk space"
		case Other(message) => message
	}

	// The numbers that the C# side uses.
	function ProblemOf(number: int32, message: string): Option<Problem> {
		match number
		case 0 => None
		case 1 => Some(NotThere)
		case 2 => Some(AlreadyThere)
		case 3 => Some(NotAllowed)
		case 4 => Some(NoRoom)
		case _ => Some(Other(message))
	}

	function ResultOf<T>(number: int32, message: string, value: T): Result<T, Problem> {
		match ProblemOf(number, message)
		case None => Success(value)
		case Some(problem) => Failure(problem)
	}

	// ---------------------------------------------------------------- copying

	// A copy that goes piece by piece, so that it can be watched and given up.
	class {:extern "Copying"} Copying {
		// The size of the source when it was opened.
		method {:extern "Size"} SizeRaw() returns (bytes: int)
		// Copies at most so many bytes. 0 when all is copied.
		method {:extern "Step"} StepRaw(most: int32) returns (copied: int32, number: int32, message: string)
		// Ends it. Without `keep` the new file is deleted.
		method {:extern "Close"} CloseRaw(keep: bool) returns (number: int32, message: string)
	}

	// Opens the source, and makes the new file `to`, which must not be there yet: nothing is ever replaced.
	method StartCopy(source: string, to: string) returns (r: Result<Copying, Problem>) {
		var copying, number, message := StartCopyRaw(source, to);
		r := ResultOf(number, message, copying);
	}

	method Step(copying: Copying, most: int32 := 1_048_576) returns (r: Result<nat, Problem>)
		requires most > 0
	{
		var copied, number, message := copying.StepRaw(most);
		r := ResultOf(number, message, if copied < 0 then 0 else copied as nat);
	}

	method Close(copying: Copying, keep: bool) returns (r: Result<(), Problem>) {
		var number, message := copying.CloseRaw(keep);
		r := ResultOf(number, message, ());
	}

	method SizeOfSource(copying: Copying) returns (bytes: nat) {
		var size := copying.SizeRaw();
		return if size < 0 then 0 else size;
	}

	// ---------------------------------------------------------------- zips

	// A zip file that is written piece by piece. Its entries are stored as they are, and it can be larger than 4 GB.
	class {:extern "Zip"} Zip {
		// Begins an entry with the bytes of a file. Copy it to its end and close it before the next one.
		method {:extern "Add"} {:axiom} AddRaw(source: string, name: string) returns (copying: Copying, number: int32, message: string)
		method {:extern "Close"} CloseRaw(keep: bool) returns (number: int32, message: string)
	}

	method CreateZip(path: string) returns (r: Result<Zip, Problem>) {
		var zip, number, message := CreateZipRaw(path);
		r := ResultOf(number, message, zip);
	}

	method AddToZip(zip: Zip, source: string, name: string) returns (r: Result<Copying, Problem>) {
		var copying, number, message := zip.AddRaw(source, name);
		r := ResultOf(number, message, copying);
	}

	method CloseZip(zip: Zip, keep: bool) returns (r: Result<(), Problem>) {
		var number, message := zip.CloseRaw(keep);
		r := ResultOf(number, message, ());
	}

	// ---------------------------------------------------------------- files and folders

	// Gives a file another path, where nothing may be yet.
	method MoveNew(source: string, to: string) returns (r: Result<(), Problem>) {
		var number, message := MoveNewRaw(source, to);
		r := ResultOf(number, message, ());
	}

	// The size of a regular file, or of what a link leads to. None when there is none.
	method SizeOf(path: string) returns (size: Option<nat>) {
		var bytes := SizeOfRaw(path);
		return if bytes < 0 then None else Some(bytes);
	}

	// Free bytes for this user on the disk of a path that exists. None when that cannot be found out.
	method FreeSpace(path: string) returns (free: Option<nat>) {
		var bytes := FreeSpaceRaw(path);
		return if bytes < 0 then None else Some(bytes);
	}

	// The regular files below a folder, from there on: the files of a folder before its subfolders, sorted. Links are left out.
	method FilesBelow(folder: string) returns (names: seq<string>, bytes: nat) {
		var found, size := FilesBelowRaw(folder);
		return found, if size < 0 then 0 else size;
	}

	// How many files are below a folder, and how many of these have one of the extensions. What is in folders whose names
	// are in `skipped` does not count.
	method CountBelow(folder: string, extensions: seq<string>, skipped: seq<string>) returns (all: nat, some: nat) {
		var a, s := CountBelowRaw(folder, extensions, skipped);
		return if a < 0 then 0 else a, if s < 0 then 0 else s;
	}

	method {:extern "Adapters.DiskExterns", "StartCopy"} {:axiom} StartCopyRaw(source: string, to: string) returns (copying: Copying, number: int32, message: string)
	method {:extern "Adapters.DiskExterns", "CreateZip"} {:axiom} CreateZipRaw(path: string) returns (zip: Zip, number: int32, message: string)
	method {:extern "Adapters.DiskExterns", "MoveNew"} MoveNewRaw(source: string, to: string) returns (number: int32, message: string)
	method {:extern "Adapters.DiskExterns", "SizeOf"} SizeOfRaw(path: string) returns (bytes: int)
	method {:extern "Adapters.DiskExterns", "FreeSpace"} FreeSpaceRaw(path: string) returns (bytes: int)
	method {:extern "Adapters.DiskExterns", "FilesBelow"} FilesBelowRaw(folder: string) returns (names: seq<string>, bytes: int)
	method {:extern "Adapters.DiskExterns", "CountBelow"} CountBelowRaw(folder: string, extensions: seq<string>, skipped: seq<string>) returns (all: int, some: int)

	// Whether this user can make files in the folder.
	method {:extern "Adapters.DiskExterns", "CanWriteTo"} CanWriteTo(folder: string) returns (can: bool)

	// The path without links and "..". When nothing is there, as far as there is something.
	method {:extern "Adapters.DiskExterns", "RealPath"} RealPath(path: string) returns (resolved: string)

	// The address of this machine in its network, or "127.0.0.1" without one.
	method {:extern "Adapters.DiskExterns", "LanAddress"} LanAddress() returns (address: string)

	// Hours and minutes of now, on the clock of this machine.
	method {:extern "Adapters.DiskExterns", "LocalTime"} LocalTime() returns (hour: int32, minute: int32)
}
