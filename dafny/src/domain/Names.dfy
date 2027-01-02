// Names of files, folders and entries of zips: which text is a name, and how clashes get a number.
// Also the texts of messages and the Content-Disposition header, which are made from names and texts.
module Domain.Names {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Buffers
	import Plus.Format
	import Plus.Text
	import Plus.Url
	import Plus.Utf8

	// ---------------------------------------------------------------- lists

	// Those that `keep` accepts, in their order.
	// T(0): without it Dafny 4.11 writes C# that does not compile, for the buffer.
	function Filter<T(0)>(xs: seq<T>, keep: T -> bool): (r: seq<T>)
		ensures forall x <- r :: x in xs && keep(x)
	{
		if |xs| == 0 then []
		else Filter(xs[..|xs| - 1], keep) + (if keep(xs[|xs| - 1]) then [xs[|xs| - 1]] else [])
	} by method {
		var n := Buffers.Size(xs);
		var out := new Buffers.Buffer<T>();
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == Filter(xs[..i], keep)
		{
			assert xs[..i + 1][..i] == xs[..i];
			if keep(xs[i]) {
				out.Put(xs[i]);
			}
		}
		assert xs[..n] == xs;
		r := out.Contents();
	}

	// Whether `p` accepts one of them.
	predicate Any<T>(xs: seq<T>, p: T -> bool) {
		exists i | 0 <= i < |xs| :: p(xs[i])
	} by method {
		var n := Buffers.Size(xs);
		for i: uint32 := 0 to n
			invariant forall k | 0 <= k < i as int :: !p(xs[k])
		{
			if p(xs[i]) {
				return true;
			}
		}
		return false;
	}

	// ---------------------------------------------------------------- trimming

	// What Python's str.strip removes: more than ASCII whitespace.
	predicate IsSpace(c: char) {
		c == ' ' || '\t' <= c <= '\r' || '\U{1C}' <= c <= '\U{1F}' || c == '\U{85}' || c == '\U{A0}' || c == '\U{1680}'
		|| '\U{2000}' <= c <= '\U{200A}' || c == '\U{2028}' || c == '\U{2029}' || c == '\U{202F}' || c == '\U{205F}'
		|| c == '\U{3000}'
	}

	function StripStart(s: string): (r: string)
		ensures |r| <= |s| && r == s[|s| - |r|..]
		ensures |r| > 0 ==> !IsSpace(r[0])
	{
		if |s| > 0 && IsSpace(s[0]) then StripStart(s[1..]) else s
	} by method {
		var n := Buffers.Size(s);
		var i: uint32 := 0;
		assert s[0..] == s;
		while i < n && IsSpace(s[i])
			invariant i <= n
			invariant StripStart(s) == StripStart(s[i..])
		{
			assert s[i..][1..] == s[i + 1..];
			i := i + 1;
		}
		return if i == 0 then s else s[i..];
	}

	function StripEnd(s: string): (r: string)
		ensures r <= s
		ensures |r| > 0 ==> !IsSpace(r[|r| - 1])
	{
		if |s| > 0 && IsSpace(s[|s| - 1]) then StripEnd(s[..|s| - 1]) else s
	} by method {
		var n := Buffers.Size(s);
		var i := n;
		assert s[..|s|] == s;
		while i > 0 && IsSpace(s[i - 1])
			invariant i as int <= |s|
			invariant StripEnd(s) == StripEnd(s[..i])
		{
			assert s[..i][..i - 1] == s[..i - 1];
			i := i - 1;
		}
		return if i == n then s else s[..i];
	}

	function Strip(s: string): string {
		StripEnd(StripStart(s))
	}

	lemma StripKeepsSegments(s: string)
		requires IsSegment(s)
		ensures IsSegment(Strip(s))
	{
		reveal IsSegment();
		var tail := StripStart(s);
		assert forall c <- tail :: c in s;
		assert forall c <- Strip(s) :: c in tail;
	}

	// ---------------------------------------------------------------- one name

	// A Windows path may come from a browser, so both are separators.
	predicate IsSeparator(c: char) {
		c == '/' || c == '\\'
	}

