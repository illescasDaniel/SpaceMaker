import { closeInfoPanel } from "./info-panels.ts";

/**
 * Transfers-only dismissal for its shared `.info-btn` popover (toggle and Escape come from `bindInfoPanels`):
 * a click outside it, or leaving the view, closes it. Kept local because other screens' panels stay open on outside clicks.
 */
export function bindTransferInfo(): void {
	const button = document.getElementById("btn-transfer-info");
	const panel = document.getElementById("transfer-session-info");
	const view = document.getElementById("view-transfers");
	if (!button || !panel) {
		return;
	}
	document.addEventListener("click", (ev) => {
		const target = ev.target as Node;
		if (panel.classList.contains("visible") && !panel.contains(target) && !button.contains(target)) {
			closeInfoPanel(button);
		}
	});
	if (view) {
		// Leaving the Transfers view (the shell drops `.active`) closes the popover.
		new MutationObserver(() => {
			if (!view.classList.contains("active")) {
				closeInfoPanel(button);
			}
		}).observe(view, { attributes: true, attributeFilter: ["class"] });
	}
}
