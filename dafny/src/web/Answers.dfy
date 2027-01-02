// Responses as the pages expect them: JSON, and {"detail": ...} when something is wrong.
module Web.Answers {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Plus.Http.Message
	import Plus.Format
	import Plus.Json
	import Plus.Utf8
	import Domain.Qr
	import Domain.Sharing
	import opened Application.Problems

	function Str(text: string): Json.Json { Json.String(text) }

	function Texts(texts: seq<string>): Json.Json { Json.EncodeItems(texts, (text: string) => Json.String(text)) }

	function Number(n: nat): Json.Json { Json.OfInt(n) }

	function Flag(flag: bool): Json.Json { Json.Bool(flag) }

	function Detail(status: nat, detail: string): Response {
		JsonResponse(status, Json.Object([("detail", Json.String(detail))]))
	}

	const Done := JsonResponse(200, Json.Object([("ok", Json.Bool(true))]))

	const RetryAfterSeconds := "5"

	function Failed(status: nat, message: string, failure: Json.Json): Response {
		JsonResponse(status, Json.Object([("detail", Json.Object([("message", Json.String(message)), ("failure", failure)]))]))
	}

	// The names of the failures are those of the pages.
	function FailureName(why: Sharing.SaveFailure): Json.Json {
		match why
		case NotWritable => Json.String("F1")
		case NoRoom => Json.String("F2")
		case Unknown => Json.Null
	}

	function Refusal(problem: Problem): Response {
		match problem
		case Wrong(text) => Detail(400, text)
		case Ended(text) => Detail(403, text)
		case NotFound(text) => Detail(404, text)
		case NotNow(text) => Detail(409, text)
		case Unavailable => Detail(410, "unavailable")
		case StillPreparing => Detail(503, "still_preparing").WithHeader("Retry-After", RetryAfterSeconds)
		case NotSaved(why) => Failed(409, "Not saved", FailureName(why))
		case NoFolder => Failed(404, "Save folder not found", Json.String("F8"))
		case NotOpened => Failed(409, "Could not open", Json.String("F3"))
		case NoPhones(text) => Detail(503, text)
		case NotSupported(text) => Detail(501, text)
		case Broken(text) => Detail(500, text)
	}

	function DoneOr(r: Result<(), Problem>): Response { if r.Failure? then Refusal(r.error) else Done }

	// It changes with the passcode, so nobody keeps it.
	method QrCode(link: string) returns (response: Response) {
		var code := Qr.Encode(Utf8.Encode(link));
		if code.None? { return Detail(500, "the link is too long for a QR code"); }
		return BytesResponse(200, "image/svg+xml", Utf8.Encode(Qr.ToSvg(code.value))).WithHeader("Cache-Control", "no-store");
	}
}