	// Without a separator.
	// Opaque: with its quantifiers over characters in sight, the proofs about lists of parts time out.
	opaque predicate IsSegment(s: string) {
		'/' !in s && '\\' !in s
	}

	function Segments(path: string): (r: seq<string>)
		ensures |r| >= 1
		ensures forall s <- r :: IsSegment(s)
	{
		Text.PartsHaveNoSeparator(path, IsSeparator);
		reveal IsSegment();
		Text.SplitBy(path, IsSeparator)
	}

	// One path segment that can be joined to a folder.
	predicate IsName(s: string) {
		|s| > 0 && s != "." && s != ".." && '/' !in s && '\\' !in s && '\0' !in s
	}

	function CleanName(raw: string): (r: Option<string>)
		ensures r.Some? ==> IsName(r.value)
	{
		var name := Strip(raw);
		if IsName(name) then Some(name) else None
	}

	// Empty and "." segments name nothing, as in Python's PurePosixPath.
	predicate IsReal(segment: string) {
		segment != "" && segment != "."
	}

	function LastReal(segments: seq<string>): (r: Option<string>)
		ensures r.Some? ==> r.value in segments && IsReal(r.value)
	{
		var named := Filter(segments, IsReal);
		if |named| == 0 then None else Some(named[|named| - 1])
	}

	const FallbackUpload := "upload.bin"

	function LeafName(raw: string): (r: string)
		ensures IsName(r)
	{
		var leaf := LastReal(Segments(raw));
		if leaf.Some? && IsName(leaf.value) then leaf.value else FallbackUpload
	}

	// Stem and suffix: ".bashrc" has no suffix, "a.tar.gz" is ("a.tar", ".gz").
	// The stem keeps the folders, so that a numbered entry of a zip stays in its folder.
	function SplitName(name: string): (r: (string, string))
		ensures r.0 + r.1 == name
	{
		var dot := Text.LastIndexOf(name, '.');
		var slash := Text.LastIndexOf(name, '/');
		var start := if slash.Some? then slash.value + 1 else 0;
		if dot.Some? && start < dot.value < |name| - 1 then (name[..dot.value], name[dot.value..])
		else (name, "")
	}

	// ---------------------------------------------------------------- numbering

	function Numbered(stem: string, suffix: string, n: nat): string {
		stem + " (" + Format.Nat(n) + ")" + suffix
	}

	lemma NumberedInjective(stem: string, suffix: string, a: nat, b: nat)
		requires Numbered(stem, suffix, a) == Numbered(stem, suffix, b)
		ensures a == b
	{
		var x, y := Format.Nat(a), Format.Nat(b);
		assert |x| == |y|;
		assert Numbered(stem, suffix, a)[|stem| + 2..|stem| + 2 + |x|] == x;
		assert Numbered(stem, suffix, b)[|stem| + 2..|stem| + 2 + |y|] == y;
		Format.ParseNat(a);
		Format.ParseNat(b);
	}

	// The first `count` numbered names, which are all different.
	ghost function Candidates(stem: string, suffix: string, count: nat): (r: set<string>)
		ensures |r| == count
		ensures forall c <- r :: exists k: nat :: 2 <= k < count + 2 && c == Numbered(stem, suffix, k)
	{
		if count == 0 then {}
		else
			var before := Candidates(stem, suffix, count - 1);
			var last := Numbered(stem, suffix, count + 1);
			assert last !in before by {
				if last in before {
					var k: nat :| 2 <= k < count + 1 && last == Numbered(stem, suffix, k);
					NumberedInjective(stem, suffix, k, count + 1);
				}
			}
			before + {last}
	}

	lemma SubsetIsNoLarger<T>(a: set<T>, b: set<T>)
		requires a <= b
		ensures |a| <= |b|
		decreases |a|
	{
		if a != {} {
			var x :| x in a;
			SubsetIsNoLarger(a - {x}, b - {x});
		}
	}

	// Pigeonhole: |taken| + 1 different names cannot all be taken.
	lemma SomeNumberIsFree(stem: string, suffix: string, taken: set<string>)
		ensures exists k: nat :: 2 <= k <= |taken| + 2 && Numbered(stem, suffix, k) !in taken
	{
		var candidates := Candidates(stem, suffix, |taken| + 1);
		if candidates <= taken {
			SubsetIsNoLarger(candidates, taken);
		}
		var free :| free in candidates && free !in taken;
		var k: nat :| 2 <= k < |taken| + 3 && free == Numbered(stem, suffix, k);
	}

