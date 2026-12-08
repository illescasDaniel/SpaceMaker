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
