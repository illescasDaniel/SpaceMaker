// A client of the ADB server protocol over TCP: the phones, their shell and the files on them, without the `adb` program.
// The first part is pure: the quoting for the phone's shell, the commands and the reading of what comes back. The methods
// after it only move bytes. Each call has a connection of its own.
module Adapters.Adb {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Plus.Buffers
	import Tcp = Plus.Tcp
	import Files = Plus.Files
	import Utf8 = Plus.Utf8
	import Text = Plus.Text
	import Parse = Plus.Parse
	import Sort = Plus.Sort
	import Hex = Plus.Hex

	datatype Error = NoServer | Refused(message: string) | Broken(message: string)

	function Describe(error: Error): string {
		match error
		case NoServer => "no ADB server is running"
		case Refused(message) => "the phone refused: " + message
		case Broken(message) => "the connection to the phone failed: " + message
	}

	// `name` is the model of the phone; `label`, as the Python calls it, is a word of Dafny.
	datatype Device = Device(id: string, name: string)
	datatype Server = Server(host: string, port: nat)
	const Local := Server("127.0.0.1", 5037)

	const MediaRoots: seq<string> := [
		"/sdcard/DCIM",
		"/sdcard/Pictures",
		"/sdcard/Movies",
		"/storage/emulated/0/DCIM",
		"/storage/emulated/0/Pictures"
	]

	const FileRoots: seq<string> := [
		"/sdcard/Download",
		"/sdcard/Documents",
		"/sdcard/DCIM",
		"/sdcard/Pictures",
		"/sdcard/Movies",
		"/sdcard/Music",
		"/storage/emulated/0/Download",
		"/storage/emulated/0/Documents",
		"/storage/emulated/0/DCIM",
		"/storage/emulated/0/Pictures",
		"/storage/emulated/0/Movies",
		"/storage/emulated/0/Music"
	]

	// ---------------------------------------------------------------- quoting for the phone's shell

	// One word in single quotes. A quote inside ends the quoted part, is written as \' and starts the next one.
	function Escaped(s: string): string {
		if |s| == 0 then ""
		else (if s[0] == '\'' then "'\\''" else [s[0]]) + Escaped(s[1..])
	} by method {
		var n := Size(s);
		var out := new Buffer<char>();
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all + Escaped(s[i..]) == Escaped(s)
		{
			assert s[i..][1..] == s[i + 1..];
			if s[i] == '\'' {
				out.PutAll("'\\''");
			} else {
				out.Put(s[i]);
			}
		}
		var done := out.Contents();
		return done;
	}

	function Quoted(s: string): string {
		"'" + Escaped(s) + "'"
	}

	// How sh reads quotes: the text that a line stands for, when all of it is one plain word. `None` when anything in it
	// could do something else: a character outside quotes (other than a quote or an escaped character), or a quote
	// that is not closed.
	ghost function Unquoted(line: string, inside: bool): Option<string>
		decreases |line|
	{
		if |line| == 0 then
			if inside then None else Some("")
		else if inside then
			if line[0] == '\'' then Unquoted(line[1..], false) else Before([line[0]], Unquoted(line[1..], true))
		else if line[0] == '\'' then
			Unquoted(line[1..], true)
		else if line[0] == '\\' && |line| >= 2 && line[1] != '\n' then
			Before([line[1]], Unquoted(line[2..], false))
		else
			None
	}

	ghost function Before(start: string, rest: Option<string>): Option<string> {
		match rest
		case None => None
		case Some(text) => Some(start + text)
	}

	lemma BeforeNothing(rest: Option<string>)
		ensures Before("", rest) == rest
	{
		if rest.Some? {
			assert "" + rest.value == rest.value;
		}
	}

	lemma BeforeTwice(first: string, second: string, rest: Option<string>)
		ensures Before(first, Before(second, rest)) == Before(first + second, rest)
	{
		if rest.Some? {
			assert first + (second + rest.value) == (first + second) + rest.value;
		}
	}

