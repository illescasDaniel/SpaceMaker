import { afterEach, describe, expect, it, vi } from "vitest";
import {
	draftProblem,
	MessageSendError,
	type MessageSendResult,
	openMessageDialog,
	sendErrorFor,
} from "../src/transfer-message.ts";

const ADDED: MessageSendResult = { status: "added", id: "i1", name: "Message.txt" };

function dialog(): HTMLElement | null {
	return document.querySelector<HTMLElement>("[role=dialog]");
}
function box(): HTMLTextAreaElement {
	return document.querySelector("[role=dialog] textarea") as HTMLTextAreaElement;
}
function button(label: string): HTMLButtonElement {
	const found = Array.from(document.querySelectorAll<HTMLButtonElement>("[role=dialog] button")).find(
		(b) => b.textContent === label,
	);
	return found as HTMLButtonElement;
}
function status(): string {
	return document.querySelector("[role=dialog] [role=status]")?.textContent ?? "";
}
async function flush(): Promise<void> {
	await Promise.resolve();
	await Promise.resolve();
	await Promise.resolve();
}

afterEach(() => {
	document.body.innerHTML = "";
	vi.useRealTimers();
});

describe("draftProblem", () => {
	it("given blank or whitespace text when checked then it asks to write something", () => {
		// given / when / then
		expect(draftProblem("")).toBe("Write something first.");
		expect(draftProblem("   \n\t ")).toBe("Write something first.");
	});

	it("given control characters when checked then it is rejected", () => {
		// given / when / then
		expect(draftProblem("a\x00b")).toBe("This text can’t be shared.");
		expect(draftProblem("a\x7fb")).toBe("This text can’t be shared.");
		expect(draftProblem("a\x85b")).toBe("This text can’t be shared.");
		expect(draftProblem("a\x1bb")).toBe("This text can’t be shared.");
	});

	it("given tab, LF, CR or normal text when checked then there is no problem", () => {
		// given / when / then
		expect(draftProblem("a\tb\r\nc\nd")).toBeNull();
		expect(draftProblem("Hello <b>there</b> ✓")).toBeNull();
	});
});

describe("message dialog", () => {
	it("given a blank draft when Send is clicked then send is not called and the problem shows", () => {
		// given
		const send = vi.fn();
		openMessageDialog({ send });
		box().value = "   ";
		// when
		button("Send").click();
		// then
		expect(send).not.toHaveBeenCalled();
		expect(status()).toBe("Write something first.");
		expect(dialog()).not.toBeNull();
	});

	it("given an Enter key in the box when pressed then nothing is sent", () => {
		// given
		const send = vi.fn();
		openMessageDialog({ send });
		box().value = "hi";
		// when
		box().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
		// then
		expect(send).not.toHaveBeenCalled();
	});

	it("given a send in flight when Send is clicked twice then send runs once", async () => {
		// given
		let resolve: (r: MessageSendResult) => void = () => {};
		const send = vi.fn(() => new Promise<MessageSendResult>((r) => (resolve = r)));
		openMessageDialog({ send });
		box().value = "hello";
		// when
		button("Send").click();
		button("Send").click();
		// then
		expect(send).toHaveBeenCalledTimes(1);
		expect(send).toHaveBeenCalledWith("hello");
		expect(button("Send").disabled).toBe(true);
		resolve(ADDED);
		await flush();
		expect(dialog()).toBeNull();
	});

	it("given a duplicate result when sent then the dialog closes and onDuplicate gets the notice", async () => {
		// given
		const send = vi.fn(async () => ({ ...ADDED, status: "skipped_duplicate" as const }));
		const onDuplicate = vi.fn();
		const onClosed = vi.fn();
		openMessageDialog({ send, onDuplicate, onClosed });
		box().value = "again";
		// when
		button("Send").click();
		await flush();
		// then
		expect(dialog()).toBeNull();
		expect(onDuplicate).toHaveBeenCalledWith("Already in this session. Not added again.");
		expect(onClosed).not.toHaveBeenCalled();
	});

	it("given server error kinds when sent then the approved messages show and the text stays", async () => {
		// given
		const cases: [ConstructorParameters<typeof MessageSendError>[0], string][] = [
			["empty", "Write something first."],
			["invalid", "This text can’t be shared."],
			["network", "Could not send. Check the connection and try again."],
		];
		for (const [kind, message] of cases) {
			const send = vi.fn(async () => {
				throw new MessageSendError(kind);
			});
			openMessageDialog({ send });
			box().value = "keep me";
			// when
			button("Send").click();
			await flush();
			// then
			expect(status()).toBe(message);
			expect(box().value).toBe("keep me");
			expect(button("Send").disabled).toBe(false);
			button("Cancel").click();
		}
	});

	it("given the session ended when sent then the dialog closes and onClosed gets the message", async () => {
		// given
		const onClosed = vi.fn();
		openMessageDialog({
			send: async () => {
				throw new MessageSendError("ended");
			},
			onClosed,
		});
		box().value = "late";
		// when
		button("Send").click();
		await flush();
		// then
		expect(dialog()).toBeNull();
		expect(onClosed).toHaveBeenCalledWith("The transfer session ended.");
	});

	it("given the PC turned uploads off when sent then the dialog closes and onUploadsDisabled is called", async () => {
		// given
		const onClosed = vi.fn();
		const onUploadsDisabled = vi.fn();
		openMessageDialog({
			send: async () => {
				throw sendErrorFor(403, "uploads_disabled");
			},
			onClosed,
			onUploadsDisabled,
		});
		box().value = "late";
		// when
		button("Send").click();
		await flush();
		// then
		expect(dialog()).toBeNull();
		expect(onUploadsDisabled).toHaveBeenCalledOnce();
		expect(onClosed).not.toHaveBeenCalled();
	});

	it("given a 403 uploads_disabled when mapping then it is its own kind, not session ended", () => {
		// then
		expect(sendErrorFor(403, "uploads_disabled").kind).toBe("uploads_disabled");
		expect(sendErrorFor(403, "transfer session ended").kind).toBe("ended");
	});

	it("given Escape or Cancel when used then the dialog closes without sending", () => {
		// given
		const send = vi.fn();
		openMessageDialog({ send });
		// when
		document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
		// then
		expect(dialog()).toBeNull();
		openMessageDialog({ send });
		button("Cancel").click();
		expect(dialog()).toBeNull();
		expect(send).not.toHaveBeenCalled();
	});
});
