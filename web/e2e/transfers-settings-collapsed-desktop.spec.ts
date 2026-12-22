import { expect, type Page, test } from "@playwright/test";
import { installMockBackend, type MockBackend, MockReply, ORIGIN } from "./mock-backend.ts";

/** SDD-004: the settings card (Auto-download, Save folder, Who can upload) sits behind a collapsed "Settings" line (880 px). */

const PHONE_URL = "http://192.168.1.24:8765/transfer?t=abc123";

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

const SAVE = { folder: "/home/tester/Documents/SpaceMaker", auto_download: true, waiting: [], items: {} };

let backend: MockBackend;

test.use({ viewport: { width: 880, height: 900 } });

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

interface OpenOptions {
	policy?: "pc_only" | "anyone_with_qr";
	withSave?: boolean;
	desktopShell?: boolean;
	api?: Parameters<typeof installMockBackend>[1]["api"];
}

async function open(page: Page, options: OpenOptions = {}): Promise<void> {
	if (options.desktopShell) {
		await page.addInitScript(() => {
			Object.defineProperty(window, "pywebview", {
				value: { api: { choose_transfer_save_folder: () => null } },
				configurable: true,
			});
		});
	}
	const items = [REPORT];
	backend = await installMockBackend(page, {
		items,
		api: options.api ?? {},
		snapshotExtra: {
			...(options.withSave === false ? {} : { transfer_save: SAVE }),
			transfer_upload_policy: options.policy ?? "anyone_with_qr",
			documents_receive_root: "/home/tester/Documents/SpaceMaker",
			documents_receive_root_display: "~/Documents/SpaceMaker/",
			transfers_session: { active: true, items, page_url: PHONE_URL, qr_url: "/qr.svg" },
		},
	});
	await page.goto(`${ORIGIN}/`);
	await expect(page.locator("#transfer-item-list > li")).toHaveCount(items.length);
	await expect(page.locator("#view-transfers")).toBeVisible();
}

const disclosure = (page: Page) => page.locator("#transfer-settings-details");
const summary = (page: Page) => page.locator("#transfer-settings-details > summary");
const card = (page: Page) => page.locator("#transfer-save-settings");
const caret = (page: Page) =>
	summary(page).evaluate((el) => {
		const style = getComputedStyle(el, "::before");
		return { content: style.content.replace(/^"|"$/g, ""), marginRight: style.marginRight };
	});

test("S1: closed by default, only a Settings line between the scan line and Add", async ({ page }) => {
	await open(page);

	await expect(disclosure(page)).toBeVisible();
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);
	await expect(summary(page)).toHaveText("Settings");
	expect(await caret(page)).toEqual({ content: "▸", marginRight: "8px" });
	await expect(card(page).getByRole("switch", { name: "Auto-download" })).toBeHidden();
	await expect(page.locator("#transfer-save-folder-text")).toBeHidden();
	await expect(page.locator("#transfer-upload-policy")).toBeHidden();
	await expect(page.locator("#transfer-upload-policy").getByRole("button", { name: "Only this PC" })).toBeHidden();

	const y = async (selector: string) => (await page.locator(selector).first().boundingBox())?.y ?? -1;
	const order = [await y(".transfer-lead-title"), await y("#transfer-settings-details > summary"), await y("#btn-transfer-add")];
	expect(order).toEqual([...order].sort((a, b) => a - b));
	expect(new Set(order).size).toBe(order.length);
});

test("S2: a click opens the card with its values and a second click closes it", async ({ page }) => {
	await open(page);

	await summary(page).click();

	await expect(disclosure(page)).toHaveAttribute("open", "");
	expect(await caret(page)).toEqual({ content: "▾", marginRight: "8px" });
	await expect(card(page).getByRole("switch", { name: "Auto-download" })).toBeChecked();
	await expect(card(page).getByLabel("Save folder")).toHaveValue("~/Documents/SpaceMaker");
	await expect(page.locator("#transfer-upload-policy")).toContainText("Who can upload");
	await expect(page.locator("#transfer-upload-policy").getByRole("button", { name: "Only this PC" })).toBeVisible();

	await summary(page).click();

	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);
	expect(await caret(page)).toEqual({ content: "▸", marginRight: "8px" });
	await expect(card(page).getByRole("switch", { name: "Auto-download" })).toBeHidden();
});

test("S2: Enter and Space on the focused summary toggle it, and the focus is outlined", async ({ page }) => {
	await open(page);

	await summary(page).focus();
	await page.keyboard.press("Enter");
	await expect(disclosure(page)).toHaveAttribute("open", "");
	await page.keyboard.press("Enter");
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);
	await page.keyboard.press("Space");
	await expect(disclosure(page)).toHaveAttribute("open", "");
	await page.keyboard.press("Space");
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);

	// Keyboard use is in progress, so :focus-visible applies to the still focused summary.
	await expect(summary(page)).toBeFocused();
	const outline = await summary(page).evaluate((el) => {
		const style = getComputedStyle(el);
		return { width: style.outlineWidth, style: style.outlineStyle };
	});
	expect(outline.style).not.toBe("none");
	expect(outline.width).not.toBe("0px");
});

