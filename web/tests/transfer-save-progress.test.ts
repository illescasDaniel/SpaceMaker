import { describe, expect, it } from "vitest";
import {
	failureNoteElement,
	failureText,
	progressBarElement,
	progressPercent,
	saveBadgeFor,
	saveRowKind,
} from "../src/transfer-save-progress.ts";
import type { TransferSaveItem } from "../src/types.ts";

function save(overrides: Partial<TransferSaveItem> = {}): TransferSaveItem {
	return { state: "saving", bytes_done: 0, bytes_total: 100, failure: null, saved: false, ...overrides };
}

describe("saveRowKind", () => {
	it("shows Download when there is no save record", () => {
		expect(saveRowKind(undefined)).toBe("download");
	});

	it("shows the eye once the item is saved", () => {
		expect(saveRowKind(save({ state: "saved", saved: true }))).toBe("saved");
	});

	it("shows cancel while queued or saving", () => {
		expect(saveRowKind(save({ state: "queued" }))).toBe("saving");
		expect(saveRowKind(save({ state: "saving" }))).toBe("saving");
	});

	it("shows retry after a failure", () => {
		expect(saveRowKind(save({ state: "failed", failure: "F2" }))).toBe("failed");
	});

	it("falls back to Download after a cancel", () => {
		expect(saveRowKind(save({ state: "cancelled" }))).toBe("download");
	});
});

describe("progressPercent", () => {
	it("rounds bytes done over total", () => {
		expect(progressPercent(save({ bytes_done: 33, bytes_total: 100 }))).toBe(33);
		expect(progressPercent(save({ bytes_done: 2, bytes_total: 3 }))).toBe(67);
	});

	it("is zero while queued or when the total is unknown", () => {
		expect(progressPercent(save({ state: "queued", bytes_done: 5, bytes_total: 10 }))).toBe(0);
		expect(progressPercent(save({ bytes_done: 0, bytes_total: 0 }))).toBe(0);
	});

	it("never exceeds 100", () => {
		expect(progressPercent(save({ bytes_done: 150, bytes_total: 100 }))).toBe(100);
	});
});

describe("failureText", () => {
	it("maps each design failure ID to its message", () => {
		expect(failureText("F1")).toBe("Not saved: folder not writable");
		expect(failureText("F2")).toBe("Not enough disk space");
		expect(failureText("F3")).toBe("Could not open");
		expect(failureText("F8")).toBe("Save folder not found");
	});

	it("uses the generic message when there is no known ID", () => {
		expect(failureText(null)).toBe("Not saved");
		expect(failureText("F99")).toBe("Not saved");
	});
});

describe("progress elements", () => {
	it("renders a progressbar with the percent and an accessible name", () => {
		const el = progressBarElement("photo.jpg", save({ bytes_done: 50, bytes_total: 100 }));
		expect(el.getAttribute("role")).toBe("progressbar");
		expect(el.getAttribute("aria-label")).toBe("Saving photo.jpg");
		expect(el.getAttribute("aria-valuenow")).toBe("50");
		expect(el.querySelector(".transfer-save-percent")?.textContent).toBe("50%");
	});

	it("labels a queued item as Queued", () => {
		const el = progressBarElement("a.pdf", save({ state: "queued" }));
		expect(el.classList.contains("queued")).toBe(true);
		expect(el.querySelector(".transfer-save-percent")?.textContent).toBe("Queued");
	});

	it("puts the failure reason in a status line", () => {
		const note = failureNoteElement(save({ state: "failed", failure: "F1" }));
		expect(note.getAttribute("role")).toBe("status");
		expect(note.textContent).toBe("Not saved: folder not writable");
	});
});

describe("saveBadgeFor", () => {
	it("given a ready file that is not saved when asked then Not downloaded", () => {
		expect(saveBadgeFor("file", "ready", "download")).toBe("Not downloaded");
		expect(saveBadgeFor("folder_zip", "ready", "download")).toBe("Not downloaded");
	});

	it("given a ready file that is saved when asked then Saved", () => {
		expect(saveBadgeFor("file", "ready", "saved")).toBe("Saved");
	});

	it("given a message, a row being saved or a failed save when asked then no pill", () => {
		expect(saveBadgeFor("text", "ready", "download")).toBeNull();
		expect(saveBadgeFor("file", "ready", "saving")).toBeNull();
		expect(saveBadgeFor("file", "ready", "failed")).toBeNull();
	});

	it("given a preparing, unavailable or failed row when asked then the state badge owns the line", () => {
		for (const state of ["preparing", "unavailable", "failed"]) {
			expect(saveBadgeFor("file", state, "download")).toBeNull();
		}
	});
});
