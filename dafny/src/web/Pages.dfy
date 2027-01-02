// The files of the user interface, read once when the program starts. The pages of the desktop get a stamp: a version that
// changes with the scripts, so that no browser runs an old one.
module Web.Pages {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Plus.Http.Message
	import Plus.Buffers
	import Plus.Files
	import Plus.Hash
	import Plus.Hex
	import Plus.Http.Assets
	import Plus.Json
	import Plus.Path
	import Plus.Text
	import Plus.Utf8
	import Answers

	datatype Pages = Pages(
		files: map<string, Response>,      // by their path: "/static/theme.css"
		desktop: Response,                 // index.html with its stamp
		version: string,
		legal: map<string, string>)
	{
		function File(path: string): Response {
			if path in files then files[path] else Answers.Detail(404, "Not Found")
		}

		function Page(name: string): Response { File("/static/" + name) }
	}

	const LegalNames: seq<(string, string)> :=
		[("privacy", "PRIVACY.md"), ("disclaimer", "DISCLAIMER.md"), ("third_party", "THIRD_PARTY_TOOLS.md")]

	method Load(folder: string, legalFolder: string) returns (r: Result<Pages, string>) {
		var found := Files.Below(folder);
		if found.Failure? { return Failure(Files.Describe(found.error)); }
		var names := found.value;
		var files: map<string, Response> := map[];
		var scripts: seq<string> := [];
		var scriptBytes := new Buffers.Buffer<uint8>();
		for i := 0 to |names|
			invariant scriptBytes.Valid() && fresh(scriptBytes.Own())
		{
			var bytes := Files.ReadBytes(folder + "/" + names[i]);
			if bytes.Failure? { return Failure(Files.Describe(bytes.error)); }
			files := files["/static/" + names[i] := BytesResponse(200, Assets.TypeOf(names[i]), bytes.value)];
			if IsScript(names[i]) {
				var name := Path.FileName(names[i]);
				scripts := scripts + [name];
				scriptBytes.PutAll(Utf8.Encode(name) + [0] + bytes.value + [0]);
			}
		}
		if "/static/index.html" !in files { return Failure("there is no index.html in " + folder); }
		var all := scriptBytes.Contents();
		var hash := Hex.OfBytes(Hash.Sha256(all));
		var version := if |hash| > 12 then hash[..12] else hash;
		var index := files["/static/index.html"];
		var desktop := index.(body := Utf8.Encode(Stamped(Utf8.DecodeAll(index.body), version, scripts)));
		var legal := ReadLegal(legalFolder);
		return Success(Pages(files, desktop, version, legal));
	}

	predicate IsScript(name: string) { Text.StartsWith(name, "js/") && '/' !in name[3..] && Text.EndsWith(name, ".js") }

	method ReadLegal(folder: string) returns (legal: map<string, string>) {
		legal := map[];
		for i := 0 to |LegalNames| {
			var text := Files.ReadText(folder + "/" + LegalNames[i].1);
			if text.Success? { legal := legal[LegalNames[i].0 := text.value]; }
		}
	}

	// ---------------------------------------------------------------- the stamp

	const ShellBefore := "<script>window.SPACEMAKER_SHELL = \"desktop\";</script>"

	function ImportMap(version: string, scripts: seq<string>): string {
		var imports := seq(|scripts|, i requires 0 <= i < |scripts| =>
			("/static/js/" + scripts[i], Json.String("/static/js/" + scripts[i] + "?v=" + version)));
		"<script type=\"importmap\">" + Json.Write(Json.Object([("imports", Json.Object(imports))])) + "</script>\n"
	}

	// The address of each of these files, with the version behind it.
	function WithVersions(html: string, files: seq<string>, version: string): string
		decreases |files|
	{
		if |files| == 0 then html
		else WithVersions(Text.Replace(html, "\"" + files[0] + "\"", "\"" + files[0] + "?v=" + version + "\""), files[1..], version)
	}

	const Styles: seq<string> := ["/static/theme.css", "/static/shell-layout.css", "/static/shell-forms.css",
		"/static/shell-components.css", "/static/shell-gallery.css", "/static/shell-misc.css"]

	function Stamped(html: string, version: string, scripts: seq<string>): string {
		var meta := "<head>\n\t<meta name=\"ui-shell-version\" content=\"" + version + "\">";
		var shell := "<script>window.SPACEMAKER_SHELL = \"desktop\"; window.SPACEMAKER_UI_SHELL_VERSION = \"" + version + "\";</script>";
		var main := "<script type=\"module\" src=\"/static/js/main.js";
		var withHead := Text.Replace(Text.Replace(html, "<head>", meta), ShellBefore, shell);
		var withFiles := WithVersions(withHead, Styles + ["/static/js/main.js"], version);
		// The map has to come before the first module.
		Text.Replace(withFiles, main, ImportMap(version, scripts) + main)
	}
}
