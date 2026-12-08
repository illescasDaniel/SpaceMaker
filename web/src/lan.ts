import { ApiError, apiSend } from "./api.ts";
import { errorMessage, onClick, setQrImage, showFormBanner } from "./dom.ts";
import { setIconButton } from "./icon-button.ts";
import { applyState, easyFileCountLabel } from "./shell.ts";
import { S } from "./state.ts";
import { createCopyControl } from "./transfer-copy.ts";
import { bindTransferInfo } from "./transfer-info.ts";
import {
	closeMessageDialog,
	MessageSendError,
	type MessageSendResult,
	MSG_ENDED,
	openMessageDialog,
	sendErrorFor,
	textRowParts,
} from "./transfer-message.ts";
import { hasPcItem, startTransferPoll, type TransferPoller } from "./transfer-poll.ts";
import {
	badgeElement,
	detailElement,
	rowActionButton,
	saveBadgeElement,
	zipProgressElement,
} from "./transfer-row-parts.ts";
import {
	failureNoteElement,
	failureText,
	progressBarElement,
	type SaveRowKind,
	saveRowKind,
} from "./transfer-save-progress.ts";
import { showTransferSaveProblem, updateTransferSaveSettings } from "./transfer-save-settings.ts";
import { desktopRowView } from "./transfer-state.ts";
import {
	isUploadPolicyMounted,
	mountUploadPolicy,
	type UploadPolicy,
	updateUploadPolicy,
} from "./transfer-upload-policy.ts";
import type { AppSnapshot, TransferItem, TransferSaveItem, TransferSaveResult } from "./types.ts";
import { setUrlField } from "./url-field.ts";

/** Full texts already fetched with "Show full text", kept so list re-renders do not collapse them. */
const expandedTexts = new Map<string, string>();

function transfersVisible(): boolean {
	return !!document.getElementById("view-transfers")?.classList.contains("active");
}

function showTransferNotice(message: string): void {
	const status = document.getElementById("transfer-item-status");
	if (status) {
		status.textContent = message;
		status.classList.remove("sr-only");
	}
}

/** Browser-only pick notice: the Transfers status line while that screen is visible, else the form banner. */
export function showPickUnavailable(message: string): void {
	if (transfersVisible()) {
		showTransferNotice(message);
		return;
	}
	showFormBanner(message);
}

/**
 * "Session ended" notice for the screen the user lands on: the status line while Transfers is visible, else the
 * Home banner. Deferred one task because the state that ends the session is applied before the view switches.
 */
export function showSessionEndedNotice(message: string): void {
	setTimeout(() => {
		if (transfersVisible()) {
			showTransferNotice(message);
			return;
		}
		showFormBanner(message, "home-form-banner");
	}, 0);
}

/** Status-line notice for a message that was already in the session. */
export function showDuplicateNotice(message: string): void {
	showTransferNotice(message);
}

function fetchFullText(fileId: string): Promise<string> {
	return fetch("/api/transfer/text?file_id=" + encodeURIComponent(fileId)).then((response) => {
		if (!response.ok) {
			throw new Error("Could not load the full text.");
		}
		return response.text();
	});
}

function buildTextRow(item: TransferItem, li: HTMLElement, name: HTMLElement, meta: HTMLElement): void {
	li.classList.add("transfer-item-text");
	li.style.flexWrap = "wrap";
	const parts = textRowParts(item);
	name.textContent = parts.name;
	const preview = document.createElement("span");
	preview.className = "transfer-item-preview";
	preview.textContent = parts.preview;
	preview.style.display = "block";
	preview.style.whiteSpace = "pre-wrap";
	preview.style.overflowWrap = "anywhere";
	meta.appendChild(preview);
}

/** Show the full text under the row (once) and return the element that holds it. */
function showFullBlock(li: HTMLElement, text: string): HTMLElement {
	const existing = li.querySelector<HTMLElement>(".transfer-full-text");
	if (existing) {
		return existing;
	}
	const block = buildFullTextBlock(text);
	block.classList.add("transfer-full-text");
	li.appendChild(block);
	return block;
}

function loadFullText(fileId: string): Promise<string> {
	const cached = expandedTexts.get(fileId);
	return cached !== undefined ? Promise.resolve(cached) : fetchFullText(fileId);
}

