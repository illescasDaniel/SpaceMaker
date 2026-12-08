import { describe, expect, it } from "vitest";
import {
	desktopRowView,
	downloadAllView,
	isUploadsDisabled,
	phoneRowView,
	pollIntervalMs,
	progressPercent,
	type StatefulRow,
	UPLOADS_OFF_BANNER,
	uploadsAllowedFrom,
} from "../src/transfer-state.ts";

const READY: StatefulRow = { id: "f1", name: "report.pdf", kind: "file", origin: "pc", state: "ready" };

describe("progress percent", () => {
	it("given 49 of 118 files when computing then 42 percent", () => {
		// then
		expect(progressPercent({ done: 49, total: 118 })).toBe(42);
	});

	it("given no progress or a zero total when computing then null (unknown)", () => {
		// then
		expect(progressPercent(undefined)).toBeNull();
		expect(progressPercent({ done: 0, total: 0 })).toBeNull();
	});

	it("given done above total when computing then it is capped at 100", () => {
		// then
		expect(progressPercent({ done: 9, total: 3 })).toBe(100);
	});
});

describe("desktop row view", () => {
	it("given a ready PC file when mapping then it shows where it is shared from and an enabled Download", () => {
		// when
		const view = desktopRowView({ ...READY, source_display: "~/Documents/Reports/report.pdf" });
		// then
		expect(view).toMatchObject({
			state: "ready",
			badge: null,
			detail: "Shared from ~/Documents/Reports/report.pdf",
			downloadVisible: true,
			downloadEnabled: true,
			showRemove: false,
			showRetry: false,
		});
	});

	it("given a ready PC folder zip with count and size when mapping then the caption names the folder, files and size", () => {
		// when
		const view = desktopRowView({
			...READY,
			name: "vacation.zip",
			kind: "folder_zip",
			source_display: "~/Pictures/vacation",
			file_count: 118,
			total_bytes: 312 * 1024 * 1024,
		});
		// then
		expect(view.detail).toBe("Folder ~/Pictures/vacation, 118 files, zipped when added (312 MB)");
	});

	it("given a PC folder zip of one file when mapping then it says 1 file", () => {
		// when
		const view = desktopRowView({
			...READY,
			kind: "folder_zip",
			source_display: "~/Pictures/vacation",
			file_count: 1,
			total_bytes: 2 * 1024 * 1024,
		});
		// then
		expect(view.detail).toBe("Folder ~/Pictures/vacation, 1 file, zipped when added (2.0 MB)");
	});

	it("given a PC folder zip without count and size (older server) when mapping then it falls back to Shared from", () => {
		// when
		const view = desktopRowView({ ...READY, kind: "folder_zip", source_display: "~/Pictures/vacation" });
		// then
		expect(view.detail).toBe("Shared from ~/Pictures/vacation");
	});

	it("given a preparing PC folder zip when mapping then the caption is the folder and its file count only", () => {
		// when
		const view = desktopRowView({
			...READY,
			kind: "folder_zip",
			state: "preparing",
			progress: { done: 49, total: 118 },
			source_display: "~/Pictures/vacation",
			file_count: 118,
			total_bytes: 312 * 1024 * 1024,
		});
		// then
		expect(view.detail).toBe("Folder ~/Pictures/vacation, 118 files");
		expect(view.progressText).toBe("42% · 49 of 118 files");
	});

	it("given a PC text message with a source_display when mapping then it never shows Shared from", () => {
		// when
		const view = desktopRowView({ ...READY, kind: "text", source_display: "~/Documents/note.txt" });
		// then
		expect(view.detail).toBeNull();
	});

	it("given uploads are off when mapping a phone file then it says it was added before, a PC file does not", () => {
		// then
		expect(desktopRowView({ ...READY, origin: "phone" }, true).detail).toBe("Added before uploads were turned off");
		expect(desktopRowView({ ...READY, origin: "phone" }, false).detail).toBeNull();
		expect(desktopRowView({ ...READY, origin: "phone", kind: "text" }, true).detail).toBeNull();
	});

	it("given a row without a state (older server) when mapping then it is ready", () => {
		// when
		const view = desktopRowView({ id: "x", name: "a", kind: "file", origin: "phone" });
		// then
		expect(view.state).toBe("ready");
		expect(view.detail).toBeNull();
		expect(view.downloadEnabled).toBe(true);
	});

	it("given a preparing zip at 49 of 118 when mapping then badge, percent, count and a disabled Download", () => {
		// when
		const view = desktopRowView({
			...READY,
			name: "vacation.zip",
			kind: "folder_zip",
			state: "preparing",
			progress: { done: 49, total: 118 },
		});
		// then
		expect(view).toMatchObject({
			state: "preparing",
			badge: "Preparing zip…",
			percent: 42,
			progressText: "42% · 49 of 118 files",
			downloadVisible: true,
			downloadEnabled: false,
			showRemove: false,
			showRetry: false,
		});
	});

	it("given a preparing zip without progress when mapping then the bar text is Receiving and zipping", () => {
		// when
		const view = desktopRowView({ ...READY, kind: "folder_zip", origin: "phone", state: "preparing" });
		// then
		expect(view.percent).toBe(0);
		expect(view.progressText).toBe("Receiving and zipping…");
	});

	it("given an unavailable PC file when mapping then File moved or deleted, Remove only, no Download", () => {
		// when
		const view = desktopRowView({
			...READY,
			state: "unavailable",
			failure: "source_missing",
			source_display: "~/Documents/Reports/report.pdf",
		});
		// then
		expect(view).toMatchObject({
			state: "unavailable",
			badge: "File moved or deleted",
			detail: "Was ~/Documents/Reports/report.pdf. Phones cannot download it.",
			downloadVisible: false,
			showRemove: true,
			showRetry: false,
		});
	});

	it("given a failed row with source_missing when mapping then it reads like an unavailable file", () => {
		// when
		const view = desktopRowView({ ...READY, state: "failed", failure: "source_missing" });
		// then
		expect(view.badge).toBe("File moved or deleted");
		expect(view.detail).toBe("Phones cannot download it.");
		expect(view.showRetry).toBe(false);
	});

	it("given a zip that failed for lack of space when mapping then the reason, Try again and Remove", () => {
		// when
		const view = desktopRowView({
			...READY,
			kind: "folder_zip",
			state: "failed",
			failure: "no_space",
			failure_detail: "Not enough free disk space for the zip (needs about 4.1 GB)",
		});
		// then
		expect(view).toMatchObject({
			state: "failed",
			badge: "Could not prepare zip",
			detail: "Not enough free disk space for the zip (needs about 4.1 GB)",
			downloadVisible: false,
			showRemove: true,
			showRetry: true,
		});
	});

	it("given a failed zip without a server reason when mapping then a plain reason per failure kind", () => {
		// then
		expect(desktopRowView({ ...READY, state: "failed", failure: "no_space" }).detail).toBe(
			"Not enough free disk space for the zip.",
		);
		expect(desktopRowView({ ...READY, state: "failed", failure: "zip_failed" }).detail).toBe(
			"The zip could not be built.",
		);
	});
});

