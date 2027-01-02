// The header Range, well formed and not.
module RangesTests {
	import opened Std.Wrappers
	import opened Web.Ranges
	import opened Plus.Http.Message

	method {:test} test_given_ranges_of_a_file_of_100_when_read_then_cut_to_the_file() {
		var cases := [
			("bytes=0-0", Part(0, 0)), ("bytes=0-99", Part(0, 99)), ("bytes=5-", Part(5, 99)), ("bytes=99-", Part(99, 99)),
			("bytes=50-1000", Part(50, 99)), ("bytes=-10", Part(90, 99)), ("bytes=-100", Part(0, 99)),
			("bytes=-1000", Part(0, 99)), ("bytes= 1 - 2 ", Part(1, 2)),
			("bytes=100-", Beyond), ("bytes=100-200", Beyond), ("bytes=-0", Beyond),
			("bytes=0-18446744073709551616", Part(0, 99)), ("bytes=99999999999999999999999-", Beyond),
			("bytes=-99999999999999999999999", Part(0, 99))];
		for i := 0 to |cases| {
			var range := Wanted(cases[i].0, 100);
			expect range == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_headers_that_are_not_understood_when_read_then_the_whole_file() {
		var headers := ["", "bytes", "bytes=", "bytes=-", "bytes=1", "bytes=5-4", "bytes=100-4", "bytes=a-", "bytes=-a",
			"bytes=a-5", "bytes=1-b", "bytes=--1", "bytes=1-2-3", "bytes=-1-2", "bytes=+1-2", "bytes=0x1-2", "bytes=1.0-2", "bytes=1_0-",
			"bytes=0-1,3-4", "bytes=0-1,", "items=0-1", "Bytes=0-1", " bytes=0-1", "bytes 0-1"];
		for i := 0 to |headers| {
			var range := Wanted(headers[i], 100);
			expect range == Whole, headers[i];
		}
	}

	method {:test} test_given_an_empty_file_when_any_part_is_asked_for_then_beyond() {
		var headers := ["bytes=0-", "bytes=0-0", "bytes=-1", "bytes=-0"];
		for i := 0 to |headers| {
			var range := Wanted(headers[i], 0);
			expect range == Beyond, headers[i];
		}
	}

	function Asking(headers: Headers): Request { Request(GET, "/f", "", headers, []) }

	method {:test} test_given_if_range_when_the_file_is_another_one_then_the_whole_file() {
		expect RangeFor(Asking([]), "\"t\"", 10) == Whole;
		expect RangeFor(Asking([("Range", "bytes=1-2")]), "\"t\"", 10) == Part(1, 2);
		expect RangeFor(Asking([("range", "bytes=1-2"), ("if-range", "\"t\"")]), "\"t\"", 10) == Part(1, 2);
		var others := ["\"u\"", "t", "W/\"t\"", "Wed, 21 Oct 2015 07:28:00 GMT", ""];
		for i := 0 to |others| {
			var range := RangeFor(Asking([("Range", "bytes=1-2"), ("If-Range", others[i])]), "\"t\"", 10);
			expect range == Whole, others[i];
		}
	}
}
