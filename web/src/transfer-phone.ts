import { setIconButton } from "./icon-button.ts";
import { createCopyControl } from "./transfer-copy.ts";
import { textRowParts } from "./transfer-message.ts";
import {
	downloadAllView,
	isUploadsDisabled,
	phoneRowView,
	pollIntervalMs,
	UPLOADS_OFF_BANNER,
	uploadsAllowedFrom,
} from "./transfer-state.ts";
import type { TransferItem } from "./types.ts";

/** The fields of a session file the phone page uses for message rows. */
export interface PhoneFile {
	id: string;
	name?: string;
	origin?: string;
	origin_label?: string;
	preview?: string;
	truncated?: boolean;
}

export function phoneTextUrl(token: string, fileId: string): string {
	return "/api/transfer/text?t=" + encodeURIComponent(token) + "&file_id=" + encodeURIComponent(fileId);
}

/** Name, origin and preview lines of a message row (ellipsis only when truncated). */
export function phoneRowParts(file: PhoneFile): { name: string; origin: string; preview: string } {
	return textRowParts({ kind: "text", ...file } as unknown as TransferItem);
}

/** Full texts already fetched, kept so the 5 second re-render does not collapse them. */
const fullTexts = new Map<string, string>();

function loadFullText(token: string, fileId: string): Promise<string> {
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

function buildFullBlock(row: HTMLElement, text: string): HTMLElement {
	const existing = row.querySelector<HTMLElement>(".text-block");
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
export function renderPhoneTextRow(
	row: HTMLElement,
	block: HTMLElement,
	file: PhoneFile,
	download: HTMLElement,
	token: string,
): void {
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
					.catch((err: unknown) => {
						window.alert(err instanceof Error ? err.message : "Could not load the full text.");
					});
			});
			row.insertBefore(more, download);
		}
	}
	row.appendChild(control.notice);
}

declare global {
	interface Window {
		transferPhone?: {
			renderTextRow: typeof renderPhoneTextRow;
			rowView: typeof phoneRowView;
			pollIntervalMs: typeof pollIntervalMs;
			downloadAllView: typeof downloadAllView;
			uploadsAllowedFrom: typeof uploadsAllowedFrom;
			isUploadsDisabled: typeof isUploadsDisabled;
			uploadsOffBanner: string;
		};
	}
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
