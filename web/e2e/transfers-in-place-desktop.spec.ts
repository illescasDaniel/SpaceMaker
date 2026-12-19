import { expect, type Page, test } from "@playwright/test";
import { installMockBackend, type MockBackend, MockReply, ORIGIN, transferSnapshot } from "./mock-backend.ts";

/** SDD-003 desktop frames: `transfers-default`, `-zip-preparing`, `-uploads-off`, `-item-problems`. */

const SAVE = {
	transfer_save: { folder: "~/Documents/SpaceMaker", auto_download: true, waiting: [], items: {} },
};

const REPORT = {
	id: "r1",
	name: "report.pdf",
	kind: "file",
	origin: "pc",
	origin_label: "PC",
	download_name: "report.pdf",
	state: "ready",
	source_display: "~/Documents/Reports/report.pdf",
};
const VACATION_READY = {
	id: "v1",
	name: "vacation.zip",
	kind: "folder_zip",
	origin: "pc",
	origin_label: "PC",
	download_name: "vacation.zip",
	state: "ready",
	source_display: "~/Pictures/vacation",
	file_count: 118,
	total_bytes: 312 * 1024 * 1024,
};
const VACATION_PREPARING = {
	...VACATION_READY,
	state: "preparing",
	progress: { done: 49, total: 118 },
};
const TRIP_PREPARING = {
	id: "p1",
	name: "trip-photos.zip",
	kind: "folder_zip",
	origin: "phone",
	origin_label: "Phone",
	download_name: "trip-photos.zip",
	state: "preparing",
};
const HOLIDAY = {
	id: "h1",
	name: "holiday.jpg",
	kind: "file",
	origin: "phone",
	origin_label: "Phone",
	download_name: "holiday.jpg",
	state: "ready",
};
const REPORT_GONE = { ...REPORT, state: "unavailable", failure: "source_missing" };
const PHOTOS_FAILED = {
	id: "z1",
	name: "photos-2024.zip",
	kind: "folder_zip",
	origin: "pc",
	origin_label: "PC",
	download_name: "photos-2024.zip",
	state: "failed",
	failure: "no_space",
	failure_detail: "Not enough free disk space for the zip (needs about 4.1 GB)",
	source_display: "~/Pictures/photos-2024",
	file_count: 2400,
	total_bytes: 4 * 1024 * 1024 * 1024,
};

let backend: MockBackend;

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

async function open(
	page: Page,
	items: Array<Record<string, unknown>>,
	policy: "pc_only" | "anyone_with_qr",
	api: Parameters<typeof installMockBackend>[1]["api"] = {},
): Promise<void> {
	backend = await installMockBackend(page, {
		items,
		snapshotExtra: { ...SAVE, transfer_upload_policy: policy },
		api,
	});
	await page.goto(`${ORIGIN}/`);
	await expect(page.locator("#transfer-item-list > li")).toHaveCount(items.length);
	// Rows render before the Transfers view is shown (see transfers-desktop.spec.ts): wait for it to be visible.
	await expect(page.locator("#view-transfers")).toBeVisible();
}

const rows = (page: Page) => page.locator("#transfer-item-list > li");

/** The settings card sits behind the collapsed Settings line (SDD-004): open it before using its controls. */
async function openSettings(page: Page): Promise<void> {
	await page.locator("#transfer-settings-details > summary").click();
	await expect(page.locator("#transfer-settings-details")).toHaveAttribute("open", "");
}
const policy = (page: Page) => page.locator("#transfer-upload-policy");

test("default: Who can upload offers both options and rows say where they are shared from", async ({ page }) => {
	await open(page, [REPORT, VACATION_READY, HOLIDAY], "anyone_with_qr");
	await openSettings(page);

	await expect(policy(page)).toContainText("Who can upload");
	await expect(policy(page).getByRole("button", { name: "Only this PC" })).toHaveAttribute("aria-pressed", "false");
	await expect(policy(page).getByRole("button", { name: "This PC and anyone with the QR" })).toHaveAttribute(
		"aria-pressed",
		"true",
	);
	await expect(policy(page)).toContainText("Phones can add files and messages too.");
	await expect(rows(page).nth(0)).toContainText("Shared from ~/Documents/Reports/report.pdf");
	await expect(rows(page).nth(1)).toContainText(
		"Folder ~/Pictures/vacation, 118 files, zipped when added (312 MB)",
	);
	await expect(rows(page).nth(1)).not.toContainText("Shared from");
	await expect(rows(page).nth(2)).not.toContainText("Shared from");
	await expect(rows(page).getByRole("button", { name: "Download" })).toHaveCount(3);
});

