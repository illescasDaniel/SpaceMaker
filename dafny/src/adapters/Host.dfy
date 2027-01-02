// This machine and its user: where things are kept, and how the desktop opens a file.
module Adapters.Host {
	import opened Std.Wrappers
	import Plus.Env
	import Plus.Files
	import Plus.Path
	import Plus.Process
	import Plus.Tcp
	import Plus.Text

	datatype Places = Places(
		home: string,
		pictures: string,
		documents: string,
		defaultLibrary: string,
		receive: string,           // where files of phones go, unless the user says something else
		data: string,
		tools: string,
		stagings: string)          // the parent of the staging folders

	method Find() returns (r: Result<Places, string>) {
		var home := Env.Get("HOME");
		if home.None? || !Path.IsAbsolute(home.value) { return Failure("HOME is not set"); }
		var own := Env.PlacesOf("spacemaker");
		if own.None? { return Failure("there is no place for the data of this program"); }
		var pictures := UserFolder("XDG_PICTURES_DIR", home.value, "Pictures");
		var documents := UserFolder("XDG_DOCUMENTS_DIR", home.value, "Documents");
		var library := RealPath(pictures + "/SpaceMakerLibrary");
		var receive := RealPath(documents + "/SpaceMaker");
		var tools := Env.Get("SPACEMAKER_TOOLS_DIR");
		var data := own.value.data;
		if tools.Some? && tools.value != "" { data := Path.Parent(tools.value).GetOr(data); }
		return Success(Places(home.value, pictures, documents, library, receive, data,
			if tools.Some? && tools.value != "" then tools.value else data + "/tools", own.value.cache + "/transfers"));
	}

	// The path without links, or as it is when they lead nowhere.
	method RealPath(path: string) returns (resolved: string) {
		var found := Files.RealPath(path);
		return found.GetOr(path);
	}

	// Where phones in the same network find this machine.
	method Address() returns (address: string) {
		var lan := Tcp.LanAddress();
		return lan.GetOr("127.0.0.1");
	}

	// The folder that the desktop names in a variable; the usual one when that is not there.
	method UserFolder(variable: string, home: string, usual: string) returns (folder: string) {
		var named := Env.Get(variable);
		if named.None? || named.value == "" { return home + "/" + usual; }
		var isThere := Files.IsDirectory(named.value);
		if isThere { return named.value; }
		var isUsual := Files.IsDirectory(home + "/" + usual);
		return if isUsual then home + "/" + usual else named.value;
	}

	// A path as the pages show it: "~" for the home.
	function Display(path: string, home: string): string {
		if path == home then "~"
		else if Text.StartsWith(path, home + "/") then "~" + path[|home|..]
		else path
	}

	function DisplayFolder(path: string, home: string): string {
		var shown := Display(path, home);
		if Text.EndsWith(shown, "/") then shown else shown + "/"
	}

	// What the user typed, as a whole path without links: "~" is their home. None when it is not a whole path.
	method Resolve(typed: string, home: string) returns (path: Option<string>) {
		var trimmed := Text.Trim(typed);
		var whole := if trimmed == "~" || Text.StartsWith(trimmed, "~/") then home + trimmed[1..] else trimmed;
		if !Path.IsAbsolute(whole) || '\0' in whole { return None; }
		var resolved := Files.RealPath(whole);
		return resolved.ToOption();
	}

	// Shows a file or a folder in the program that the desktop has for it. Does not wait for that program.
	method Open(path: string) returns (isStarted: bool) {
		var started := Process.Launch("xdg-open", [path]);
		return started.Success?;
	}
}
