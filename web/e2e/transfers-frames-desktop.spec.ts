import { expect, type Page, test } from "@playwright/test";
import { installMockBackend, type MockBackend, ORIGIN, transferSnapshot } from "./mock-backend.ts";

/** SDD-003 second build round: the desktop page is drawn like the `Transfers / *` frames (880 px viewport). */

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
const VACATION = {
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
const HOLIDAY = {
	id: "h1",
	name: "holiday.jpg",
	kind: "file",
	origin: "phone",
	origin_label: "Phone",
	download_name: "holiday.jpg",
	state: "ready",
};
const MESSAGE = {
	id: "m1",
	name: "Message 10-00.txt",
	kind: "text",
	origin: "phone",
	origin_label: "Phone",
	download_name: "Message 10-00.txt",
	state: "ready",
	preview: "hello",
	truncated: false,
};

const SAVE = {
	folder: "/home/tester/Documents/SpaceMaker",
	auto_download: true,
	waiting: [],
	items: {
		h1: { state: "saved", bytes_done: 10, bytes_total: 10, failure: null, saved: true },
	},
};

let backend: MockBackend;

test.use({ viewport: { width: 880, height: 900 } });

test.afterEach(() => {
	expect(backend.unmocked, "the page called API paths without a mock").toEqual([]);
});

async function open(
	page: Page,
	items: Array<Record<string, unknown>>,
	options: { desktopShell?: boolean; folder?: string; api?: Parameters<typeof installMockBackend>[1]["api"] } = {},
): Promise<void> {
	if (options.desktopShell) {
		await page.addInitScript(() => {
			Object.defineProperty(window, "pywebview", {
				value: { api: { choose_transfer_save_folder: () => null } },
				configurable: true,
			});
		});
	}
	backend = await installMockBackend(page, {
		items,
		api: options.api ?? {},
		snapshotExtra: {
			transfer_save: { ...SAVE, folder: options.folder ?? SAVE.folder },
			transfer_upload_policy: "anyone_with_qr",
			documents_receive_root: "/home/tester/Documents/SpaceMaker",
			documents_receive_root_display: "~/Documents/SpaceMaker/",
			transfers_session: { active: true, items, page_url: PHONE_URL, qr_url: "/qr.svg" },
		},
	});
	await page.goto(`${ORIGIN}/`);
	await expect(page.locator("#transfer-item-list > li")).toHaveCount(items.length);
	await expect(page.locator("#view-transfers")).toBeVisible();
}

const rows = (page: Page) => page.locator("#transfer-item-list > li");

test("header: a small QR beside the title, the phone URL and a Copy button", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	await expect(page.getByRole("heading", { name: "Transfers", level: 1 })).toBeVisible();
	await expect(page.getByText(/Scan with a phone on the same Wi.Fi/)).toBeVisible();
	const qr = await page.locator("#view-transfers .transfer-qr").boundingBox();
	expect(qr?.width ?? 0, "QR box width").toBeGreaterThanOrEqual(132);
	expect(qr?.width ?? 999, "QR box width").toBeLessThanOrEqual(134);
	const url = page.locator("#transfer-qr-url");
	await expect(url).toBeVisible();
	await expect(url).toHaveValue(PHONE_URL);
	const copy = page.getByRole("button", { name: "Copy URL" });
	await expect(copy).toBeVisible();
	await expect.poll(() => copy.innerText()).toBe("Copy");
	await copy.click();
	await expect.poll(() => copy.innerText()).toBe("Copied");
});

const SESSION_INFO =
	"Everyone in the session can see and download the items. Who can upload is set below. The session ends when you return to Home.";

test("header: the QR box is 133 px square and the text block is centered beside it", async ({ page }) => {
	await open(page, [REPORT]);

	const qr = await page.locator("#view-transfers .transfer-qr").boundingBox();
	expect(qr?.width).toBeCloseTo(133, 0);
	expect(qr?.height).toBeCloseTo(133, 0);
	const text = await page.locator("#view-transfers .transfer-header-text").boundingBox();
	const qrMid = (qr?.y ?? 0) + (qr?.height ?? 0) / 2;
	const textMid = (text?.y ?? 0) + (text?.height ?? 0) / 2;
	expect(Math.abs(qrMid - textMid), "vertical centers").toBeLessThan(3);
});