test("Only this PC is posted and shown after the click", async ({ page }) => {
	await open(page, [REPORT], "anyone_with_qr", {
		"POST /api/transfer/upload-policy": () =>
			transferSnapshot([REPORT], { ...SAVE, transfer_upload_policy: "pc_only" }),
	});
	await openSettings(page);

	await policy(page).getByRole("button", { name: "Only this PC" }).click();

	await expect.poll(() => backend.bodies["POST /api/transfer/upload-policy"]).toEqual([{ policy: "pc_only" }]);
	await expect(policy(page).getByRole("button", { name: "Only this PC" })).toHaveAttribute("aria-pressed", "true");
	await expect(policy(page)).toContainText("Phones can download but not upload.");
});

test("a refused policy change shows a problem and keeps the old choice", async ({ page }) => {
	await open(page, [REPORT], "anyone_with_qr", {
		"POST /api/transfer/upload-policy": () => new MockReply(400, { detail: "bad policy" }),
	});
	await openSettings(page);

	await policy(page).getByRole("button", { name: "Only this PC" }).click();

	await expect(page.locator("#transfer-save-problem")).toContainText("bad policy");
	await expect(policy(page).getByRole("button", { name: "This PC and anyone with the QR" })).toHaveAttribute(
		"aria-pressed",
		"true",
	);
});

test("uploads off: the control shows Only this PC", async ({ page }) => {
	await open(page, [REPORT, VACATION_READY, HOLIDAY], "pc_only");
	await openSettings(page);

	await expect(policy(page).getByRole("button", { name: "Only this PC" })).toHaveAttribute("aria-pressed", "true");
	await expect(policy(page).getByRole("button", { name: "This PC and anyone with the QR" })).toHaveAttribute(
		"aria-pressed",
		"false",
	);
	await expect(policy(page)).toContainText("Phones can download but not upload.");
});

test("zip preparing: badge, progress bar and a disabled Download", async ({ page }) => {
	await open(page, [VACATION_PREPARING, REPORT, TRIP_PREPARING], "anyone_with_qr");

	const vacation = rows(page).nth(0);
	await expect(vacation).toContainText("Preparing zip…");
	await expect(vacation).toContainText("Folder ~/Pictures/vacation, 118 files");
	await expect(vacation).not.toContainText("zipped when added");
	await expect(vacation.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "42");
	await expect(vacation).toContainText("42% · 49 of 118 files");
	await expect(vacation.getByRole("button", { name: "Download" })).toBeDisabled();

	const trip = rows(page).nth(2);
	await expect(trip).toContainText("Preparing zip…");
	await expect(trip).toContainText("Receiving and zipping…");
	await expect(trip.getByRole("button", { name: "Download" })).toBeDisabled();

	await expect(rows(page).nth(1).getByRole("button", { name: "Download" })).toBeEnabled();
});

