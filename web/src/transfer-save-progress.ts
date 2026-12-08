import type { TransferSaveItem } from "./types.ts";

/** Which control a transfer row shows for its save: the eye once saved, cancel and a bar while saving,
 * retry after a failure, otherwise Download (design: auto-download and save folder). */
export type SaveRowKind = "saved" | "saving" | "failed" | "download";

export function saveRowKind(save: TransferSaveItem | undefined): SaveRowKind {
	if (!save) {
		return "download";
	}
	if (save.saved || save.state === "saved") {
		return "saved";
	}
	if (save.state === "queued" || save.state === "saving") {
		return "saving";
	}
	if (save.state === "failed") {
		return "failed";
	}
	return "download";
}

/** Pill after "from PC" of a ready file row (frames): "Saved" once it is in the save folder, else "Not downloaded". No pill for messages or while it is being saved or failed. */
export type SaveBadge = "Saved" | "Not downloaded";

export function saveBadgeFor(itemKind: string | undefined, rowState: string, kind: SaveRowKind): SaveBadge | null {
	if (itemKind === "text" || rowState !== "ready") {
		return null;
	}
	if (kind === "saved") {
		return "Saved";
	}
	return kind === "download" ? "Not downloaded" : null;
}

/** Whole percent of the copy done; a queued item shows 0%. */
export function progressPercent(save: TransferSaveItem): number {
	if (save.state === "queued" || save.bytes_total <= 0) {
		return 0;
	}
	return Math.min(100, Math.round((save.bytes_done / save.bytes_total) * 100));
}

/** Text for a failed save, by design failure ID (F1, F2, F3, F8). */
export function failureText(failure: string | null): string {
	switch (failure) {
		case "F1":
			return "Not saved: folder not writable";
		case "F2":
			return "Not enough disk space";
		case "F3":
			return "Could not open";
		case "F8":
			return "Save folder not found";
		default:
			return "Not saved";
	}
}

/** Progress bar under an item being saved (grey while queued). */
export function progressBarElement(name: string, save: TransferSaveItem): HTMLElement {
	const percent = progressPercent(save);
	const wrap = document.createElement("div");
	wrap.className = save.state === "queued" ? "transfer-save-progress queued" : "transfer-save-progress";
	wrap.setAttribute("role", "progressbar");
	wrap.setAttribute("aria-label", `Saving ${name}`);
	wrap.setAttribute("aria-valuemin", "0");
	wrap.setAttribute("aria-valuemax", "100");
	wrap.setAttribute("aria-valuenow", String(percent));
	const track = document.createElement("span");
	track.className = "transfer-save-bar";
	const fill = document.createElement("span");
	fill.style.width = `${percent}%`;
	track.appendChild(fill);
	const label = document.createElement("span");
	label.className = "transfer-save-percent";
	label.textContent = save.state === "queued" ? "Queued" : `${percent}%`;
	wrap.appendChild(track);
	wrap.appendChild(label);
	return wrap;
}

/** Status line under a failed item (reason and the retry button next to it). */
export function failureNoteElement(save: TransferSaveItem): HTMLElement {
	const note = document.createElement("p");
	note.className = "transfer-save-note";
	note.setAttribute("role", "status");
	note.textContent = failureText(save.failure);
	return note;
}
