import { ApiError, apiSend } from "./api.ts";
import { errorMessage } from "./dom.ts";
import { bindInfoPanels } from "./info-panels.ts";
import type { TransferSaveSnapshot } from "./types.ts";

/** The block above the Add button: Auto-download switch, Save folder field (Browse…, Open folder, Use default) and its info panel. */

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
		<label class="transfer-save-auto-row" for="transfer-save-auto">
			<input type="checkbox" role="switch" id="transfer-save-auto" />
			<span class="transfer-save-auto-text">Auto-download</span>
			<span class="hint">Save items sent by other devices</span>
		</label>
		<div class="label-row">
			<label class="label transfer-save-folder-label" for="transfer-save-folder-text">Save folder</label>
			<button type="button" class="info-btn" id="btn-transfer-save-info" title="Where files are saved" aria-expanded="false" aria-controls="transfer-save-info-panel">i</button>
		</div>
		<div class="library-row">
			<input class="field" type="text" readonly id="transfer-save-folder-text" aria-label="Save folder" />
			<button type="button" class="btn btn-secondary" id="btn-transfer-save-choose">Browse…</button>
			<button type="button" class="btn btn-secondary" id="btn-transfer-save-open">Open folder</button>
			<button type="button" class="btn btn-ghost" id="btn-transfer-save-default">Use default</button>
		</div>
		<div class="info-panel" id="transfer-save-info-panel" aria-hidden="true">
			<p>Items from other devices are saved here automatically when Auto-download is on, and so are files you download from this screen. The default folder is <code>~/Documents/SpaceMaker/</code>. <strong>Browse…</strong> picks another folder (desktop app only); <strong>Use default</strong> goes back to the default.</p>
		</div>`;
	bindInfoPanels(document);
	const auto = byId<HTMLInputElement>("transfer-save-auto");
	auto?.addEventListener("change", () => {
		const on = auto.checked;
		turnedOnPending = on;
		pushSettings({ auto_download: on }).catch((err: unknown) => {
			auto.checked = !on;
			showTransferSaveProblem(errorMessage(err, "Could not change auto-download."));
		});
	});
	const choose = (): void => {
		const api = window.pywebview?.api;
		if (!api?.choose_transfer_save_folder) {
			return;
		}
		const current = byId<HTMLInputElement>("transfer-save-folder-text")?.value ?? "";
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
	};
	byId<HTMLButtonElement>("btn-transfer-save-choose")?.addEventListener("click", choose);
	byId<HTMLButtonElement>("btn-transfer-save-open")?.addEventListener("click", () => {
		apiSend<{ ok: boolean }>("POST", "/api/transfer/open-folder").catch((err: unknown) => {
			if (err instanceof ApiError && err.status === 404) {
				showTransferSaveProblem("Save folder not found.", { label: "Browse…", run: choose });
				return;
			}
			showTransferSaveProblem("Could not open the folder.");
		});
	});
	byId<HTMLButtonElement>("btn-transfer-save-default")?.addEventListener("click", () => {
		pushSettings({ folder: "" }).catch((err: unknown) => {
			showTransferSaveProblem(errorMessage(err, "Could not restore the default folder."));
		});
	});
}

/** Reflect the snapshot in the block; shows the switch-on dialog when items are waiting. */
export function updateTransferSaveSettings(save: TransferSaveSnapshot): void {
	mountTransferSaveSettings();
	const root = byId<HTMLElement>("transfer-save-settings");
	if (root) {
		root.hidden = false;
	}
	const desktop = !!window.pywebview?.api;
	const auto = byId<HTMLInputElement>("transfer-save-auto");
	if (auto && document.activeElement !== auto) {
		auto.checked = save.auto_download;
	}
	const folder = byId<HTMLInputElement>("transfer-save-folder-text");
	if (folder) {
		folder.value = save.folder;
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
