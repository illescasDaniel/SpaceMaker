import { setIconButton } from "./icon-button.js";
import { createCopyControl } from "./transfer-copy.js";
import { textRowParts } from "./transfer-message.js";
import {
	downloadAllView,
	isUploadsDisabled,
	phoneRowView,
	pollIntervalMs,
	UPLOADS_OFF_BANNER,
	uploadsAllowedFrom,
} from "./transfer-state.js";
export function phoneTextUrl(token, fileId) {
	return "/api/transfer/text?t=" + encodeURIComponent(token) + "&file_id=" + encodeURIComponent(fileId);
}
/** Name, origin and preview lines of a message row (ellipsis only when truncated). */
export function phoneRowParts(file) {
	return textRowParts({ kind: "text", ...file });
}
/** Full texts already fetched, kept so the 5 second re-render does not collapse them. */
const fullTexts = new Map();
function loadFullText(token, fileId) {
	const cached = fullTexts.get(fileId);
	if (cached !== undefined) {
		return Promise.resolve(cached);
	}
	return fetch(phoneTextUrl(token, fileId)).then((response) => {
		if (!response.ok) {
			throw new Error("Could not load the full text.");
		}
		return response.text().then((text) => {
			fullTexts.set(fileId, text);
			return text;
		});
	});
}
function buildFullBlock(row, text) {
	const existing = row.querySelector(".text-block");
	if (existing) {
		return existing;
	}
	const block = document.createElement("pre");
	block.className = "text-block";
	block.textContent = text;
	row.appendChild(block);
	row.querySelector(".text-show-full")?.remove();
	return block;
}
/** Fill a message row: preview line, Copy, Show full text (when truncated). Text is set with textContent only. */
export function renderPhoneTextRow(row, block, file, download, token) {
	row.classList.add("text-row");
	const parts = phoneRowParts(file);
	const preview = document.createElement("span");
	preview.className = "text-preview";
	preview.style.display = "block";
	preview.textContent = parts.preview;
	block.appendChild(preview);
	const control = createCopyControl({
		fetchText: () => loadFullText(token, file.id),
		showFull: (text) => (file.truncated ? buildFullBlock(row, text) : preview),
	});
	control.button.className = "btn-mini";
	control.button.classList.add("text-copy");
	setIconButton(control.button, "fa-copy", "Copy message");
	row.insertBefore(control.button, download);
	const cached = fullTexts.get(file.id);
	if (file.truncated) {
		if (cached !== undefined) {
			buildFullBlock(row, cached);
		} else {
			const more = document.createElement("button");
			more.type = "button";
			more.className = "btn-mini text-show-full";
			setIconButton(more, "fa-expand", "Show full text");
			more.addEventListener("click", () => {
				loadFullText(token, file.id)
					.then((text) => {
						buildFullBlock(row, text);
					})
					.catch((err) => {
						window.alert(err instanceof Error ? err.message : "Could not load the full text.");
					});
			});
			row.insertBefore(more, download);
		}
	}
	row.appendChild(control.notice);
}
window.transferPhone = {
	renderTextRow: renderPhoneTextRow,
	rowView: phoneRowView,
	pollIntervalMs,
	downloadAllView,
	uploadsAllowedFrom,
	isUploadsDisabled,
	uploadsOffBanner: UPLOADS_OFF_BANNER,
};
/** Lets the page re-render rows it drew before this module loaded. */
window.dispatchEvent(new Event("transferphone-ready"));