test("item problems: File moved or deleted and Could not prepare zip with Remove and Try again", async ({ page }) => {
	await open(page, [REPORT_GONE, PHOTOS_FAILED, HOLIDAY], "anyone_with_qr", {
		"POST /api/transfer/remove": () => transferSnapshot([PHOTOS_FAILED, HOLIDAY], { ...SAVE }),
		"POST /api/transfer/retry": () => transferSnapshot([REPORT_GONE, { ...PHOTOS_FAILED, state: "preparing" }, HOLIDAY], { ...SAVE }),
	});

	const gone = rows(page).nth(0);
	await expect(gone).toContainText("File moved or deleted");
	await expect(gone).toContainText("Was ~/Documents/Reports/report.pdf. Phones cannot download it.");
	await expect(gone.getByRole("button", { name: "Remove" })).toBeVisible();
	await expect(gone.getByRole("button", { name: "Try again" })).toHaveCount(0);
	await expect(gone.getByRole("button", { name: "Download" })).toHaveCount(0);

	const failed = rows(page).nth(1);
	await expect(failed).toContainText("Could not prepare zip");
	await expect(failed).toContainText("Not enough free disk space for the zip (needs about 4.1 GB)");
	await expect(failed.getByRole("button", { name: "Try again" })).toBeVisible();
	await expect(failed.getByRole("button", { name: "Remove" })).toBeVisible();
	await expect(failed.getByRole("button", { name: "Download" })).toHaveCount(0);

	await failed.getByRole("button", { name: "Try again" }).click();
	await expect.poll(() => backend.bodies["POST /api/transfer/retry"]).toEqual([{ file_id: "z1" }]);
	await expect(rows(page).nth(1)).toContainText("Preparing zip…");

	await rows(page).nth(0).getByRole("button", { name: "Remove" }).click();
	await expect.poll(() => backend.bodies["POST /api/transfer/remove"]).toEqual([{ file_id: "r1" }]);
	await expect(rows(page)).toHaveCount(2);
});

/** What `GET /api/settings` answers: the desktop snapshot the page re-fetches (S9). */
function settingsAnswer(items: () => Array<Record<string, unknown>>): () => Record<string, unknown> {
	return () => ({
		...transferSnapshot(items(), { ...SAVE, transfer_upload_policy: "anyone_with_qr" }),
		library_root: "/home/tester/Pictures",
	});
}

test("a PC row flips to File moved or deleted by itself while Transfers is open (S9)", async ({ page }) => {
	let items = [REPORT, HOLIDAY];
	await open(page, items, "anyone_with_qr", { "GET /api/settings": settingsAnswer(() => items) });
	await expect(rows(page).nth(0).getByRole("button", { name: "Download" })).toBeVisible();

	items = [REPORT_GONE, HOLIDAY];

	const gone = rows(page).nth(0);
	await expect(gone).toContainText("File moved or deleted", { timeout: 7000 });
	await expect(gone.getByRole("button", { name: "Remove" })).toBeVisible();
	await expect(gone.getByRole("button", { name: "Download" })).toHaveCount(0);
});

test("the poll does not re-render the list when nothing changed", async ({ page }) => {
	await open(page, [REPORT, HOLIDAY], "anyone_with_qr", { "GET /api/settings": settingsAnswer(() => [REPORT, HOLIDAY]) });
	const listRow = await rows(page).nth(0).elementHandle();
	const before = backend.calls.filter((call) => call === "GET /api/settings").length;

	await expect.poll(() => backend.calls.filter((call) => call === "GET /api/settings").length, { timeout: 7000 }).toBeGreaterThan(before);

	expect(await listRow?.evaluate((el) => el.isConnected)).toBe(true);
});

test("a failed Download (404 transfer item not found) refreshes the rows at once", async ({ page }) => {
	let items = [REPORT, HOLIDAY];
	await open(page, items, "anyone_with_qr", {
		"GET /api/settings": settingsAnswer(() => items),
		"POST /api/transfer/save": () => {
			items = [REPORT_GONE, HOLIDAY]; // the file is gone by the time the save is attempted
			return new MockReply(404, { detail: "transfer item not found" });
		},
	});

	await rows(page).nth(0).getByRole("button", { name: "Download" }).click();

	// Well under the 5 s poll interval: the refresh comes from the 404 itself.
	await expect(rows(page).nth(0)).toContainText("File moved or deleted", { timeout: 2500 });
	await expect(rows(page).nth(0).getByRole("button", { name: "Remove" })).toBeVisible();
});

test("a failed Download all (404) refreshes the rows at once", async ({ page }) => {
	let items = [REPORT, HOLIDAY];
	await open(page, items, "anyone_with_qr", {
		"GET /api/settings": settingsAnswer(() => items),
		"POST /api/transfer/save-all": () => {
			items = [REPORT_GONE, HOLIDAY];
			return new MockReply(404, { detail: "transfer item not found" });
		},
	});
	page.on("dialog", (dialog) => dialog.dismiss());

	await page.locator("#btn-transfer-download-all").click();

	await expect(rows(page).nth(0)).toContainText("File moved or deleted", { timeout: 2500 });
});
