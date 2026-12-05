import { expect, test } from "@playwright/test";
import { ITEMS, TEXTS } from "./fixtures.ts";
import { installMockBackend, ORIGIN } from "./mock-backend.ts";

test("phone message rows use icon buttons with accessible names", async ({ page }) => {
	const backend = await installMockBackend(page, {
		items: ITEMS,
		texts: TEXTS,
		api: { "GET /api/transfer/session": { active: true, files: ITEMS } },
	});
	await page.goto(`${ORIGIN}/transfer?t=test-token`);
	const list = page.locator("#panel-list");
	await expect(list.locator(".file-row")).toHaveCount(ITEMS.length);
	await expect(list.getByRole("button", { name: "Copy message" })).toHaveCount(2);
	await expect(list.getByRole("button", { name: "Show full text" })).toHaveCount(1);
	await expect(list.getByRole("link", { name: "Download" })).toHaveCount(ITEMS.length);
	await expect(list.locator(".icon-btn").first()).toHaveText("");
	expect(backend.unmocked).toEqual([]);
});
