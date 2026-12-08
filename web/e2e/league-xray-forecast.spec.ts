import { expect, test, type Page } from "@playwright/test";

import { XRAY_COPY } from "../src/features/league/xray/xrayCopy";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import {
  XRAY_ENTRIES,
  XRAY_LATEST,
  XRAY_NOW,
  xrayCalendar,
  xrayForecastDocument,
  xrayLive,
  xrayForwarderBundle,
  xrayTable,
} from "../src/testSupport/xrayLeague";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { closedWeek, MARKED } from "./liveWeek";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * Lig Röntgeni's forecast tab over the synthetic league and its forecast record
 * (`testSupport/xrayLeague.ts`): the record from the published tree, the live gameweek's
 * points and the viewer's own bundle from the forwarder. The tab is read on a desktop and on
 * two phones in both palettes: the pictures are drawn, a press on the season's picture takes
 * the mark nearest to it, axe finds nothing, nothing scrolls sideways and every control takes
 * a thumb.
 */

const copy = XRAY_COPY.tr;
const LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const ADDRESS = `/league/${LEAGUE}/xray?tab=forecast`;
const BLOCKING = new Set(["critical", "serious"]);
/** Element 35, alone at its place in the season's picture. */
const QUILL = 9035;

async function serve(page: Page) {
  await page.clock.install({ time: XRAY_NOW });
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  await closedWeek(page, xrayCalendar(), xrayTable());
  await page.route("**/data/*/forecast-record.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(xrayForecastDocument()),
    }),
  );
  const asked: string[] = [];
  await page.route("**/api/v1/fpl/**", (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    const path = pathname.replace("/api/v1/fpl", "");
    asked.push(`${path}${searchParams.size > 0 ? `?${searchParams}` : ""}`);
    const bundle = path.match(/^\/entry\/(\d+)\/bundle$/);
    if (bundle !== null && XRAY_ENTRIES.includes(Number(bundle[1]))) {
      const document = xrayForwarderBundle(Number(bundle[1]), Number(searchParams.get("gw")));
      return route.fulfill({ headers: MARKED, body: JSON.stringify(document) });
    }
    const live = path.match(/^\/live\/(\d+)$/);
    if (live !== null) {
      return route.fulfill({ headers: MARKED, body: JSON.stringify(xrayLive(Number(live[1]))) });
    }
    return route.fulfill({ status: 404, headers: MARKED, body: '{"error":"not_found"}' });
  });
  return asked;
}

async function blocking(page: Page) {
  await atRest(page);
  return (await axeViolations(page))
    .filter((violation) => BLOCKING.has(violation.impact ?? ""))
    .map((violation) => ({
      id: violation.id,
      targets: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
    }));
}

/** The list of the viewer's team and the players, as a table. */
function list(page: Page) {
  return page.getByRole("table", { name: `${copy.forecast}, ${copy.seasonTotal}` });
}

/** Presses the season's picture a little off the middle of one player's mark. */
async function pressNear(page: Page, player: number) {
  const mark = page.locator(`[data-testid="forecast-scatter"] circle[data-player="${player}"]`);
  const box = (await mark.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2 + 8, box.y + box.height / 2 - 8);
}