	// How the shell reads what one character became, inside quotes.
	lemma CharIsRead(c: char, tail: string)
		ensures Unquoted((if c == '\'' then "'\\''" else [c]) + tail, true) == Before([c], Unquoted(tail, true))
	{
		if c == '\'' {
			// Out of the quotes, an escaped quote, into quotes again.
			var line := "'\\''" + tail;
			var outside := line[1..];
			var after := outside[2..];
			assert |outside| >= 2 && outside[0] == '\\' && outside[1] == '\'';
			assert after == "'" + tail && after[1..] == tail;
			assert Unquoted(after, false) == Unquoted(tail, true);
			assert Unquoted(outside, false) == Before("'", Unquoted(after, false));
		} else {
			assert ([c] + tail)[1..] == tail;
		}
	}

	lemma EscapedIsRead(s: string, rest: string)
		ensures Unquoted(Escaped(s) + "'" + rest, true) == Before(s, Unquoted(rest, false))
	{
		if |s| == 0 {
			assert Escaped(s) + "'" + rest == "'" + rest;
			assert ("'" + rest)[1..] == rest;
			BeforeNothing(Unquoted(rest, false));
		} else {
			var first := if s[0] == '\'' then "'\\''" else [s[0]];
			var tail := Escaped(s[1..]) + "'" + rest;
			assert Escaped(s) + "'" + rest == first + tail;
			CharIsRead(s[0], tail);
			EscapedIsRead(s[1..], rest);
			BeforeTwice([s[0]], s[1..], Unquoted(rest, false));
			assert [s[0]] + s[1..] == s;
		}
	}

	// A file name never becomes a command: the shell reads exactly the name, and is outside quotes after it, so that
	// what follows is read as if the name was not there.
	lemma QuotedIsOneWord(s: string, rest: string)
		ensures Unquoted(Quoted(s) + rest, false) == Before(s, Unquoted(rest, false))
		ensures Unquoted(Quoted(s), false) == Some(s)
	{
		EscapedIsRead(s, rest);
		assert (Quoted(s) + rest)[1..] == Escaped(s) + "'" + rest;
		EscapedIsRead(s, "");
		assert Quoted(s)[1..] == Escaped(s) + "'" + "";
		assert s + "" == s;
	}

	// ---------------------------------------------------------------- commands

	// A path that a command can name. A NUL would cut the command short, and a relative one could be an option of `find`.
	predicate IsFilePath(path: string) {
		|path| > 0 && path[0] == '/' && '\0' !in path
	}

	function Usable(roots: seq<string>): seq<string> {
		if |roots| == 0 then []
		else (if IsFilePath(roots[0]) then [roots[0]] else []) + Usable(roots[1..])
	}

	function FindStart(roots: seq<string>): string
		requires |roots| > 0
	{
		"find " + Text.Join(seq(|roots|, i requires 0 <= i < |roots| => Quoted(roots[i])), " ") + " -type f"
	}

	// A NUL ends each name, so that a line break in a name stays a part of it.
	function FindCommand(roots: seq<string>): string
		requires |roots| > 0
	{
		FindStart(roots) + " -print0 2>/dev/null || true"
	}

	// `stat` of toybox has no --printf for a NUL. It ends each line with a line break, and "//" before it cannot be
	// part of a path that `find` makes, since a name has no "/" in it.
	function SizesCommand(roots: seq<string>): string
		requires |roots| > 0
	{
		FindStart(roots) + " -exec stat -c '%s/%n//' {} + 2>/dev/null || true"
	}

	function KindCommand(path: string): string {
		var q := Quoted(path);
		"if [ -f " + q + " ]; then echo file; elif [ -d " + q + " ]; then echo dir; else echo missing; fi"
	}

	function SizeCommand(path: string): string {
		var q := Quoted(path);
		"stat -c %s -- " + q + " 2>/dev/null || wc -c 2>/dev/null < " + q
	}

	// The shell of this protocol says nothing about the exit code, so success is said in words.
	function DeleteCommand(path: string): string {
		"rm -f -- " + Quoted(path) + " 2>&1 && echo removed"
	}

	// ---------------------------------------------------------------- the protocol

	const MostRequest := 0xFFFF

