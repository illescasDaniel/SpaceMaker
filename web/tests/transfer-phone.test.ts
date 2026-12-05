import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { COPIED_NOTICE } from "../src/transfer-copy.ts";
import { phoneRowParts, phoneTextUrl, renderPhoneTextRow } from "../src/transfer-phone.ts";

const FILE = { id: "f 1", name: "Message 15-43.txt", origin: "pc", preview: "abc", truncated: true };

describe("phone message rows", () => {
	beforeEach(() => {
		document.body.innerHTML = "";
		vi.useFakeTimers();
	});
	afterEach(() => {
		vi.useRealTimers();
		Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
	});

	it("given a truncated PC message when building parts then name, origin and preview with an ellipsis", () => {
		// when
		const parts = phoneRowParts(FILE);
		// then
		expect(parts).toEqual({ name: "Message 15-43.txt", origin: "from PC", preview: "abc…" });
	});

	it("given an untruncated phone message when building parts then the preview has no ellipsis", () => {
		// when
		const parts = phoneRowParts({ ...FILE, origin: "phone", truncated: false });
		// then
		expect(parts.origin).toBe("from Phone");
		expect(parts.preview).toBe("abc");
	});

	it("given a token and file id when building the text url then both are encoded", () => {
		// then
		expect(phoneTextUrl("T&1", "f 1")).toBe("/api/transfer/text?t=T%261&file_id=f%201");
	});

	it("given a truncated message when Copy is clicked then the full text is fetched from the token url and copied", async () => {
		// given
		const writeText = vi.fn(() => Promise.resolve());
		Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
		Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
		const fetchMock = vi.fn(() => Promise.resolve(new Response("z".repeat(500))));
		vi.stubGlobal("fetch", fetchMock);
		const row = document.createElement("div");
		const block = document.createElement("span");
		const btn = document.createElement("a");
		row.append(block, btn);
		document.body.appendChild(row);
		renderPhoneTextRow(row, block, FILE, btn, "TOK");
		const copy = Array.from(row.querySelectorAll("button")).find(
			(b) => b.getAttribute("aria-label") === "Copy message",
		);
		// when
		copy?.click();
		await vi.advanceTimersByTimeAsync(0);
		// then
		expect(row.querySelector(".text-preview")?.textContent).toBe("abc…");
		expect(row.querySelector('button[aria-label="Show full text"]')).not.toBeNull();
		expect(fetchMock).toHaveBeenCalledWith("/api/transfer/text?t=TOK&file_id=f%201");
		expect(writeText).toHaveBeenCalledWith("z".repeat(500));
		expect(row.textContent).toContain(COPIED_NOTICE);
		vi.unstubAllGlobals();
	});
});