/** Copy and Show full text controls of a message row. */
function appendTextControls(item: TransferItem, li: HTMLElement): void {
	const preview = li.querySelector<HTMLElement>(".transfer-item-preview");
	const control = createCopyControl({
		fetchText: () => loadFullText(item.id),
		showFull: (text) => {
			if (!item.truncated) {
				return preview;
			}
			expandedTexts.set(item.id, text);
			li.querySelector(".transfer-show-full")?.remove();
			return showFullBlock(li, text);
		},
	});
	control.button.className = "btn btn-secondary transfer-copy";
	setIconButton(control.button, "fa-copy", "Copy message");
	li.append(control.button);
	if (item.truncated) {
		const more = document.createElement("button");
		more.type = "button";
		more.className = "btn btn-secondary transfer-show-full";
		setIconButton(more, "fa-expand", "Show full text");
		more.addEventListener("click", () => {
			loadFullText(item.id)
				.then((text) => {
					expandedTexts.set(item.id, text);
					more.remove();
					showFullBlock(li, text);
				})
				.catch((err: unknown) => {
					window.alert(errorMessage(err, "Could not load the full text."));
				});
		});
		li.appendChild(more);
	}
	// The notice sits under the file name, so it never pushes the Download button sideways.
	li.querySelector(".transfer-item-meta")?.appendChild(control.notice);
}

function buildFullTextBlock(text: string): HTMLElement {
	const block = document.createElement("pre");
	block.className = "transfer-item-full";
	block.style.cssText =
		"white-space:pre-wrap;user-select:text;overflow-wrap:anywhere;flex-basis:100%;margin:0.4rem 0 0;font:inherit;";
	block.textContent = text;
	return block;
}