test("info button: the session paragraph is hidden until the button is pressed", async ({ page }) => {
	await open(page, [REPORT]);

	const button = page.getByRole("button", { name: "About this session" });
	await expect(button).toBeVisible();
	await expect(button).toHaveAttribute("aria-expanded", "false");
	await expect(page.getByText(SESSION_INFO)).toBeHidden();
	const heading = await page.locator(".transfer-lead-title").boundingBox();
	const box = await button.boundingBox();
	expect(box?.width).toBeCloseTo(22, 0);
	expect(box?.height).toBeCloseTo(22, 0);
	expect(Math.abs((box?.x ?? 0) - ((heading?.x ?? 0) + (heading?.width ?? 0)))).toBeLessThan(60);
});

test("info button: pressing it shows the text, pressing again hides it", async ({ page }) => {
	await open(page, [REPORT]);

	const button = page.getByRole("button", { name: "About this session" });
	await button.click();
	await expect(page.getByText(SESSION_INFO)).toBeVisible();
	await expect(button).toHaveAttribute("aria-expanded", "true");
	await expect(button).toHaveAttribute("aria-controls", "transfer-session-info");
	const panel = page.locator("#transfer-session-info");
	await expect(panel).toHaveClass(/\binfo-panel\b.*\bvisible\b/);
	await expect(panel).toHaveAttribute("aria-hidden", "false");
	expect((await panel.boundingBox())?.width).toBeCloseTo(440, 0);
	await button.click();
	await expect(page.getByText(SESSION_INFO)).toBeHidden();
	await expect(panel).not.toHaveClass(/\bvisible\b/);
	await expect(panel).toHaveAttribute("aria-hidden", "true");
	await expect(button).toHaveAttribute("aria-expanded", "false");
});

test("info button: Escape closes the popover and returns focus to the button", async ({ page }) => {
	await open(page, [REPORT]);

	const button = page.getByRole("button", { name: "About this session" });
	await button.click();
	await page.getByRole("button", { name: "Copy URL" }).focus();
	await page.keyboard.press("Escape");

	await expect(page.getByText(SESSION_INFO)).toBeHidden();
	await expect(button).toHaveAttribute("aria-expanded", "false");
	await expect(button).toBeFocused();
});

test("info button: a click outside closes the popover", async ({ page }) => {
	await open(page, [REPORT]);

	const button = page.getByRole("button", { name: "About this session" });
	await button.click();
	await expect(page.getByText(SESSION_INFO)).toBeVisible();
	await page.locator("#view-transfers h1").click();

	await expect(page.getByText(SESSION_INFO)).toBeHidden();
	await expect(button).toHaveAttribute("aria-expanded", "false");
});

test("info button: a click inside the popover keeps it open", async ({ page }) => {
	await open(page, [REPORT]);

	await page.getByRole("button", { name: "About this session" }).click();
	await page.getByText(SESSION_INFO).click();

	await expect(page.getByText(SESSION_INFO)).toBeVisible();
});

test("info button: leaving the Transfers view closes the popover", async ({ page }) => {
	await open(page, [REPORT]);

	const button = page.getByRole("button", { name: "About this session" });
	await button.click();
	await expect(page.getByText(SESSION_INFO)).toBeVisible();
	// The shell leaves a view by dropping `.active` from its section.
	await page.evaluate(() => document.getElementById("view-transfers")?.classList.remove("active"));
	// The role query skips hidden views, so the button is addressed by id.
	await expect(page.locator("#btn-transfer-info")).toHaveAttribute("aria-expanded", "false");
	await page.evaluate(() => document.getElementById("view-transfers")?.classList.add("active"));

	await expect(page.getByText(SESSION_INFO)).toBeHidden();
});

