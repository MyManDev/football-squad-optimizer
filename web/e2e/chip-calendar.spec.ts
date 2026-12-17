import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { bundleHolding } from "../src/fixtures/forwarder";
import type { FixturesPayload } from "../src/features/fixtures/types";
import { heldChips } from "../src/features/league/chipShape";
import { CHIP_CALENDAR_COPY } from "../src/features/league/chips/chipCalendarCopy";
import { calendarQuery } from "../src/features/league/device/chipCalendar/member";
import type { DevicePlanDocument } from "../src/features/league/device/types";
import type { EntrySquad } from "../src/features/league/types";
import { MESSAGES } from "../src/i18n/messages";
import { shippedDevicePlanLines } from "../src/testSupport/shippedDevicePlanTables";
import { PUBLIC_ROOT, shippedTrees } from "../src/testSupport/shippedTrees";
import { atRest } from "./atRest";
import { dismissOpening } from "./dismissOpening";
import { claimMember, shippedClaim } from "./identity";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

// The chip calendar in a real browser, on the tree the site ships: the weeks' squads solved in
// the device's worker, a week named for every chip still held, and a chip moved by its arrows.
// Then the calendar's own address, as a visitor with no league: a team number and that team's
// calendar, from a mocked forwarder and the shipped table. Nothing leaves the site's origin.

const COPY = CHIP_CALENDAR_COPY.tr;
/** Late in a half a league may have no chip left, and early in one its weeks reach too far. */
const NOTHING_TO_PLACE = "no member has a chip to place within the calendar's reach";
const read = <T>(path: string): T => JSON.parse(readFileSync(path, "utf-8")) as T;

const tree = shippedTrees()[0]!;
const fixtures = read<{ payload: FixturesPayload }>(
  join(PUBLIC_ROOT, "data", "fixtures.json"),
).payload;
const squads = readdirSync(join(tree.root, "entries"))
  .filter((name) => /^\d+\.json$/.test(name))
  .map((name) => read<{ payload: EntrySquad }>(join(tree.root, "entries", name)).payload)
  .filter((squad) => squad.device_plan && calendarQuery(squad, fixtures) !== null);
/** The member with the most chips to place, and the weeks there are to place them in. */
const squad = squads.sort(
  (a, b) => heldChips(b.chips, b.gameweek)!.length - heldChips(a.chips, a.gameweek)!.length,
)[0];

/** A day before the shipped gameweek's deadline. */
async function whileOpen(page: Page, gameweek: number) {
  const deadline = fixtures.gameweeks.find((week) => week.gameweek === gameweek)!.deadline_utc;
  await page.clock.setFixedTime(new Date(Date.parse(deadline) - 24 * 60 * 60 * 1000));
}

const chipLines = (page: Page) => page.locator("[data-chip-calendar] [data-chip]");
/** The chips of the board with their weeks; a chip with no week left has none. */
const placed = (page: Page) =>
  chipLines(page).evaluateAll((lines) =>
    lines.map((line) => [line.getAttribute("data-chip")!, line.getAttribute("data-gameweek")]),
  );