	// A request: four hex digits of the length, then the text.
	function Framed(service: string): (r: Option<seq<uint8>>)
		ensures r.Some? ==> 4 <= |r.value| <= 4 + MostRequest
	{
		var body := Utf8.Encode(service);
		if |body| > MostRequest then None else Some(LengthDigits(|body|) + body)
	}

	function LengthDigits(n: nat): (digits: seq<uint8>)
		requires n <= MostRequest
		ensures |digits| == 4
	{
		var text := Hex.OfBytes([(n / 256) as uint8, (n % 256) as uint8]);
		DigitsAreAscii([(n / 256) as uint8, (n % 256) as uint8]);
		Utf8.EncodeAscii(text);
		Utf8.Encode(text)
	}

	lemma DigitsAreAscii(bytes: seq<uint8>)
		ensures forall i | 0 <= i < |Hex.OfBytes(bytes)| :: Hex.OfBytes(bytes)[i] < '\U{80}'
	{
		var text := Hex.OfBytes(bytes);
		forall i | 0 <= i < |text| ensures text[i] < '\U{80}' {
			Hex.OfBytesIsDigits(bytes, i);
		}
	}

	function LengthOfDigits(digits: seq<uint8>): (r: Option<nat>)
		ensures r.Some? ==> r.value <= MostRequest
	{
		match Hex.ToBytes(Utf8.DecodeAll(digits))
		case Failure(_) => None
		case Success(bytes) => if |bytes| == 2 then Some(bytes[0] as nat * 256 + bytes[1] as nat) else None
	}

	lemma LengthIsReadBack(n: nat)
		requires n <= MostRequest
		ensures LengthOfDigits(LengthDigits(n)) == Some(n)
	{
		var bytes := [(n / 256) as uint8, (n % 256) as uint8];
		var text := Hex.OfBytes(bytes);
		Utf8.DecodeEncode(text);
		Utf8.DecodeAllOfText(Utf8.Encode(text));
		Hex.ToBytesOfBytes(bytes);
	}

	// A sync message: four letters and a length of four bytes, the lowest first.
	const Okay: seq<uint8> := [0x4F, 0x4B, 0x41, 0x59]
	const Fail: seq<uint8> := [0x46, 0x41, 0x49, 0x4C]
	const Data: seq<uint8> := [0x44, 0x41, 0x54, 0x41]
	const Done: seq<uint8> := [0x44, 0x4F, 0x4E, 0x45]
	const Recv: seq<uint8> := [0x52, 0x45, 0x43, 0x56]

	// What adb itself takes at most in one message.
	const MostData := 0x1_0000

	function LittleEndian(n: nat): (bytes: seq<uint8>)
		requires n < 0x1_0000_0000
		ensures |bytes| == 4
	{
		[(n % 256) as uint8, (n / 0x100 % 256) as uint8, (n / 0x1_0000 % 256) as uint8, (n / 0x100_0000) as uint8]
	}

	function OfLittleEndian(bytes: seq<uint8>): (n: nat)
		requires |bytes| == 4
		ensures n < 0x1_0000_0000
	{
		bytes[0] as nat + bytes[1] as nat * 0x100 + bytes[2] as nat * 0x1_0000 + bytes[3] as nat * 0x100_0000
	}

	lemma LittleEndianIsReadBack(n: nat)
		requires n < 0x1_0000_0000
		ensures OfLittleEndian(LittleEndian(n)) == n
	{
	}

	datatype Reply = Chunk(size: nat) | End | Failed(size: nat)

	// The start of an answer to RECV. `None` for what no adb sends, also a length that is too large to believe.
	function ReplyOf(header: seq<uint8>): (r: Option<Reply>)
		requires |header| == 8
		ensures r.Some? && r.value.Chunk? ==> 0 < r.value.size <= MostData
		ensures r.Some? && r.value.Failed? ==> r.value.size <= MostData
	{
		var id := header[..4];
		var size := OfLittleEndian(header[4..]);
		if id == Done then Some(End)
		else if size > MostData then None
		else if id == Fail then Some(Failed(size))
		else if id == Data && size > 0 then Some(Chunk(size))
		else None
	}