test("settings card: Auto-download is a switch, Save folder row, Who can upload inside the card", async ({ page }) => {
	await open(page, [REPORT, HOLIDAY], {
		api: { "PUT /api/transfer/save-settings": { ok: true } },
	});

	const card = page.locator("#transfer-save-settings");
	const auto = card.getByRole("switch", { name: "Auto-download" });
	await expect(auto).toBeChecked();
	await expect(card).toContainText("New items from other devices are saved to the save folder automatically.");
	await expect(card.getByLabel("Save folder")).toHaveValue("~/Documents/SpaceMaker");
	await expect(card.locator("#transfer-upload-policy")).toContainText("Who can upload");
	await expect(card.getByRole("button", { name: "Use default" })).toBeHidden();

	await auto.click();
	await expect.poll(() => backend.bodies["PUT /api/transfer/save-settings"]).toEqual([{ auto_download: false }]);
});

test("settings card: Choose folder… and Open folder are shown in the desktop app only", async ({ page }) => {
	await open(page, [REPORT]);
	await expect(page.getByRole("button", { name: "Choose folder…" })).toBeHidden();
	await expect(page.getByRole("button", { name: "Open folder" })).toBeHidden();
});

test("settings card in the desktop app: Choose folder… and Open folder", async ({ page }) => {
	await open(page, [REPORT], { desktopShell: true });
	await expect(page.getByRole("button", { name: "Choose folder…" })).toBeVisible();
	await expect(page.getByRole("button", { name: "Open folder" })).toBeVisible();
});

test("a custom save folder offers Use default (SDD-002); the default folder does not", async ({ page }) => {
	await open(page, [REPORT], {
		desktopShell: true,
		folder: "/data/phone-files",
		api: { "PUT /api/transfer/save-settings": { ok: true } },
	});
	const reset = page.getByRole("button", { name: "Use default" });
	await expect(reset).toBeVisible();
	await expect(page.getByLabel("Save folder")).toHaveValue("/data/phone-files");
	await reset.click();
	await expect.poll(() => backend.bodies["PUT /api/transfer/save-settings"]).toEqual([{ folder: "" }]);
});

test("Add is a compact blue button with a caret, not a full-width bar", async ({ page }) => {
	await open(page, [REPORT, VACATION]);

	const add = page.locator("#btn-transfer-add");
	await expect(add).toHaveText(/\+\s*Add/);
	const box = await add.boundingBox();
	expect(box?.width ?? 999, "Add width").toBeLessThan(140);
	expect(box?.height ?? 0, "Add height").toBeLessThan(40);
	const primary = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent-dim"));
	const background = await add.evaluate((el) => getComputedStyle(el).backgroundColor);
	expect(primary.trim().length).toBeGreaterThan(0);
	expect(background).toBe("rgb(28, 126, 214)");
	await add.click();
	await expect(page.getByRole("button", { name: /^Message/ })).toBeVisible();
	const menu = await page.locator("#view-transfers .add-menu").boundingBox();
	expect(menu?.width ?? 0, "menu width").toBeGreaterThan(200);
});

test("rows: Not downloaded on unsaved rows, Saved and an Open button on saved rows, no folder prefix", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY, MESSAGE], { desktopShell: true });

	await expect(rows(page).nth(0).locator(".transfer-badge")).toHaveText("Not downloaded");
	await expect(rows(page).nth(0)).toContainText("from PC");
	await expect(rows(page).nth(1).locator(".transfer-badge")).toHaveText("Not downloaded");
	await expect(rows(page).nth(1)).not.toContainText("folder ·");
	await expect(rows(page).nth(1)).toContainText("Folder ~/Pictures/vacation, 118 files, zipped when added (312 MB)");
	const holiday = rows(page).nth(2);
	await expect(holiday.locator(".transfer-badge")).toHaveText("Saved");
	const openButton = holiday.getByRole("button", { name: "Open saved file" });
	await expect.poll(() => openButton.innerText()).toBe("Open");
	// text messages keep their row as before: no state badge
	await expect(rows(page).nth(3).locator(".transfer-badge")).toHaveCount(0);
});

test("row buttons sit at the top right, the zip bar is under the caption", async ({ page }) => {
	const preparing = { ...VACATION, state: "preparing", progress: { done: 49, total: 118 } };
	await open(page, [preparing, REPORT]);

	const row = rows(page).nth(0);
	const meta = row.locator(".transfer-item-meta");
	await expect(meta.getByRole("progressbar")).toBeVisible();
	await expect(row).toContainText("42% · 49 of 118 files");
	const rowBox = await row.boundingBox();
	const button = await row.getByRole("button", { name: "Download" }).boundingBox();
	expect((button?.y ?? 0) - (rowBox?.y ?? 0), "button top offset").toBeLessThan(20);
	const track = await meta.locator(".transfer-save-bar").boundingBox();
	expect(track?.width ?? 0, "bar width").toBeGreaterThan(280);
	expect(track?.width ?? 999, "bar width").toBeLessThan(320);
});

