// The transfers session: what the PC and the phones put on its list, and what is made of it on disk.
// The rules of the list are in Domain.Sharing. Here files are looked at, hashed, zipped, and deleted again.
module Application.Transfers {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Archive
	import Plus.Base64
	import Plus.Clock
	import Plus.Files
	import Plus.Hash
	import Plus.Hex
	import Plus.Path
	import Plus.Random
	import Plus.Text
	import Plus.Utf8
	import Plus.Zones
	import Adapters.Host
	import Domain.DevicePaths
	import Domain.Names
	import Domain.Sharing
	import opened Engine
	import opened Problems
	import opened Domain.Kept
	import opened State

	const StagingPrefix := "spacemaker-transfer-"
	const EmptyFolder := "This folder has no files. Choose a folder that contains at least one file."
	const MostWaiting := 120_000          // milliseconds for a zip, before the client has to ask again
	const Glance := 250                   // milliseconds until a client that waits is asked whether it is still there

	// For a link: nobody can guess it.
	method NewToken() returns (token: string) {
		var bytes := Random.Bytes(24);
		return Base64.ForUrl(bytes);
	}

	// ---------------------------------------------------------------- the session

	method Begin(engine: Engine) returns (r: Result<(), Problem>)
		decreases *
	{
		Leave(engine);
		var parent := engine.places.stagings;
		var made := Files.CreatePrivate(parent);
		if made.Success? { DeleteLeftovers(parent); }
		var uuid := Random.Uuid();
		var staging := parent + "/" + StagingPrefix + uuid;
		made := Files.CreatePrivate(staging);
		if made.Failure? { return Failure(Broken("no place for the files of a transfer: " + Files.Describe(made.error))); }
		var token := NewToken();
		engine.Set((app: App) => app.(sharing := Sharing.Begin(app.sharing, token, staging)));
		return Success(());
	}

	// Of a program that did not end by itself.
	method DeleteLeftovers(parent: string) {
		var names := Files.List(parent);
		if names.Failure? { return; }
		for i := 0 to |names.value| {
			if Text.StartsWith(names.value[i], StagingPrefix) { var _ := Files.DeleteFolder(parent + "/" + names.value[i]); }
		}
	}

	method Leave(engine: Engine) {
		var staging := engine.Change((app: App) => (app.(sharing := Sharing.Leave(app.sharing)), Staging(app)));
		if staging.Some? { var _ := Files.DeleteFolder(staging.value); }
	}

	method NewItemId(engine: Engine) returns (id: string)
		ensures Names.IsName(id)
	{
		id := engine.Quietly(NewId);
	}

	// What something in staging was for did not happen.
	method Discard(scraps: seq<Sharing.Scrap>) {
		for i := 0 to |scraps| {
			var isFolder := Files.IsDirectory(scraps[i].Path());
			if isFolder { var _ := Files.DeleteFolder(scraps[i].Path()); } else { var _ := Files.Delete(scraps[i].Path()); }
		}
	}

	// ---------------------------------------------------------------- adding

	// None: the file cannot be read, so it is like no other.
	method HashOf(path: string) returns (hash: Option<string>) {
		var digest := Hash.Sha256OfFile(path);
		return if digest.Success? then Some(Hex.OfBytes(digest.value)) else None;
	}

	// Puts something on the list. Files are only hashed when a name is taken, outside of the step that gives the names; then
	// it is tried again with what was found out.
	method Put(engine: Engine, draft: Sharing.Draft, source: string) returns (placed: Sharing.Placed)
		requires draft.Valid()
		ensures placed.Ended? || placed.Added? || placed.Duplicate?
		decreases *
	{
		var draft, known := draft, map[];
		while true
			invariant draft.Valid()
			decreases *
		{
			var now, hashes := draft, known;
			placed := engine.Change((app: App) requires now.Valid() =>
				var (sharing, placed) := Sharing.Place(app.sharing, now, hashes, app.preferences.autoSave);
				(app.(sharing := sharing), placed));
			match placed {
				case NeedsHash =>
					var hash := HashOf(source);
					draft := draft.(hash := Some(hash.GetOr(draft.id)));
				case NeedsHashOf(item) =>
					var hash := HashOf(item.source);
					known := known[item.id := hash];
				case _ => return;
			}
		}
	}

