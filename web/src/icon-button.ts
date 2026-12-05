/**
 * Make `button` icon-only: a Font Awesome glyph (`fa-solid <icon>`), with `label` as the accessible name and tooltip.
 * Styling for `.icon-btn` lives in the desktop and phone stylesheets.
 */
export function setIconButton(button: HTMLElement, icon: string, label: string): void {
	button.classList.add("icon-btn");
	button.setAttribute("aria-label", label);
	button.title = label;
	const glyph = document.createElement("i");
	glyph.className = `fa-solid ${icon}`;
	glyph.setAttribute("aria-hidden", "true");
	button.replaceChildren(glyph);
}
