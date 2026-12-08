/** Pure row-state logic shared by the desktop Transfers list and the phone page (SDD-003). */
export const PREPARING_LABEL = "Preparing zip…";
export const POLL_PREPARING_MS = 1000;
export const POLL_IDLE_MS = 5000;
export const UPLOADS_OFF_BANNER = "The PC turned off uploads. Nothing was added. You can still download.";
export function rowStateOf(row) {
	return row.state ?? "ready";
}
/** Whole percent of a zip build, capped at 100; null when the total is unknown. */
export function progressPercent(progress) {
	if (!progress || progress.total <= 0) {
		return null;
	}
	return Math.min(100, Math.max(0, Math.round((progress.done / progress.total) * 100)));
}
/** The source file is gone (F1): either state, or a failed row whose cause is the missing source. */
function sourceMissing(row) {
	const state = rowStateOf(row);
	return state === "unavailable" || (state === "failed" && row.failure === "source_missing");
}
function zipFailureReason(row) {
	if (row.failure_detail) {
		return row.failure_detail;
	}
	return row.failure === "no_space" ? "Not enough free disk space for the zip." : "The zip could not be built.";
}
/** Caption of a phone item while the PC does not accept uploads (design: "Added before uploads were turned off"). */
export const ADDED_BEFORE_OFF = "Added before uploads were turned off";
/** "312 MB", "2.0 MB", "4.1 GB": one decimal below 10 of a unit, whole numbers from 10 MB up to 1 GB. */
function formatTransferSize(bytes) {
	const kb = 1024;
	const mb = kb * kb;
	const gb = mb * kb;
	if (bytes >= gb) {
		return `${(bytes / gb).toFixed(1)} GB`;
	}
	if (bytes >= 10 * mb) {
		return `${Math.round(bytes / mb)} MB`;
	}
	if (bytes >= mb) {
		return `${(bytes / mb).toFixed(1)} MB`;
	}
	if (bytes >= kb) {
		return `${Math.round(bytes / kb)} KB`;
	}
	return `${bytes} B`;
}
/** Caption of a PC item: where it is shared from; a folder zip names its folder, file count and (once ready) size. */
function pcSourceCaption(row, state) {
	if (!row.source_display || row.kind === "text") {
		return null;
	}
	if (row.kind === "folder_zip" && row.file_count !== undefined) {
		const files = `${row.file_count} ${row.file_count === 1 ? "file" : "files"}`;
		const folder = `Folder ${row.source_display}, ${files}`;
		if (state === "preparing" || row.total_bytes === undefined) {
			return folder;
		}
		return `${folder}, zipped when added (${formatTransferSize(row.total_bytes)})`;
	}
	return `Shared from ${row.source_display}`;
}
export function desktopRowView(row, uploadsOff = false) {
	const state = rowStateOf(row);
	const shared =
		pcSourceCaption(row, state) ??
		(uploadsOff && row.origin === "phone" && row.kind !== "text" ? ADDED_BEFORE_OFF : null);
	const base = {
		state,
		badge: null,
		detail: shared,
		percent: null,
		progressText: null,
		downloadVisible: true,
		downloadEnabled: true,
		showRemove: false,
		showRetry: false,
	};
	if (state === "preparing") {
		const percent = progressPercent(row.progress);
		return {
			...base,
			badge: PREPARING_LABEL,
			percent: percent ?? 0,
			progressText:
				percent === null || !row.progress
					? "Receiving and zipping…"
					: `${percent}% · ${row.progress.done} of ${row.progress.total} files`,
			downloadEnabled: false,
		};
	}
	if (sourceMissing(row)) {
		const was = row.source_display ? `Was ${row.source_display}. ` : "";
		return {
			...base,
			state: state === "ready" ? "unavailable" : state,
			badge: "File moved or deleted",
			detail: `${was}Phones cannot download it.`,
			downloadVisible: false,
			downloadEnabled: false,
			showRemove: true,
		};
	}
	if (state === "failed") {
		return {
			...base,
			badge: "Could not prepare zip",
			detail: zipFailureReason(row),
			downloadVisible: false,
			downloadEnabled: false,
			showRemove: true,
			showRetry: true,
		};
	}
	return base;
}
export function phoneRowView(row) {
	const state = rowStateOf(row);
	if (state === "preparing") {
		const percent = progressPercent(row.progress);
		return {
			state,
			note: percent === null ? PREPARING_LABEL : `${PREPARING_LABEL} ${percent}%`,
			percent: percent ?? 0,
			downloadVisible: true,
			downloadEnabled: false,
		};
	}
	if (sourceMissing(row)) {
		return {
			state: state === "ready" ? "unavailable" : state,
			note: "No longer available on the PC",
			percent: null,
			downloadVisible: false,
			downloadEnabled: false,
		};
	}
	if (state === "failed") {
		return { state, note: "Could not be prepared", percent: null, downloadVisible: false, downloadEnabled: false };
	}
	return { state, note: null, percent: null, downloadVisible: true, downloadEnabled: true };
}
/** The phone polls every second while a zip is being prepared, otherwise every 5 seconds. */
export function pollIntervalMs(rows) {
	return rows.some((row) => rowStateOf(row) === "preparing") ? POLL_PREPARING_MS : POLL_IDLE_MS;
}
/** Download all: shown from two items, disabled while any zip is still preparing. */
export function downloadAllView(rows) {
	const waiting = rows.some((row) => rowStateOf(row) === "preparing");
	return {
		visible: rows.length >= 2,
		enabled: !waiting,
		label: waiting ? "Download all (.zip) · waiting for zips" : "Download all (.zip)",
	};
}
/** `uploads_allowed` of `GET /api/transfer/session`; a server that does not send it allows uploads. */
export function uploadsAllowedFrom(body) {
	return body.uploads_allowed !== false;
}
/** The 403 an upload gets when the PC chose "Only this PC" (the session-ended 403 has another detail). */
export function isUploadsDisabled(status, detail) {
	return status === 403 && detail === "uploads_disabled";
}