	// As Put, for something in staging. It is deleted when it did not get on the list.
	method PutStaged(engine: Engine, staging: string, draft: Sharing.Draft) returns (r: Result<Sharing.Item, Problem>)
		requires draft.Valid() && draft.inPlace.None?
		decreases *
	{
		var placed := Put(engine, draft, Sharing.Scrap(staging, draft.id).Path());
		if !placed.Added? { Discard([Sharing.Scrap(staging, draft.id), Sharing.PartsOf(staging, draft.id)]); }
		return if placed.Ended? then Failure(SessionEnded) else Success(placed.item);
	}

	// Files and folders of this machine. Files are shared where they are, folders as a zip of what is in them.
	method AddPaths(engine: Engine, paths: seq<string>) returns (r: Result<(), Problem>)
		decreases *
	{
		var app := engine.Now();
		if app.sharing.session.None? { return Failure(SessionEnded); }
		var wasEmpty := false;
		for i := 0 to |paths| {
			var path := Host.Resolve(paths[i], engine.places.home);
			if path.Some? {
				var isFolder := Files.IsDirectory(path.value);
				if isFolder {
					var hasFiles := AddFolder(engine, path.value);
					if !hasFiles { wasEmpty := true; }
				} else {
					AddFile(engine, path.value);
				}
			}
		}
		return if wasEmpty && |paths| == 1 then Failure(Wrong(EmptyFolder)) else Success(());
	}

	method AddFile(engine: Engine, path: string)
		decreases *
	{
		var size := Files.Size(path);
		if size.Failure? { return; }
		var id := NewItemId(engine);
		var _ := Put(engine, Sharing.Draft(id, Names.LeafName(path), Some(path), None, Sharing.File, Sharing.Pc), path);
	}

	method AddFolder(engine: Engine, folder: string) returns (hasFiles: bool)
		decreases *
	{
		var measured := Files.Measure(folder);
		if measured.Failure? || measured.value.files == 0 { return false; }
		var id := NewItemId(engine);
		var zip := Sharing.FolderZip(folder, true, measured.value.files, measured.value.bytes, Sharing.Preparing);
		var _ := Put(engine, Sharing.Draft(id, Names.FolderZipName(folder).GetOr("folder.zip"), None, None, zip, Sharing.Pc), folder);
		return true;
	}

	method AddText(engine: Engine, text: string, origin: Sharing.Origin) returns (r: Result<(Sharing.Item, bool), Problem>)
		decreases *
	{
		var problem := Names.MessageProblem(text);
		if problem.Some? { return Failure(Wrong(problem.value)); }
		var app := engine.Now();
		var staging := Staging(app);
		if staging.None? { return Failure(SessionEnded); }
		var id := NewItemId(engine);
		var bytes := Utf8.Encode(text);
		var written := Files.WriteNew(Sharing.Scrap(staging.value, id).Path(), bytes);
		if written.Failure? { return Failure(Broken(Files.Describe(written.error))); }
		var now := Clock.Now();
		var zone := Zones.Here();
		var local := zone.Local(now.unixMilliseconds);
		var (preview, isCut) := Names.Preview(text);
		var draft := Sharing.Draft(id, MessageName(local.hour, local.minute), None, Some(Hex.OfBytes(Hash.Sha256(bytes))),
			Sharing.Message(preview, isCut), origin);
		var item :- PutStaged(engine, staging.value, draft);
		return Success((item, item.id == id));
	}

	function MessageName(hour: int, minute: int): (r: string)
		ensures Names.IsName(r)
	{
		var name := Names.MessageName(if hour < 0 then 0 else hour, if minute < 0 then 0 else minute);
		if Names.IsName(name) then name else "Message.txt"
	}

	// The whole text of a message.
	method ReadText(engine: Engine, id: string) returns (r: Result<seq<uint8>, Problem>) {
		var app := engine.Now();
		var item := Sharing.ItemOf(app.sharing, id);
		if item.None? || !item.value.kind.Message? { return Failure(NotFound("file not found")); }
		var bytes := Files.ReadBytes(item.value.source);
		return if bytes.Failure? then Failure(NotFound("file not found")) else Success(bytes.value);
	}

	// ---------------------------------------------------------------- what phones send

	// Where the files of an upload go, if this phone may send some now.
	method MaySend(engine: Engine, token: string) returns (r: Result<string, Problem>) {
		var app := engine.Now();
		if !IsSharing(app, token) { return Failure(SessionEnded); }
		if !app.preferences.phonesMayUpload { return Failure(UploadsDisabled); }
		return Success(app.sharing.session.value.staging);
	}

