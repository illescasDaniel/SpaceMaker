import { beforeEach, describe, expect, it, vi } from "vitest";
import {
	mountUploadPolicy,
	POLICY_HINTS,
	POLICY_LABELS,
	type UploadPolicy,
	updateUploadPolicy,
} from "../src/transfer-upload-policy.ts";

function buttons(): HTMLButtonElement[] {
	return Array.from(document.querySelectorAll<HTMLButtonElement>("#transfer-upload-policy button"));
}

describe("Who can upload control", () => {
	let post: ReturnType<typeof vi.fn<(policy: UploadPolicy) => Promise<void>>>;

	beforeEach(() => {
		document.body.innerHTML = '<div id="transfer-upload-policy"></div>';
		post = vi.fn(() => Promise.resolve());
	});

	it("given the container when mounted then it offers the two approved options", () => {
		// when
		mountUploadPolicy(post);
		// then
		expect(buttons().map((b) => b.textContent)).toEqual(["Only this PC", "This PC and anyone with the QR"]);
		expect(POLICY_LABELS.pc_only).toBe("Only this PC");
	});

	it("given a snapshot policy when updating then that option is pressed and the hint follows", () => {
		// given
		mountUploadPolicy(post);
		// when
		updateUploadPolicy("pc_only");
		// then
		expect(buttons().map((b) => b.getAttribute("aria-pressed"))).toEqual(["true", "false"]);
		expect(document.getElementById("transfer-upload-policy")?.textContent).toContain(POLICY_HINTS.pc_only);
		expect(POLICY_HINTS.pc_only).toBe("Phones can download but not upload.");
	});

	it("given the other option is clicked when it is not pressed then the policy is posted", () => {
		// given
		mountUploadPolicy(post);
		updateUploadPolicy("anyone_with_qr");
		// when
		buttons()[0]?.click();
		// then
		expect(post).toHaveBeenCalledWith("pc_only");
	});

	it("given the pressed option is clicked when clicked then nothing is posted", () => {
		// given
		mountUploadPolicy(post);
		updateUploadPolicy("anyone_with_qr");
		// when
		buttons()[1]?.click();
		// then
		expect(post).not.toHaveBeenCalled();
	});

	it("given no policy in the snapshot when updating then nothing is pressed", () => {
		// given
		mountUploadPolicy(post);
		// when
		updateUploadPolicy(undefined);
		// then
		expect(buttons().map((b) => b.getAttribute("aria-pressed"))).toEqual(["false", "false"]);
	});
});
