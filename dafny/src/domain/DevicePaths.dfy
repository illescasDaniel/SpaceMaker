// Paths that come from a phone or a browser: which of them stay inside of the folder they are joined to,
// and which files of a phone are wanted.
module Domain.DevicePaths {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Names
	import Plus.Buffers
	import Plus.Text

	// ---------------------------------------------------------------- slashes

	function SlashedChar(c: char): char {
		if c == '\\' then '/' else c
	}

	function Slashed(s: string): (r: string)
		ensures |r| == |s|
	{
		seq(|s|, i requires 0 <= i < |s| => SlashedChar(s[i]))
	} by method {
		r := Text.Changed(s, SlashedChar);
	}

	function WithoutLeadingSlashes(s: string): (r: string)
		ensures |r| > 0 ==> r[0] != '/'
	{
		if |s| > 0 && s[0] == '/' then WithoutLeadingSlashes(s[1..]) else s
	} by method {
		var n := Buffers.Size(s);
		var i: uint32 := 0;
		assert s[0..] == s;
		while i < n && s[i] == '/'
			invariant i <= n
			invariant WithoutLeadingSlashes(s) == WithoutLeadingSlashes(s[i..])
		{
			assert s[i..][1..] == s[i + 1..];
			i := i + 1;
		}
		return if i == 0 then s else s[i..];
	}

	function WithoutTrailingSlashes(s: string): string {
		if |s| > 0 && s[|s| - 1] == '/' then WithoutTrailingSlashes(s[..|s| - 1]) else s
	} by method {
		var n := Buffers.Size(s);
		var i := n;
		assert s[..|s|] == s;
		while i > 0 && s[i - 1] == '/'
			invariant i as int <= |s|
			invariant WithoutTrailingSlashes(s) == WithoutTrailingSlashes(s[..i])
		{
			assert s[..i][..i - 1] == s[..i - 1];
			i := i - 1;
		}
		return if i == n then s else s[..i];
	}

	// ---------------------------------------------------------------- staying inside

	// On Windows "C:x" replaces the folder that it is joined to. Python takes any character before the colon.
	predicate HasDrive(path: string) {
		|path| >= 2 && path[1] == ':'
	}

	// Joined to a folder, the path stays in that folder.
	predicate StaysInside(relative: string) {
		|relative| > 0 && relative[0] != '/' && '\\' !in relative && '\0' !in relative && !HasDrive(relative)
		&& ".." !in Text.Split(relative, '/')
	}

	// Stays inside and names something below the folder, not the folder itself.
	predicate IsBelow(relative: string) {
		StaysInside(relative) && Names.LastReal(Text.Split(relative, '/')).Some?
	}

	function UploadPath(raw: string): (r: Option<string>)
		ensures r.Some? ==> StaysInside(r.value)
	{
		var clean := WithoutLeadingSlashes(Names.Strip(Slashed(raw)));
		if IsBelow(clean) then Some(clean) else None
	}

	// ---------------------------------------------------------------- the storage of Android

	// The names under which Android shows the storage of its user, as segments and as paths.
	const StorageRoots: seq<seq<string>> := [["storage", "self", "primary"], ["storage", "emulated", "0"], ["sdcard"]]
	const StorageRootPaths: seq<string> := ["storage/self/primary", "storage/emulated/0", "sdcard"]

	predicate StartsWithSegments(parts: seq<string>, root: seq<string>) {
		|root| <= |parts| && forall i | 0 <= i < |root| :: Text.EqualsIgnoreAsciiCase(parts[i], root[i])
	}

	// How many segments at the start are a storage root.
	function RootLength(parts: seq<string>): (n: nat)
		ensures n <= |parts|
	{
		if StartsWithSegments(parts, StorageRoots[0]) then |StorageRoots[0]|
		else if StartsWithSegments(parts, StorageRoots[1]) then |StorageRoots[1]|
		else if StartsWithSegments(parts, StorageRoots[2]) then |StorageRoots[2]|
		else 0
	}

	function WithoutStorageRoot(path: string): string {
		var parts := Text.NonEmpty(Names.Segments(Names.Strip(path)));
		Text.Join(parts[RootLength(parts)..], "/")
	}

	// A file or folder that the user added, relative to the storage.
	function ExtraPath(raw: string): (r: Option<string>)
		ensures r.Some? ==> StaysInside(r.value)
	{
		var flattened := WithoutStorageRoot(WithoutLeadingSlashes(Names.Strip(Slashed(raw))));
		var path := Text.Join(Names.Filter(Text.Split(flattened, '/'), Names.IsReal), "/");
		if StaysInside(path) then Some(path) else None
	}

	// Two extras that differ only in case are one.
	function Keys(paths: seq<string>): set<string> {
		set path <- paths :: Text.ToLowerAscii(path)
	}

	function Merged(raws: seq<string>): (r: seq<string>) {
		if |raws| == 0 then []
		else
			var before := Merged(raws[..|raws| - 1]);
			var next := ExtraPath(WithoutLeadingSlashes(raws[|raws| - 1]));
			if next.Some? && Text.ToLowerAscii(next.value) !in Keys(before) then before + [next.value] else before
	} by method {
		// With what an extra looks like in sight, the proof of the loop passes only sometimes.
		hide ExtraPath, WithoutLeadingSlashes;
		var n := Buffers.Size(raws);
		var out := new Buffers.Buffer<string>();
		var keys: set<string> := {};
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == Merged(raws[..i])
			invariant keys == Keys(out.all)
		{
			assert raws[..i + 1][..i] == raws[..i];
			var next := ExtraPath(WithoutLeadingSlashes(raws[i]));
			if next.Some? {
				var key := Text.ToLowerAscii(next.value);
				if key !in keys {
					ghost var before := out.all;
					out.Put(next.value);
					keys := keys + {key};
					assert Keys(before + [next.value]) == Keys(before) + {key};
				}
			}
		}
		assert raws[..n] == raws;
		r := out.Contents();
	}

