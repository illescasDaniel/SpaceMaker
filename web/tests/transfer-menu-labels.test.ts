import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const STATIC = "src/spacemaker/adapters/inbound/web/static/";

function page(name: string): Document {
	return new DOMParser().parseFromString(readFileSync(STATIC + name, "utf8"), "text/html");
}

function label(doc: Document, id: string): string {
	const button = doc.getElementById(id);
	button?.querySelector(".add-menu-sub")?.remove();
	return button?.textContent?.trim() ?? "";
}

describe("Transfers menu labels", () => {
	it("given the index page when read then the Transfers menu items have no ellipsis", () => {
		// given
		const doc = page("index.html");
		// then
		expect(label(doc, "btn-transfer-add-files")).toBe("Files");
		expect(label(doc, "btn-transfer-add-folder")).toBe("Folder");
		expect(label(doc, "btn-transfer-add-message")).toBe("Message");
	});

	it("given the index page when read then the Transfers Add button says Add with a caret", () => {
		// given
		const doc = page("index.html");
		// when
		const text = doc.getElementById("btn-transfer-add")?.textContent?.replace(/\s+/g, " ").trim();
		// then
		expect(text).toBe("+ Add ▾");
	});

	it("given the index page when read then the Send files menu keeps its labels", () => {
		// given
		const doc = page("index.html");
		// then
		expect(label(doc, "btn-share-add-files")).toBe("Files…");
		expect(label(doc, "btn-share-add-folder")).toBe("Folder…");
		const add = doc.getElementById("btn-share-add-files")?.closest(".add-menu-wrap")?.querySelector(".btn-add-more");
		expect(add?.textContent).toContain("(files or folders)");
	});

	it("given the phone page when read then Send a message is its own button and the chooser lists Files and Folder", () => {
		// given
		const doc = page("transfer.html");
		// then
		expect(doc.getElementById("btn-send-message")?.textContent).toBe("Send a message");
		expect(doc.getElementById("btn-pick-message")).toBeNull();
		expect(doc.getElementById("btn-pick-files-item")?.textContent).toBe("Files");
		expect(doc.getElementById("btn-pick-folder")?.textContent).toBe("Folder");
	});

	it("given the phone page when read then its message rows come from the transfer-phone module", () => {
		// given
		const html = readFileSync(STATIC + "transfer.html", "utf8");
		// then
		expect(html).toContain("/static/js/transfer-phone.js");
		expect(html).not.toContain("function addFullTextBlock");
	});
});