for (const width of [390, 1280]) {
  test(`every chip held gets a week of its own, and can be moved, at ${width}px`, async ({
    page,
  }) => {
    test.setTimeout(120_000);
    test.skip(squad === undefined, NOTHING_TO_PLACE);
    const chips = heldChips(squad!.chips, squad!.gameweek)!;
    const held = chips.map((chip) => chip.name);
    // Early in a second half a chip can be kept for a week past the ones the device solves.
    const until = Math.min(...chips.map((chip) => chip.lastGameweek));
    const weeks = until - squad!.gameweek + 1;
    await page.setViewportSize({ width, height: 900 });
    await whileOpen(page, squad!.gameweek);
    // Nothing is asked of the service but what it can do, which every page of a build that has
    // one reads as it opens.
    const elsewhere: string[] = [];
    page.on("request", (request) => {
      const url = request.url();
      if (
        !/^(http:\/\/127\.0\.0\.1:4173\/|data:|blob:)/.test(url) &&
        !url.endsWith("/capabilities")
      )
        elsewhere.push(url);
    });
    await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
    await claimMember(page, shippedClaim());
    await page.goto(`/league/${squad!.league_id}/members/${squad!.entry.entry_id}/chips`);
    await dismissOpening(page);
    await expect(chipLines(page)).toHaveCount(held.length, { timeout: 90_000 });

    const suggested = await placed(page);
    expect(suggested.map(([chip]) => chip)).toEqual(held);
    const taken = suggested.flatMap(([, week]) => (week === null ? [] : [Number(week)]));
    expect(taken).toHaveLength(Math.min(held.length, weeks));
    expect(new Set(taken).size).toBe(taken.length);
    expect(taken.every((week) => week >= squad!.gameweek && week <= until)).toBe(true);
    await expect(page.getByRole("button", { name: COPY.backToBest })).toHaveCount(0);

    if (weeks > 1) {
      // Every arrow names the week it leads to; the first one open moves its chip there.
      const arrow = page.locator("[data-chip-calendar] button:enabled").first();
      const label = (await arrow.getAttribute("aria-label"))!;
      await arrow.click();
      await expect.poll(() => placed(page)).not.toEqual(suggested);
      const moved = await placed(page);
      expect(moved.some(([, week]) => label.includes(`${week}. hafta`))).toBe(true);
      const back = page.getByRole("button", { name: COPY.backToBest });
      if (await back.isVisible()) {
        await back.click();
        await expect.poll(() => placed(page)).toEqual(suggested);
      }
    }
    await expectNoSidewaysOverflow(page);
    await atRest(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    expect(elsewhere).toEqual([]);
  });
}

test("the calendar's own address opens any team's calendar from its number", async ({ page }) => {
  test.setTimeout(120_000);
  const line = shippedDevicePlanLines().at(0);
  test.skip(squad === undefined || line === undefined, NOTHING_TO_PLACE);
  const table = read<{ payload: DevicePlanDocument }>(
    join(PUBLIC_ROOT, "data", ...String(line!.devicePlan).split("/")),
  ).payload;
  // A team nobody here publishes, with the fifteen of one that is and every chip to play.
  const ENTRY = 987654;
  const elements = new Map(table.players.map((player) => [player.id, player.element_id!]));
  const fifteen = [...squad!.starting_xi, ...squad!.bench].map((player) =>
    elements.get(player.player_id)!,
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await whileOpen(page, table.gameweek);
  await page.route("**/api/v1/fpl/**", (route) => {
    const { pathname, search } = new URL(route.request().url());
    const own =
      pathname === `/api/v1/fpl/entry/${ENTRY}/bundle` && search === `?gw=${table.gameweek}`;
    return route.fulfill({
      status: own ? 200 : 404,
      headers: { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" },
      body: JSON.stringify(
        own
          ? bundleHolding(ENTRY, table.gameweek, fifteen, {
              bank: 0,
              value: 1000,
              captain: fifteen[10]!,
              vice: fifteen[9]!,
              name: "Any Team",
            })
          : { error: "not_found" },
      ),
    });
  });
  await page.goto("/cip");
  await dismissOpening(page);
  await expect(page.getByRole("heading", { level: 1, name: COPY.question })).toBeVisible();
  await atRest(page);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole("textbox", { name: COPY.number }).fill(String(ENTRY));
  await page.getByRole("button", { name: COPY.show }).click();
  await expect(page).toHaveURL(`/entry/${ENTRY}/chips`);
  await expect(chipLines(page)).toHaveCount(4, { timeout: 90_000 });

  // The week's own page has the same run's plan and says the same in one line, with the way back.
  await page.getByRole("button", { name: MESSAGES.tr.shell.openMenu }).click();
  await page.getByRole("link", { name: MESSAGES.tr.shell.thisWeek, exact: true }).click();
  await expect(page).toHaveURL(`/entry/${ENTRY}`);
  const oneLine = page.locator("[data-week-chip]");
  await expect(oneLine).toBeVisible();
  await oneLine.getByRole("link", { name: COPY.title }).click();
  await expect(page).toHaveURL(`/entry/${ENTRY}/chips`);
  await expect(chipLines(page)).toHaveCount(4);
});
