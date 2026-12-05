import { defineConfig } from "@playwright/test";
import { ORIGIN } from "./mock-backend.ts";

/** UI tests: the real desktop page with the backend mocked in the browser (see mock-backend.ts). Run `npm run test:ui`. */
export default defineConfig({
	testDir: ".",
	testMatch: "**/*.spec.ts",
	fullyParallel: true,
	reporter: [["list"]],
	outputDir: "../../test-results/playwright",
	use: {
		baseURL: ORIGIN,
		viewport: { width: 1280, height: 900 },
		trace: "retain-on-failure",
	},
	projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