	function FirstFree(stem: string, suffix: string, taken: set<string>, from: nat): (n: nat)
		requires exists k: nat :: from <= k <= |taken| + 2 && Numbered(stem, suffix, k) !in taken
		ensures from <= n && Numbered(stem, suffix, n) !in taken
		decreases |taken| + 2 - from
	{
		if Numbered(stem, suffix, from) !in taken then from else FirstFree(stem, suffix, taken, from + 1)
	} by method {
		n := from;
		while Numbered(stem, suffix, n) in taken
			invariant from <= n
			invariant exists k: nat :: n <= k <= |taken| + 2 && Numbered(stem, suffix, k) !in taken
			invariant FirstFree(stem, suffix, taken, n) == FirstFree(stem, suffix, taken, from)
			decreases |taken| + 2 - n
		{
			n := n + 1;
		}
	}

	// `name`, or else "stem (2).ext", "stem (3).ext", and so on.
	function NextFree(name: string, taken: set<string>): (r: string)
		ensures r !in taken
		ensures IsName(name) ==> IsName(r)
		ensures name !in taken ==> r == name
	{
		if name !in taken then name
		else
			var (stem, suffix) := SplitName(name);
			SomeNumberIsFree(stem, suffix, taken);
			var n := FirstFree(stem, suffix, taken, 2);
			assert IsName(name) ==> IsName(Numbered(stem, suffix, n)) by {
				var digits := Format.Nat(n);
				assert '/' !in digits && '\\' !in digits && '\0' !in digits;
				assert forall c <- stem + suffix :: c in name;
			}
			Numbered(stem, suffix, n)
	}

	// The names made unique, in order.
	function UniqueNames(names: seq<string>): (r: seq<string>)
		ensures |r| == |names|
		ensures forall i, j | 0 <= i < j < |r| :: r[i] != r[j]
	{
		if |names| == 0 then []
		else
			var before := UniqueNames(names[..|names| - 1]);
			before + [NextFree(names[|names| - 1], set name <- before)]
	} by method {
		var n := Buffers.Size(names);
		var out := new Buffers.Buffer<string>();
		var taken: set<string> := {};
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == UniqueNames(names[..i])
			invariant taken == set name <- out.all
		{
			assert names[..i + 1][..i] == names[..i];
			var unique := NextFree(names[i], taken);
			out.Put(unique);
			taken := taken + {unique};
		}
		assert names[..n] == names;
		r := out.Contents();
	}

	function FolderZipName(folder: string): (r: Option<string>)
		ensures r.Some? ==> IsName(r.value)
	{
		var leaf := LastReal(Segments(folder));
		if leaf.None? then None
		else
			var name := Strip(leaf.value);
			if !IsName(name) then None
			else if Text.EndsWith(Text.ToLowerAscii(name), ".zip") then Some(name)
			else Some(name + ".zip")
	}

	// ---------------------------------------------------------------- entries of a zip

	predicate IsAsciiLetter(c: char) {
		'a' <= c <= 'z' || 'A' <= c <= 'Z'
	}

	predicate HasDriveLetter(s: string) {
		|s| >= 2 && IsAsciiLetter(s[0]) && s[1] == ':'
	}

	predicate IsUsable(part: string) {
		part != "" && part != "." && part != ".."
	}

	// A usable part of the name of an entry.
	predicate IsPart(part: string) {
		IsUsable(part) && IsSegment(part)
	}

	// The usable segments, each trimmed.
	function Parts(segments: seq<string>): (r: seq<string>) {
		if |segments| == 0 then []
		else
			var part := Strip(segments[|segments| - 1]);
			Parts(segments[..|segments| - 1]) + (if IsUsable(part) then [part] else [])
	} by method {
		var n := Buffers.Size(segments);
		var out := new Buffers.Buffer<string>();
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == Parts(segments[..i])
		{
			assert segments[..i + 1][..i] == segments[..i];
			var part := Strip(segments[i]);
			if IsUsable(part) {
				out.Put(part);
			}
		}
		assert segments[..n] == segments;
		r := out.Contents();
	}

