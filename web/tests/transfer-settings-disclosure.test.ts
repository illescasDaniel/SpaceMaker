import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { showTransferSaveProblem, updateTransferSaveSettings } from "../src/transfer-save-settings.ts";
import {
	bindTransferSettingsDisclosure,
	openTransferSettings,
	showTransferSettingsDisclosure,
} from "../src/transfer-settings-disclosure.ts";
import type { TransferSaveSnapshot } from "../src/types.ts";

const SNAPSHOT: TransferSaveSnapshot = {
	folder: "/home/u/Documents/SpaceMaker",
	auto_download: true,
	waiting: [],
	items: {},
};

const details = (): HTMLDetailsElement => document.getElementById("transfer-settings-details") as HTMLDetailsElement;
const nextTick = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0));

beforeEach(() => {
	document.body.innerHTML = `
		<section id="view-transfers" class="active">
			<details id="transfer-settings-details" hidden>
				<summary>Settings</summary>
				<div id="transfer-save-settings" hidden></div>
			</details>
		</section>`;
});

afterEach(() => {
	document.body.innerHTML = "";
});

describe("visibility (S6)", () => {
	it("is hidden until a settings snapshot arrives", () => {
		expect(details().hidden).toBe(true);
	});

	it("is shown once updateTransferSaveSettings runs, and still closed", () => {
		updateTransferSaveSettings(SNAPSHOT);
		expect(details().hidden).toBe(false);
		expect(details().open).toBe(false);
	});

	it("showTransferSettingsDisclosure un-hides it", () => {
		showTransferSettingsDisclosure();
		expect(details().hidden).toBe(false);
	});

	it("does nothing when the markup is missing", () => {
		document.body.innerHTML = "";
		expect(() => {
			showTransferSettingsDisclosure();
			openTransferSettings();
		}).not.toThrow();
	});
});

describe("save problem opens the section (S5, F1)", () => {
	it("opens a closed section when a problem is shown", () => {
		updateTransferSaveSettings(SNAPSHOT);
		showTransferSaveProblem("Save folder not found.");
		expect(details().open).toBe(true);
		expect(details().querySelector("#transfer-save-problem")?.textContent).toContain("Save folder not found.");
	});

	it("keeps an already open section open", () => {
		updateTransferSaveSettings(SNAPSHOT);
		details().open = true;
		showTransferSaveProblem("Could not open the folder.");
		expect(details().open).toBe(true);
	});

	it("leaves the section open after Dismiss", () => {
		updateTransferSaveSettings(SNAPSHOT);
		showTransferSaveProblem("Save folder not found.");
		const dismiss = Array.from(document.querySelectorAll<HTMLButtonElement>("#transfer-save-problem button")).find(
			(b) => b.textContent === "Dismiss",
		);
		dismiss?.click();
		expect(document.getElementById("transfer-save-problem")).toBeNull();
		expect(details().open).toBe(true);
	});

	it("opens the section for a problem that has an action too", () => {
		updateTransferSaveSettings(SNAPSHOT);
		showTransferSaveProblem("Save folder not found.", { label: "Choose folder…", run: () => undefined });
		expect(details().open).toBe(true);
	});
});

describe("leaving Transfers closes the section (S3)", () => {
	it("closes an open section when #view-transfers loses .active", async () => {
		bindTransferSettingsDisclosure();
		updateTransferSaveSettings(SNAPSHOT);
		openTransferSettings();
		expect(details().open).toBe(true);

		document.getElementById("view-transfers")?.classList.remove("active");
		await nextTick();

		expect(details().open).toBe(false);
	});

	it("keeps it open while the view stays active", async () => {
		bindTransferSettingsDisclosure();
		openTransferSettings();
		document.getElementById("view-transfers")?.setAttribute("data-x", "1");
		await nextTick();
		expect(details().open).toBe(true);
	});
});
