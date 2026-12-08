import { expect, type Page, test } from "@playwright/test";
import { installMockBackend, type MockBackend, MockReply, ORIGIN } from "./mock-backend.ts";

/** SDD-003 phone frames: `phone-default`, `-zip-preparing`, `-uploads-off`, `-upload-refused`, `-item-unavailable`. */

function row(id: string, name: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
	return {
		id,
		name,
		kind: "file",
		origin: "pc",
		origin_label: "PC",
		download_name: name,
		state: "ready",
		...extra,
	};
}

const REPORT = row("r1", "report.pdf");
const VACATION = row("v1", "vacation.zip", { kind: "folder_zip" });
const HOLIDAY = row("h1", "holiday.jpg", { origin: "phone", origin_label: "Phone" });

let backend: MockBackend;

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

interface Session {
	active: boolean;
	uploads_allowed: boolean;
	files: Array<Record<string, unknown>>;
}

/** Open the phone page; `session()` is read on every poll so a test can change what the server answers. */
async function open(
	page: Page,
	session: () => Session,
	api: Parameters<typeof installMockBackend>[1]["api"] = {},
): Promise<void> {
	backend = await installMockBackend(page, {
		items: [],
		api: { "GET /api/transfer/session": () => session(), ...api },
	});
	await page.goto(`${ORIGIN}/transfer?t=test-token`);
}

const rows = (page: Page) => page.locator("#panel-list .file-row");

test("default: the Upload card and plain rows", async ({ page }) => {
	await open(page, () => ({ active: true, uploads_allowed: true, files: [REPORT, VACATION, HOLIDAY] }));

	await expect(rows(page)).toHaveCount(3);
	await expect(page.locator("#upload-card")).toBeVisible();
	await expect(page.locator("#uploads-off-card")).toBeHidden();
	await expect(page.getByRole("button", { name: "Choose files or folder" })).toBeVisible();
	await expect(page.locator("#btn-download-all")).toHaveText("Download all (.zip)");
	await expect(page.locator("#btn-download-all")).toHaveAttribute("href", /download-all/);
	await expect(page.getByText("Files you add from the PC stay on the PC")).toBeVisible();
	await expect(page.locator("#panel-list").getByRole("link", { name: "Download" })).toHaveCount(3);
});

test("zip preparing: disabled Download with the percentage and Download all waiting", async ({ page }) => {
	const vacation = row("v1", "vacation.zip", {
		kind: "folder_zip",
		state: "preparing",
		progress: { done: 49, total: 118 },
	});
	await open(page, () => ({ active: true, uploads_allowed: true, files: [vacation, REPORT, HOLIDAY] }));

	const first = rows(page).nth(0);
	await expect(first).toContainText("Preparing zip… 42%");
	await expect(first.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "42");
	await expect(first.getByRole("button", { name: "Download" })).toBeDisabled();
	await expect(first.getByRole("link", { name: "Download" })).toHaveCount(0);
	await expect(rows(page).nth(1).getByRole("link", { name: "Download" })).toBeVisible();
	await expect(page.locator("#btn-download-all")).toHaveText("Download all (.zip) · waiting for zips");
	await expect(page.locator("#btn-download-all")).toHaveAttribute("aria-disabled", "true");
	await expect(page.locator("#btn-download-all")).not.toHaveAttribute("href", /.+/);
});

test("a preparing page polls every second and enables Download once the zip is ready", async ({ page }) => {
	let ready = false;
	await open(page, () => ({
		active: true,
		uploads_allowed: true,
		files: [
			ready
				? row("v1", "vacation.zip", { kind: "folder_zip" })
				: row("v1", "vacation.zip", { kind: "folder_zip", state: "preparing", progress: { done: 1, total: 2 } }),
			REPORT,
		],
	}));
	await expect(rows(page).nth(0)).toContainText("Preparing zip… 50%");

	ready = true;

	// Within 1 s of the state turning ready (5 s polling would miss this window).
	await expect(rows(page).nth(0).getByRole("link", { name: "Download" })).toBeVisible({ timeout: 2500 });
	await expect(page.locator("#btn-download-all")).toHaveText("Download all (.zip)");
	const polls = backend.calls.filter((call) => call === "GET /api/transfer/session").length;
	expect(polls).toBeGreaterThanOrEqual(2);
});

