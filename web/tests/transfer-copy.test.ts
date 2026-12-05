import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { COPIED_NOTICE, COPY_SELECTED_NOTICE, copyText, createCopyControl } from "../src/transfer-copy.ts";

function setClipboard(value: unknown, secure = true): void {
	Object.defineProperty(navigator, "clipboard", { value, configurable: true });
	Object.defineProperty(window, "isSecureContext", { value: secure, configurable: true });
}

function setExec(result: boolean | "throw"): ReturnType<typeof vi.fn> {
	const fn = vi.fn(() => {
		if (result === "throw") {
			throw new Error("blocked");
		}
		return result;
	});
	Object.defineProperty(document, "execCommand", { value: fn, configurable: true });
	return fn;
}

function selectTarget(): HTMLElement {
	const el = document.createElement("pre");
	document.body.appendChild(el);
	return el;
}

describe("copyText", () => {
	beforeEach(() => {
		document.body.innerHTML = "";
	});
	afterEach(() => {
		setClipboard(undefined);
	});

	it("given a secure clipboard when copying then writeText receives the text and the outcome is copied", async () => {
		// given
		const writeText = vi.fn(() => Promise.resolve());
		setClipboard({ writeText });
		const exec = setExec(true);
		// when
		const outcome = await copyText("hello", selectTarget);
		// then
		expect(outcome).toBe("copied");
		expect(writeText).toHaveBeenCalledWith("hello");
		expect(exec).not.toHaveBeenCalled();
	});

	it("given a 500 character text when copying then the clipboard receives all 500 characters", async () => {
		// given
		const writeText = vi.fn(() => Promise.resolve());
		setClipboard({ writeText });
		const full = "x".repeat(500);
		// when
		await copyText(full, selectTarget);
		// then
		expect((writeText.mock.calls[0] as unknown as [string])[0]).toHaveLength(500);
	});

	it("given no clipboard when copying then execCommand copy is used with a hidden textarea holding the text", async () => {
		// given
		setClipboard(undefined);
		let copied = "";
		const exec = setExec(true);
		exec.mockImplementation(() => {
			copied = (document.querySelector("textarea") as HTMLTextAreaElement).value;
			return true;
		});
		// when
		const outcome = await copyText("plain http", selectTarget);
		// then
		expect(outcome).toBe("copied");
		expect(exec).toHaveBeenCalledWith("copy");
		expect(copied).toBe("plain http");
		expect(document.querySelector("textarea")).toBeNull();
	});

	it("given an insecure page when copying then execCommand is used instead of the clipboard", async () => {
		// given
		const writeText = vi.fn(() => Promise.resolve());
		setClipboard({ writeText }, false);
		const exec = setExec(true);
		// when
		const outcome = await copyText("abc", selectTarget);
		// then
		expect(outcome).toBe("copied");
		expect(writeText).not.toHaveBeenCalled();
		expect(exec).toHaveBeenCalledWith("copy");
	});

	it("given a rejecting clipboard when copying then it falls back to execCommand", async () => {
		// given
		setClipboard({ writeText: vi.fn(() => Promise.reject(new Error("denied"))) });
		const exec = setExec(true);
		// when
		const outcome = await copyText("abc", selectTarget);
		// then
		expect(outcome).toBe("copied");
		expect(exec).toHaveBeenCalledWith("copy");
	});

	it("given both methods fail when copying then the full text of the target is selected", async () => {
		// given
		setClipboard(undefined);
		setExec("throw");
		const target = selectTarget();
		target.textContent = "the full text";
		// when
		const outcome = await copyText("the full text", () => target);
		// then
		expect(outcome).toBe("selected");
		expect(window.getSelection()?.toString()).toBe("the full text");
	});
});

describe("createCopyControl", () => {
	beforeEach(() => {
		document.body.innerHTML = "";
		vi.useFakeTimers();
	});
	afterEach(() => {
		vi.useRealTimers();
		setClipboard(undefined);
	});

	it("given a successful copy when clicked then it fetches the full text and shows Copied for about 2 seconds", async () => {
		// given
		const writeText = vi.fn(() => Promise.resolve());
		setClipboard({ writeText });
		const fetchText = vi.fn(() => Promise.resolve("y".repeat(500)));
		const control = createCopyControl({ fetchText, showFull: selectTarget });
		document.body.append(control.button, control.notice);
		// when
		control.button.click();
		await vi.advanceTimersByTimeAsync(0);
		// then
		expect(control.button.textContent).toBe("Copy");
		expect(writeText).toHaveBeenCalledWith("y".repeat(500));
		expect(control.notice.textContent).toBe(COPIED_NOTICE);
		expect(control.notice.getAttribute("aria-live")).toBe("polite");
		await vi.advanceTimersByTimeAsync(2100);
		expect(control.notice.textContent).toBe("");
	});

	it("given both copy methods fail when clicked then the selection notice is shown", async () => {
		// given
		setClipboard(undefined);
		setExec(false);
		const control = createCopyControl({ fetchText: () => Promise.resolve("abc"), showFull: selectTarget });
		document.body.append(control.button, control.notice);
		// when
		control.button.click();
		await vi.advanceTimersByTimeAsync(0);
		// then
		expect(control.notice.textContent).toBe(COPY_SELECTED_NOTICE);
		expect(COPY_SELECTED_NOTICE).toBe("Could not copy. The text is selected: press Ctrl+C (Cmd+C on Mac).");
	});
});
