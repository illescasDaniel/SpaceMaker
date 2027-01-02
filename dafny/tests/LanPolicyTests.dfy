// Who is let through, and what an odd address or path does not open.
module LanPolicyTests {
	import opened Domain.LanPolicy

	const Phone := "192.168.1.20"

	method {:test} test_given_addresses_when_asked_then_only_loopback_is_this_machine() {
		var cases := [("127.0.0.1", true), ("127.255.0.9", true), ("::1", true), ("::ffff:127.0.0.1", true),
			("::ffff:192.168.1.2", false), ("127.evil", false), ("1270.0.0.1", false), ("127.0.0.256", false),
			("127.0.0.01", false), ("127.0.0", false), ("testclient", false), ("localhost", false), ("", false), (Phone, false)];
		for i := 0 to |cases| {
			var mine := IsThisMachine(cases[i].0);
			expect mine == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_a_phone_and_no_passcode_when_calling_then_only_the_list() {
		var cases := [("GET", "/", Proceed), ("HEAD", "/upload", Proceed), ("GET", "/static/js/a.js", Proceed),
			("POST", "/api/transfer", Proceed), ("GET", "/api/transfer/download-all", Proceed),
			("POST", "/api/settings", DesktopOnly), ("get", "/upload", DesktopOnly), ("DELETE", "/upload", DesktopOnly),
			("GET", "//upload", DesktopOnly), ("GET", "/upload/", DesktopOnly), ("GET", "/api%2Ftransfer%2Ftext", DesktopOnly),
			("GET", "/static/", DesktopOnly), ("GET", "/static/../api/settings", DesktopOnly),
			("GET", "/static/%2e%2e/api/settings", DesktopOnly), ("GET", "/static//etc", DesktopOnly),
			("GET", "/static/a\\..\\b", DesktopOnly), ("GET", "/gallery", DesktopOnly), ("GET", "/api/device/list", DesktopOnly)];
		for i := 0 to |cases| {
			var verdict := Judge(Phone, cases[i].0, cases[i].1, false, false);
			expect verdict == cases[i].2, cases[i].0 + " " + cases[i].1;
		}
	}

	method {:test} test_given_a_passcode_when_a_phone_calls_then_login_comes_first() {
		expect Judge(Phone, "GET", "/upload", true, false) == NeedsLogin;
		expect Judge(Phone, "GET", "/api/settings", true, false) == NeedsLogin;
		expect Judge(Phone, "POST", "/api/unlock", true, false) == Proceed;
		expect Judge(Phone, "GET", "/static/unlock.css", true, false) == Proceed;
		expect Judge(Phone, "GET", "//api/unlock", true, false) == NeedsLogin;
		expect Judge(Phone, "GET", "/upload", true, true) == Proceed;
		expect Judge(Phone, "GET", "/api/settings", true, true) == DesktopOnly;
		expect Judge("127.0.0.1", "PUT", "/api/settings", true, false) == Proceed;
	}
}