describe("phone row view", () => {
	it("given a ready row when mapping then Download is enabled and there is no note", () => {
		// then
		expect(phoneRowView(READY)).toMatchObject({ state: "ready", note: null, downloadEnabled: true, percent: null });
	});

	it("given a preparing zip at 42 percent when mapping then the note, the bar and a disabled Download", () => {
		// when
		const view = phoneRowView({ ...READY, state: "preparing", progress: { done: 49, total: 118 } });
		// then
		expect(view).toMatchObject({
			note: "Preparing zip… 42%",
			percent: 42,
			downloadEnabled: false,
			downloadVisible: true,
		});
	});

	it("given a preparing zip without progress when mapping then the note has no percent", () => {
		// then
		expect(phoneRowView({ ...READY, state: "preparing" }).note).toBe("Preparing zip…");
	});

	it("given an unavailable file when mapping then the PC note and no Download", () => {
		// when
		const view = phoneRowView({ ...READY, state: "unavailable", failure: "source_missing" });
		// then
		expect(view).toMatchObject({ note: "No longer available on the PC", downloadVisible: false });
	});

	it("given a failed zip when mapping then Could not be prepared and no Download", () => {
		// when
		const view = phoneRowView({ ...READY, state: "failed", failure: "zip_failed" });
		// then
		expect(view).toMatchObject({ note: "Could not be prepared", downloadVisible: false });
	});
});

describe("poll interval", () => {
	it("given an item is preparing when choosing then 1 second", () => {
		// then
		expect(pollIntervalMs([READY, { ...READY, id: "z", state: "preparing" }])).toBe(1000);
	});

	it("given no item is preparing when choosing then 5 seconds", () => {
		// then
		expect(pollIntervalMs([READY, { ...READY, id: "z", state: "failed" }])).toBe(5000);
		expect(pollIntervalMs([])).toBe(5000);
	});
});

describe("Download all view", () => {
	it("given fewer than two items when computing then hidden", () => {
		// then
		expect(downloadAllView([READY]).visible).toBe(false);
	});

	it("given two ready items when computing then enabled with the plain label", () => {
		// then
		expect(downloadAllView([READY, { ...READY, id: "b" }])).toEqual({
			visible: true,
			enabled: true,
			label: "Download all (.zip)",
		});
	});

	it("given a preparing item when computing then disabled with waiting for zips", () => {
		// then
		expect(downloadAllView([READY, { ...READY, id: "b", state: "preparing" }])).toEqual({
			visible: true,
			enabled: false,
			label: "Download all (.zip) · waiting for zips",
		});
	});
});

describe("uploads switch", () => {
	it("given the session answer when reading uploads_allowed then false only when it is false", () => {
		// then
		expect(uploadsAllowedFrom({ uploads_allowed: false })).toBe(false);
		expect(uploadsAllowedFrom({ uploads_allowed: true })).toBe(true);
		expect(uploadsAllowedFrom({})).toBe(true);
	});

	it("given a 403 with uploads_disabled when classifying then it is the refusal, other 403s are not", () => {
		// then
		expect(isUploadsDisabled(403, "uploads_disabled")).toBe(true);
		expect(isUploadsDisabled(403, "transfer session ended")).toBe(false);
		expect(isUploadsDisabled(500, "uploads_disabled")).toBe(false);
	});

	it("given the banner text when reading then it matches the approved copy", () => {
		// then
		expect(UPLOADS_OFF_BANNER).toBe("The PC turned off uploads. Nothing was added. You can still download.");
	});
});