test("the tab draws the season, takes a press on its picture and lists every player", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const asked = await serve(page);
  await page.goto(`/league/${LEAGUE}/xray`);
  const radio = page
    .getByRole("group", { name: copy.tabsLegend })
    .getByRole("radio", { name: copy.forecast, exact: true });
  await radio.click();
  await expect(radio).toBeChecked();
  await expect(page).toHaveURL(/\?tab=forecast$/);

  const tab = page.locator('[data-zone="xray-forecast"]');
  await expect(tab.getByRole("heading", { name: copy.seasonTotal })).toBeVisible();
  await expect(tab.getByRole("heading", { name: copy.gameweekTotals })).toBeVisible();
  await expect(tab.locator('[data-testid="forecast-scatter"] circle[data-player]')).toHaveCount(22);
  await expect(tab.getByTestId("forecast-week-lines")).toHaveAccessibleName(
    /OH1: Beklenen 95,0, Gerçek 99; OH2: Beklenen 44,0, Gerçek 121$/,
  );
  // The season has no gameweek of its own: the stepper is gone.
  await expect(page.getByRole("button", { name: copy.previousWeek })).toHaveCount(0);

  // The viewer's own team is the list's first row, then the player who scored the most.
  const rows = list(page).locator("tbody > tr");
  await expect(rows).toHaveCount(23);
  await expect(rows.nth(0)).toContainText(copy.mySquad);
  await expect(rows.nth(0)).toContainText("55,0");
  await expect(rows.nth(0)).toContainText("+31,0");
  await expect(rows.nth(1)).toContainText("Player 17");
  await expect(rows.nth(1)).toContainText("+7,5");

  // A press near a mark takes it, and its gameweeks open under the picture.
  await pressNear(page, QUILL);
  const chosen = tab.getByTestId("forecast-chosen");
  await expect(chosen).toContainText("Quill");
  await expect(chosen).toContainText("−1,5");
  await expect(chosen.getByRole("table")).toContainText("OH1");
  await pressNear(page, QUILL);
  await expect(chosen).toHaveCount(0);

  // A row of the list opens the same reading.
  await rows.nth(1).getByRole("button").click();
  await expect(tab.getByRole("table", { name: `Player 17, ${copy.byGameweek}` })).toContainText(
    "+7,0",
  );

  // One live read for the gameweek the record does not hold, and the viewer's own bundle
  // once for each recorded gameweek that has started.
  expect(asked.filter((path) => path.startsWith("/live/"))).toContain(`/live/${XRAY_LATEST}`);
  for (const week of [1, 2]) {
    expect(asked).toContain(`/entry/${XRAY_ENTRIES[0]}/bundle?gw=${week + 1}`);
  }
});

test("the tab opens from its address without reading the league's squads", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const asked = await serve(page);
  await page.goto(ADDRESS);
  await expect(list(page).locator("tbody > tr")).toHaveCount(23);
  expect(asked.filter((path) => path.startsWith("/live/"))).toEqual([`/live/${XRAY_LATEST}`]);
  expect(asked.filter((path) => path.includes("/bundle")).sort()).toEqual([
    `/entry/${XRAY_ENTRIES[0]}/bundle?gw=2`,
    `/entry/${XRAY_ENTRIES[0]}/bundle?gw=3`,
  ]);
});

for (const [palette, colorScheme] of [
  ["day", "light"],
  ["night", "dark"],
] as const) {
  test(`axe finds nothing on the tab on a desktop (${palette})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width: 1280, height: 900 });
    await serve(page);
    await page.goto(ADDRESS);
    const tab = page.locator('[data-zone="xray-forecast"]');
    await expect(list(page).locator("tbody > tr")).toHaveCount(23);
    await pressNear(page, QUILL);
    await expect(tab.getByTestId("forecast-chosen")).toBeVisible();
    await list(page).locator("tbody > tr").first().getByRole("button").click();
    expect(await blocking(page)).toEqual([]);
    await expectNoSidewaysOverflow(page);
  });

  for (const width of [320, 390]) {
    test(`a phone at ${width} px reads the tab as cards (${palette})`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 844 });
      await serve(page);
      await page.goto(ADDRESS);
      const tab = page.locator('[data-zone="xray-forecast"]');
      const cards = tab.locator("ul > li").filter({ has: page.locator("button[aria-expanded]") });
      await expect(cards).toHaveCount(23);
      await expect(tab.locator("table")).toHaveCount(0);
      await expect(cards.first()).toContainText(copy.mySquad);

      // The pictures keep to the screen, and a press on the small mark still takes it.
      const picture = tab.getByTestId("forecast-scatter");
      const box = (await picture.boundingBox())!;
      expect(box.width).toBeLessThanOrEqual(width - 16);
      await pressNear(page, QUILL);
      await expect(tab.getByTestId("forecast-chosen")).toContainText("Quill");

      await cards.nth(1).getByRole("button").click();
      await expect(cards.nth(1).getByRole("table")).toContainText("OH2");
      await expectNoSidewaysOverflow(page);
      expect(await blocking(page)).toEqual([]);

      // Every control of the tab takes a thumb.
      await atRest(page);
      const controls = [
        tab.getByRole("searchbox", { name: copy.search }),
        cards.first().getByRole("button"),
        cards.nth(1).getByRole("button"),
        ...(await page.locator("main fieldset label").all()),
      ];
      for (const control of controls) {
        const size = (await control.boundingBox())!;
        expect(size.height, await control.textContent()).toBeGreaterThanOrEqual(44);
      }
    });
  }
}