	lemma PartsOfSegments(segments: seq<string>)
		requires forall s <- segments :: IsSegment(s)
		ensures forall part <- Parts(segments) :: IsPart(part)
	{
		hide Strip, IsUsable;
		if |segments| > 0 {
			var rest, last := segments[..|segments| - 1], segments[|segments| - 1];
			assert last in segments;
			assert forall s <- rest :: s in segments;
			StripKeepsSegments(last);
			PartsOfSegments(rest);
		}
	}

	predicate IsTraversal(segment: string) {
		Strip(segment) == ".."
	}

	lemma DriveOffKeepsSegments(part: string)
		requires |part| >= 2
		ensures IsSegment(part) ==> IsSegment(part[2..]) && IsSegment(Strip(part[2..]))
	{
		reveal IsSegment();
		if IsSegment(part) {
			assert forall c <- part[2..] :: c in part;
			StripKeepsSegments(part[2..]);
		}
	}

	// Without drive letters at its start: "C:D:x" is "x".
	function WithoutDrive(part: string): (r: string)
		ensures !HasDriveLetter(r)
		ensures IsSegment(part) ==> IsSegment(r)
		decreases |part|
	{
		if HasDriveLetter(part) then
			DriveOffKeepsSegments(part);
			WithoutDrive(Strip(part[2..]))
		else part
	}

	// The parts, so that the first one has no drive letter.
	function Rootless(parts: seq<string>): seq<string> {
		if |parts| == 0 then []
		else
			var first := WithoutDrive(parts[0]);
			if IsUsable(first) then [first] + parts[1..] else Rootless(parts[1..])
	}

	lemma RootlessParts(parts: seq<string>)
		requires forall part <- parts :: IsPart(part)
		ensures forall part <- Rootless(parts) :: IsPart(part)
		ensures |Rootless(parts)| > 0 ==> !HasDriveLetter(Rootless(parts)[0])
	{
		hide WithoutDrive, IsUsable, HasDriveLetter;
		if |parts| > 0 {
			var first := WithoutDrive(parts[0]);
			assert parts[0] in parts;
			assert forall part <- parts[1..] :: part in parts;
			if IsUsable(first) {
				assert IsPart(first);
			} else {
				RootlessParts(parts[1..]);
			}
		}
	}

	const FallbackEntry := "file"

	// The parts that make up the name of the entry, at least one.
	function EntryParts(raw: string): (r: seq<string>)
		ensures |r| >= 1 && !HasDriveLetter(r[0])
		ensures forall part <- r :: IsPart(part)
	{
		var segments := Segments(raw);
		var first := if HasDriveLetter(segments[0]) then segments[0][2..] else segments[0];
		FirstWithoutDrive(segments);
		var unrooted := segments[0 := first];
		var parts := Parts(unrooted);
		PartsOfSegments(unrooted);
		var kept := if Any(unrooted, IsTraversal) && |parts| > 0 then [parts[|parts| - 1]] else parts;
		assert forall part <- kept :: part in parts;
		var safe := Rootless(kept);
		RootlessParts(kept);
		FallbackIsPart();
		if |safe| == 0 then [FallbackEntry] else safe
	}

	lemma FirstWithoutDrive(segments: seq<string>)
		requires |segments| >= 1 && forall s <- segments :: IsSegment(s)
		ensures var first := if HasDriveLetter(segments[0]) then segments[0][2..] else segments[0];
			forall s <- segments[0 := first] :: IsSegment(s)
	{
		assert segments[0] in segments;
		if HasDriveLetter(segments[0]) {
			DriveOffKeepsSegments(segments[0]);
		}
	}

	lemma FallbackIsPart()
		ensures IsPart(FallbackEntry) && !HasDriveLetter(FallbackEntry)
	{
		reveal IsSegment();
	}

