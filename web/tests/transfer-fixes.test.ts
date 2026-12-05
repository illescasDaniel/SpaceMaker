import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { showPickUnavailable, showSessionEndedNotice, updateTransferUi } from "../src/lan.ts";
import { textRowParts } from "../src/transfer-message.ts";
import type { AppSnapshot, TransferItem } from "../src/types.ts";

const TRANSFERS_DOM = `
	<div class="form-banner" id="home-form-banner" hidden></div>
	<div class="form-banner" id="form-banner" hidden></div>
	<section id="view-transfers" class="screen"><p id="transfer-item-status">0 items in session</p></section>`;

function textItem(extra: Partial<TransferItem>): TransferItem {
	return { id: "a", kind: "text", name: "Message 15-43.txt", origin: "pc", preview: "hello", ...extra } as TransferItem;
}

function text(id: string): string {
	return document.getElementById(id)?.textContent ?? "";
}

describe("transfer browser fixes", () => {
	beforeEach(() => {
		document.body.innerHTML = TRANSFERS_DOM;
	});

	it("given the phone page when read then a hidden pick-menu button is not displayed", () => {
		// given
		const html = readFileSync("src/spacemaker/adapters/inbound/web/static/transfer.html", "utf8");
		// when
		const hasRule = /\.pick-menu button\[hidden\]\s*\{\s*display:\s*none/.test(html);
		// then
		expect(hasRule).toBe(true);
	});

	it("given a PC text item when building row parts then name, origin and preview are separate", () => {
		// given
		const item = textItem({ preview: "hello" });
		// when
		const parts = textRowParts(item);
		// then
		expect(parts).toEqual({ name: "Message 15-43.txt", origin: "from PC", preview: "hello" });
	});

	it("given a truncated text item when building row parts then the preview ends with an ellipsis", () => {
		// given
		const item = textItem({ origin: "phone", preview: "abc", truncated: true });
		// when
		const parts = textRowParts(item);
		// then
		expect(parts.origin).toBe("from Phone");
		expect(parts.preview).toBe("abc…");
	});

	it("given an untruncated text item when building row parts then the preview has no ellipsis", () => {
		// given
		const item = textItem({ preview: "abc", truncated: false });
		// when
		const parts = textRowParts(item);
		// then
		expect(parts.preview).toBe("abc");
	});

	it("given the Transfers screen is visible when a pick is unavailable then the status line shows the message", () => {
		// given
		document.getElementById("view-transfers")?.classList.add("active");
		// when
		showPickUnavailable("Use the desktop app to pick files.");
		// then
		expect(text("transfer-item-status")).toBe("Use the desktop app to pick files.");
	});

	it("given another screen is visible when a pick is unavailable then the banner shows the message", () => {
		// given
		const message = "Use the desktop app to pick a folder.";
		// when
		showPickUnavailable(message);
		// then
		expect(text("form-banner")).toBe(message);
		expect(text("transfer-item-status")).toBe("0 items in session");
	});

	it("given the Transfers screen is hidden when the session ended notice is shown then the home banner shows it", async () => {
		// given
		const message = "The transfer session ended.";
		// when
		showSessionEndedNotice(message);
		await vi.waitFor(() => expect((document.getElementById("home-form-banner") as HTMLElement).hidden).toBe(false));
		// then
		const banner = document.getElementById("home-form-banner") as HTMLElement;
		expect(banner.textContent).toBe(message);
		expect(banner.hidden).toBe(false);
	});

	it("given the Transfers screen is visible when the session ended notice is shown then the status line shows it", async () => {
		// given
		document.getElementById("view-transfers")?.classList.add("active");
		// when
		showSessionEndedNotice("The transfer session ended.");
		await vi.waitFor(() => expect(text("transfer-item-status")).toBe("The transfer session ended."));
		// then
		expect(text("transfer-item-status")).toBe("The transfer session ended.");
		expect((document.getElementById("home-form-banner") as HTMLElement).hidden).toBe(true);
	});

	it("given the view switches to Home right after the session ended when the notice is shown then Home gets it", async () => {
		// given
		const view = document.getElementById("view-transfers") as HTMLElement;
		view.classList.add("active");
		// when
		showSessionEndedNotice("The transfer session ended.");
		view.classList.remove("active");
		// then
		await vi.waitFor(() => expect(text("home-form-banner")).toBe("The transfer session ended."));
	});

	it("given a text item in the session when the list renders then the row shows its preview", () => {
		// given
		document.body.insertAdjacentHTML("beforeend", '<ul id="transfer-item-list"></ul>');
		const next = {
			transfers_session: { active: true, items: [textItem({ preview: "hello there", truncated: true })] },
		} as unknown as AppSnapshot;
		// when
		updateTransferUi(next);
		// then
		const preview = document.querySelector("#transfer-item-list .transfer-item-meta .transfer-item-preview");
		expect(preview?.textContent).toBe("hello there…");
	});
});
