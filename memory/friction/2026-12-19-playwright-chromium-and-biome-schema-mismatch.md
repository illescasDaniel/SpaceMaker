---
date: 2026-12-19
area: tooling
severity: blocking
status: fixed (local Playwright browser install; biome.json schema 2.6.8)
---

**Call:** `npm run test:ui` and `npm run check`
**Expected:** Playwright suite and the web gate run.
**Got:** Playwright 1.65.2 wants `chromium_headless_shell-1255`, only 1260 is in `~/.cache/ms-playwright`, so every test fails at launch. `biome check .` fails on `biome.json:2:13 deserialize` (schema 2.5.14, CLI 2.6.8), and `&&` then skips tsc and vitest.
**Workaround:** A temporary Playwright config outside the repo that extends `web/e2e/playwright.config.ts` with `use.launchOptions.executablePath` set to the 1260 headless shell (63 of 63 pass). Run `tsc` and `npm run test:web` separately.
**Idea:** `npx playwright install chromium` (downloads) and update the `$schema` in `biome.json` to the installed CLI version (`biome migrate`).

**Fixed (2026-12-19):** `npx playwright install chromium-headless-shell` added build 1255; `npx biome migrate --write` moved `biome.json` to schema 2.6.8. `npm run check` (362 tests) and `npm run test:ui` (63 tests) pass with the repo config.
