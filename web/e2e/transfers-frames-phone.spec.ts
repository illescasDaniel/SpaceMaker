import { expect, type Page, test } from "@playwright/test";
import { installMockBackend, type MockBackend, ORIGIN } from "./mock-backend.ts";

/** SDD-003 second build round: the phone page is drawn like the `Phone / *` frames (390 px viewport). */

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

test.use({ viewport: { width: 390, height: 700 } });

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

async function open(
	page: Page,
	files: Array<Record<string, unknown>>,
	uploadsAllowed = true,
	api: Parameters<typeof installMockBackend>[1]["api"] = {},
): Promise<void> {
	backend = await installMockBackend(page, {
		items: [],
		api: { "GET /api/transfer/session": { active: true, uploads_allowed: uploadsAllowed, files }, ...api },
	});
	await page.goto(`${ORIGIN}/transfer?t=test-token`);
	await expect(page.locator("#panel-list .file-row")).toHaveCount(files.length);
}

test("upload card: Choose files or folder with a plus, and a separate outlined Send a message button", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	const choose = page.getByRole("button", { name: "Choose files or folder" });
	const message = page.getByRole("button", { name: "Send a message" });
	await expect(choose).toBeVisible();
	await expect(message).toBeVisible();
	await expect(message).toHaveText("Send a message");
	const plus = await choose.evaluate((el) => getComputedStyle(el, "::before").content);
	expect(plus).toContain("+");
	const chooseBox = await choose.boundingBox();
	const messageBox = await message.boundingBox();
	expect(messageBox?.y ?? 0).toBeGreaterThan((chooseBox?.y ?? 0) + (chooseBox?.height ?? 0));
	// outlined: white/transparent fill, not the blue fill of the primary button
	const messageFill = await message.evaluate((el) => getComputedStyle(el).backgroundColor);
	const chooseFill = await choose.evaluate((el) => getComputedStyle(el).backgroundColor);
	expect(messageFill).not.toBe(chooseFill);
	// the old chooser menu no longer carries Message
	await choose.click();
	await expect(page.locator("#pick-menu").getByRole("button", { name: "Message" })).toHaveCount(0);
	await expect(page.locator("#pick-menu").getByRole("button", { name: "Files" })).toBeVisible();
	await expect(page.locator("#pick-menu").getByRole("button", { name: "Folder" })).toBeVisible();
});

test("Send a message opens the message dialog", async ({ page }) => {
	await open(page, [REPORT, HOLIDAY]);

	await page.getByRole("button", { name: "Send a message" }).click();

	await expect(page.getByRole("dialog", { name: "Write a message" })).toBeVisible();
});

test("row Download buttons are grey outlined squares, not solid blue", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	const download = page.locator("#panel-list").getByRole("link", { name: "Download" }).first();
	const fill = await download.evaluate((el) => getComputedStyle(el).backgroundColor);
	const blue = await page.locator("#btn-pick-files").evaluate((el) => getComputedStyle(el).backgroundColor);
	expect(fill).not.toBe(blue);
	const border = await download.evaluate((el) => getComputedStyle(el).borderTopWidth);
	expect(border).toBe("1px");
	const box = await download.boundingBox();
	expect(box?.width).toBeGreaterThanOrEqual(32);
	expect(box?.width).toBeLessThanOrEqual(36);
	await expect(page.locator("#panel-list").getByText("folder ·")).toHaveCount(0);
});

test("Download all (.zip) is outlined and is the last thing in the Session files card", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	const all = page.locator("#btn-download-all");
	await expect(all).toHaveText("Download all (.zip)");
	await expect(all).toHaveClass(/btn-outline/);
	const rows = page.locator("#panel-list .file-row");
	const lastRow = await rows.last().boundingBox();
	const allBox = await all.boundingBox();
	expect(allBox?.y ?? 0).toBeGreaterThan((lastRow?.y ?? 0) + (lastRow?.height ?? 0) - 1);
	const label = await page.getByText("Session files").boundingBox();
	expect(allBox?.y ?? 0).toBeGreaterThan(label?.y ?? 0);
	// the same element survives a re-render of the list
	await expect(page.locator("#list-card > #btn-download-all")).toHaveCount(1);
});

test("zip preparing: the waiting Download all is a grey button at the bottom", async ({ page }) => {
	const preparing = row("v1", "vacation.zip", { kind: "folder_zip", state: "preparing", progress: { done: 49, total: 118 } });
	await open(page, [preparing, REPORT, HOLIDAY]);

	const all = page.locator("#btn-download-all");
	await expect(all).toHaveText("Download all (.zip) · waiting for zips");
	await expect(all).toHaveAttribute("aria-disabled", "true");
	const lastRow = await page.locator("#panel-list .file-row").last().boundingBox();
	expect((await all.boundingBox())?.y ?? 0).toBeGreaterThan((lastRow?.y ?? 0) + (lastRow?.height ?? 0) - 1);
	await expect(page.locator("#panel-list .file-row").first()).toContainText("Preparing zip… 42%");
});

test("uploads off: no Send a message button, only the Uploads are off card", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY], false);

	await expect(page.locator("#uploads-off-card")).toBeVisible();
	await expect(page.getByRole("button", { name: "Send a message" })).toBeHidden();
	await expect(page.getByRole("button", { name: "Choose files or folder" })).toBeHidden();
});
