import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { hasPcItem, startTransferPoll, TRANSFER_POLL_MS, type TransferPoller } from "../src/transfer-poll.ts";
import type { AppSnapshot } from "../src/types.ts";

function snapshot(...origins: string[]): AppSnapshot {
	return {
		transfers_session: {
			active: true,
			items: origins.map((origin, n) => ({ id: `i${n}`, name: `f${n}`, origin })),
		},
	} as unknown as AppSnapshot;
}

interface Harness {
	poller: TransferPoller;
	fetchSnapshot: ReturnType<typeof vi.fn>;
	apply: ReturnType<typeof vi.fn>;
	visible: { value: boolean };
	current: { value: AppSnapshot | null };
}

function start(next: () => Promise<AppSnapshot>, shown: AppSnapshot | null = snapshot("pc")): Harness {
	const visible = { value: true };
	const current = { value: shown };
	const fetchSnapshot = vi.fn(next);
	const apply = vi.fn((s: AppSnapshot) => {
		current.value = s;
	});
	const poller = startTransferPoll({
		shouldPoll: () => visible.value && hasPcItem(current.value),
		fetchSnapshot,
		current: () => current.value,
		apply,
	});
	return { poller, fetchSnapshot, apply, visible, current };
}

describe("transfer poll", () => {
	beforeEach(() => {
		vi.useFakeTimers();
	});
	afterEach(() => {
		vi.useRealTimers();
	});

	it("given a PC item when 5 s pass then the snapshot is fetched and a changed one is applied", async () => {
		// given
		const changed = snapshot("pc", "phone");
		const h = start(() => Promise.resolve(changed));
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS);
		// then
		expect(TRANSFER_POLL_MS).toBe(5000);
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(1);
		expect(h.apply).toHaveBeenCalledWith(changed);
		h.poller.stop();
	});

	it("given an equal payload when polled then nothing is applied", async () => {
		// given
		const h = start(() => Promise.resolve(snapshot("pc")));
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS * 2);
		// then
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(2);
		expect(h.apply).not.toHaveBeenCalled();
		h.poller.stop();
	});

	it("given the view is hidden when 5 s pass then nothing is fetched", async () => {
		// given
		const h = start(() => Promise.resolve(snapshot("pc", "pc")));
		h.visible.value = false;
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS * 3);
		// then
		expect(h.fetchSnapshot).not.toHaveBeenCalled();
		h.poller.stop();
	});

	it("given only phone items when 5 s pass then nothing is fetched", async () => {
		// given
		const h = start(() => Promise.resolve(snapshot("phone")), snapshot("phone"));
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS);
		// then
		expect(h.fetchSnapshot).not.toHaveBeenCalled();
		h.poller.stop();
	});

	it("given a slow request when the next tick comes then no second request overlaps", async () => {
		// given
		let finish: (s: AppSnapshot) => void = () => {};
		const h = start(() => new Promise<AppSnapshot>((resolve) => (finish = resolve)));
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS * 3);
		// then
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(1);
		finish(snapshot("pc"));
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS);
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(2);
		h.poller.stop();
	});

	it("given a failing request when polled then the next tick still polls", async () => {
		// given
		const h = start(() => Promise.reject(new Error("offline")));
		// when
		await vi.advanceTimersByTimeAsync(TRANSFER_POLL_MS * 2);
		// then
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(2);
		expect(h.apply).not.toHaveBeenCalled();
		h.poller.stop();
	});

	it("given refreshNow when the view is hidden then it still fetches and applies", async () => {
		// given
		const changed = snapshot("pc", "pc");
		const h = start(() => Promise.resolve(changed));
		h.visible.value = false;
		// when
		await h.poller.refreshNow();
		// then
		expect(h.apply).toHaveBeenCalledWith(changed);
		h.poller.stop();
	});

	it("given refreshNow during a request when it finishes then a fresh request follows", async () => {
		// given
		const finish: Array<(s: AppSnapshot) => void> = [];
		const h = start(() => new Promise<AppSnapshot>((resolve) => finish.push(resolve)));
		const first = h.poller.refreshNow();
		// when
		const second = h.poller.refreshNow();
		finish[0]?.(snapshot("pc"));
		await vi.advanceTimersByTimeAsync(0);
		finish[1]?.(snapshot("pc", "pc"));
		await Promise.all([first, second]);
		// then
		expect(h.fetchSnapshot).toHaveBeenCalledTimes(2);
		expect(h.apply).toHaveBeenCalledTimes(1);
		h.poller.stop();
	});

	it("given hasPcItem when the session has a PC item then true, else false", () => {
		expect(hasPcItem(snapshot("phone", "pc"))).toBe(true);
		expect(hasPcItem(snapshot("phone"))).toBe(false);
		expect(hasPcItem(null)).toBe(false);
		expect(hasPcItem({} as AppSnapshot)).toBe(false);
	});
});
