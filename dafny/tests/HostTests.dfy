// Paths as the pages show them and as the user types them.
module HostTests {
	import opened Std.Wrappers
	import opened Adapters.Host
	import Plus.Env
	import Plus.Files

	method {:test} test_given_paths_when_shown_then_the_home_is_a_tilde_only_when_it_is_the_home() {
		var cases := [("/home/u", "~", "~/"), ("/home/u/a", "~/a", "~/a/"), ("/home/user/a", "/home/user/a", "/home/user/a/"),
			("/x/home/u/a", "/x/home/u/a", "/x/home/u/a/"), ("/", "/", "/")];
		for i := 0 to |cases| {
			expect Display(cases[i].0, "/home/u") == cases[i].1, cases[i].0;
			expect DisplayFolder(cases[i].0, "/home/u") == cases[i].2, cases[i].0;
		}
	}

	method {:test} test_given_typed_paths_when_resolved_then_whole_paths_only() {
		// A home that is not there, so that no link of this machine is followed.
		var home := "/nonexistent/u";
		var cases := [("~", Some(home)), ("~/a", Some(home + "/a")), ("  /nonexistent/b \n", Some("/nonexistent/b")),
			("~/a/../../v", Some("/nonexistent/v")), ("~other/a", None), ("a", None), ("./a", None), ("", None), ("  ", None),
			("/nonexistent/a\0b", None)];
		for i := 0 to |cases| {
			var path := Resolve(cases[i].0, home);
			expect path == cases[i].1, cases[i].0;
		}
	}

	method {:test} test_given_the_variable_of_a_folder_when_it_is_no_folder_then_the_usual_one_if_there_is_one() {
		var made := Files.MakeTemporary();
		expect made.Success?;
		var home := made.value;
		var unset := UserFolder("SPACEMAKER_NOT_SET", home, "Pictures");
		expect unset == home + "/Pictures";
		var named := UserFolder("HOME", home, "Pictures");
		var ofSystem := Env.Get("HOME");
		expect Some(named) == ofSystem;
		// PATH is set, and is no folder.
		var path := Env.Get("PATH");
		var kept := UserFolder("PATH", home, "Pictures");
		expect Some(kept) == path;
		var _ := Files.CreateDirectory(home + "/Pictures");
		var usual := UserFolder("PATH", home, "Pictures");
		expect usual == home + "/Pictures";
	}
}