	// A file that was received at staging/id.
	method Received(engine: Engine, staging: string, id: string, name: string) returns (r: Result<Sharing.Item, Problem>)
		requires Names.IsName(id)
		decreases *
	{
		r := PutStaged(engine, staging, Sharing.Draft(id, Names.LeafName(name), None, None, Sharing.File, Sharing.Phone));
	}

	// A folder that was received at staging/id.parts.
	method ReceivedFolder(engine: Engine, staging: string, id: string, name: string) returns (r: Result<Sharing.Item, Problem>)
		requires Names.IsName(id)
		decreases *
	{
		var parts := Sharing.PartsOf(staging, id);
		var measured := Files.Measure(parts.Path());
		if measured.Failure? || measured.value.files == 0 {
			Discard([parts]);
			return Failure(Wrong(EmptyFolder));
		}
		var zip := Sharing.FolderZip(parts.Path(), false, measured.value.files, measured.value.bytes, Sharing.Preparing);
		r := PutStaged(engine, staging, Sharing.Draft(id, Names.FolderZipName(name).GetOr("folder.zip"), None, None, zip, Sharing.Phone));
	}

	// ---------------------------------------------------------------- broken items

	method Retry(engine: Engine, id: string) returns (r: Result<(), Problem>) {
		r := engine.Change((app: App) =>
			match Sharing.ItemOf(app.sharing, id)
			case None => (app, Failure(NoItem))
			case Some(item) =>
				if !item.IsBroken() then (app, Failure(NotNow("only a failed zip can be tried again")))
				else (app.(sharing := Sharing.Retry(app.sharing, id)), Success(())));
	}

	method IsThere(item: Sharing.Item) returns (isThere: bool) {
		var size := Files.Size(item.source);
		return size.Success?;
	}

	method Remove(engine: Engine, id: string) returns (r: Result<(), Problem>) {
		var app := engine.Now();
		var item := Sharing.ItemOf(app.sharing, id);
		if item.None? { return Failure(NoItem); }
		var isThere := IsThere(item.value);
		if item.value.IsPreparing() || (item.value.IsReady() && isThere) { return Failure(NotNow("only a broken row can be removed")); }
		// Meanwhile somebody can have tried it again: then it stays.
		var removed := engine.Change((app: App) =>
			if Sharing.ItemOf(app.sharing, id) != item then (app, false)
			else (app.(sharing := Sharing.Remove(app.sharing, id)), true));
		var staging := Staging(app);
		if removed && staging.Some? { Discard(Sharing.ScrapsOf(staging.value, item.value)); }
		return if removed then Success(()) else Failure(NotNow("only a broken row can be removed"));
	}

	// ---------------------------------------------------------------- getting items

	// Something to ask while waiting: whether the client is still there.
	trait {:termination false} Patient extends object {
		method IsThere() returns (isThere: bool)
	}

	class Always extends Patient {
		constructor () {}
		method IsThere() returns (isThere: bool) { return true; }
	}

	// An item whose file can be read now. Waits for a zip that is being made.
	method Get(engine: Engine, token: string, id: string, patient: Patient) returns (r: Result<Sharing.Item, Problem>)
		decreases *
	{
		var begun := Milliseconds();
		while true
			decreases *
		{
			var app, _ := engine.cell.WaitUntil((app: App) => !IsWaitedFor(app, token, id), Glance);
			var item := if IsSharing(app, token) then Sharing.ItemOf(app.sharing, id) else None;
			if item.None? { return Failure(NotFound("file not found")); }
			if !item.value.IsPreparing() {
				var isThere := IsThere(item.value);
				return if item.value.IsReady() && isThere then Success(item.value) else Failure(Unavailable);
			}
			var now := Milliseconds();
			var isThere := patient.IsThere();
			if !isThere || now > begun + MostWaiting { return Failure(StillPreparing); }
		}
	}

	predicate IsPreparing(items: seq<Sharing.Item>) {
		Sharing.Find(items, (item: Sharing.Item) => item.IsPreparing()).Some?
	}

	predicate IsWaitedFor(app: App, token: string, id: string) {
		IsSharing(app, token) && var item := Sharing.ItemOf(app.sharing, id); item.Some? && item.value.IsPreparing()
	}

	predicate IsAnyWaitedFor(app: App, token: string) { IsSharing(app, token) && IsPreparing(app.sharing.session.value.items) }