test("uploads off: Uploads are off replaces the Upload card and the message button", async ({ page }) => {
	await open(page, () => ({ active: true, uploads_allowed: false, files: [REPORT, VACATION, HOLIDAY] }));

	const card = page.locator("#uploads-off-card");
	await expect(card).toBeVisible();
	await expect(card).toContainText("Uploads are off");
	await expect(card).toContainText("The PC is sharing files without accepting uploads.");
	await expect(page.locator("#upload-card")).toBeHidden();
	await expect(page.getByRole("button", { name: "Choose files or folder" })).toBeHidden();
	await expect(page.getByRole("button", { name: "Message" })).toBeHidden();
	await expect(page.locator("#panel-list").getByRole("link", { name: "Download" })).toHaveCount(3);
});

test("the card follows the PC's switch on the next poll and the list stays", async ({ page }) => {
	let allowed = true;
	await open(page, () => ({ active: true, uploads_allowed: allowed, files: [REPORT, HOLIDAY] }));
	await expect(page.locator("#upload-card")).toBeVisible();
	// Idle page: the next poll is at most 5 s away (S7: within 6 s).
	allowed = false;
	await expect(page.locator("#uploads-off-card")).toBeVisible({ timeout: 6000 });
	await expect(page.locator("#upload-card")).toBeHidden();
	await expect(rows(page)).toHaveCount(2);
});

test("upload refused: banner, nothing added, then the Uploads are off card", async ({ page }) => {
	let allowed = true;
	await open(page, () => ({ active: true, uploads_allowed: allowed, files: [REPORT, HOLIDAY] }), {
		"POST /api/transfer": () => {
			allowed = false; // the PC switched to Only this PC before this upload arrived
			return new MockReply(403, { detail: "uploads_disabled" });
		},
	});
	await expect(page.locator("#upload-card")).toBeVisible();

	await page.locator("#file-input").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hi") });

	const banner = page.getByRole("alert");
	await expect(banner).toHaveText("The PC turned off uploads. Nothing was added. You can still download.");
	await expect(page.locator("#uploads-off-card")).toBeVisible();
	await expect(page.locator("#upload-card")).toBeHidden();
	await expect(page.locator("#panel-uploading")).toBeHidden();
	await expect(rows(page)).toHaveCount(2);
});

test("upload refused: the banner clears when the PC switches uploads back on", async ({ page }) => {
	let allowed = true;
	await open(page, () => ({ active: true, uploads_allowed: allowed, files: [REPORT, HOLIDAY] }), {
		"POST /api/transfer": () => {
			allowed = false;
			return new MockReply(403, { detail: "uploads_disabled" });
		},
	});
	await page.locator("#file-input").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hi") });
	await expect(page.getByRole("alert")).toHaveText("The PC turned off uploads. Nothing was added. You can still download.");

	allowed = true;

	await expect(page.locator("#upload-banner")).toBeHidden({ timeout: 7000 });
	await expect(page.locator("#upload-card")).toBeVisible();
	await expect(page.locator("#uploads-off-card")).toBeHidden();
});

test("item unavailable: No longer available on the PC and Could not be prepared, no Download", async ({ page }) => {
	const gone = row("r1", "report.pdf", { state: "unavailable", failure: "source_missing" });
	const failed = row("z1", "photos-2024.zip", { kind: "folder_zip", state: "failed", failure: "zip_failed" });
	await open(page, () => ({ active: true, uploads_allowed: true, files: [gone, failed, HOLIDAY] }));

	await expect(rows(page).nth(0)).toContainText("No longer available on the PC");
	await expect(rows(page).nth(1)).toContainText("Could not be prepared");
	await expect(rows(page).nth(0).getByRole("link", { name: "Download" })).toHaveCount(0);
	await expect(rows(page).nth(0).getByRole("button", { name: "Download" })).toHaveCount(0);
	await expect(rows(page).nth(1).getByRole("link", { name: "Download" })).toHaveCount(0);
	await expect(rows(page).nth(2).getByRole("link", { name: "Download" })).toBeVisible();
});

test("a server without the new fields still shows the Upload card and Download links", async ({ page }) => {
	await open(page, () => ({
		active: true,
		uploads_allowed: undefined as unknown as boolean,
		files: [
			{ id: "a", name: "a.txt", kind: "file", origin: "pc", origin_label: "PC", download_name: "a.txt" },
			{ id: "b", name: "b.txt", kind: "file", origin: "pc", origin_label: "PC", download_name: "b.txt" },
		],
	}));
	await expect(rows(page)).toHaveCount(2);
	await expect(page.locator("#upload-card")).toBeVisible();
	await expect(page.locator("#panel-list").getByRole("link", { name: "Download" })).toHaveCount(2);
});
