// What the server keeps on disk between two runs: what the user prefers, and the passcode for the network.
module Domain.Kept {
	import opened Std.Wrappers
	import opened Std.BoundedInts

	// None: the default of this machine.
	datatype Preferences = Preferences(saveFolder: Option<string>, usbFolder: Option<string>, autoSave: bool, phonesMayUpload: bool)

	// `login` is what the cookie of a device with a login says, `link` is what is in the QR codes.
	datatype Lock = Lock(salt: seq<uint8>, hash: seq<uint8>, secret: seq<uint8>, login: string, link: string)

	const DefaultPreferences := Preferences(None, None, true, true)
}
