import { expect, test, type Page, type Route } from "@playwright/test";

import horizons from "../src/fixtures/device-plan/horizons-top100.json" with { type: "json" };
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";

// A three- or five-week plan under a Top 100 weight on the member's own device (the owner's
// decision of 31 December 2026): where the member block says the capture's weeks state the
// weighted points, the page solves the member's own window and the weighted one in the worker
// and draws the weighted plan with its price. The service is not asked.
const ENTRY = 35249001;
const { horizon, ...table } = horizons.document;
const capture = table.source_snapshot_id;
const member = horizons.members[1]!;
const squad = mockEntrySquadEnvelopes[ENTRY]!;
const copy = MESSAGES.tr.leagueMembers;

async function publish(page: Page) {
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
  await page.route(/\/data\/device\/[^/]+\/horizon\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        contract_version: "provisional_league_ui_v1",
        generated_at_utc: "2026-10-03T00:00:00Z",
        source_kind: "live",
        payload: { ...horizon, source_snapshot_id: capture },
      },
    }),
  );
  const posted: unknown[] = [];
  await page.route("**/api/v1/**", async (route: Route) => {
    if (route.request().method() === "POST") posted.push(route.request().postDataJSON());
    return route.fulfill({ status: 404, body: "" });
  });
  return posted;
}

for (const window of [3, 5] as const) {
  test(`solves the ${window}-week plan under a Top 100 weight on the device`, async ({ page }) => {
    const posted = await publish(page);
    const reference = member.reference[`${window}:50`].presentation;
    await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=${window}&top100=50`);
    await page.getByRole("button", { name: copy.computeButton, exact: true }).click();
    await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 120_000 });
    expect(posted).toEqual([]);
    // The plan drawn is the weighted one: its first week buys the player the weight favours.
    const plan = page.getByRole("region", { name: `${window} haftalık pencere`, exact: true });
    await expect(plan).toBeVisible();
    const bought = reference.moves[0]!.player_in.player_id;
    await expect(plan).toContainText(
      table.players.find((player) => player.id === bought)!.short_name,
    );
    expect(new URL(page.url()).searchParams.get("top100")).toBe("50");
  });
}
