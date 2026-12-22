import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
	mountTransferSaveSettings,
	showTransferSaveProblem,
	updateTransferSaveSettings,
} from "../src/transfer-save-settings.ts";
import type { TransferSaveSnapshot } from "../src/types.ts";

const SNAPSHOT: TransferSaveSnapshot = {
	folder: "/home/u/Documents/SpaceMaker",
	auto_download: true,
	waiting: [],
	items: {},
};

function setPywebview(api: object | undefined): void {
	Object.defineProperty(window, "pywebview", { value: api === undefined ? undefined : { api }, configurable: true });
}

/** Open folder sits in the Add row (static markup in index.html), outside the settings card that mount rebuilds. */
beforeEach(() => {
	document.body.innerHTML = `
		<div id="transfer-save-settings" hidden></div>
		<div id="transfer-picker-actions"><button type="button" class="btn btn-secondary" id="btn-transfer-save-open" hidden>Open folder</button></div>`;
	setPywebview(undefined);
});

afterEach(() => {
	setPywebview(undefined);
	vi.unstubAllGlobals();
});

describe("Open folder visibility", () => {
	it("is hidden in browser-only mode (S15)", () => {
		updateTransferSaveSettings(SNAPSHOT);
		const open = document.getElementById("btn-transfer-save-open") as HTMLButtonElement;
		expect(open.hidden).toBe(true);
	});

	it("is shown in the desktop app", () => {
		setPywebview({ choose_transfer_save_folder: () => null });
		updateTransferSaveSettings(SNAPSHOT);
		const open = document.getElementById("btn-transfer-save-open") as HTMLButtonElement;
		expect(open.hidden).toBe(false);
	});

	it("is not inside the settings card (S3)", () => {
		setPywebview({ choose_transfer_save_folder: () => null });
		updateTransferSaveSettings(SNAPSHOT);
		expect(document.querySelector("#transfer-save-settings #btn-transfer-save-open")).toBeNull();
		expect(document.querySelectorAll("#btn-transfer-save-open")).toHaveLength(1);
	});
});

describe("Open folder click", () => {
	it("given the settings card is rebuilt when clicked then exactly one open-folder request is sent", async () => {
		// given
		setPywebview({ choose_transfer_save_folder: () => null });
		const fetchMock = vi.fn().mockResolvedValue(new Response('{"ok":true}', { status: 200 }));
		vi.stubGlobal("fetch", fetchMock);
		updateTransferSaveSettings(SNAPSHOT);
		document.getElementById("transfer-save-settings")?.replaceChildren();
		mountTransferSaveSettings();
		// when
		(document.querySelector("#transfer-picker-actions #btn-transfer-save-open") as HTMLButtonElement).click();
		await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
		await new Promise((resolve) => setTimeout(resolve, 0));
		// then
		const openFolderCalls = fetchMock.mock.calls.filter(([path]) => path === "/api/transfer/open-folder");
		expect(openFolderCalls).toHaveLength(1);
		expect(openFolderCalls[0]?.[1]).toEqual(expect.objectContaining({ method: "POST" }));
	});
});

describe("save problem banner", () => {
	it("shows the message in a labelled alert", () => {
		updateTransferSaveSettings(SNAPSHOT);
		showTransferSaveProblem("Save folder not found.");
		const box = document.getElementById("transfer-save-problem");
		expect(box?.getAttribute("role")).toBe("alert");
		expect(box?.textContent).toContain("Save folder not found.");
	});

	it("runs its action and closes", () => {
		updateTransferSaveSettings(SNAPSHOT);
		let ran = false;
		showTransferSaveProblem("Save folder not found.", { label: "Choose folder…", run: () => (ran = true) });
		const action = Array.from(document.querySelectorAll<HTMLButtonElement>("#transfer-save-problem button")).find(
			(b) => b.textContent === "Choose folder…",
		);
		action?.click();
		expect(ran).toBe(true);
		expect(document.getElementById("transfer-save-problem")).toBeNull();
	});
});

describe("Use default and the folder shown", () => {
	const DEFAULT = { path: "/home/u/Documents/SpaceMaker", display: "~/Documents/SpaceMaker/" };
	const field = () => document.getElementById("transfer-save-folder-text") as HTMLInputElement;
	const reset = () => document.getElementById("btn-transfer-save-default") as HTMLButtonElement;

	it("given the default folder when shown then the field reads ~/… and Use default is hidden", () => {
		updateTransferSaveSettings({ ...SNAPSHOT, folder: "/home/u/Documents/SpaceMaker" }, DEFAULT);
		expect(field().value).toBe("~/Documents/SpaceMaker");
		expect(field().dataset["path"]).toBe("/home/u/Documents/SpaceMaker");
		expect(reset().hidden).toBe(true);
	});

	it("given a custom folder when shown then the field shows its path and Use default is offered", () => {
		updateTransferSaveSettings({ ...SNAPSHOT, folder: "/data/phone-files" }, DEFAULT);
		expect(field().value).toBe("/data/phone-files");
		expect(reset().hidden).toBe(false);
	});

	it("given no default from the snapshot when shown then the folder is shown as sent and Use default stays hidden", () => {
		updateTransferSaveSettings(SNAPSHOT);
		expect(field().value).toBe(SNAPSHOT.folder);
		expect(reset().hidden).toBe(true);
	});
});

describe("Auto-download switch", () => {
	it("given auto-download on when shown then the switch is checked and named Auto-download", () => {
		updateTransferSaveSettings(SNAPSHOT);
		const auto = document.getElementById("transfer-save-auto") as HTMLInputElement;
		expect(auto.getAttribute("role")).toBe("switch");
		expect(auto.checked).toBe(true);
		const label = document.getElementById(auto.getAttribute("aria-labelledby") ?? "");
		expect(label?.textContent).toBe("Auto-download");
	});
});