test("S3: leaving Transfers and coming back starts closed again", async ({ page }) => {
	await open(page);
	await summary(page).click();
	await expect(disclosure(page)).toHaveAttribute("open", "");

	// The shell leaves a view by dropping `.active` from its section and shows it again by adding it back.
	await page.evaluate(() => document.getElementById("view-transfers")?.classList.remove("active"));
	await page.evaluate(() => document.getElementById("view-transfers")?.classList.add("active"));

	await expect(disclosure(page)).toBeVisible();
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);
	await expect(card(page).getByRole("switch", { name: "Auto-download" })).toBeHidden();
});

test("S3: going Home and back to Transfers through the UI starts closed again", async ({ page }) => {
	await open(page);
	await summary(page).click();
	await expect(disclosure(page)).toHaveAttribute("open", "");

	await page.locator("#view-transfers .breadcrumb-home").click();
	await expect(page.locator("#view-transfers")).toBeHidden();
	await page.locator('.module-tile[data-module="transfers"]').click();
	await expect(page.locator("#view-transfers")).toBeVisible();

	await expect(disclosure(page)).toBeVisible();
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);
	await expect(card(page).getByRole("switch", { name: "Auto-download" })).toBeHidden();
});

test("S4: with Only this PC the closed line still reads exactly Settings; opened it shows Only this PC pressed", async ({
	page,
}) => {
	await open(page, { policy: "pc_only" });

	await expect(summary(page)).toHaveText("Settings");
	expect(await summary(page).innerText()).toBe("Settings");

	await summary(page).click();
	await expect(page.locator("#transfer-upload-policy").getByRole("button", { name: "Only this PC" })).toHaveAttribute(
		"aria-pressed",
		"true",
	);
});

test("S5 (F1): a failed Download while the section is closed opens it and shows the alert at the top of the card", async ({
	page,
}) => {
	await open(page, { api: { "POST /api/transfer/save": () => new MockReply(500, { detail: "disk full" }) } });
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);

	await page.locator("#transfer-item-list > li").first().getByRole("button", { name: "Download" }).click();

	await expect(disclosure(page)).toHaveAttribute("open", "");
	const alert = page.getByRole("alert");
	await expect(alert).toBeVisible();
	await expect(alert).toContainText("disk full");
	await expect(alert.getByRole("button", { name: "Dismiss" })).toBeVisible();
	const alertBox = await alert.boundingBox();
	const cardBox = await card(page).boundingBox();
	expect((alertBox?.y ?? 0) - (cardBox?.y ?? 0), "banner offset from the card top").toBeLessThan(30);

	await alert.getByRole("button", { name: "Dismiss" }).click();
	await expect(alert).toHaveCount(0);
	await expect(disclosure(page)).toHaveAttribute("open", "");
});

test("SDD-005 S4 (F1): Open folder answering 404 with Settings closed opens it and shows Save folder not found. with Choose folder… and Dismiss", async ({
	page,
}) => {
	await open(page, {
		desktopShell: true,
		api: { "POST /api/transfer/open-folder": () => new MockReply(404, { detail: "not found" }) },
	});
	await expect(disclosure(page)).not.toHaveAttribute("open", /.*/);

	await page.getByRole("button", { name: "Open folder", exact: true }).click();

	await expect(disclosure(page)).toHaveAttribute("open", "");
	const alert = page.getByRole("alert");
	await expect(alert).toContainText("Save folder not found.");
	await expect(alert.getByRole("button", { name: "Choose folder…" })).toBeVisible();
	await expect(alert.getByRole("button", { name: "Dismiss" })).toBeVisible();
});

test("S5 (F1): a refused Who can upload change keeps the section open with the problem visible", async ({ page }) => {
	await open(page, { api: { "POST /api/transfer/upload-policy": () => new MockReply(400, { detail: "bad policy" }) } });
	await summary(page).click();

	await page.locator("#transfer-upload-policy").getByRole("button", { name: "Only this PC" }).click();

	await expect(disclosure(page)).toHaveAttribute("open", "");
	await expect(page.getByRole("alert")).toContainText("bad policy");
});

test("S6: no Settings line before a snapshot with save settings arrives", async ({ page }) => {
	await open(page, { withSave: false });

	await expect(disclosure(page)).toHaveAttribute("hidden", "");
	await expect(disclosure(page)).toBeHidden();
	await expect(summary(page)).toBeHidden();
});

test("S7: the info popover says who can upload is under Settings", async ({ page }) => {
	await open(page);

	await page.getByRole("button", { name: "About this session" }).click();

	await expect(
		page.getByText(
			"Everyone in the session can see and download the items. Who can upload is under Settings below. The session ends when you return to Home.",
		),
	).toBeVisible();
});