	// A safe name for an entry of a zip. A name that climbs with ".." keeps only its leaf.
	function EntryName(raw: string): (r: string)
		ensures |r| > 0 && r[0] != '/' && !HasDriveLetter(r)
		ensures forall part <- Text.Split(r, '/') :: IsUsable(part)
	{
		var parts := EntryParts(raw);
		JoinedParts(parts);
		Text.Join(parts, "/")
	}

	lemma JoinedParts(parts: seq<string>)
		requires |parts| >= 1 && !HasDriveLetter(parts[0])
		requires forall part <- parts :: IsPart(part)
		ensures var r := Text.Join(parts, "/");
			|r| > 0 && r[0] != '/' && !HasDriveLetter(r) && Text.Split(r, '/') == parts
	{
		reveal IsSegment();
		Text.SplitJoin(parts, '/');
		var first := parts[0];
		assert first in parts;
		var r := Text.Join(parts, "/");
		assert first <= r;
		assert r[0] == first[0] && first[0] in first;
		if |parts| > 1 && |first| == 1 {
			assert r[1] == '/';
		}
	}

	// ---------------------------------------------------------------- messages

	// Control characters other than tab and the line ends. Surrogates cannot be in a Dafny string.
	predicate IsForbidden(c: char) {
		(c < ' ' && c != '\t' && c != '\n' && c != '\r') || '\U{7F}' <= c <= '\U{9F}'
	}

	function MessageProblem(text: string): Option<string> {
		if |Strip(text)| == 0 then Some("text required")
		else if Any(text, IsForbidden) then Some("invalid text")
		else None
	}

	const PreviewLength := 200

	// The start of the text, and whether that is not all of it.
	function Preview(text: string): (string, bool) {
		if |text| > PreviewLength then (text[..PreviewLength], true) else (text, false)
	}

	function TwoDigits(n: nat): string {
		Text.PadStart(Format.Nat(n), 2, '0')
	}

	function MessageName(hour: nat, minute: nat): string {
		"Message " + TwoDigits(hour) + "-" + TwoDigits(minute) + ".txt"
	}

	// ---------------------------------------------------------------- Content-Disposition

	predicate IsPrintableAscii(c: char) {
		' ' <= c <= '~'
	}

	// What may be in a file name inside of a header, quoted or not.
	predicate IsKeptInHeader(c: char) {
		c != '"' && c != '\\' && ' ' <= c && c != '\U{7F}'
	}

	function AsciiChar(c: char): char {
		if c > '\U{7F}' || c == '?' then '_' else c
	}

	function AsciiOnly(s: string): (r: string)
		ensures |r| == |s|
	{
		seq(|s|, i requires 0 <= i < |s| => AsciiChar(s[i]))
	} by method {
		r := Text.Changed(s, AsciiChar);
	}

	lemma AsciiIsPrintable(s: string)
		requires forall c <- s :: IsKeptInHeader(c)
		ensures forall c <- AsciiOnly(s) :: IsPrintableAscii(c)
	{
		var ascii := AsciiOnly(s);
		forall i | 0 <= i < |ascii|
			ensures IsPrintableAscii(ascii[i])
		{
			assert s[i] in s;
		}
	}

	lemma EncodedIsPrintable(bytes: seq<uint8>)
		ensures forall c <- Url.EncodeBytes(bytes) :: IsPrintableAscii(c)
	{
		if |bytes| > 0 {
			EncodedIsPrintable(bytes[1..]);
			assert forall c <- Url.EncodeByte(bytes[0]) :: IsPrintableAscii(c);
		}
	}

	// An attachment with this name. Names that are not ASCII also get the RFC 5987 form in UTF-8.
	// Only printable ASCII comes out, so a name cannot add a header line.
	function Disposition(name: string): (r: string)
		ensures forall c <- r :: IsPrintableAscii(c)
	{
		var clean := Filter(name, IsKeptInHeader);
		var ascii := if |clean| == 0 then "download" else AsciiOnly(clean);
		AsciiIsPrintable(clean);
		assert forall c <- ascii :: IsPrintableAscii(c);
		var plain := "attachment; filename=\"" + ascii + "\"";
		if |clean| == 0 || clean == ascii then plain
		else
			EncodedIsPrintable(Utf8.Encode(clean));
			plain + "; filename*=UTF-8''" + Url.PercentEncode(clean)
	}
}