test("Download all sits next to Add, not above the list, and the count line is not shown", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	const all = page.locator("#btn-transfer-download-all");
	await expect(all).toBeVisible();
	const add = await page.locator("#btn-transfer-add").boundingBox();
	const allBox = await all.boundingBox();
	expect(Math.abs((allBox?.y ?? 0) - (add?.y ?? 99))).toBeLessThan(6);
	await expect(page.locator("#view-transfers").getByText("Session files", { exact: true })).toHaveCount(0);
	await expect(page.locator("#transfer-item-status")).toHaveText("3 items in session");
	await expect(page.locator("#transfer-item-status")).toHaveClass(/sr-only/);
});

test("the page reads top down: header, settings card, Add, list, note", async ({ page }) => {
	await open(page, [REPORT, VACATION, HOLIDAY]);

	const y = async (selector: string) => (await page.locator(selector).first().boundingBox())?.y ?? -1;
	const order = [
		await y("#view-transfers h1"),
		await y("#transfer-qr"),
		await y("#transfer-save-settings"),
		await y("#btn-transfer-add"),
		await y("#transfer-item-list"),
		await y("#transfer-in-place-note"),
	];
	expect(order).toEqual([...order].sort((a, b) => a - b));
	expect(new Set(order).size).toBe(order.length);
});

test("the QR image is not requested again while the phone URL stays the same", async ({ page }) => {
	const qrRequests: string[] = [];
	page.on("request", (request) => {
		if (new URL(request.url()).pathname === "/qr.svg") {
			qrRequests.push(request.url());
		}
	});
	const items = [REPORT, HOLIDAY];
	const snapshot = transferSnapshot(items, {
		transfer_save: SAVE,
		transfer_upload_policy: "anyone_with_qr",
		transfers_session: { active: true, items, page_url: PHONE_URL, qr_url: "/qr.svg" },
	});
	await open(page, items, { api: { "POST /api/transfer/upload-policy": () => snapshot } });
	const policy = page.locator("#transfer-upload-policy");
	await expect.poll(() => qrRequests.length).toBeGreaterThan(0);
	await page.waitForTimeout(300); // the page reloads once at boot (_shell=latest); let that settle
	const loaded = qrRequests.length;

	// Each answer is applied as a new state push (as during a zip build); the mock keeps "anyone_with_qr".
	for (let n = 0; n < 3; n++) {
		const answered = page.waitForResponse((r) => r.url().endsWith("/api/transfer/upload-policy"));
		await policy.getByRole("button", { name: "Only this PC" }).click();
		await answered;
	}
	await page.waitForTimeout(300);

	expect(backend.bodies["POST /api/transfer/upload-policy"]).toHaveLength(3);
	expect(qrRequests).toHaveLength(loaded);
});

test("Escape closes the Add menu and returns focus to + Add", async ({ page }) => {
	await open(page, [REPORT]);
	const add = page.locator("#btn-transfer-add");
	await add.click();
	await expect(page.getByRole("button", { name: /^Message/ })).toBeVisible();
	await page.getByRole("button", { name: /^Files/ }).focus();
	await expect(add).not.toBeFocused();

	await page.keyboard.press("Escape");

	await expect(page.getByRole("button", { name: /^Message/ })).toBeHidden();
	await expect(add).toBeFocused();
});

test("the Who can upload hint stays on one line at 880 px", async ({ page }) => {
	await open(page, [REPORT]);

	const lines = await page.locator(".transfer-policy-hint").evaluate((el) => {
		const range = document.createRange();
		range.selectNodeContents(el);
		return new Set(Array.from(range.getClientRects()).map((rect) => Math.round(rect.top))).size;
	});
	expect(lines).toBe(1);
	await expect(page.locator(".transfer-policy-hint")).toHaveText("Phones can add files and messages too.");
});
