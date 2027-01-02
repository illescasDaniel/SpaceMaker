// Sends a file, or the part of it that was asked for (RFC 9110, section 14): a browser that lost the connection goes on
// where it was, and a video can be started in the middle. One part at a time: who asks for several gets the whole file,
// which the standard allows.
module Web.Ranges {
	import opened Std.Wrappers
	import opened Plus.Http.Message
	import Plus.Files
	import Plus.Format
	import Plus.Http.Server
	import Plus.Parse
	import Plus.Text

	datatype Range =
		| Whole
		| Part(first: nat, last: nat)    // both are sent
		| Beyond                         // the file is shorter

	const Unit := "bytes="

	// What the header Range asks for. What is not understood is ignored, as the standard says.
	function Wanted(header: string, size: nat): (range: Range)
		ensures range.Part? ==> range.first <= range.last < size
	{
		if !Text.StartsWith(header, Unit) || ',' in header then Whole
		else
			var ends := Text.Split(header[|Unit|..], '-');
			if |ends| != 2 then Whole
			else
				var (from, to) := (Text.Trim(ends[0]), Text.Trim(ends[1]));
				match (Parse.Nat(from), Parse.Nat(to))
				case (Success(first), Success(last)) =>
					if last < first then Whole else if first >= size then Beyond else Part(first, if last < size then last else size - 1)
				case (Success(first), Failure(_)) =>
					if to != "" then Whole else if first >= size then Beyond else Part(first, size - 1)
				case (Failure(_), Success(count)) =>      // the last so many bytes
					if from != "" then Whole
					else if count == 0 || size == 0 then Beyond
					else Part(if count < size then size - count else 0, size - 1)
				case _ => Whole
	}

	// What of the file the request gets: a part only as long as the file is the one that it knows.
	function RangeFor(request: Request, tag: string, size: nat): (range: Range)
		ensures range.Part? ==> range.first <= range.last < size
	{
		match request.Header("Range")
		case None => Whole
		case Some(header) => if request.Header("If-Range").GetOr(tag) == tag then Wanted(header, size) else Whole
	}

	// Another tag when the file is another one.
	function TagOf(info: Files.Info): string { "\"" + Format.Int(info.modified) + "-" + Format.Int(info.size) + "\"" }

	const PieceBytes := 256 * 1024

	// None: it was sent. Otherwise the answer, as StreamHandler wants it: also when the connection broke.
	method Send(stream: Server.Stream, request: Request, path: string, headers: Headers) returns (answer: Option<Response>)
		decreases *
	{
		var about := Files.About(path);
		if about.Failure? { return Some(TextResponse(410, "Gone\n")); }
		var file := Files.OpenParts(path);
		if file.Failure? { return Some(TextResponse(410, "Gone\n")); }
		var size := Files.LengthOf(file.value);
		var tag := TagOf(about.value);
		var head := Response(200, headers, []).WithHeader("Accept-Ranges", "bytes").WithHeader("ETag", tag);
		match RangeFor(request, tag, size) {
			case Whole => answer := SendPart(stream, file.value, head, 0, size);
			case Part(first, last) =>
				head := head.(status := 206).WithHeader("Content-Range", "bytes " + Format.Nat(first) + "-" + Format.Nat(last) + "/" + Format.Nat(size));
				answer := SendPart(stream, file.value, head, first, last + 1 - first);
			case Beyond => answer := Some(EmptyResponse(416).WithHeader("Content-Range", "bytes */" + Format.Nat(size)));
		}
		var _ := file.value.Close();
	}

	method SendPart(stream: Server.Stream, file: Files.PartReader, head: Response, from: nat, length: nat) returns (answer: Option<Response>)
		decreases *
	{
		var started := stream.Start(head.WithHeader("Content-Length", Format.Nat(length)));
		var isHead := stream.IsHead();
		if started.Failure? || isHead { return None; }
		var done: nat := 0;
		while done < length
			decreases *
		{
			var piece := file.ReadAt(from + done, if length - done < PieceBytes then length - done else PieceBytes);
			// The file became shorter: a response after the start breaks the connection, so that nobody takes this for everything.
			if piece.Failure? || |piece.value| == 0 { return Some(EmptyResponse(500)); }
			var sent := stream.Write(piece.value);
			if sent.Failure? { return Some(EmptyResponse(500)); }
			done := done + |piece.value|;
		}
		return None;
	}
}
