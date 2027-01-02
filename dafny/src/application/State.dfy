// The whole state of the server as one value, and each thing that can happen to it as a function. Nothing here has an effect:
// see Engine for the cell that holds it, and for the threads that do the work.
module Application.State {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Format
	import Plus.Text
	import Domain.DevicePaths
	import Domain.Names
	import Domain.Passcode
	import opened Domain.Jobs
	import opened Domain.Kept
	import Domain.Sharing

	datatype Connection = Wifi | Adb | Iphone
	datatype Screen = Home | PhotoBackup | UsbPhotoBackup | UsbFileTransfer | Transfers

	// A phone on a cable.
	datatype Phone = Phone(id: string, name: string)

	// What the pages can change. Nothing of it is kept when the program ends.
	datatype Settings = Settings(
		library: string,               // "" when there is none
		screen: Screen,
		isEasy: bool,
		connection: Connection,
		moves: bool,                   // deletes on the phone what was copied
		phone: Option<Phone>,
		photoFolders: seq<string>,
		photoExtras: seq<string>,
		fileFolders: seq<string>,
		fileExtras: seq<string>,
		foldersOnPhone: Option<seq<string>>)     // those of the usual ones that the phone has, when that is known

	datatype Security = Security(lock: Option<Lock>, wasDamaged: bool, attempts: Passcode.Attempts)

	// Whether the pages know the state. Only one thread tells them, so that they never get an older one after a newer one.
	datatype News = Told | Telling(again: bool)

	datatype App = App(
		settings: Settings,
		preferences: Preferences,
		security: Security,
		photos: Job,                      // the photo backup, over Wi-Fi or USB
		photosRun: nat,                   // counts the starts, so that an upload does not count for a later one
		uploadToken: Option<string>,      // of the page with which phones send photos
		files: Job,                       // the USB file transfer
		sharing: Sharing.Sharing,
		lastError: string,
		nextId: nat,
		news: News)
	{
		ghost predicate Valid() { Sharing.Valid(sharing) }
	}

	const AtHome := Settings("", Home, true, Wifi, false, None, [], [], [], [], None)

	function Initial(library: string, preferences: Preferences, security: Security): (r: App)
		ensures r.Valid()
	{
		App(AtHome.(library := library), preferences, security, Fresh, 0, None, Fresh, Sharing.Nothing, "", 1, Told)
	}

	// ---------------------------------------------------------------- news for the pages

	// The state changed. True: somebody has to start telling.
	function Changed(app: App): (App, bool) {
		match app.news
		case Told => (app.(news := Telling(false)), true)
		case Telling(_) => (app.(news := Telling(true)), false)
	}

	function BeginTelling(app: App): App { app.(news := Telling(false)) }

	// True: it changed meanwhile, so once more.
	function EndTelling(app: App): (App, bool) {
		if app.news == Telling(true) then (app.(news := Telling(false)), true) else (app.(news := Told), false)
	}

	const Breath: nat := 100               // milliseconds between two messages to the pages, at least
	const LongestBreath: nat := 2000

	// How long to wait after a message that took `spent` milliseconds to make, so that making them takes at most a fifth of
	// the time. A message counts the files of the library, which takes long when there are many, or when the disk is slow.
	function Rest(spent: nat): (r: nat)
		ensures Breath <= r <= LongestBreath
	{
		if 4 * spent <= Breath then Breath else if 4 * spent >= LongestBreath then LongestBreath else 4 * spent
	}

	// ---------------------------------------------------------------- settings

	datatype Wanted = Wanted(
		library: string,
		isEasy: Option<bool>,
		connection: Connection,
		moves: bool,
		phone: Option<Phone>,               // one that is connected now
		foldersOnPhone: Option<seq<string>>,
		photoFolders: Option<seq<string>>,
		fileFolders: Option<seq<string>>,
		fileExtras: Option<seq<string>>)

	// A job reads the settings when it starts; they stay as they are until it has ended.
	predicate IsBusy(app: App) { app.photos.IsActive() || app.files.IsActive() }

	function WithSettings(app: App, wanted: Wanted): App {
		var before := app.settings;
		var isEasy := wanted.isEasy.GetOr(before.isEasy);
		if IsBusy(app) then app.(settings := before.(isEasy := isEasy))
		else
			var isOther := wanted.connection != before.connection;
			var isWifi := wanted.connection.Wifi?;
			app.(settings := Settings(
				wanted.library,
				before.screen,
				isEasy,
				wanted.connection,
				wanted.moves && !isWifi,
				if isWifi then None else wanted.phone,
				if wanted.photoFolders.Some? then Lowered(wanted.photoFolders.value) else before.photoFolders,
				if isOther || wanted.library != before.library then [] else before.photoExtras,
				if wanted.fileFolders.Some? then Lowered(wanted.fileFolders.value)
				else if isOther && before.screen.UsbFileTransfer? then []
				else before.fileFolders,
				if wanted.fileExtras.Some? then DevicePaths.MergeExtras([], wanted.fileExtras.value)
				else if isOther then []
				else before.fileExtras,
				if isWifi then None else wanted.foldersOnPhone))
	}

	function Lowered(names: seq<string>): seq<string> {
		seq(|names|, i requires 0 <= i < |names| => Text.ToLowerAscii(names[i]))
	}

	// The phones that are connected now: the chosen one may be gone, or have another name.
	function PhonesSeen(app: App, connection: Connection, phones: seq<Phone>): App {
		if app.settings.connection != connection || app.settings.phone.None? || app.settings.phone.value in phones then app
		else app.(settings := app.settings.(phone := WithId(phones, app.settings.phone.value.id)))
	}

