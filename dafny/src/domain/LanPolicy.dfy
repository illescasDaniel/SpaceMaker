// Who may call what: this machine everything, the other devices of the network only what is on a list,
// and nothing but the unlock page while a passcode is set and they have not given it.
//
// Paths are compared as the client sent them, not decoded: "/api%2Fsettings" or "//api/unlock" match nothing.
module Domain.LanPolicy {
	import Names
	import Plus.Parse
	import Plus.Text

	// ---------------------------------------------------------------- the address

	// A number from 0 to 255 in its only spelling.
	predicate IsByte(s: string) {
		1 <= |s| <= 3 && (forall i | 0 <= i < |s| :: '0' <= s[i] <= '9') && (|s| > 1 ==> s[0] != '0')
		&& (|s| == 3 ==> s <= "255" || s[0] == '1' || (s[0] == '2' && (s[1] < '5' || (s[1] == '5' && s[2] <= '5'))))
	}

	// 127.0.0.0/8
	predicate IsLoopbackV4(address: string) {
		var parts := Text.Split(address, '.');
		|parts| == 4 && parts[0] == "127" && IsByte(parts[1]) && IsByte(parts[2]) && IsByte(parts[3])
	}

	// How .NET writes an IPv4 peer of a socket that takes both.
	const Mapped := "::ffff:"

	// The peer of the connection is this machine. Never decided by a Host header, and "localhost" is no address.
	predicate IsThisMachine(address: string) {
		address == "::1" || IsLoopbackV4(address)
		|| (Text.StartsWith(address, Mapped) && IsLoopbackV4(address[|Mapped|..]))
	}

	// ---------------------------------------------------------------- the list

	datatype Route =
		| Exact(verb: string, path: string)
		| Files(verb: string, folder: string)     // any file below the folder

	// What other devices may reach. The gallery, thumbs and media of the Python list are left out:
	// the port has no gallery.
	const LanRoutes: seq<Route> := [
		Exact("GET", "/"),                          // answered with the notice page, not the app
		Exact("GET", "/upload"),
		Exact("GET", "/upload/ended"),
		Exact("GET", "/transfer"),
		Exact("GET", "/favicon.ico"),
		Files("GET", "/static/"),
		Exact("GET", "/api/upload/session"),
		Exact("GET", "/api/transfer/session"),
		Exact("POST", "/api/upload"),
		Exact("POST", "/api/transfer"),
		Exact("POST", "/api/transfer/text"),
		Exact("GET", "/api/transfer/text"),
		Exact("GET", "/api/transfer/download"),
		Exact("GET", "/api/transfer/download-all"),
		Exact("POST", "/api/unlock")
	]

	predicate IsPlainSegment(segment: string) {
		Names.IsUsable(segment)
	}

	// A path of a file that needs no decoding and cannot climb.
	predicate IsPlainFile(path: string) {
		'%' !in path && '\\' !in path
		&& !Names.Any(Text.Split(path, '/'), (segment: string) => !IsPlainSegment(segment))
	}

	predicate Matches(route: Route, verb: string, path: string) {
		route.verb == verb
		&& match route
			case Exact(_, exact) => path == exact
			case Files(_, folder) => Text.StartsWith(path, folder) && IsPlainFile(path[|folder|..])
	}

	// HEAD reads what GET reads.
	predicate IsListed(verb: string, path: string) {
		var asked := if verb == "HEAD" then "GET" else verb;
		Names.Any(LanRoutes, (route: Route) => Matches(route, asked, path))
	}

	// What a device without a login may reach: the unlock endpoint, and what the unlock page needs.
	predicate IsExempt(path: string) {
		path == "/api/unlock" || path == "/favicon.ico" || path == "/static/unlock.css" || path == "/static/js/unlock.js"
	}

	// ---------------------------------------------------------------- the judgement

	datatype Verdict = Proceed | NeedsLogin | DesktopOnly

	function Judge(address: string, verb: string, path: string, passcodeSet: bool, hasLogin: bool): Verdict {
		if IsThisMachine(address) then Proceed
		else if passcodeSet && !hasLogin && !IsExempt(path) then NeedsLogin
		else if IsListed(verb, path) then Proceed
		else DesktopOnly
	}

	lemma ThisMachineProceeds(address: string, verb: string, path: string, passcodeSet: bool, hasLogin: bool)
		requires IsThisMachine(address)
		ensures Judge(address, verb, path, passcodeSet, hasLogin) == Proceed
	{
	}

	lemma DefaultDeny(address: string, verb: string, path: string, passcodeSet: bool, hasLogin: bool)
		requires !IsThisMachine(address) && !IsListed(verb, path)
		ensures Judge(address, verb, path, passcodeSet, hasLogin) != Proceed
	{
	}

	lemma WithoutLoginOnlyTheUnlockPage(address: string, verb: string, path: string)
		requires !IsThisMachine(address)
		requires Judge(address, verb, path, true, false) == Proceed
		ensures IsExempt(path)
	{
	}
}
