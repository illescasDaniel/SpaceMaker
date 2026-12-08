import { expect, type Locator, type Page, test } from "@playwright/test";
import { ITEMS, TEXTS } from "./fixtures.ts";
import { installMockBackend, type MockBackend, ORIGIN } from "./mock-backend.ts";



let backend: MockBackend;

test.beforeEach(async ({ page }) => {
	backend = await installMockBackend(page, { items: ITEMS, texts: TEXTS });
	await page.goto(ORIGIN + "/");
	await expect(page.locator("#transfer-item-list > li")).toHaveCount(ITEMS.length);
	// The rows are rendered by the first `/ws` state while the Home view is still showing; the Transfers view
	// (`display: none` until `showView`) only becomes visible a moment later. Wait for it before measuring boxes.
	await expect(page.locator("#view-transfers")).toBeVisible();
	await expect(page.locator("#transfer-item-list > li").first()).toBeVisible();
});

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

interface RowButtons {
	row: Locator;
	download: Locator;
	copy: Locator;
	showFull: Locator;
}

/** The buttons of one list row, read from the rendered page. */
async function rowButtons(page: Page, rowIndex: number): Promise<RowButtons> {
	const row = page.locator("#transfer-item-list > li").nth(rowIndex);
	return {
		row,
		download: row.locator(".transfer-dl"),
		copy: row.locator(".transfer-copy"),
		showFull: row.locator(".transfer-show-full"),
	};
}

test("Copy, Show full text and Download sit on one line in every row", async ({ page }) => {
	// Regression: the global .btn rule (margin-top: auto, bigger padding) pushed Copy below Download.
	for (const index of [0, 1, 2]) {
		const { download, copy, showFull } = await rowButtons(page, index);
		const downloadBox = await download.boundingBox();
		expect(downloadBox, `row ${index} Download box`).not.toBeNull();
		for (const locator of [copy, showFull]) {
			if ((await locator.count()) === 0) {
				continue;
			}
			const box = await locator.first().boundingBox();
			expect(box, `row ${index} button box`).not.toBeNull();
			expect(Math.abs((box?.y ?? 0) - (downloadBox?.y ?? 0)), `row ${index} top edge`).toBeLessThanOrEqual(1);
			expect(Math.abs((box?.height ?? 0) - (downloadBox?.height ?? 0)), `row ${index} height`).toBeLessThanOrEqual(1);
		}
	}
});

test("Copy does not move Download when the notice appears", async ({ page }) => {
	const { row, download, copy } = await rowButtons(page, 1);
	// Measure relative to the row: Playwright scrolls the button into view, which moves page coordinates.
	const offset = async () => {
		const r = await row.boundingBox();
		const d = await download.boundingBox();
		return { x: (d?.x ?? 0) - (r?.x ?? 0), y: (d?.y ?? 0) - (r?.y ?? 0) };
	};
	const before = await offset();
	await copy.click();
	await expect(row.locator('[role="status"]')).not.toHaveText("");
	const after = await offset();
	// Within 1px: sub-pixel rounding is allowed, a visible jump is not.
	expect(Math.abs(after.x - before.x), "Download x shift").toBeLessThanOrEqual(1);
	expect(Math.abs(after.y - before.y), "Download y shift").toBeLessThanOrEqual(1);
});

test("Message menu items have no ellipsis", async ({ page }) => {
	await page.locator("#btn-transfer-add").click();
	const labels = await page.locator("#btn-transfer-add-files, #btn-transfer-add-folder, #btn-transfer-add-message").allInnerTexts();
	expect(labels.map((text) => text.split("\n")[0])).toEqual(["Files", "Folder", "Message"]);
	for (const label of labels) {
		expect(label).not.toContain("…");
	}
});

test("the Message dialog blocks Home until it is closed", async ({ page }) => {
	await page.locator("#btn-transfer-add").click();
	await page.locator("#btn-transfer-add-message").click();
	const dialog = page.getByRole("dialog", { name: "Write a message" });
	await expect(dialog).toBeVisible();

	const home = page.locator("section:has(#transfer-item-list) .breadcrumb-home");
	await expect(home.click({ timeout: 1000 })).rejects.toThrow(/intercepts pointer events/);
	expect(backend.calls).not.toContain("POST /api/module/home");

	await dialog.getByRole("button", { name: "Cancel" }).click();
	await expect(dialog).toHaveCount(0);
	await home.click();
	await expect.poll(() => backend.calls).toContain("POST /api/module/home");
});

test("row actions are icon buttons with accessible names", async ({ page }) => {
	const list = page.locator("#transfer-item-list");
	await expect(list.getByRole("button", { name: "Download" })).toHaveCount(ITEMS.length);
	await expect(list.getByRole("button", { name: "Copy message" })).toHaveCount(2);
	await expect(list.getByRole("button", { name: "Show full text" })).toHaveCount(1);
	// icon-only: no visible text inside the buttons
	await expect(list.locator(".icon-btn").first()).toHaveText("");
});
