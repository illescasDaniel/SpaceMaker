import { ApiError, apiSend } from "./api.ts";
import { errorMessage } from "./dom.ts";
import { openTransferSettings, showTransferSettingsDisclosure } from "./transfer-settings-disclosure.ts";
import type { TransferSaveSnapshot } from "./types.ts";

/**
 * The settings card behind the Settings line (frames `Transfers / *`): Auto-download switch, Save folder row (Choose folder…, Use default once it differs from the default) and Who can upload.
 * Open folder is not in the card: it is the static button after Add in `index.html` (SDD-005), wired here and shown in the desktop app only.
 */

let mounted = false;
let turnedOnPending = false;

function byId<T extends HTMLElement>(id: string): T | null {
	return document.getElementById(id) as T | null;
}

function pushSettings(body: { auto_download?: boolean; folder?: string }): Promise<void> {
	return apiSend<{ ok: boolean }>("PUT", "/api/transfer/save-settings", body).then(() => undefined);
}

/** Problem banner inside the save block (design: toast with an action). Falls back to an alert before the block exists. */
export function showTransferSaveProblem(message: string, action?: { label: string; run: () => void }): void {
	const root = byId<HTMLElement>("transfer-save-settings");
	if (!root) {
		window.alert(message);
		return;
	}
	let box = byId<HTMLElement>("transfer-save-problem");
	if (!box) {
		box = document.createElement("div");
		box.id = "transfer-save-problem";
		box.className = "transfer-save-problem";
		box.setAttribute("role", "alert");
		root.prepend(box);
	}
	box.replaceChildren();
	const text = document.createElement("span");
	text.textContent = message;
	box.appendChild(text);
	if (action) {
		const run = document.createElement("button");
		run.type = "button";
		run.className = "btn btn-secondary";
		run.textContent = action.label;
		run.addEventListener("click", () => {
			box?.remove();
			action.run();
		});
		box.appendChild(run);
	}
	const dismiss = document.createElement("button");
	dismiss.type = "button";
	dismiss.className = "btn btn-secondary";
	dismiss.textContent = "Dismiss";
	dismiss.addEventListener("click", () => box?.remove());
	box.appendChild(dismiss);
	// The banner lives inside the collapsed Settings section: open it so the problem is seen (SDD-004 F1).
	openTransferSettings();
}

function showSaveDialog(count: number): void {
	const overlay = document.createElement("div");
	overlay.className = "transfer-save-dialog-overlay";
	const dialog = document.createElement("div");
	dialog.className = "transfer-save-dialog";
	dialog.setAttribute("role", "dialog");
	dialog.setAttribute("aria-modal", "true");
	dialog.setAttribute("aria-label", "Received content");
	const text = document.createElement("p");
	text.textContent = `Download received content now? (${count} waiting)`;
	const actions = document.createElement("div");
	actions.className = "transfer-save-dialog-actions";
	const no = document.createElement("button");
	no.type = "button";
	no.className = "btn btn-secondary";
	no.textContent = "No";
	const yes = document.createElement("button");
	yes.type = "button";
	yes.className = "btn btn-primary";
	yes.textContent = "Yes";
	const close = () => overlay.remove();
	no.addEventListener("click", close);
	yes.addEventListener("click", () => {
		close();
		apiSend<{ ok: boolean }>("POST", "/api/transfer/save-waiting").catch((err: unknown) => {
			showTransferSaveProblem(errorMessage(err, "Could not start the downloads."));
		});
	});
	actions.appendChild(no);
	actions.appendChild(yes);
	dialog.appendChild(text);
	dialog.appendChild(actions);
	overlay.appendChild(dialog);
	document.body.appendChild(overlay);
	yes.focus();
}

function chooseSaveFolder(): void {
	const api = window.pywebview?.api;
	if (!api?.choose_transfer_save_folder) {
		return;
	}
	const field = byId<HTMLInputElement>("transfer-save-folder-text");
	const current = field?.dataset["path"] ?? field?.value ?? "";
	Promise.resolve(api.choose_transfer_save_folder(current))
		.then((chosen) => {
			if (chosen && chosen !== current) {
				return pushSettings({ folder: chosen });
			}
			return undefined;
		})
		.catch((err: unknown) => {
			showTransferSaveProblem(errorMessage(err, "Could not set the save folder."));
		});
}

