import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { showTransferSaveProblem, updateTransferSaveSettings } from "../src/transfer-save-settings.ts";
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

beforeEach(() => {
	document.body.innerHTML = '<div id="transfer-save-settings" hidden></div>';
	setPywebview(undefined);
});

afterEach(() => {
	setPywebview(undefined);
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