function updateReceiveUi(next: AppSnapshot): void {
	const session = next.receive_files_session;
	const uploadQr = document.getElementById("receive-upload-qr");
	const uploadWait = document.getElementById("receive-upload-wait");
	const transferStatus = document.getElementById("receive-transfer-status");
	const transferFill = document.getElementById("receive-transfer-fill");
	const destHint = document.getElementById("receive-dest-hint");
	const rp = next.receive_files?.progress ?? { completed: 0, percent: 0, total: 0 };
	if (session?.active && uploadQr instanceof HTMLImageElement) {
		uploadQr.hidden = false;
		if (session.qr_url) {
			uploadQr.src = session.qr_url + "&_=" + Date.now();
		}
		if (uploadWait) {
			uploadWait.hidden = true;
		}
	} else if (uploadQr instanceof HTMLImageElement) {
		uploadQr.hidden = true;
		if (uploadWait) {
			uploadWait.hidden = false;
			uploadWait.textContent = "Waiting to start receive session…";
		}
	}
	if (transferStatus) {
		transferStatus.textContent = easyFileCountLabel(rp.completed, "file received", "files received");
	}
	if (transferFill) {
		const transferPct = rp.total > 0 ? rp.percent : rp.completed > 0 ? 100 : 0;
		transferFill.style.width = transferPct + "%";
	}
	const destDisplay = next.documents_receive_root_display || next.documents_receive_root;
	if (destHint && destDisplay) {
		destHint.textContent = "Files are saved under " + destDisplay;
	}
	const openWrap = document.getElementById("receive-open-wrap");
	if (openWrap) {
		const fileCount =
			typeof next.documents_receive_file_count === "number" ? next.documents_receive_file_count : rp.completed;
		openWrap.classList.toggle("panel-hidden", fileCount < 1);
	}
	setUrlField("receive-qr-url", session?.page_url || "");
}
function updateSendUi(next: AppSnapshot): void {
	const share = next.file_share;
	const paths = next.share_selection || [];
	const list = document.getElementById("share-path-list");
	const qrSection = document.getElementById("send-qr-section");
	const uploadQr = document.getElementById("send-share-qr");
	const serverHint = document.getElementById("send-server-only-hint");
	const hasDesktop = !!window.pywebview?.api;
	if (serverHint) {
		serverHint.classList.toggle("panel-hidden", hasDesktop);
	}
	if (list) {
		list.innerHTML = "";
		paths.forEach((p) => {
			const li = document.createElement("li");
			li.textContent = p;
			list.appendChild(li);
		});
	}
	if (share?.active && paths.length && qrSection && uploadQr instanceof HTMLImageElement) {
		qrSection.classList.remove("panel-hidden");
		uploadQr.hidden = false;
		if (share.qr_url) {
			uploadQr.src = share.qr_url + "&_=" + Date.now();
		}
		setUrlField("send-qr-url", share.page_url || "");
	} else if (qrSection && uploadQr instanceof HTMLImageElement) {
		qrSection.classList.add("panel-hidden");
		uploadQr.hidden = true;
		setUrlField("send-qr-url", "");
	}
}
function showTransferSaveTip(displayPath: string): void {
	const tip = document.getElementById("transfer-save-tip");
	const tipText = document.getElementById("transfer-save-tip-text");
	const actions = document.getElementById("transfer-save-actions");
	if (tipText) {
		tipText.textContent = "Saved to " + (displayPath || "Documents/SpaceMaker");
	}
	if (tip) {
		tip.hidden = false;
	}
	if (actions) {
		actions.hidden = false;
	}
}
function hideTransferSaveTip(): void {
	const tip = document.getElementById("transfer-save-tip");
	const tipText = document.getElementById("transfer-save-tip-text");
	const actions = document.getElementById("transfer-save-actions");
	if (tip) {
		tip.hidden = true;
	}
	if (tipText) {
		tipText.textContent = "";
	}
	if (actions) {
		actions.hidden = true;
	}
}
/** Error text for a save request: a 409 carries the design failure ID, shown as its plain message. */
function saveErrorText(err: unknown, fallback: string): string {
	if (err instanceof ApiError && err.status === 409 && err.detail && typeof err.detail === "object") {
		const failure = (err.detail as { failure?: unknown }).failure;
		if (typeof failure === "string") {
			return failureText(failure);
		}
	}
	return errorMessage(err, fallback);
}
/** Re-reads the session while Transfers is open (see `bindLanDesktop`); a 404 from a save refreshes at once (S9). */
let transferPoller: TransferPoller | null = null;
function refreshAfterMissingItem(err: unknown): void {
	if (err instanceof ApiError && err.status === 404) {
		void transferPoller?.refreshNow();
	}
}
function saveTransferItemToDocuments(fileId: string): Promise<void> {
	return apiSend<TransferSaveResult>("POST", "/api/transfer/save", { file_id: fileId })
		.then((result) => {
			showTransferSaveTip(result.saved_path_display || result.saved_path || "");
		})
		.catch((err: unknown) => {
			showTransferSaveProblem(saveErrorText(err, "Could not save to the save folder."));
			refreshAfterMissingItem(err);
		});
}
function shouldShowDownloadAll(count: number): boolean {
	return count >= 2;
}
function saveAllTransferItemsToDocuments(): Promise<void> {
	const button = document.getElementById("btn-transfer-download-all");
	if (button instanceof HTMLButtonElement) {
		button.disabled = true;
	}
	return apiSend<TransferSaveResult>("POST", "/api/transfer/save-all")
		.then((result) => {
			showTransferSaveTip(result.saved_path_display || result.saved_path || "");
		})
		.catch((err: unknown) => {
			window.alert(errorMessage(err, "Could not build the zip."));
			refreshAfterMissingItem(err);
		})
		.finally(() => {
			if (button instanceof HTMLButtonElement) {
				button.disabled = false;
			}
		});
}
/** The save control of one transfer row: eye (saved), cancel (saving), retry (failed), Download (otherwise). */
function saveRowButton(fileId: string, kind: SaveRowKind): HTMLButtonElement {
	const btn = document.createElement("button");
	btn.type = "button";
	btn.className = "btn btn-secondary transfer-dl";
	if (kind === "saved") {
		// Frame: a green "Open" pill (the eye button of SDD-002); the accessible name stays "Open saved file".
		btn.classList.add("transfer-open");
		btn.textContent = "Open";
		btn.setAttribute("aria-label", "Open saved file");
		btn.title = "Open saved file";
		btn.addEventListener("click", () => {
			apiSend("POST", "/api/transfer/open-file", { file_id: fileId }).catch((err: unknown) => {
				showTransferSaveProblem(saveErrorText(err, "Could not open the saved file."), {
					label: "Open folder",
					run: () => {
						apiSend("POST", "/api/transfer/open-folder").catch((folderErr: unknown) => {
							showTransferSaveProblem(errorMessage(folderErr, "Could not open the folder."));
						});
					},
				});
			});
		});
	} else if (kind === "saving") {
		setIconButton(btn, "fa-xmark", "Cancel save");
		btn.addEventListener("click", () => {
			apiSend("POST", "/api/transfer/cancel-save", { file_id: fileId }).catch((err: unknown) => {
				showTransferSaveProblem(errorMessage(err, "Could not cancel the save."));
			});
		});
	} else if (kind === "failed") {
		setIconButton(btn, "fa-rotate-right", "Retry download");
		btn.addEventListener("click", () => {
			saveTransferItemToDocuments(fileId);
		});
	} else {
		setIconButton(btn, "fa-arrow-down", "Download");
		btn.addEventListener("click", () => {
			saveTransferItemToDocuments(fileId);
		});
	}
	return btn;
}
/** Row action of a broken item: `POST /api/transfer/<action>` with the file id, then the new snapshot. */
function brokenRowAction(action: "remove" | "retry", fileId: string): void {
	apiSend<AppSnapshot>("POST", `/api/transfer/${action}`, { file_id: fileId })
		.then((snapshot) => {
			applyState(snapshot);
		})
		.catch((err: unknown) => {
			showTransferSaveProblem(
				errorMessage(err, action === "remove" ? "Could not remove the item." : "Could not try again."),
			);
		});
}

