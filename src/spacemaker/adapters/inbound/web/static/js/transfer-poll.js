/** Keeps the desktop Transfers rows true to the PC's files (SDD-003 S9): a file that was moved shows up by itself. */
/** How often the open Transfers page re-reads the session while it holds a PC item. */
export const TRANSFER_POLL_MS = 5000;
/** Whether the session has an item shared from this PC (the only rows whose file can go away). */
export function hasPcItem(snapshot) {
	const session = snapshot?.transfers_session;
	return !!session?.active && (session.items ?? []).some((item) => item.origin === "pc");
}
export function startTransferPoll(deps, intervalMs = TRANSFER_POLL_MS) {
	let inFlight = null;
	let again = false;
	async function readOnce() {
		try {
			const next = await deps.fetchSnapshot();
			// Equal payload: keep the DOM as it is (no list rebuild, no flicker).
			if (JSON.stringify(next) !== JSON.stringify(deps.current())) {
				deps.apply(next);
			}
		} catch {
			// Offline or a restart: the next tick tries again.
		}
	}
	function refreshNow() {
		if (inFlight) {
			again = true;
			return inFlight;
		}
		inFlight = (async () => {
			do {
				again = false;
				await readOnce();
			} while (again);
		})().finally(() => {
			inFlight = null;
		});
		return inFlight;
	}
	const timer = setInterval(() => {
		if (!inFlight && deps.shouldPoll()) {
			void refreshNow();
		}
	}, intervalMs);
	return {
		refreshNow,
		stop: () => clearInterval(timer),
	};
}
