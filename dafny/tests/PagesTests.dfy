// The stamp of the desktop page, on a small page and on the real one, as ui_shell.py of the Python program makes it.
module PagesTests {
	import opened Std.Wrappers
	import opened Web.Pages
	import Plus.Files
	import Plus.Text
	import Plus.Utf8

	const Static := "../src/spacemaker/adapters/inbound/web/static"

	method {:test} test_given_a_small_page_when_stamped_then_meta_shell_versions_and_map() {
		// given
		var html := "<head>\n" + "<link href=\"/static/theme.css\">\n" + "<link href=\"/static/unlock.css\">\n" + ShellBefore
			+ "\n<script type=\"module\" src=\"/static/js/main.js\"></script>";
		// when
		var stamped := Stamped(html, "abc", ["a.js", "main.js"]);
		// then
		expect stamped == "<head>\n\t<meta name=\"ui-shell-version\" content=\"abc\">\n"
			+ "<link href=\"/static/theme.css?v=abc\">\n" + "<link href=\"/static/unlock.css\">\n"
			+ "<script>window.SPACEMAKER_SHELL = \"desktop\"; window.SPACEMAKER_UI_SHELL_VERSION = \"abc\";</script>\n"
			+ "<script type=\"importmap\">{\"imports\":{\"/static/js/a.js\":\"/static/js/a.js?v=abc\",\"/static/js/main.js\":\"/static/js/main.js?v=abc\"}}</script>\n"
			+ "<script type=\"module\" src=\"/static/js/main.js?v=abc\"></script>", stamped;
	}

	// Where `part` is first, or the length of the text.
	function At(text: string, part: string): nat {
		var found := Text.Find(text, part);
		if found.Some? then found.value else |text|
	}

	method {:test} test_given_the_real_page_when_loaded_then_stamped_as_by_python() {
		var loaded := Load(Static, Static);
		expect loaded.Success?, loaded;
		var pages := loaded.value;
		var decoded := Utf8.Decode(pages.desktop.body);
		expect decoded.Success?;
		var html, v := decoded.value, pages.version;
		expect |v| == 12;
		expect Text.Contains(html, "<meta name=\"ui-shell-version\" content=\"" + v + "\">");
		expect Text.Contains(html, "window.SPACEMAKER_UI_SHELL_VERSION = \"" + v + "\";</script>");
		var versioned := ["theme.css", "shell-layout.css", "shell-forms.css", "shell-components.css", "shell-gallery.css",
			"shell-misc.css", "js/main.js"];
		for i := 0 to |versioned| {
			expect Text.Contains(html, "\"/static/" + versioned[i] + "?v=" + v + "\""), versioned[i];
			// The keys of the import map have no version, attributes do.
			expect !Text.Contains(html, "=\"/static/" + versioned[i] + "\""), versioned[i];
		}
		// Python stamps no other address of these kinds: neither may the page have one that was left out.
		var unstamped := ["src=\"/static/js/", "href=\"/static/shell-", "href=\"/static/theme"];
		for i := 0 to |unstamped| {
			var pieces := Text.Split(html, '\n');
			for j := 0 to |pieces| {
				if Text.Contains(pieces[j], unstamped[i]) { expect Text.Contains(pieces[j], "?v=" + v), pieces[j]; }
			}
		}
		expect At(html, "<script type=\"importmap\">") < At(html, "<script type=\"module\"") < |html|;
		var scripts := Files.Below(Static + "/js", "*.js");
		expect scripts.Success? && |scripts.value| > 0;
		for i := 0 to |scripts.value| {
			var address := "/static/js/" + scripts.value[i];
			expect Text.Contains(html, "\"" + address + "\":\"" + address + "?v=" + v + "\""), address;
		}
	}
}