function changeUploadPolicy(policy: UploadPolicy): Promise<void> {
	return apiSend<AppSnapshot>("POST", "/api/transfer/upload-policy", { policy })
		.then((snapshot) => {
			applyState(snapshot);
		})
		.catch((err: unknown) => {
			showTransferSaveProblem(errorMessage(err, "Could not change who can upload."));
		});
}

function updateTransferUi(next: AppSnapshot): void {
	if (next.transfer_save) {
		updateTransferSaveSettings(
			next.transfer_save,
			next.documents_receive_root
				? {
						path: next.documents_receive_root,
						display: next.documents_receive_root_display || next.documents_receive_root,
					}
				: undefined,
		);
	}
	if (!isUploadPolicyMounted()) {
		mountUploadPolicy(changeUploadPolicy);
	}
	updateUploadPolicy(next.transfer_upload_policy);
	const session = next.transfers_session;
	const uploadQr = document.getElementById("transfer-qr");
	const uploadWait = document.getElementById("transfer-qr-wait");
	const list = document.getElementById("transfer-item-list");
	const status = document.getElementById("transfer-item-status");
	const serverHint = document.getElementById("transfer-server-only-hint");
	const hasDesktop = !!window.pywebview?.api;
	const items = session?.items || [];
	if (!session?.active) {
		closeMessageDialog(MSG_ENDED);
	}
	const pageUrl = session?.page_url || "";
	if (serverHint) {
		serverHint.classList.toggle("panel-hidden", hasDesktop);
	}
	if (session?.active && uploadQr instanceof HTMLImageElement) {
		uploadQr.hidden = false;
		if (session.qr_url) {
			// Only a changed phone URL reloads the image: state pushes arrive several times a second during zip builds.
			setQrImage(uploadQr, session.qr_url, "transfer-qr");
		}
		if (uploadWait) {
			uploadWait.hidden = true;
		}
	} else if (uploadQr instanceof HTMLImageElement) {
		uploadQr.hidden = true;
		setQrImage(uploadQr, "", "transfer-qr");
		if (uploadWait) {
			uploadWait.hidden = false;
			uploadWait.textContent = "Waiting to start transfer session…";
		}
		hideTransferSaveTip();
	}
	setUrlField("transfer-qr-url", pageUrl);
	if (list) {
		list.innerHTML = "";
		items.forEach((item) => {
			const li = document.createElement("li");
			li.className = "transfer-item";
			const meta = document.createElement("span");
			meta.className = "transfer-item-meta";
			const name = document.createElement("span");
			name.className = "transfer-item-name";
			name.textContent = item.name || "";
			const from = document.createElement("span");
			from.className = "transfer-item-from";
			from.textContent = "from " + (item.origin_label || (item.origin === "pc" ? "PC" : "Phone"));
			const view = desktopRowView(item, next.transfer_upload_policy === "pc_only");
			const save: TransferSaveItem | undefined = next.transfer_save?.items[item.id];
			let kind = saveRowKind(save);
			// A state badge (preparing, moved, failed) wins; a ready file says whether it is saved yet (frames).
			const badge = badgeElement(view) ?? saveBadgeElement(item.kind, view.state, kind);
			if (badge) {
				from.append(" ", badge);
			}
			if (view.state === "failed" || view.state === "unavailable") {
				li.classList.add("transfer-item-broken");
			}
			meta.appendChild(name);
			meta.appendChild(from);
			const detail = detailElement(view);
			if (detail) {
				meta.appendChild(detail);
			}
			if (view.state === "preparing") {
				meta.appendChild(zipProgressElement(item.name || "item", view));
			}
			if (item.kind === "text") {
				buildTextRow(item, li, name, meta);
			}
			// Browser-only mode: no eye, the Download button stays (S15).
			if (!hasDesktop && kind === "saved") {
				kind = "download";
			}
			if (save && kind === "failed") {
				meta.appendChild(failureNoteElement(save));
			}
			li.appendChild(meta);
			if (item.kind === "text") {
				appendTextControls(item, li);
			}
			if (view.downloadVisible) {
				const download = saveRowButton(item.id, view.downloadEnabled ? kind : "download");
				download.disabled = !view.downloadEnabled;
				li.appendChild(download);
			}
			if (view.showRetry) {
				li.appendChild(rowActionButton("Try again", "transfer-retry", () => brokenRowAction("retry", item.id)));
			}
			if (view.showRemove) {
				li.appendChild(rowActionButton("Remove", "transfer-remove", () => brokenRowAction("remove", item.id)));
			}
			if (save && kind === "saving" && view.downloadEnabled) {
				li.appendChild(progressBarElement(item.name || "item", save));
			}
			if (item.kind === "text" && item.truncated) {
				const full = expandedTexts.get(item.id);
				if (full !== undefined) {
					li.querySelector(".transfer-show-full")?.remove();
					showFullBlock(li, full);
				}
			}
			list.appendChild(li);
		});
	}
	const downloadAll = document.getElementById("btn-transfer-download-all");
	if (downloadAll) {
		downloadAll.hidden = !shouldShowDownloadAll(items.length);
	}
	if (status) {
		// The frames show no count: it stays for screen readers until a notice needs the line.
		status.textContent = items.length === 1 ? "1 item in session" : items.length + " items in session";
		status.classList.add("sr-only");
	}
}
export function bindAddMenus(): void {
	const wraps = Array.from(document.querySelectorAll<HTMLElement>(".add-menu-wrap"));
	const setOpen = (wrap: HTMLElement, open: boolean): void => {
		const menu = wrap.querySelector<HTMLElement>(".add-menu");
		const button = wrap.querySelector<HTMLElement>(".btn-add-more");
		if (!menu || !button) {
			return;
		}
		menu.hidden = !open;
		button.setAttribute("aria-expanded", String(open));
	};
	for (const wrap of wraps) {
		const menu = wrap.querySelector<HTMLElement>(".add-menu");
		wrap.querySelector(".btn-add-more")?.addEventListener("click", (ev) => {
			ev.stopPropagation();
			setOpen(wrap, Boolean(menu?.hidden));
		});
		menu?.addEventListener("click", () => setOpen(wrap, false));
	}
	document.addEventListener("click", () => {
		for (const wrap of wraps) {
			setOpen(wrap, false);
		}
	});
	document.addEventListener("keydown", (ev) => {
		if (ev.key === "Escape") {
			for (const wrap of wraps) {
				const wasOpen = wrap.querySelector<HTMLElement>(".add-menu")?.hidden === false;
				setOpen(wrap, false);
				if (wasOpen) {
					wrap.querySelector<HTMLElement>(".btn-add-more")?.focus();
				}
			}
		}
	});
}

