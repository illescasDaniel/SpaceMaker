// What is refused before any route is looked at: other sites that use this machine's browser, and phones without a login.
module GuardTests {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Web.Guard
	import opened Plus.Http.Message
	import opened Application.State
	import opened Domain.Kept
	import Domain.Passcode
	import Web.Pages
	import Plus.Text

	const Phone := "192.168.1.20"
	const Lan := "192.168.1.2:8000"

	const NoLock := Initial("", DefaultPreferences, Security(None, false, Passcode.Attempts([])))

	function Locked(): App {
		NoLock.(security := Security(Some(Lock([], [], [], "the-login", "the-link")), false, Passcode.Attempts([])))
	}

	const Site := Pages.Pages(map["/static/unlock.html" := TextResponse(200, "unlock")], TextResponse(200, "app"), "v", map[])

	function Call(client: string, verb: Method, path: string, headers: Headers): Request {
		Request(verb, path, "", headers, [], client)
	}

	// 0 when it goes on.
	function Status(app: App, request: Request): nat {
		var refusal := Refusal(app, Site, 8000, request);
		if refusal.Some? then refusal.value.status else 0
	}

	method {:test} test_given_this_machine_when_the_host_is_another_name_then_refused() {
		var cases := [("localhost:8000", 0), ("LocalHost:8000", 0), ("127.0.0.1:8000", 0), ("[::1]:8000", 0),
			("evil.example:8000", 403), ("localhost.evil.example:8000", 403), ("127.0.0.1.evil.example:8000", 403),
			("localhost:8001", 403), ("localhost", 403), ("127.0.0.1:8000.evil.example", 403), ("localhost.:8000", 403),
			(Lan, 403), ("", 403)];
		var clients := ["127.0.0.1", "::1", "::ffff:127.0.0.1"];
		for c := 0 to |clients| {
			for i := 0 to |cases| {
				var status := Status(NoLock, Call(clients[c], GET, "/api/settings", [("Host", cases[i].0)]));
				expect status == cases[i].1, clients[c] + " " + cases[i].0;
			}
		}
		expect Status(NoLock, Call("127.0.0.1", GET, "/api/settings", [])) == 403;
	}

	method {:test} test_given_this_machine_when_a_page_of_elsewhere_changes_something_then_refused() {
		var host := ("Host", "localhost:8000");
		var cases: seq<(Headers, nat)> := [
			([host], 0),
			([host, ("Origin", "http://localhost:8000"), ("Sec-Fetch-Site", "same-origin")], 0),
			([host, ("Origin", "http://localhost:8000")], 0),
			([host, ("Origin", "http://evil.example")], 403),
			([host, ("Origin", "http://localhost:3000")], 403),
			([host, ("Origin", "null")], 403),
			([host, ("Sec-Fetch-Site", "cross-site")], 403),
			([host, ("Sec-Fetch-Site", "same-site")], 403)];
		var verbs := [POST, PUT, DELETE];
		for i := 0 to |cases| {
			for j := 0 to |verbs| {
				var status := Status(NoLock, Call("127.0.0.1", verbs[j], "/api/transfer/add", cases[i].0));
				expect status == cases[i].1, MethodName(verbs[j]) + " case " + [('0' as int + i) as char];
			}
		}
	}

	method {:test} test_given_a_phone_and_no_passcode_when_calling_then_only_what_phones_may() {
		var host := [("Host", Lan)];
		expect Status(NoLock, Call(Phone, GET, "/upload", host)) == 0;
		expect Status(NoLock, Call(Phone, POST, "/api/transfer", host)) == 0;
		expect Status(NoLock, Call(Phone, POST, "/api/transfer/add", host)) == 403;
		expect Status(NoLock, Call(Phone, PUT, "/api/settings", host)) == 403;
		expect Status(NoLock, Call("::ffff:192.168.1.20", GET, "/api/settings", host)) == 403;
		// A header cannot make a phone this machine.
		expect Status(NoLock, Call(Phone, GET, "/api/settings", [("Host", "localhost:8000"), ("X-Forwarded-For", "127.0.0.1")])) == 403;
		expect Status(NoLock, Call("", GET, "/api/settings", host)) == 403;
	}

	method {:test} test_given_a_passcode_when_a_phone_has_no_login_then_the_unlock_page_or_401() {
		var html := ("Accept", "text/html,application/xhtml+xml");
		var page := Refusal(Locked(), Site, 8000, Call(Phone, GET, "/upload", [html]));
		expect page.Some? && page.value.status == 401 && page.value.body == TextResponse(200, "unlock").body;
		expect page.value.Header("Cache-Control") == Some("no-store");
		var others := [Call(Phone, GET, "/upload", []), Call(Phone, POST, "/api/upload", [html])];
		for i := 0 to |others| {
			var refusal := Refusal(Locked(), Site, 8000, others[i]);
			expect refusal.Some? && refusal.value.status == 401 && refusal.value.body != page.value.body;
			expect refusal.value.Header("Cache-Control") == Some("no-store");
		}
		expect Status(Locked(), Call(Phone, POST, "/api/unlock", [])) == 0;
		expect Status(Locked(), Call("127.0.0.1", GET, "/api/settings", [("Host", "localhost:8000")])) == 0;
	}

	method {:test} test_given_a_passcode_when_a_phone_sends_a_cookie_then_only_the_login_counts() {
		var cases := [("spacemaker_login=the-login", 0), ("a=b; spacemaker_login=the-login", 0),
			("spacemaker_login=the-link", 401), ("spacemaker_login=the-logi", 401), ("spacemaker_login=the-login2", 401),
			("spacemaker_login=", 401), ("spacemaker_login_x=the-login", 401), ("other=the-login", 401)];
		for i := 0 to |cases| {
			var status := Status(Locked(), Call(Phone, GET, "/upload", [("Cookie", cases[i].0)]));
			expect status == cases[i].1, cases[i].0;
		}
		// The login does not open what phones may not have.
		expect Status(Locked(), Call(Phone, GET, "/api/settings", [("Cookie", "spacemaker_login=the-login")])) == 403;
	}

	method {:test} test_given_responses_when_headers_are_added_then_as_the_python_server_does() {
		var ok := TextResponse(200, "x");
		var cases := [(("127.0.0.1", "/"), (true, Some(true))), ((Phone, "/upload"), (false, Some(false))),
			((Phone, "/transfer"), (false, Some(false))), ((Phone, "/static/js/a.js"), (true, None)),
			(("127.0.0.1", "/gallery/item/1"), (true, Some(true))), (("127.0.0.1", "/api/settings"), (false, None))];
		for i := 0 to |cases| {
			var (asked, wanted) := cases[i];
			var response := WithHeaders(Call(asked.0, GET, asked.1, []), ok);
			expect response.Header("Cache-Control").Some? == wanted.0, asked.1;
			var policy := response.Header("Content-Security-Policy");
			expect policy.Some? == wanted.1.Some?, asked.1;
			if policy.Some? { expect Text.Contains(policy.value, "'unsafe-eval'") == wanted.1.value, asked.1; }
		}
	}
}
