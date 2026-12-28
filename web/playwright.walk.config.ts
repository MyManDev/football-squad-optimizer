import { defineConfig, devices } from "@playwright/test";

/**
 * The walk of other leagues on the live site after a production deploy (`e2e/site-walk.spec.ts`),
 * run by `.github/workflows/site-walk.yml` and by hand:
 *
 *     LIVE_BASE_URL=https://squadopt.mymandev.com npx playwright test --config playwright.walk.config.ts
 *
 * Unlike `playwright.live.config.ts` it runs in CI, whose log is public: nothing it prints names a
 * member or a league, and it keeps no trace, screenshot or video, which could.
 */

const baseURL = process.env.LIVE_BASE_URL;
if (!baseURL) throw new Error("Set LIVE_BASE_URL to the site the walk reads.");
if (!/^https?:$/.test(new URL(baseURL).protocol)) throw new Error("LIVE_BASE_URL must be HTTP(S).");

export default defineConfig({
  testDir: "./e2e",
  testMatch: "site-walk.spec.ts",
  // One member per league, read before any page and handed to the workers.
  globalSetup: "./e2e/siteWalk.setup.ts",
  timeout: 90_000,
  globalTimeout: 35 * 60_000,
  // One page at a time, with a pause between pages (`PAUSE_MS`): the zone answers more than 50
  // reads in 10 seconds with 429, and a page of a forwarded league reads about 20.
  workers: 1,
  // A second look, so that one slow answer of the game's is not an alarm.
  retries: 1,
  reporter: process.env.CI
    ? [["line"], ["json", { outputFile: "test-results/site-walk.json" }]]
    : "list",
  use: {
    baseURL,
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  projects: [
    {
      name: "walk-desktop-tr",
      metadata: { language: "tr" },
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 720 },
        locale: "tr-TR",
      },
    },
    {
      name: "walk-phone-en",
      metadata: { language: "en" },
      use: { ...devices["Desktop Chrome"], viewport: { width: 360, height: 800 }, locale: "en-GB" },
    },
  ],
});