function bindLanDesktop(): void {
	bindAddMenus();
	bindTransferInfo();
	transferPoller?.stop();
	transferPoller = startTransferPoll({
		shouldPoll: () => transfersVisible() && hasPcItem(S.state),
		fetchSnapshot: () => apiSend<AppSnapshot>("GET", "/api/settings"),
		current: () => S.state,
		apply: applyState,
	});
	function mergeShareSelection(extra?: string | string[] | null): string[] {
		const base = S.state?.share_selection ? S.state.share_selection.slice() : [];
		const seen: Record<string, boolean> = {};
		const merged: string[] = [];
		function addPath(path: string | undefined | null): void {
			if (!path || !String(path).trim()) {
				return;
			}
			const key = String(path).trim();
			if (seen[key]) {
				return;
			}
			seen[key] = true;
			merged.push(key);
		}
		base.forEach(addPath);
		if (extra) {
			if (Array.isArray(extra)) {
				extra.forEach(addPath);
			} else {
				addPath(extra);
			}
		}
		return merged;
	}
	function refreshShareSelection(paths: string[]): Promise<AppSnapshot> {
		return apiSend<AppSnapshot>("POST", "/api/share/selection", { paths: paths })
			.then((data) => {
				applyState(data);
				return data;
			})
			.catch((err: unknown) => {
				if (paths.length) {
					window.alert(errorMessage(err, "Could not update the share list."));
				} else {
					showFormBanner(errorMessage(err, "Could not update the share list."));
				}
				throw err;
			});
	}
	onClick("btn-share-clear", () => {
		refreshShareSelection([]);
	});
	onClick("btn-share-add-files", () => {
		if (!window.pywebview?.api?.choose_files) {
			showFormBanner("Use the desktop app to pick files.");
			return;
		}
		const current = S.state?.share_selection?.[0] || "";
		Promise.resolve(window.pywebview.api.choose_files(current))
			.then((picked) => {
				if (!picked?.length) {
					return null;
				}
				return refreshShareSelection(mergeShareSelection(picked));
			})
			.catch(() => {
				showFormBanner("Could not open the file picker.");
			});
	});
	onClick("btn-share-add-folder", () => {
		if (!window.pywebview?.api?.choose_share_folder) {
			showFormBanner("Use the desktop app to pick a folder.");
			return;
		}
		const shareSelection = S.state?.share_selection;
		const current = shareSelection?.[shareSelection.length - 1] || "";
		Promise.resolve(window.pywebview.api.choose_share_folder(current))
			.then((folder) => {
				if (!folder || !String(folder).trim()) {
					return null;
				}
				const countPromise = window.pywebview?.api?.share_folder_file_count
					? Promise.resolve(window.pywebview.api.share_folder_file_count(folder))
					: Promise.resolve(1);
				return countPromise.then((count) => {
					if (count < 1) {
						window.alert("This folder has no files. Choose a folder that contains at least one file.");
						return null;
					}
					const merged = mergeShareSelection(folder);
					if (S.state?.share_selection && merged.length === S.state.share_selection.length) {
						return null;
					}
					return refreshShareSelection(merged);
				});
			})
			.catch(() => {
				showFormBanner("Could not open the folder picker.");
			});
	});
	function addTransferPaths(paths: string[] | undefined | null): Promise<AppSnapshot | null> {
		if (!paths?.length) {
			return Promise.resolve(null);
		}
		return apiSend<AppSnapshot>("POST", "/api/transfer/add", { paths: paths })
			.then((data) => {
				applyState(data);
				return data;
			})
			.catch((err: unknown) => {
				window.alert(errorMessage(err, "Could not add to the transfer session."));
				throw err;
			});
	}
	onClick("btn-transfer-download-all", () => {
		saveAllTransferItemsToDocuments();
	});
	onClick("btn-transfer-add-files", () => {
		if (!window.pywebview?.api?.choose_files) {
			showPickUnavailable("Use the desktop app to pick files.");
			return;
		}
		Promise.resolve(window.pywebview.api.choose_files(""))
			.then((picked) => {
				if (!picked?.length) {
					return null;
				}
				return addTransferPaths(picked);
			})
			.catch(() => {
				showFormBanner("Could not open the file picker.");
			});
	});
	function sendTransferText(text: string): Promise<MessageSendResult> {
		return apiSend<MessageSendResult>("POST", "/api/transfer/add-text", { text: text }).catch((err: unknown) => {
			if (err instanceof ApiError) {
				throw sendErrorFor(err.status, err.detail);
			}
			throw new MessageSendError("network");
		});
	}
	onClick("btn-transfer-add-message", () => {
		openMessageDialog({
			send: sendTransferText,
			onClosed: (message) => {
				if (message) {
					showSessionEndedNotice(message);
				}
			},
			onDuplicate: showDuplicateNotice,
		});
	});
	onClick("btn-transfer-add-folder", () => {
		if (!window.pywebview?.api?.choose_share_folder) {
			showPickUnavailable("Use the desktop app to pick a folder.");
			return;
		}
		Promise.resolve(window.pywebview.api.choose_share_folder(""))
			.then((folder) => {
				if (!folder || !String(folder).trim()) {
					return null;
				}
				const countPromise = window.pywebview?.api?.share_folder_file_count
					? Promise.resolve(window.pywebview.api.share_folder_file_count(folder))
					: Promise.resolve(1);
				return countPromise.then((count) => {
					if (count < 1) {
						window.alert("This folder has no files. Choose a folder that contains at least one file.");
						return null;
					}
					return addTransferPaths([folder]);
				});
			})
			.catch(() => {
				showFormBanner("Could not open the folder picker.");
			});
	});
}

export {
	bindLanDesktop,
	hideTransferSaveTip,
	saveAllTransferItemsToDocuments,
	saveTransferItemToDocuments,
	shouldShowDownloadAll,
	showTransferSaveTip,
	updateReceiveUi,
	updateSendUi,
	updateTransferUi,
};
