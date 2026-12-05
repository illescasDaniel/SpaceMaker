export function deviceKind(userAgent) {
	if (/iPhone|iPad|iPod/i.test(userAgent)) {
		return "ios";
	}
	if (/Android/i.test(userAgent)) {
		return "android";
	}
	return "other";
}
function byId(doc, id) {
	return doc.getElementById(id);
}
/**
 * Phone upload pages: one button that opens a Files / Folder chooser (browser file inputs cannot
 * select both). iPhone keeps a single "Choose" button that opens the files input directly, unless
 * `options.onMessage` is given: then it keeps the menu (Files… and Message…) and hides Folder.
 */
export function initPickChooser(doc, userAgent, hints, options) {
	const button = byId(doc, "btn-pick-files");
	const menu = byId(doc, "pick-menu");
	const filesItem = byId(doc, "btn-pick-files-item");
	const folderItem = byId(doc, "btn-pick-folder");
	const fileInput = byId(doc, "file-input");
	const folderInput = byId(doc, "folder-input");
	const hint = byId(doc, "device-hint");
	if (!button || !menu || !filesItem || !folderItem || !fileInput || !folderInput) {
		return;
	}
	const kind = deviceKind(userAgent);
	const onMessage = options?.onMessage;
	const messageItem = byId(doc, "btn-pick-message");
	const single = kind === "ios" && !onMessage;
	if (kind === "ios" && onMessage) {
		folderItem.hidden = true;
	}
	button.textContent = single ? "Choose" : kind === "ios" ? "Choose" : "Choose files or folder";
	if (hint) {
		hint.textContent = hints[kind];
	}
	const setOpen = (open) => {
		menu.hidden = !open;
		button.setAttribute("aria-expanded", String(open));
	};
	button.addEventListener("click", (ev) => {
		ev.stopPropagation();
		if (single) {
			fileInput.click();
			return;
		}
		setOpen(Boolean(menu.hidden));
	});
	filesItem.addEventListener("click", () => {
		setOpen(false);
		fileInput.click();
	});
	folderItem.addEventListener("click", () => {
		setOpen(false);
		folderInput.click();
	});
	if (onMessage && messageItem) {
		messageItem.addEventListener("click", () => {
			setOpen(false);
			onMessage();
		});
	}
	doc.addEventListener("click", () => setOpen(false));
	doc.addEventListener("keydown", (ev) => {
		if (ev.key === "Escape") {
			setOpen(false);
		}
	});
}