	// ---------------------------------------------------------------- what the phone says

	// The serial of a line of `host:devices` for a phone that is ready.
	function ReadySerial(line: string): Option<string> {
		var parts := Text.Split(line, '\t');
		if |parts| == 2 && parts[1] == "device" && |parts[0]| > 0 then Some(parts[0]) else None
	}

	function ReadySerials(lines: seq<string>): seq<string> {
		if |lines| == 0 then []
		else ReadySerials(lines[..|lines| - 1]) + (match ReadySerial(lines[|lines| - 1]) case Some(serial) => [serial] case None => [])
	} by method {
		var n := Size(lines);
		var out := new Buffer<string>();
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == ReadySerials(lines[..i])
		{
			assert lines[..i + 1][..i] == lines[..i];
			var serial := ReadySerial(lines[i]);
			if serial.Some? {
				out.Put(serial.value);
			}
		}
		assert lines[..|lines|] == lines;
		var done := out.Contents();
		return done;
	}

	// The names of `find -print0`. `None` when the last one has no end: the output was cut.
	function Names(output: string): Option<seq<string>> {
		var pieces := Text.Split(output, '\0');
		if |pieces[|pieces| - 1]| == 0 then Some(pieces[..|pieces| - 1]) else None
	}

	const MostSizeDigits := 18

	// One record of SizesCommand without its end: "123//sdcard/a.jpg" is the file /sdcard/a.jpg with 123 bytes.
	function SizeRecord(record: string): (r: Option<(string, nat)>)
		ensures r.Some? ==> |r.value.0| > 0 && r.value.0[0] == '/'
	{
		match Text.IndexOf(record, '/')
		case None => None
		case Some(slash) =>
			var path := record[slash + 1..];
			if slash > MostSizeDigits || !IsFilePath(path) then None
			else
				match Parse.Nat(record[..slash])
				case Failure(_) => None
				case Success(size) => Some((path, size))
	}

	predicate EndsRecord(s: string, at: nat) {
		at + 3 <= |s| && s[at] == '/' && s[at + 1] == '/' && s[at + 2] == '\n'
	}

	function Prepend(record: (string, nat), rest: Option<seq<(string, nat)>>): Option<seq<(string, nat)>> {
		match rest
		case None => None
		case Some(records) => Some([record] + records)
	}

	// The records from `start` on, where no record ends between `start` and `at`.
	function SizesFrom(s: string, start: nat, at: nat): Option<seq<(string, nat)>>
		requires start <= at <= |s|
		decreases |s| - at
	{
		if at == |s| then
			if start == |s| then Some([]) else None
		else if EndsRecord(s, at) then
			match SizeRecord(s[start..at])
			case None => None
			case Some(record) => Prepend(record, SizesFrom(s, at + 3, at + 3))
		else SizesFrom(s, start, at + 1)
	}

	function Sizes(output: string): Option<seq<(string, nat)>> {
		SizesFrom(output, 0, 0)
	} by method {
		var n := Size(output);
		var out := new Buffer<(string, nat)>();
		var start: uint32, at: uint32 := 0, 0;
		AfterNothing(SizesFrom(output, 0, 0));
		while at < n
			invariant start <= at <= n && out.Valid() && fresh(out.Own())
			invariant Sizes(output) == After(out.all, SizesFrom(output, start as nat, at as nat))
			decreases n - at
		{
			if n - at >= 3 && output[at] == '/' && output[at + 1] == '/' && output[at + 2] == '\n' {
				var record := SizeRecord(output[start..at]);
				if record.None? { return None; }
				AfterPrepend(out.all, record.value, SizesFrom(output, at as nat + 3, at as nat + 3));
				out.Put(record.value);
				at := at + 3;
				start := at;
			} else {
				at := at + 1;
			}
		}
		if start != n { return None; }
		var done := out.Contents();
		assert done + [] == done;
		return Some(done);
	}

	ghost function After(done: seq<(string, nat)>, rest: Option<seq<(string, nat)>>): Option<seq<(string, nat)>> {
		match rest
		case None => None
		case Some(records) => Some(done + records)
	}

