/**
 * The collapsed "Settings" disclosure around the Transfers settings card (SDD-004). The `<details>` wraps the card in
 * `index.html` (the card's own innerHTML is rebuilt by `mountTransferSaveSettings`), so this module only toggles it.
 */

function details(): HTMLDetailsElement | null {
	return document.getElementById("transfer-settings-details") as HTMLDetailsElement | null;
}

/** Show the Settings line once the first snapshot with save settings has arrived (S6). */
export function showTransferSettingsDisclosure(): void {
	const el = details();
	if (el) {
		el.hidden = false;
	}
}

/** Open the section, for example so a save problem banner is seen (S5, F1). No-op when the markup is missing. */
export function openTransferSettings(): void {
	const el = details();
	if (el) {
		el.open = true;
	}
}

/** Close the section when the shell drops `.active` from the Transfers view, so the next visit starts closed (S3). */
export function bindTransferSettingsDisclosure(): void {
	const view = document.getElementById("view-transfers");
	if (!view) {
		return;
	}
	new MutationObserver(() => {
		if (!view.classList.contains("active")) {
			const el = details();
			if (el) {
				el.open = false;
			}
		}
	}).observe(view, { attributes: true, attributeFilter: ["class"] });
}
