import type { TransferItem } from "./types.ts";

export type MessageSendResult = { status: "added" | "skipped_duplicate"; id: string; name: string };

export type MessageSendErrorKind = "empty" | "invalid" | "ended" | "uploads_disabled" | "network";

export class MessageSendError extends Error {
	readonly kind: MessageSendErrorKind;

	constructor(kind: MessageSendErrorKind) {
		super(kind);
		this.name = "MessageSendError";
		this.kind = kind;
	}
}

export const MSG_EMPTY = "Write something first.";
export const MSG_INVALID = "This text can’t be shared.";
export const MSG_DUPLICATE = "Already in this session. Not added again.";
export const MSG_NETWORK = "Could not send. Check the connection and try again.";
export const MSG_ENDED = "The transfer session ended.";

export interface TextRowParts {
	name: string;
	origin: string;
	preview: string;
}

/** The three lines of a text row: display name, origin label, and the preview (ellipsis only when truncated). */
export function textRowParts(item: TransferItem): TextRowParts {
	return {
		name: item.name || "",
		origin: "from " + (item.origin_label || (item.origin === "pc" ? "PC" : "Phone")),
		preview: (item.preview ?? "") + (item.truncated ? "…" : ""),
	};
}

function isForbiddenControl(code: number): boolean {
	if (code === 9 || code === 10 || code === 13) {
		return false;
	}
	return code <= 0x1f || (code >= 0x7f && code <= 0x9f);
}

/** First problem with a draft, or null when it can be sent (mirrors the server's checks). */
export function draftProblem(text: string): string | null {
	if (text.trim() === "") {
		return MSG_EMPTY;
	}
	for (let i = 0; i < text.length; i++) {
		if (isForbiddenControl(text.charCodeAt(i))) {
			return MSG_INVALID;
		}
	}
	return null;
}

/** Map a failed add-text response (HTTP status plus FastAPI `detail`) to a MessageSendError. */
export function sendErrorFor(status: number, detail: unknown): MessageSendError {
	if (status === 403 && detail === "transfer session ended") {
		return new MessageSendError("ended");
	}
	if (status === 403 && detail === "uploads_disabled") {
		return new MessageSendError("uploads_disabled");
	}
	if (status === 400 && detail === "text required") {
		return new MessageSendError("empty");
	}
	if (status === 400 && detail === "invalid text") {
		return new MessageSendError("invalid");
	}
	return new MessageSendError("network");
}

export interface MessageDialogOptions {
	send(text: string): Promise<MessageSendResult>;
	onClosed?(message?: string): void;
	/** Called after the dialog closed because the text was already in the session. */
	onDuplicate?(message: string): void;
	/** Called after the dialog closed because the PC turned uploads off (the message was not added). */
	onUploadsDisabled?(): void;
}

let closeCurrent: ((message?: string) => void) | null = null;

/** Close the open message dialog (if any), passing `message` to its `onClosed`. Returns whether one was open. */
export function closeMessageDialog(message?: string): boolean {
	if (!closeCurrent) {
		return false;
	}
	closeCurrent(message);
	return true;
}

const BACKDROP_CSS =
	"position:fixed;inset:0;z-index:1000;display:flex;align-items:center;justify-content:center;padding:1rem;background:rgba(0,0,0,0.55);";
const PANEL_CSS =
	"box-sizing:border-box;width:100%;max-width:28rem;padding:1rem;border-radius:12px;background:var(--surface,#fff);color:var(--text,#111);border:1px solid var(--border,#ccc);font-family:inherit;";
const BOX_CSS =
	"box-sizing:border-box;display:block;width:100%;min-height:9rem;margin:0.6rem 0 0;padding:0.6rem;font:inherit;resize:vertical;border-radius:8px;border:1px solid var(--border,#ccc);background:var(--surface2,#fff);color:inherit;";
const ROW_CSS = "display:flex;gap:0.5rem;justify-content:flex-end;margin-top:0.75rem;";

/** Modal "write a message" dialog. All text is set with textContent. */
export function openMessageDialog(options: MessageDialogOptions): void {
	closeMessageDialog();
	const backdrop = document.createElement("div");
	backdrop.style.cssText = BACKDROP_CSS;
	const panel = document.createElement("div");
	panel.setAttribute("role", "dialog");
	panel.setAttribute("aria-modal", "true");
	panel.setAttribute("aria-label", "Write a message");
	panel.style.cssText = PANEL_CSS;
	const title = document.createElement("p");
	title.style.cssText = "margin:0;font-weight:700;";
	title.textContent = "Write a message";
	const box = document.createElement("textarea");
	box.style.cssText = BOX_CSS;
	box.setAttribute("aria-label", "Message text");
	const note = document.createElement("p");
	note.setAttribute("role", "status");
	note.setAttribute("aria-live", "polite");
	note.style.cssText = "margin:0.5rem 0 0;min-height:1.25rem;font-size:0.85rem;color:var(--muted,#666);";
	const row = document.createElement("div");
	row.style.cssText = ROW_CSS;
	const cancel = document.createElement("button");
	cancel.type = "button";
	cancel.className = "btn btn-secondary";
	cancel.textContent = "Cancel";
	const sendButton = document.createElement("button");
	sendButton.type = "button";
	sendButton.className = "btn btn-primary";
	sendButton.textContent = "Send";
	row.append(cancel, sendButton);
	panel.append(title, box, note, row);
	backdrop.appendChild(panel);
	document.body.appendChild(backdrop);

	let sending = false;
	const close = (message?: string): void => {
		document.removeEventListener("keydown", onKey);
		backdrop.remove();
		if (closeCurrent === close) {
			closeCurrent = null;
		}
		if (message !== undefined) {
			options.onClosed?.(message);
		}
	};
	const onKey = (ev: KeyboardEvent): void => {
		if (ev.key === "Escape") {
			close();
		}
	};
	document.addEventListener("keydown", onKey);
	closeCurrent = close;

	const submit = async (): Promise<void> => {
		if (sending) {
			return;
		}
		const text = box.value;
		const problem = draftProblem(text);
		if (problem) {
			note.textContent = problem;
			return;
		}
		sending = true;
		sendButton.disabled = true;
		note.textContent = "";
		try {
			const result = await options.send(text);
			if (result.status === "skipped_duplicate") {
				close();
				options.onDuplicate?.(MSG_DUPLICATE);
				return;
			}
			close();
		} catch (err) {
			const kind = err instanceof MessageSendError ? err.kind : "network";
			if (kind === "ended") {
				close(MSG_ENDED);
				return;
			}
			if (kind === "uploads_disabled") {
				close();
				options.onUploadsDisabled?.();
				return;
			}
			note.textContent = kind === "empty" ? MSG_EMPTY : kind === "invalid" ? MSG_INVALID : MSG_NETWORK;
			sending = false;
			sendButton.disabled = false;
		}
	};
	sendButton.addEventListener("click", () => {
		void submit();
	});
	cancel.addEventListener("click", () => close());
	box.focus();
}
