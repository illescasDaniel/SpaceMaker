import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const INDEX = "src/spacemaker/adapters/inbound/web/static/index.html";

function page(): Document {
	return new DOMParser().parseFromString(readFileSync(INDEX, "utf8"), "text/html");
}

describe("Home modules", () => {
	it("given the index page when read then Receive files and Send files are gone", () => {
		// given
		const doc = page();
		// then
		expect(doc.querySelector('[data-module="receive_files"]')).toBeNull();
		expect(doc.querySelector('[data-module="send_files"]')).toBeNull();
		expect(doc.getElementById("view-receive-files")).toBeNull();
		expect(doc.getElementById("view-send-files")).toBeNull();
	});

	it("given the index page when read then Home offers exactly four module tiles", () => {
		// given
		const doc = page();
		// when
		const modules = Array.from(doc.querySelectorAll("#view-home [data-module]")).map((el) =>
			el.getAttribute("data-module"),
		);
		// then
		expect(modules).toEqual(["photo_backup", "usb_photo_backup", "transfers", "usb_file_transfer"]);
	});
});