	// The items whose files can be read now, when no zip is being made any more.
	method GetAll(engine: Engine, token: string, patient: Patient) returns (r: Result<seq<Sharing.Item>, Problem>)
		decreases *
	{
		var begun := Milliseconds();
		while true
			decreases *
		{
			var app, _ := engine.cell.WaitUntil((app: App) => !IsAnyWaitedFor(app, token), Glance);
			if !IsSharing(app, token) { return Failure(Ended("session ended")); }
			var items := app.sharing.session.value.items;
			if !IsPreparing(items) {
				var ready: seq<Sharing.Item> := [];
				for i := 0 to |items| {
					var isThere := IsThere(items[i]);
					if items[i].IsReady() && isThere { ready := ready + [items[i]]; }
				}
				return if |ready| == 0 then Failure(NotFound("nothing to download")) else Success(ready);
			}
			var now := Milliseconds();
			var isThere := patient.IsThere();
			if !isThere || now > begun + MostWaiting { return Failure(StillPreparing); }
		}
	}

	const AllName := "SpaceMaker-transfer.zip"
	const NoZip := Broken("could not build zip")

	// One zip with all items, at a path in this folder where nothing was. Whoever calls this deletes it when it is not needed any more.
	method ZipAll(items: seq<Sharing.Item>, folder: string, name: string) returns (r: Result<string, Problem>)
		decreases *
	{
		var made := Files.CreateDirectory(folder);
		if made.Failure? { return Failure(NoZip); }
		var bytes := 0;
		for i := 0 to |items| {
			var size := Files.Size(items[i].source);
			bytes := bytes + size.GetOr(0);
		}
		var free := Files.FreeSpace(folder);
		if free.Success? && free.value < bytes + Margin { return Failure(NoZip); }
		for attempt := 0 to MostNames {
			var path := folder + "/" + NumberedName(name, attempt);
			var zip := Archive.CreateZip(path);
			if zip.Success? {
				var isDone := ZipItems(zip.value, items);
				if !isDone { zip.value.Discard(); }
				var closed := zip.value.Close();
				return if isDone && closed.Success? then Success(path) else Failure(NoZip);
			}
			if !zip.error.AlreadyExists? { return Failure(NoZip); }
		}
		return Failure(NoZip);
	}

	method ZipItems(zip: Archive.ZipWriter, items: seq<Sharing.Item>) returns (isDone: bool)
		decreases *
	{
		var anybody := new Anybody();
		for i := 0 to |items| {
			var added := AddToZip(zip, items[i].source, items[i].name, anybody);
			if added != Success(true) { return false; }
		}
		return true;
	}

	// For copies that nobody gives up or looks at.
	class Anybody extends Watcher {
		constructor () {}
		method GoesOn() returns (goesOn: bool) { return true; }
		method Tell(done: nat) {}
	}

	method DownloadAll(engine: Engine, token: string, patient: Patient) returns (r: Result<string, Problem>)
		decreases *
	{
		var items :- GetAll(engine, token, patient);
		var app := engine.Now();
		var staging := Staging(app);
		if staging.None? { return Failure(Ended("session ended")); }
		var uuid := Random.Uuid();
		r := ZipAll(items, staging.value, uuid + ".zip");
	}

	method SaveAll(engine: Engine) returns (r: Result<string, Problem>)
		decreases *
	{
		var app := engine.Now();
		if app.sharing.session.None? { return Failure(SessionEnded); }
		var always := new Always();
		var items :- GetAll(engine, SharingToken(app), always);
		var folder := engine.SaveFolder();
		r := ZipAll(items, folder, AllName);
	}

	// ---------------------------------------------------------------- saving

	// Where an item was saved, when that file is still there, and the save folder is still the same.
	method SavedPath(item: Sharing.Item, folder: string) returns (path: Option<string>) {
		if !item.save.Saved? || !Text.StartsWith(item.save.path, folder + "/") { return None; }
		var size := Files.Size(item.save.path);
		return if size.Success? then Some(item.save.path) else None;
	}

	predicate IsSaveOver(app: App, id: string) {
		match Sharing.ItemOf(app.sharing, id)
		case None => true
		case Some(item) => item.save.Saved? || item.save.SaveFailed? || item.save.Cancelled?
	}

