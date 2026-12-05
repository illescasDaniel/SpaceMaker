export const COPIED_NOTICE = "Copied.";
export const COPY_SELECTED_NOTICE = "Could not copy. The text is selected: press Ctrl+C (Cmd+C on Mac).";
export const COPY_FAILED_NOTICE = "Could not load the full text.";

const NOTICE_MS = 2000;

export type CopyOutcome = "copied" | "selected";

function copyWithTextarea(text: string): boolean {
	const area = document.createElement("textarea");
	area.value = text;
	area.setAttribute("readonly", "");
	area.setAttribute("aria-hidden", "true");
	area.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
	document.body.appendChild(area);
	try {
		area.select();
		return document.execCommand("copy");
	} catch {
		return false;
	} finally {
		area.remove();
	}
}

function selectContents(el: HTMLElement): void {
	const selection = window.getSelection();
	if (!selection) {
		return;
	}
	const range = document.createRange();
	range.selectNodeContents(el);
	selection.removeAllRanges();
	selection.addRange(range);
}

/**
 * Copy `text`: the async clipboard on secure pages, then a hidden textarea with execCommand (plain http),
 * then select the text shown by `showFull` so the user can press Ctrl+C.
 */
export async function copyText(text: string, showFull: (text: string) => HTMLElement | null): Promise<CopyOutcome> {
	if (window.isSecureContext && typeof navigator.clipboard?.writeText === "function") {
		try {
			await navigator.clipboard.writeText(text);
			return "copied";
		} catch {
			// fall through to execCommand
		}
	}
	if (copyWithTextarea(text)) {
		return "copied";
	}
	const target = showFull(text);
	if (target) {
		selectContents(target);
	}
	return "selected";
}

export interface CopyControlOptions {
	/** Resolve the FULL text of the message (never the preview). */
	fetchText(): Promise<string>;
	/** Show the full text in the row and return the element holding it, for the selection fallback. */
	showFull(text: string): HTMLElement | null;
}

export interface CopyControl {
	button: HTMLButtonElement;
	notice: HTMLElement;
}

/** A Copy button plus an aria-live notice that shows the result for about two seconds. */
export function createCopyControl(options: CopyControlOptions): CopyControl {
	const button = document.createElement("button");
	button.type = "button";
	button.textContent = "Copy";
	const notice = document.createElement("span");
	notice.setAttribute("role", "status");
	notice.setAttribute("aria-live", "polite");
	let timer: ReturnType<typeof setTimeout> | undefined;
	const show = (message: string, ms: number | null): void => {
		if (timer !== undefined) {
			clearTimeout(timer);
		}
		notice.textContent = message;
		if (ms !== null) {
			timer = setTimeout(() => {
				notice.textContent = "";
			}, ms);
		}
	};
	button.addEventListener("click", () => {
		void (async () => {
			try {
				const text = await options.fetchText();
				const outcome = await copyText(text, options.showFull);
				// the selection hint stays until the next click; "Copied." clears itself
				show(outcome === "copied" ? COPIED_NOTICE : COPY_SELECTED_NOTICE, outcome === "copied" ? NOTICE_MS : null);
			} catch {
				show(COPY_FAILED_NOTICE, NOTICE_MS);
			}
		})();
	});
	return { button, notice };
}