	lemma MergedStaysInside(raws: seq<string>)
		ensures forall path <- Merged(raws) :: StaysInside(path)
	{
		hide ExtraPath, StaysInside, Keys, WithoutLeadingSlashes;
		if |raws| > 0 {
			MergedStaysInside(raws[..|raws| - 1]);
		}
	}

	function MergeExtras(existing: seq<string>, more: seq<string>): (r: seq<string>)
		ensures forall path <- r :: StaysInside(path)
	{
		MergedStaysInside(existing + more);
		Merged(existing + more)
	}

	// Where a transferred file goes, relative to the Documents folder.
	function DocumentsPath(devicePath: string): (r: Option<string>)
		ensures r.Some? ==> StaysInside(r.value)
	{
		UploadPath(WithoutStorageRoot(devicePath))
	}

	// Where an extracted photo goes, relative to the originals: the path as it is on the device.
	function LibraryPath(devicePath: string): (r: Option<string>)
		ensures r.Some? ==> StaysInside(r.value)
	{
		var relative := WithoutLeadingSlashes(devicePath);
		if IsBelow(relative) then Some(relative) else None
	}

	predicate IsRooted(lower: string, root: string) {
		lower == root || Text.StartsWith(lower, root + "/")
	}

	// The absolute paths on the device that an extra may mean.
	function ExtraCandidates(extra: string): seq<string> {
		var relative := WithoutLeadingSlashes(extra);
		var lower := Text.ToLowerAscii(relative);
		var asIs := "/" + WithoutTrailingSlashes(relative);
		if IsRooted(lower, StorageRootPaths[0]) || IsRooted(lower, StorageRootPaths[1]) || IsRooted(lower, StorageRootPaths[2])
		then [asIs]
		else [
			WithoutTrailingSlashes("/" + StorageRootPaths[0] + "/" + relative),
			WithoutTrailingSlashes("/" + StorageRootPaths[1] + "/" + relative),
			WithoutTrailingSlashes("/" + StorageRootPaths[2] + "/" + relative),
			asIs
		]
	}

	// ---------------------------------------------------------------- which files

	// No extension is longer than 4, which IsMedia relies on.
	predicate IsMediaExtension(e: string)
		ensures IsMediaExtension(e) ==> |e| <= 4
	{
		// images
		e == "jpg" || e == "jpeg" || e == "png" || e == "webp" || e == "tiff" || e == "jxl" || e == "heic" || e == "heif"
		|| e == "dng" || e == "avif" || e == "cr2" || e == "cr3" || e == "nef" || e == "nrw" || e == "arw" || e == "srf"
		|| e == "sr2" || e == "raf" || e == "orf" || e == "rw2" || e == "pef" || e == "srw"
		// videos
		|| e == "mp4" || e == "mov" || e == "mkv" || e == "webm" || e == "avi" || e == "m4v" || e == "mts" || e == "m2ts"
	}

	predicate IsMedia(path: string) {
		var dot := Text.LastIndexOf(path, '.');
		dot.Some? && |path| - dot.value - 1 <= 4 && IsMediaExtension(Text.ToLowerAscii(path[dot.value + 1..]))
	}

	predicate IsSkippedFolder(name: string) {
		name == ".thumbnails" || name == ".exports" || name == ".convert-staging"
	}

	predicate IsSkipped(path: string) {
		Names.Any(Names.Segments(path), IsSkippedFolder)
	}

	predicate IsSourceFolder(name: string) {
		Text.EqualsIgnoreAsciiCase(name, "dcim") || Text.EqualsIgnoreAsciiCase(name, "pictures")
		|| Text.EqualsIgnoreAsciiCase(name, "movies")
	}

	predicate IsTransferFolder(name: string) {
		IsSourceFolder(name) || Text.EqualsIgnoreAsciiCase(name, "download")
		|| Text.EqualsIgnoreAsciiCase(name, "documents") || Text.EqualsIgnoreAsciiCase(name, "music")
	}

	// Whether a segment of a path stands for the transfer folder: its name, or its other name.
	predicate Marks(segment: string, folder: string) {
		IsTransferFolder(folder)
		&& (Text.EqualsIgnoreAsciiCase(segment, folder)
			|| (Text.EqualsIgnoreAsciiCase(folder, "download") && Text.EqualsIgnoreAsciiCase(segment, "downloads"))
			|| (Text.EqualsIgnoreAsciiCase(folder, "documents") && Text.EqualsIgnoreAsciiCase(segment, "docs")))
	}

	predicate InSourceFolders(path: string, folders: seq<string>) {
		Names.Any(Names.Segments(path), (segment: string) =>
			IsSourceFolder(segment)
			&& Names.Any(folders, (folder: string) => Text.EqualsIgnoreAsciiCase(segment, folder)))
	}

	predicate InTransferFolders(path: string, folders: seq<string>) {
		Names.Any(Names.Segments(path), (segment: string) =>
			Names.Any(folders, (folder: string) => Marks(segment, folder)))
	}
}