	lemma AfterNothing(rest: Option<seq<(string, nat)>>)
		ensures After([], rest) == rest
	{
		if rest.Some? {
			assert [] + rest.value == rest.value;
		}
	}

	lemma AfterPrepend(done: seq<(string, nat)>, record: (string, nat), rest: Option<seq<(string, nat)>>)
		ensures After(done, Prepend(record, rest)) == After(done + [record], rest)
	{
		if rest.Some? {
			assert done + ([record] + rest.value) == (done + [record]) + rest.value;
		}
	}

	// The size that SizeCommand printed last; 0 when it is none.
	function LastNumber(output: string): nat {
		var lines := Text.Lines(Text.Trim(output));
		if |lines| == 0 then 0
		else
			var last := Text.Trim(lines[|lines| - 1]);
			if |last| > MostSizeDigits then 0
			else
				match Parse.Nat(last)
				case Failure(_) => 0
				case Success(size) => size
	}

	// Of neighbours that are equal, one.
	function WithoutRepeats<T(==,0)>(s: seq<T>): seq<T> {
		if |s| == 0 then []
		else if |s| >= 2 && s[|s| - 2] == s[|s| - 1] then WithoutRepeats(s[..|s| - 1])
		else WithoutRepeats(s[..|s| - 1]) + [s[|s| - 1]]
	} by method {
		var n := Size(s);
		var out := new Buffer<T>();
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == WithoutRepeats(s[..i])
		{
			assert s[..i + 1][..i] == s[..i];
			if i == 0 || s[i - 1] != s[i] {
				out.Put(s[i]);
			}
		}
		assert s[..|s|] == s;
		var done := out.Contents();
		return done;
	}

	// As the Python lists them: each path once, by code point.
	function SortedPaths(paths: seq<string>): seq<string> {
		WithoutRepeats(Sort.Sorted(paths, Sort.Texts()))
	}

	function SortedSizes(files: seq<(string, nat)>): seq<(string, nat)> {
		WithoutRepeats(Sort.Sorted(files, Sort.OnKey((file: (string, nat)) => file.0, Sort.Texts())))
	}

	// ---------------------------------------------------------------- connections

	// Milliseconds without an answer, for one read or write.
	const ShellTime := 20_000
	const FindTime := 120_000
	const PullTime := 60_000

	// No listing is longer than this; what is, is not believed.
	const MostOutput := 0x400_0000
	const MostFile := 0x100_0000_0000

	function Lost(error: Tcp.Error): Error {
		Broken(Tcp.Describe(error))
	}

	method ReadExactly(connection: Tcp.Connection, count: nat) returns (r: Result<seq<uint8>, Error>)
		ensures r.Success? ==> |r.value| == count
	{
		var read := connection.Read(count);
		if read.Failure? { return Failure(Lost(read.error)); }
		if |read.value| != count { return Failure(Broken("the answer is cut short")); }
		return Success(read.value);
	}

	// A length of four hex digits, then so many bytes of text.
	method ReadMessage(connection: Tcp.Connection) returns (r: Result<string, Error>) {
		var digits :- ReadExactly(connection, 4);
		var length := LengthOfDigits(digits);
		if length.None? { return Failure(Broken("no length where one is expected")); }
		var bytes :- ReadExactly(connection, length.value);
		return Success(Utf8.DecodeAll(bytes));
	}

	method Request(connection: Tcp.Connection, service: string) returns (r: Result<(), Error>) {
		var framed := Framed(service);
		if framed.None? { return Failure(Broken("the request is too long")); }
		var written := connection.Write(framed.value);
		if written.Failure? { return Failure(Lost(written.error)); }
		var status :- ReadExactly(connection, 4);
		if status == Okay { return Success(()); }
		if status != Fail { return Failure(Broken("neither OKAY nor FAIL")); }
		var message :- ReadMessage(connection);
		return Failure(Refused(message));
	}

	method Connect(server: Server, time: nat) returns (r: Result<Tcp.Connection, Error>) {
		var connected := Tcp.Connect(server.host, server.port, Tcp.Plain, time);
		if connected.Failure? { return Failure(NoServer); }
		return Success(connected.value);
	}

