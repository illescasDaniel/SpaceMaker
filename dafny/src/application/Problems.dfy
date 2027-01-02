// Why something that was asked for is not done. The texts are for the user.
module Application.Problems {
	import opened Std.Wrappers
	import Domain.Sharing

	datatype Problem =
		| Wrong(text: string)                 // the request makes no sense as it is
		| Ended(text: string)                 // the page belongs to a session that is over, or may not do this
		| NotFound(text: string)
		| NotNow(text: string)
		| Unavailable                         // the file behind an item is gone, or its zip could not be made
		| StillPreparing
		| NotSaved(why: Sharing.SaveFailure)
		| NoFolder                            // the save folder is not there
		| NotOpened
		| NoPhones(text: string)              // the phones cannot be asked
		| NotSupported(text: string)
		| Broken(text: string)

	const NoId := "file_id required"
	const SessionEnded := Ended("transfer session ended")
	const UploadsDisabled := Ended("uploads_disabled")
	const NoItem := NotFound("transfer item not found")
}
