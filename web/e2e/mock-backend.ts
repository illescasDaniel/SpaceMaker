import { readFile } from "node:fs/promises";
import path from "node:path";
import type { Page, Route } from "@playwright/test";

/** Origin the pages are served from. Nothing listens there: every request is answered by `installMockBackend`. */
export const ORIGIN = "http://spacemaker.test";

const STATIC_DIR = path.resolve(__dirname, "../../src/spacemaker/adapters/inbound/web/static");

const CONTENT_TYPES: Record<string, string> = {
	".html": "text/html; charset=utf-8",
	".js": "application/javascript; charset=utf-8",
	".css": "text/css; charset=utf-8",
	".png": "image/png",
	".svg": "image/svg+xml",
	".woff2": "font/woff2",
	".json": "application/json; charset=utf-8",
};

export interface MockBackendOptions {
	/** Transfer session rows, in the order the server lists them. */
	items: Array<Record<string, unknown>>;
	/** Full text of text rows by file id, served by `GET /api/transfer/text`. */
	texts?: Record<string, string>;
	/** Answers for `GET`/`POST` API paths other than the transfer session (defaults to `{}`). */
	api?: Record<string, unknown>;
}

export interface MockBackend {
	/** Every API call the page made, as `METHOD /path`. */
	calls: string[];
	/** API calls that had no mock answer. A test should fail if this is not empty. */
	unmocked: string[];
}

/** A transfers-module snapshot as `/ws` sends it (`type: "state"`). */
export function transferSnapshot(items: Array<Record<string, unknown>>): Record<string, unknown> {
	return {
		ui_mode: "advanced",
		active_module: "transfers",
		transfers_session: { active: true, items },
	};
}

/**
 * Serve the real desktop UI (`static/index.html` and the built `static/js`) from memory and answer its
 * `/api` calls and `/ws` state from fixtures. Register before `page.goto(ORIGIN + "/")`.
 */
export async function installMockBackend(page: Page, options: MockBackendOptions): Promise<MockBackend> {
	const backend: MockBackend = { calls: [], unmocked: [] };
	const answers: Record<string, unknown> = {
		"GET /api/defaults": { default_library_root: "/home/tester/Pictures" },
		"GET /api/settings": { ...transferSnapshot(options.items), library_root: "/home/tester/Pictures" },
		"GET /api/network-passcode": { passcode: "123456" },
		"GET /api/server-info": {
			host: "192.168.1.20",
			port: 8765,
			gallery_url: `${ORIGIN}/gallery`,
			qr_url: "",
			lan_listening: true,
			lan_reachable: true,
			firewall: { backend: null, active: null, port_open: null, lan_connect_ok: null, message: "" },
		},
		"POST /api/module/home": transferSnapshot(options.items),
		...options.api,
	};

	await page.route(`${ORIGIN}/**`, async (route: Route) => {
		const url = new URL(route.request().url());
		if (url.pathname === "/") {
			return fulfillFile(route, "index.html");
		}
		if (url.pathname === "/transfer") {
			return fulfillFile(route, "transfer.html");
		}
		if (url.pathname.startsWith("/static/")) {
			return fulfillFile(route, url.pathname.slice("/static/".length));
		}
		if (url.pathname.endsWith(".svg")) {
			return route.fulfill({ status: 200, contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg"/>' });
		}
		if (url.pathname === "/api/transfer/text") {
			backend.calls.push("GET /api/transfer/text");
			const text = options.texts?.[url.searchParams.get("file_id") ?? ""];
			if (text === undefined) {
				backend.unmocked.push("GET /api/transfer/text");
				return route.fulfill({ status: 404, body: "not found" });
			}
			return route.fulfill({ status: 200, contentType: "text/plain; charset=utf-8", body: text });
		}
		if (url.pathname.startsWith("/api/")) {
			const key = `${route.request().method()} ${url.pathname}`;
			backend.calls.push(key);
			if (!(key in answers)) {
				backend.unmocked.push(key);
				return route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"unmocked"}' });
			}
			return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(answers[key]) });
		}
		return route.fulfill({ status: 404, body: "not found" });
	});

	await page.routeWebSocket(`ws://spacemaker.test/ws`, (ws) => {
		ws.send(JSON.stringify({ type: "state", state: transferSnapshot(options.items) }));
	});

	return backend;
}

async function fulfillFile(route: Route, relativePath: string): Promise<void> {
	const file = path.resolve(STATIC_DIR, relativePath === "" ? "index.html" : relativePath);
	if (!file.startsWith(STATIC_DIR + path.sep) && file !== STATIC_DIR) {
		return route.fulfill({ status: 404, body: "not found" });
	}
	const name = relativePath === "" || relativePath === "index.html" ? "index.html" : relativePath;
	try {
		const body = await readFile(file);
		const type = CONTENT_TYPES[path.extname(name)] ?? "application/octet-stream";
		return route.fulfill({ status: 200, contentType: type, body });
	} catch {
		return route.fulfill({ status: 404, body: "not found" });
	}
}
