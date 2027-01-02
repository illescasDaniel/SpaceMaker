// The pure parts of Adapters.Adb: quoting, commands and the reading of what the phone says.
module AdbTests {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Adb = Adapters.Adb
	import Utf8 = Plus.Utf8

	method {:test} TestQuoted() {
		var cases := [
			("", "''"),
			("a b.jpg", "'a b.jpg'"),
			("it's; rm -rf $HOME", "'it'\\''s; rm -rf $HOME'"),
			("''", "''\\'''\\'''")
		];
		for i := 0 to |cases| {
			expect Adb.Quoted(cases[i].0) == cases[i].1, cases[i].0;
		}
	}

	method {:test} TestRequestIsFramed() {
		var framed := Adb.Framed("host:devices");
		expect framed == Some(Utf8.Encode("000chost:devices"));
		expect Adb.LengthOfDigits(Utf8.Encode("000C")) == Some(12);
		var bad := ["00", "zzzz", "-001", "é12"];
		for i := 0 to |bad| {
			expect Adb.LengthOfDigits(Utf8.Encode(bad[i])) == None, bad[i];
		}
	}

	method {:test} TestSyncReplies() {
		var cases: seq<(seq<uint8>, Option<Adb.Reply>)> := [
			(Adb.Data + [0, 0, 1, 0], Some(Adb.Chunk(0x1_0000))),
			(Adb.Data + [1, 0, 1, 0], None),
			(Adb.Data + [0, 0, 0, 0], None),
			(Adb.Done + [9, 9, 9, 9], Some(Adb.End)),
			(Adb.Fail + [3, 0, 0, 0], Some(Adb.Failed(3))),
			(Adb.Okay + [3, 0, 0, 0], None)
		];
		for i := 0 to |cases| {
			expect Adb.ReplyOf(cases[i].0) == cases[i].1;
		}
		expect Adb.LittleEndian(0x01020304) == [4, 3, 2, 1];
	}

	method {:test} TestOnlyReadyPhones() {
		var serials := Adb.ReadySerials(["abc\tdevice", "def\toffline", "ghi\tunauthorized", "192.168.1.2:5555\tdevice", ""]);
		expect serials == ["abc", "192.168.1.2:5555"];
	}

	method {:test} TestNamesKeepLineBreaks() {
		expect Adb.Names("") == Some([]);
		expect Adb.Names("/a\nb\U{0}/c \U{0}") == Some(["/a\nb", "/c "]);
		expect Adb.Names("/a\U{0}/cut") == None;
	}

	method {:test} TestSizes() {
		var cases: seq<(string, Option<seq<(string, nat)>>)> := [
			("", Some([])),
			("3//sdcard/a b//\n0//sdcard/x\ny.jpg//\n", Some([("/sdcard/a b", 3), ("/sdcard/x\ny.jpg", 0)])),
			("12//sdcard/ends in a line break\n//\n", Some([("/sdcard/ends in a line break\n", 12)])),
			("3//sdcard/cut", None),
			("find: bad argument\n", None),
			("x//sdcard/a//\n", None),
			("3/relative//\n", None)
		];
		for i := 0 to |cases| {
			expect Adb.Sizes(cases[i].0) == cases[i].1, cases[i].0;
		}
	}

	method {:test} TestLastNumber() {
		var cases := [("123\n", 123), ("sh: no stat\n 7\r\n", 7), ("", 0), ("No such file\n", 0)];
		for i := 0 to |cases| {
			expect Adb.LastNumber(cases[i].0) == cases[i].1, cases[i].0;
		}
	}

	method {:test} TestPathsAreSortedAndOnce() {
		expect Adb.SortedPaths(["/b", "/a", "/b", "/B"]) == ["/B", "/a", "/b"];
		expect Adb.SortedSizes([("/b", 1), ("/a", 2), ("/b", 1)]) == [("/a", 2), ("/b", 1)];
		expect Adb.Usable(["/a", "-delete", "", "b", "/c\U{0}"]) == ["/a"];
	}
}
