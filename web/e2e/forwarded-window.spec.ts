import { expect, test, type Page } from "@playwright/test";

import horizons from "../src/fixtures/device-plan/horizons.json" with { type: "json" };
import { MESSAGES } from "../src/i18n/messages";
import { BUNDLE, CAPTURE, ENTRY, PUBLISHED, serveSite, TABLE } from "./forwardedSite";

// A team of a league the site does not publish has the three- and five-week plans too (the
// owner's decision of 31 December 2026): its entry names the windows the calendar covers, the
// page reads the capture's weeks beside the table, and the member's own device solves them
// with the real worker and solver. No service is asked: there is none for such a team.
const copy = MESSAGES.tr.leagueMembers;

/** The capture's weeks: the table's own players in each of five weeks, at the fixture's rules. */
const WEEKS = {
  contract_version: "league_device_horizon_v1",
  windows: [3, 5],
  source_snapshot_id: CAPTURE,
  rules: horizons.document.horizon.rules,
  weeks: Array.from({ length: 5 }, (_, week) => ({
    gameweek: TABLE.gameweek + week,
    discount_weight: horizons.document.horizon.rules.objective_weight_scale,
    players: TABLE.players.map((player) => ({
      id: player.id,
      buy_tenths: player.buy_tenths,
      expected_points: player.expected_points,
      coefficients: player.coefficients,
    })),
  })),
};

/** The forwarded site with a calendar that states `stated` gameweeks from the table's on. */
async function serve(page: Page, stated: number, weeks: "published" | "missing") {
  await serveSite(page, "up");
  await page.route("**/data/fixtures.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        contract_version: "fixtures_v1",
        generated_at_utc: "2026-10-16T08:00:00Z",
        source_kind: "live",
        payload: {
          season: TABLE.season,
          source_snapshot_id: CAPTURE,
          captured_at_utc: "2026-10-16T06:00:00Z",
          current_gameweek: PUBLISHED.gameweek,
          unscheduled_count: 0,
          gameweeks: [
            ...new Set([
              PUBLISHED.gameweek,
              ...Array.from({ length: stated }, (_, week) => TABLE.gameweek + week),
            ]),
          ].map((gameweek) => ({
            gameweek,
            deadline_utc: "2999-01-01T00:00:00Z",
            fixtures: [],
          })),
        },
      }),
    }),
  );
  const asked: string[] = [];
  await page.route(/\/data\/device\/[^/]+\/horizon\.json(?:\?.*)?$/, (route) => {
    asked.push(new URL(route.request().url()).pathname);
    return weeks === "missing"
      ? route.fulfill({ status: 404, body: "" })
      : route.fulfill({
          json: {
            contract_version: "provisional_league_ui_v1",
            generated_at_utc: "2026-10-16T08:00:00Z",
            source_kind: "live",
            payload: WEEKS,
          },
        });
  });
  const service: string[] = [];
  await page.route("**/api/v1/leagues/**", (route) => {
    service.push(new URL(route.request().url()).pathname);
    return route.fulfill({ status: 404, body: "" });
  });
  return { asked, service };
}

for (const window of [3, 5] as const) {
  test(`a team opened by its ID has its ${window}-week plan solved on the device`, async ({
    page,
  }) => {
    const { asked } = await serve(page, 5, "published");
    await page.goto(`/entry/${ENTRY}?mode=saf-puan&window=${window}`);
    await expect(page.getByRole("heading", { level: 1, name: BUNDLE.entry.name })).toBeVisible();
    await page.locator("[data-device-compute]").click();
    await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 90_000 });
    expect(asked).toEqual([`/data/device/${CAPTURE}/horizon.json`]);
    await expect(
      page.getByRole("region", { name: `${window} haftalık pencere`, exact: true }),
    ).toBeVisible();
  });
}

test("a calendar that states three weeks offers three and not five", async ({ page }) => {
  await serve(page, 3, "published");
  await page.goto(`/entry/${ENTRY}?mode=saf-puan&window=5`);
  await expect(page.getByRole("heading", { level: 1, name: BUNDLE.entry.name })).toBeVisible();
  // Five weeks are not this team's to ask for; the page falls back to what it offers.
  await expect(page.getByRole("region", { name: "5 haftalık pencere", exact: true })).toHaveCount(
    0,
  );
  await page.goto(`/entry/${ENTRY}?mode=saf-puan&window=3`);
  await page.locator("[data-device-compute]").click();
  await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("region", { name: "3 haftalık pencere", exact: true })).toBeVisible();
});

test("a capture without its weeks leaves the longer plan unsolved and says so", async ({
  page,
}) => {
  const { asked } = await serve(page, 5, "missing");
  await page.goto(`/entry/${ENTRY}?mode=saf-puan&window=3`);
  await expect(page.getByRole("heading", { level: 1, name: BUNDLE.entry.name })).toBeVisible();
  await page.locator("[data-device-compute]").click();
  await expect(page.locator("[data-device-state='unpublished']")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-device-state='unpublished']")).toHaveText(copy.deviceFailed);
  expect(asked).toEqual([`/data/device/${CAPTURE}/horizon.json`]);
  await expect(page.getByRole("region", { name: "3 haftalık pencere", exact: true })).toHaveCount(
    0,
  );
});
