// What every request passes, whoever answers it: who may ask for it, and the headers of what goes back.
// Main puts the Gate before the ordinary routes and before all streams and WebSockets.
module Web.Guard {
	import opened Std.Wrappers
	import opened Plus.Http.Message
	import Plus.Http.Cookies
	import Plus.Http.Middleware
	import Plus.Http.Origins
	import Plus.Text
	import Application.Access
	import Application.Engine
	import Domain.LanPolicy
	import opened Application.State
	import Answers
	import Pages

	const LoginCookie := "spacemaker_login"

	predicate IsDesktop(request: Request) { LanPolicy.IsThisMachine(request.client) }

	predicate WantsPage(request: Request) {
		(request.verb.GET? || request.verb.HEAD?) && Text.Contains(request.Header("Accept").GetOr(""), "text/html")
	}

	// A page elsewhere can send requests to this machine, also under a name of its own (DNS rebinding). This machine is trusted,
	// so its browser has to be asked where a request comes from.
	predicate IsForeign(request: Request, port: nat) {
		IsDesktop(request)
		&& (Middleware.OnlyHosts(Middleware.LocalHosts(port))(request).Some?
			|| (!Origins.IsReading(request.verb) && Origins.IsFromElsewhere(request, [])))
	}

	// None: go on. Otherwise this is the answer.
	function Refusal(app: App, pages: Pages.Pages, port: nat, request: Request): (refusal: Option<Response>)
		ensures refusal.None? ==> Verdict(app, request).Proceed?
	{
		if IsForeign(request, port) then Some(Answers.Detail(403, "this request comes from another site"))
		else
			match Verdict(app, request)
			case Proceed => None
			case DesktopOnly => Some(Answers.Detail(403, "desktop-only"))
			case NeedsLogin =>
				var page := if WantsPage(request) then pages.Page("unlock.html").(status := 401) else Answers.Detail(401, "passcode-required");
				Some(page.WithHeader("Cache-Control", "no-store"))
	}

	class Gate extends Middleware.Gate {
		const engine: Engine.Engine
		const pages: Pages.Pages
		const port: nat
		constructor (engine: Engine.Engine, pages: Pages.Pages, port: nat) {
			this.engine, this.pages, this.port := engine, pages, port;
		}

		method Check(request: Request) returns (refusal: Option<Response>) {
			var app := engine.Now();
			refusal := Refusal(app, pages, port, request);
			if refusal.Some? { refusal := Some(WithHeaders(request, refusal.value)); }
		}
	}

	function Verdict(app: App, request: Request): LanPolicy.Verdict {
		LanPolicy.Judge(request.client, MethodName(request.verb), request.path, app.security.lock.Some?,
			Access.HasLogin(app, Cookies.CookieValue(request, LoginCookie)))
	}

	// ---------------------------------------------------------------- headers

	const Policy := "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; media-src 'self'; connect-src 'self' ws: wss:; base-uri 'self'; frame-ancestors 'none'; script-src 'self' 'unsafe-inline'"

	predicate IsShell(path: string) { path == "/" || Text.StartsWith(path, "/gallery") }

	function WithHeaders(request: Request, response: Response): Response {
		var kept := if IsShell(request.path) || Text.StartsWith(request.path, "/static/")
			then response.WithHeader("Cache-Control", "no-store, must-revalidate") else response;
		if IsShell(request.path) || request.path == "/upload" || request.path == "/transfer"
			// The window of the desktop program needs eval for its bridge.
			then kept.WithHeader("Content-Security-Policy", if IsDesktop(request) then Policy + " 'unsafe-eval'" else Policy)
		else kept
	}
}