	// Saves an item, and waits until it is done.
	method Save(engine: Engine, id: string) returns (r: Result<string, Problem>)
		decreases *
	{
		var id := Text.Trim(id);
		if id == "" { return Failure(Wrong("file_id required")); }
		var app := engine.Now();
		if app.sharing.session.None? { return Failure(SessionEnded); }
		var item := Sharing.ItemOf(app.sharing, id);
		if item.None? { return Failure(NoItem); }
		if !item.value.IsReady() { return Failure(NotNow("transfer item is not ready")); }
		var isThere := IsThere(item.value);
		if !isThere { return Failure(NoItem); }
		var folder := engine.SaveFolder();
		var saved := SavedPath(item.value, folder);
		if saved.Some? { return Success(saved.value); }
		engine.Set((app: App) => app.(sharing := Sharing.QueueSave(app.sharing, id, true)));
		while true
			decreases *
		{
			var next, _ := engine.cell.WaitUntil((app: App) => IsSaveOver(app, id), MostWaiting);
			app := next;
			item := Sharing.ItemOf(app.sharing, id);
			if item.None? { return Failure(SessionEnded); }
			match item.value.save {
				case Saved(path, _) => return Success(path);
				case SaveFailed(why, _) => return Failure(NotSaved(why));
				case Cancelled(_, _) => return Failure(NotSaved(Sharing.Unknown));
				case _ =>
			}
		}
	}

	method SaveWaiting(engine: Engine) {
		engine.Set((app: App) => app.(sharing := Sharing.QueueWaiting(app.sharing)));
	}

	method Cancel(engine: Engine, id: string) {
		engine.Set((app: App) => app.(sharing := Sharing.Cancel(app.sharing, id)));
	}

	// folder: "" is the usual one.
	method ChangeSaving(engine: Engine, folder: Option<string>, autoSave: Option<bool>) returns (r: Result<(), Problem>) {
		if folder.Some? {
			var chosen :- OwnFolder(engine, folder.value, "save folder must be an absolute path");
			var changed := engine.ChangePreferences((p: Preferences) => p.(saveFolder := chosen));
			if changed.Failure? { return Failure(Broken(changed.error)); }
		}
		if autoSave.Some? {
			var changed := engine.ChangePreferences((p: Preferences) => p.(autoSave := autoSave.value));
			if changed.Failure? { return Failure(Broken(changed.error)); }
			if !autoSave.value { engine.Set((app: App) => app.(sharing := Sharing.SwitchOff(app.sharing))); }
		}
		return Success(());
	}

	// A folder that the user chose instead of the usual one for received files. None: that one.
	method OwnFolder(engine: Engine, typed: string, problem: string) returns (r: Result<Option<string>, Problem>) {
		if Text.Trim(typed) == "" { return Success(None); }
		var path := Host.Resolve(typed, engine.places.home);
		if path.None? { return Failure(Wrong(problem)); }
		return Success(if path.value == engine.places.receive then None else path);
	}

	method SetPolicy(engine: Engine, phonesMayUpload: bool) returns (r: Result<(), Problem>) {
		var changed := engine.ChangePreferences((p: Preferences) => p.(phonesMayUpload := phonesMayUpload));
		return if changed.Failure? then Failure(Broken(changed.error)) else Success(());
	}

	// ---------------------------------------------------------------- showing on the desktop

	method OpenSaveFolder(engine: Engine) returns (r: Result<(), Problem>) {
		var folder := engine.SaveFolder();
		var isThere := Files.IsDirectory(folder);
		if !isThere { return Failure(NoFolder); }
		var isOpen := Host.Open(folder);
		return if isOpen then Success(()) else Failure(NotOpened);
	}

	// Only a file that was saved here, and that is in the save folder when its links are followed.
	method OpenSaved(engine: Engine, id: string) returns (r: Result<(), Problem>) {
		var app := engine.Now();
		var item := Sharing.ItemOf(app.sharing, id);
		if item.None? || !item.value.save.Saved? { return Failure(NotOpened); }
		var size := Files.Size(item.value.save.path);
		var file := Files.RealPath(item.value.save.path);
		var chosen := engine.SaveFolder();
		var folder := Files.RealPath(chosen);
		if size.Failure? || file.Failure? || folder.Failure? || !Text.StartsWith(file.value, folder.value + "/") { return Failure(NotOpened); }
		var isOpen := Host.Open(file.value);
		return if isOpen then Success(()) else Failure(NotOpened);
	}
}
