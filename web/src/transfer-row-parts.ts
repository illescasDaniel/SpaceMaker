import { type SaveRowKind, saveBadgeFor } from "./transfer-save-progress.ts";
import type { DesktopRowView } from "./transfer-state.ts";

/** DOM pieces of a desktop Transfers row that depend on its state (SDD-003). All text is set with textContent. */

export function badgeElement(view: DesktopRowView): HTMLElement | null {
	if (!view.badge) {
		return null;
	}
	const badge = document.createElement("span");
	badge.className = `transfer-badge transfer-badge-${view.state}`;
	badge.textContent = view.badge;
	return badge;
}

/** The "Saved" / "Not downloaded" pill of a ready row, or null when the frames draw none. */
export function saveBadgeElement(
	itemKind: string | undefined,
	rowState: string,
	kind: SaveRowKind,
): HTMLElement | null {
	const text = saveBadgeFor(itemKind, rowState, kind);
	if (!text) {
		return null;
	}
	const badge = document.createElement("span");
	badge.className = `transfer-badge ${text === "Saved" ? "transfer-badge-saved" : "transfer-badge-pending"}`;
	badge.textContent = text;
	return badge;
}

export function detailElement(view: DesktopRowView): HTMLElement | null {
	if (!view.detail) {
		return null;
	}
	const detail = document.createElement("span");
	detail.className = "transfer-item-detail";
	detail.textContent = view.detail;
	return detail;
}

/** Bar under a row whose zip is being prepared; same look as the save bar, with the count as its label. */
export function zipProgressElement(name: string, view: DesktopRowView): HTMLElement {
	const percent = view.percent ?? 0;
	const wrap = document.createElement("div");
	wrap.className = "transfer-save-progress transfer-zip-progress";
	wrap.setAttribute("role", "progressbar");
	wrap.setAttribute("aria-label", `Preparing ${name}`);
	wrap.setAttribute("aria-valuemin", "0");
	wrap.setAttribute("aria-valuemax", "100");
	wrap.setAttribute("aria-valuenow", String(percent));
	const track = document.createElement("span");
	track.className = "transfer-save-bar";
	const fill = document.createElement("span");
	fill.style.width = `${percent}%`;
	track.appendChild(fill);
	const label = document.createElement("span");
	label.className = "transfer-save-percent transfer-zip-progress-text";
	label.textContent = view.progressText ?? "";
	wrap.append(track, label);
	return wrap;
}

/** A text button in a broken row (Remove, Try again). */
export function rowActionButton(label: string, className: string, run: () => void): HTMLButtonElement {
	const button = document.createElement("button");
	button.type = "button";
	button.className = `btn btn-secondary transfer-row-action ${className}`;
	button.textContent = label;
	button.addEventListener("click", run);
	return button;
}