	function WithId(phones: seq<Phone>, id: string): Option<Phone>
		decreases |phones|
	{
		if |phones| == 0 then None else if phones[0].id == id then Some(phones[0]) else WithId(phones[1..], id)
	}

	function WithPhotoExtras(app: App, paths: seq<string>): App {
		app.(settings := app.settings.(photoExtras := DevicePaths.MergeExtras([], paths)))
	}

	function WithFileExtras(app: App, paths: seq<string>): App {
		app.(settings := app.settings.(fileExtras := DevicePaths.MergeExtras([], paths)))
	}

	// Goes to another screen, when the work of the old one has ended.
	function Enter(app: App, screen: Screen): App {
		var before := app.settings;
		match screen
		case Home => app.(settings := before.(screen := Home, photoExtras := [], fileExtras := []))
		case PhotoBackup => app.(settings := before.(screen := screen, isEasy := true, connection := Wifi, moves := false, phone := None))
		case UsbPhotoBackup => app.(settings := before.(screen := screen, isEasy := false, photoFolders := [], photoExtras := []))
		case UsbFileTransfer => app.(
				settings := before.(screen := screen, connection := Adb, moves := false, phone := None, photoExtras := [],
					fileFolders := [], fileExtras := [], foldersOnPhone := None),
				files := if app.files.working then app.files else Fresh,
				lastError := "")
		case Transfers => app.(settings := before.(screen := screen))
	}

	// ---------------------------------------------------------------- photo backup

	predicate MayStartPhotos(app: App) {
		&& app.photos.CanStart()
		&& app.settings.library != ""
		&& match app.settings.connection
			case Wifi => true
			case Adb => app.settings.phone.Some? && (app.settings.photoFolders != [] || app.settings.photoExtras != [])
			case Iphone => false
	}

	// With a fresh token for the page of the phones.
	function StartPhotos(app: App, token: string): (r: (App, bool))
		ensures r.1 <==> MayStartPhotos(app)
	{
		if !MayStartPhotos(app) then (app, false)
		else
			var isWifi := app.settings.connection.Wifi?;
			(app.(
				photos := Start(app.photos, !isWifi),
				photosRun := app.photosRun + 1,
				uploadToken := if isWifi then Some(token) else None,
				lastError := ""), true)
	}

	function StopPhotos(app: App): App { app.(photos := Stop(app.photos), uploadToken := None) }

	// An upload begins. Go: with the number of this run, for UploadEnded.
	datatype Upload = Accepted(run: nat, library: string, isEasy: bool) | UploadsOver | UploadsPaused

	predicate IsUploadToken(app: App, token: string) { token != "" && app.uploadToken == Some(token) }

	predicate AcceptsUploads(app: App) { app.uploadToken.Some? && app.photos.phase.Running? && !app.photos.pausing }

	function UploadBegins(app: App, token: string): (App, Upload) {
		if !IsUploadToken(app, token) then (app, UploadsOver)
		else
			var (photos, turn) := Next(app.photos);
			if turn.Go? then (app.(photos := photos), Accepted(app.photosRun, app.settings.library, app.settings.isEasy)) else (app, UploadsPaused)
	}

	// The total of a Wi-Fi backup is what came so far.
	function UploadEnded(app: App, run: nat, isHere: bool): App {
		if run != app.photosRun then app
		else
			var photos := FileDone(app.photos, isHere);
			app.(photos := photos.(total := photos.completed))
	}

	// ---------------------------------------------------------------- jobs over USB

	datatype Which = Photos | Files

	// What the thread needs to know. It is taken when the job starts, whatever is changed later.
	datatype Errand = Errand(which: Which, phone: Phone, moves: bool, folders: seq<string>, extras: seq<string>, target: string)

	function PhotosErrand(app: App): Option<Errand> {
		var s := app.settings;
		if s.phone.None? then None else Some(Errand(Photos, s.phone.value, s.moves, s.photoFolders, s.photoExtras, s.library))
	}

	// `target` is the folder for the files.
	function StartFiles(app: App, target: string): (App, Option<Errand>) {
		var s := app.settings;
		if !app.files.CanStart() || !s.connection.Adb? || s.phone.None? || (s.fileFolders == [] && s.fileExtras == []) then (app, None)
		else
			(app.(files := Start(app.files, true), lastError := ""),
				Some(Errand(Files, s.phone.value, s.moves, s.fileFolders, s.fileExtras, target)))
	}

	function JobOf(app: App, which: Which): Job { if which.Photos? then app.photos else app.files }

	function WithJob(app: App, which: Which, job: Job): App {
		if which.Photos? then app.(photos := job) else app.(files := job)
	}

	function NextFile(app: App, which: Which): (App, Turn) {
		var (job, turn) := Next(JobOf(app, which));
		(WithJob(app, which, job), turn)
	}

	function JobEnded(app: App, which: Which, problem: string): App {
		var ended := WithJob(app, which, Finish(JobOf(app, which), problem != ""));
		if problem == "" then ended else ended.(lastError := problem)
	}

	// ---------------------------------------------------------------- transfers

	function NewId(app: App): (r: (App, string))
		ensures r.0.sharing == app.sharing
		ensures Names.IsName(r.1)
	{
		var digits := Format.Nat(app.nextId);
		assert '/' !in digits && '\\' !in digits && '\0' !in digits;
		assert ("t" + digits)[0] == 't';
		(app.(nextId := app.nextId + 1), "t" + digits)
	}

	predicate IsSharing(app: App, token: string) {
		token != "" && app.sharing.session.Some? && app.sharing.session.value.token == token
	}

	function SharingToken(app: App): string { if app.sharing.session.Some? then app.sharing.session.value.token else "" }

	function Staging(app: App): Option<string> {
		if app.sharing.session.Some? then Some(app.sharing.session.value.staging) else None
	}
}