	// A connection on which the service of one phone has started.
	method Open(server: Server, id: string, service: string, time: nat) returns (r: Result<Tcp.Connection, Error>) {
		var connection :- Connect(server, time);
		var started := Request(connection, "host:transport:" + id);
		if started.Success? {
			started := Request(connection, service);
		}
		if started.Failure? {
			connection.Close();
			return Failure(started.error);
		}
		return Success(connection);
	}

	// All that comes until the other side closes.
	method ReadAll(connection: Tcp.Connection) returns (r: Result<seq<uint8>, Error>) {
		var out := new Buffer<uint8>();
		var total := 0;
		while total <= MostOutput
			invariant out.Valid() && fresh(out.Own())
			decreases MostOutput - total
		{
			var some := connection.ReadSome(0x1_0000);
			if some.Failure? { return Failure(Lost(some.error)); }
			if |some.value| == 0 {
				var all := out.Contents();
				return Success(all);
			}
			out.PutAll(some.value);
			total := total + |some.value|;
		}
		return Failure(Broken("the output is too long"));
	}

	method Run(server: Server, id: string, command: string, time: nat) returns (r: Result<string, Error>) {
		var connection :- Open(server, id, "shell:" + command, time);
		var bytes := ReadAll(connection);
		connection.Close();
		if bytes.Failure? { return Failure(bytes.error); }
		return Success(Utf8.DecodeAll(bytes.value));
	}

	// ---------------------------------------------------------------- the phones and their files

	method Devices(server: Server) returns (r: Result<seq<Device>, Error>) {
		var connection :- Connect(server, ShellTime);
		var listed := Request(connection, "host:devices");
		var text: Result<string, Error> := Failure(NoServer);
		if listed.Success? {
			text := ReadMessage(connection);
		}
		connection.Close();
		if listed.Failure? { return Failure(listed.error); }
		if text.Failure? { return Failure(text.error); }
		var serials := ReadySerials(Text.Split(text.value, '\n'));
		var devices := new Buffer<Device>();
		for i := 0 to |serials|
			invariant devices.Valid() && fresh(devices.Own())
		{
			// A phone that does not tell its model is still a phone: it goes by its serial.
			var answer := Run(server, serials[i], "getprop ro.product.model", ShellTime);
			var model := if answer.Success? then Text.Trim(answer.value) else "";
			devices.Put(Device(serials[i], if |model| == 0 then serials[i] else model));
		}
		var all := devices.Contents();
		return Success(all);
	}

	method Shell(server: Server, id: string, command: string) returns (r: Result<string, Error>) {
		r := Run(server, id, command, ShellTime);
	}

	// The paths of all regular files below these folders, as `find` names them.
	method Find(server: Server, id: string, roots: seq<string>) returns (r: Result<seq<string>, Error>) {
		var usable := Usable(roots);
		if |usable| == 0 { return Success([]); }
		var output :- Run(server, id, FindCommand(usable), FindTime);
		var names := Names(output);
		if names.None? { return Failure(Broken("the list of files is cut short")); }
		return Success(names.value);
	}

	method FilesBelow(server: Server, id: string, roots: seq<string>) returns (r: Result<seq<string>, Error>) {
		var names :- Find(server, id, roots);
		return Success(SortedPaths(names));
	}

	// The files that the extras stand for. `candidates` says where an extra can be; the first that is there counts.
	// The files of a folder come with their sizes, as SizesBelow tells them; an extra that is a file has 0: nobody asked.
	method FilesOfExtras(server: Server, id: string, extras: seq<string>, candidates: string -> seq<string>)
		returns (r: Result<seq<(string, nat)>, Error>)
	{
		var found := new Buffer<(string, nat)>();
		for i := 0 to |extras|
			invariant found.Valid() && fresh(found.Own())
		{
			var places := candidates(extras[i]);
			for k := 0 to |places|
				invariant found.Valid() && fresh(found.Own())
			{
				var path := places[k];
				if !IsFilePath(path) { continue; }
				var output :- Run(server, id, KindCommand(path), ShellTime);
				var kind := Text.Trim(output);
				if kind == "file" {
					found.Put((path, 0));
					break;
				}
				if kind == "dir" {
					var files :- SizesBelow(server, id, [path]);
					found.PutAll(files);
					break;
				}
			}
		}
		var all := found.Contents();
		return Success(SortedSizes(all));
	}

