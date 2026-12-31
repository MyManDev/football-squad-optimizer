import { expect, test, type Page, type Route } from "@playwright/test";

import horizons from "../src/fixtures/device-plan/horizons-chip.json" with { type: "json" };
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";

// A three- or five-week plan with a chip played in its first week, on the member's own device
// (the owner's decision of 31 December 2026): the page solves the window in the worker and
// draws it with the chip named week by week. The service is not asked.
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

for (const [window, chip] of [
  [3, "bboost"],
  [5, "freehit"],
] as const) {
  test(`solves the ${window}-week plan with ${chip} on the device`, async ({ page }) => {
    const posted = await publish(page);
    // Two windows whose moves are unique, so the fixture states the plan's moves.
    const reference = member.reference[`${window}:${chip}`].presentation;
    await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=${window}&chip=${chip}`);
    await page.getByRole("button", { name: copy.computeButton, exact: true }).click();
    await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 120_000 });
    expect(posted).toEqual([]);
    // The chip is the plan's this week, and the weeks after it play none.
    const strategy = page.getByTestId("chip-strategy");
    await expect(strategy).toBeVisible();
    await expect(strategy).toContainText(copy.chipNames[chip]!);
    await expect(strategy).toContainText(copy.chipStrategy.hold);
    const plan = page.getByRole("region", { name: `${window} haftalık pencere`, exact: true });
    await expect(plan).toBeVisible();
    const bought = reference.moves[0]!.player_in.player_id;
    await expect(plan).toContainText(
      table.players.find((player) => player.id === bought)!.short_name,
    );
    expect(new URL(page.url()).searchParams.get("chip")).toBe(chip);
  });
}