/** Open folder (SDD-005): one request per click. Module-level so a re-mount re-adds the same listener, which the DOM ignores. */
function openSaveFolder(): void {
	apiSend<{ ok: boolean }>("POST", "/api/transfer/open-folder").catch((err: unknown) => {
		if (err instanceof ApiError && err.status === 404) {
			showTransferSaveProblem("Save folder not found.", { label: "Choose folder…", run: chooseSaveFolder });
			return;
		}
		showTransferSaveProblem("Could not open the folder.");
	});
}

/** Build the block once. Safe to call on every render. */
export function mountTransferSaveSettings(): void {
	if (mounted && document.getElementById("transfer-save-auto")) {
		return;
	}
	const root = byId<HTMLElement>("transfer-save-settings");
	if (!root) {
		return;
	}
	mounted = true;
	root.innerHTML = `
			<div class="transfer-setting-row">
				<span class="transfer-setting-label" id="transfer-save-auto-label">Auto-download</span>
				<input type="checkbox" role="switch" class="transfer-switch" id="transfer-save-auto" aria-labelledby="transfer-save-auto-label" />
				<label class="transfer-setting-hint" for="transfer-save-auto">New items from other devices are saved to the save folder automatically.</label>
			</div>
			<div class="transfer-setting-row">
				<label class="transfer-setting-label" for="transfer-save-folder-text">Save folder</label>
				<input class="field transfer-folder-field" type="text" readonly id="transfer-save-folder-text" />
				<button type="button" class="btn btn-secondary" id="btn-transfer-save-choose">Choose folder…</button>
				<button type="button" class="btn btn-ghost" id="btn-transfer-save-default" hidden>Use default</button>
			</div>
			<div class="transfer-setting-row transfer-policy-row" id="transfer-upload-policy"></div>`;
	const auto = byId<HTMLInputElement>("transfer-save-auto");
	auto?.addEventListener("change", () => {
		const on = auto.checked;
		turnedOnPending = on;
		pushSettings({ auto_download: on }).catch((err: unknown) => {
			auto.checked = !on;
			showTransferSaveProblem(errorMessage(err, "Could not change auto-download."));
		});
	});
	byId<HTMLButtonElement>("btn-transfer-save-choose")?.addEventListener("click", chooseSaveFolder);
	byId<HTMLButtonElement>("btn-transfer-save-open")?.addEventListener("click", openSaveFolder);
	byId<HTMLButtonElement>("btn-transfer-save-default")?.addEventListener("click", () => {
		pushSettings({ folder: "" }).catch((err: unknown) => {
			showTransferSaveProblem(errorMessage(err, "Could not restore the default folder."));
		});
	});
}

/** The default save folder as the snapshot knows it: its path and the `~/…` style the frames show. */
export interface DefaultSaveFolder {
	path: string;
	display: string;
}

function trimSlash(path: string): string {
	return path.length > 1 ? path.replace(/\/+$/, "") : path;
}

/** Reflect the snapshot in the block; shows the switch-on dialog when items are waiting. */
export function updateTransferSaveSettings(save: TransferSaveSnapshot, defaultFolder?: DefaultSaveFolder): void {
	mountTransferSaveSettings();
	const root = byId<HTMLElement>("transfer-save-settings");
	if (root) {
		root.hidden = false;
	}
	showTransferSettingsDisclosure();
	const desktop = !!window.pywebview?.api;
	const auto = byId<HTMLInputElement>("transfer-save-auto");
	if (auto && document.activeElement !== auto) {
		auto.checked = save.auto_download;
	}
	const folder = byId<HTMLInputElement>("transfer-save-folder-text");
	const isDefault = !!defaultFolder?.path && trimSlash(save.folder) === trimSlash(defaultFolder.path);
	if (folder) {
		folder.dataset["path"] = save.folder;
		folder.value = isDefault && defaultFolder?.display ? trimSlash(defaultFolder.display) : save.folder;
	}
	// SDD-002 "Use default": only offered while the folder differs from the default (the frames show the default state).
	const reset = byId<HTMLButtonElement>("btn-transfer-save-default");
	if (reset) {
		reset.hidden = !defaultFolder?.path || isDefault;
	}
	const choose = byId<HTMLButtonElement>("btn-transfer-save-choose");
	if (choose) {
		choose.hidden = !window.pywebview?.api?.choose_transfer_save_folder;
	}
	// Browser-only mode: the folder cannot be opened on this machine (S15), so the button is hidden.
	const open = byId<HTMLButtonElement>("btn-transfer-save-open");
	if (open) {
		open.hidden = !desktop;
	}
	if (turnedOnPending && save.auto_download) {
		turnedOnPending = false;
		if (save.waiting.length > 0) {
			showSaveDialog(save.waiting.length);
		}
	}
}