	// 0 when the phone does not say.
	method SizeOf(server: Server, id: string, path: string) returns (r: Result<nat, Error>) {
		if !IsFilePath(path) { return Success(0); }
		var output :- Run(server, id, SizeCommand(path), ShellTime);
		return Success(LastNumber(output));
	}

	// The files below these folders with their sizes, in one command, since one for each file takes minutes for
	// thousands of them. A phone whose `find` or `stat` cannot do it (the output is then empty or something else) is
	// asked file by file.
	method SizesBelow(server: Server, id: string, roots: seq<string>) returns (r: Result<seq<(string, nat)>, Error>) {
		var usable := Usable(roots);
		if |usable| == 0 { return Success([]); }
		var output :- Run(server, id, SizesCommand(usable), FindTime);
		var sizes := Sizes(output);
		if sizes.Some? && |sizes.value| > 0 {
			return Success(SortedSizes(sizes.value));
		}
		var paths :- FilesBelow(server, id, usable);
		var files := new Buffer<(string, nat)>();
		for i := 0 to |paths|
			invariant files.Valid() && fresh(files.Own())
		{
			var size :- SizeOf(server, id, paths[i]);
			files.Put((paths[i], size));
		}
		var all := files.Contents();
		return Success(all);
	}

	// ---------------------------------------------------------------- copy and delete

	// Takes the messages of an answer to RECV and writes their data, until DONE. The number of bytes written.
	method Receive(connection: Tcp.Connection, file: Files.Writer) returns (r: Result<nat, Error>) {
		var total := 0;
		while total <= MostFile
			decreases MostFile - total
		{
			var header :- ReadExactly(connection, 8);
			var reply := ReplyOf(header);
			match reply {
				case None =>
					return Failure(Broken("the phone sent what no adb sends"));
				case Some(End) =>
					return Success(total);
				case Some(Failed(size)) =>
					var message :- ReadExactly(connection, size);
					return Failure(Refused(Utf8.DecodeAll(message)));
				case Some(Chunk(size)) =>
					var bytes :- ReadExactly(connection, size);
					var written := file.WriteBytes(bytes);
					if written.Failure? { return Failure(Broken(Files.Describe(written.error))); }
					total := total + size;
			}
		}
		return Failure(Broken("the file is too large"));
	}

	// Copies a file of the phone into the file `to`, in pieces. The folders of `to` exist. After a failure there is no
	// file: half of one would look like a copy.
	method Pull(server: Server, id: string, path: string, to: string) returns (r: Result<nat, Error>) {
		var name := Utf8.Encode(path);
		if !IsFilePath(path) || |name| > MostRequest { return Failure(Refused("not a file path")); }
		var connection :- Open(server, id, "sync:", PullTime);
		var asked := connection.Write(Recv + LittleEndian(|name|) + name);
		if asked.Failure? {
			connection.Close();
			return Failure(Lost(asked.error));
		}
		var file := Files.OpenWrite(to);
		if file.Failure? {
			connection.Close();
			return Failure(Broken(Files.Describe(file.error)));
		}
		r := Receive(connection, file.value);
		connection.Close();
		var closed := file.value.Close();
		if r.Success? && closed.Failure? {
			r := Failure(Broken(Files.Describe(closed.error)));
		}
		if r.Failure? {
			var _ := Files.Delete(to);
		}
	}

	method Delete(server: Server, id: string, path: string) returns (r: Result<(), Error>) {
		if !IsFilePath(path) { return Failure(Refused("not a file path")); }
		var output :- Run(server, id, DeleteCommand(path), ShellTime);
		var said := Text.Trim(output);
		if said == "removed" { return Success(()); }
		if |said| == 0 { return Failure(Broken("no answer to the deletion")); }
		return Failure(Refused(said));
	}
}
