import { expect, test, type Page, type Route } from "@playwright/test";

import horizons from "../src/fixtures/device-plan/horizons.json" with { type: "json" };
import { mockEntryAdviceEnvelope, mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";

// A member's three- and five-week plans on the member's own device (the owner's decision of
// 18 December 2026): the page reads the capture's weeks beside its table, solves them in the
// worker with the wasm solver, and draws the window's plan. Where the device cannot (no weeks,
// or past its ceiling) the service is asked at once, without a second press.
const ENTRY = 35249001;
const { horizon, ...table } = horizons.document;
const capture = table.source_snapshot_id;
const member = horizons.members[0]!;
const squad = mockEntrySquadEnvelopes[ENTRY]!;
const copy = MESSAGES.tr.leagueMembers;

async function publish(page: Page, weeks: "published" | "missing") {
  await installLeagueMocks(page);
  await page.route(/\/data\/league\/entries\/35249001\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        ...squad,
        payload: { ...squad.payload, source_snapshot_id: capture, device_plan: member.entry },
      },
    }),
  );
  await page.route(/\/data\/league\/device-plan\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        contract_version: "provisional_league_ui_v1",
        generated_at_utc: "2026-10-03T00:00:00Z",
        source_kind: "live",
        payload: { ...table, league_id: squad.payload.league_id },
      },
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
            generated_at_utc: "2026-10-03T00:00:00Z",
            source_kind: "live",
            payload: { ...horizon, source_snapshot_id: capture },
          },
        });
  });
  return asked;
}

/** The service, answering its capabilities and a computation; counts what is asked of it. */
async function service(page: Page, window: 3 | 5) {
  const answer = mockEntryAdviceEnvelope(ENTRY, "saf-puan", window);
  answer.payload = { ...answer.payload, source_snapshot_id: capture };
  const posted: unknown[] = [];
  await page.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const headers = {
      "access-control-allow-origin": new URL(page.url()).origin,
      "access-control-allow-methods": "GET, POST, OPTIONS",
      "access-control-allow-headers": "content-type, idempotency-key",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (request.method() === "POST") posted.push(request.postDataJSON());
    const body = request.url().endsWith("/capabilities")
      ? {
          contract_version: "league_capabilities_v1",
          league_id: squad.payload.league_id,
          season: squad.payload.season,
          gameweek: squad.payload.gameweek,
          capture_snapshot_id: capture,
          strategies: { "saf-puan": { windows: [1, 3, 5], requires_rival: false } },
          models: ["current"],
          top100: { available: false, weights: [0] },
          managers_word: { available: false },
        }
      : answer;
    return route.fulfill({ json: body, headers });
  });
  return posted;
}

for (const window of [3, 5] as const) {
  test(`solves the ${window}-week plan on the device and draws it`, async ({ page }) => {
    const asked = await publish(page, "published");
    const posted = await service(page, window);
    await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=${window}`);
    await page.getByRole("button", { name: copy.computeButton, exact: true }).click();
    await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 90_000 });
    expect(asked).toEqual([`/data/device/${capture}/horizon.json`]);
    expect(posted).toEqual([]);
    await expect(
      page.getByRole("region", { name: `${window} haftalık pencere`, exact: true }),
    ).toBeVisible();
  });
}

test("asks the service at once where the capture published no weeks", async ({ page }) => {
  test.skip(!process.env.VITE_ADVICE_API_ORIGIN, "API build required");
  const asked = await publish(page, "missing");
  const posted = await service(page, 3);
  await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=3`);
  await page.getByRole("button", { name: copy.computeButton, exact: true }).click();
  // One press: the device looks for the weeks, finds none, and the service is asked at once.
  await expect.poll(() => posted.length, { timeout: 30_000 }).toBe(1);
  expect(asked).toEqual([`/data/device/${capture}/horizon.json`]);
  expect(posted[0]).toMatchObject({ strategy: "saf-puan", window: 3 });
  await expect(page.getByRole("region", { name: "3 haftalık pencere", exact: true })).toBeVisible();
  expect(posted).toHaveLength(1);
  // A further press stays with the service: the device, which ended without a plan, is not
  // tried again for this selection.
  await page.getByRole("button", { name: copy.computeButton, exact: true }).click();
  await expect.poll(() => posted.length).toBe(2);
  expect(asked).toHaveLength(1);
});
