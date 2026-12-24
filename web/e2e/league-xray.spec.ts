import { expect, test, type Page } from "@playwright/test";

import { XRAY_COPY } from "../src/features/league/xray/xrayCopy";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import {
  XRAY_ENTRIES,
  XRAY_LATEST,
  XRAY_NOW,
  xrayBundle,
  xrayCalendar,
  xrayFigures,
  xrayLive,
  xrayTable,
} from "../src/testSupport/xrayLeague";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { closedWeek, LISTED, MARKED } from "./liveWeek";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * Lig Röntgeni over a synthetic league (`testSupport/xrayLeague.ts`): the published example
 * league's ten members, each one's fifteen from the forwarder's squads route (ten to a
 * request) and the week's points from its live read. The page is opened from the sidebar,
 * read on a desktop, on two phones and on a tablet in both palettes: axe finds nothing,
 * nothing scrolls sideways and on a phone every control takes a thumb.
 */

const copy = XRAY_COPY.tr;
const shell = MESSAGES.tr;
const LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const ADDRESS = `/league/${LEAGUE}/xray`;
const BLOCKING = new Set(["critical", "serious"]);

/**
 * The league, its calendar and table, the capture's player figures unless `figures` is
 * false, and the forwarder's two routes the page reads.
 */
async function serve(page: Page, { figures = true } = {}) {
  await page.clock.install({ time: XRAY_NOW });
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  await closedWeek(page, xrayCalendar(), xrayTable());
  if (figures) {
    await page.route(/\/data\/device\/[^/]+\/player-figures\.json/, (route) =>
      route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          contract_version: "provisional_league_ui_v1",
          generated_at_utc: "2026-08-24T08:00:00Z",
          source_kind: "live",
          // The directory names the table under the example league's capture.
          payload: { ...xrayFigures(), source_snapshot_id: LISTED.source_snapshot_id },
        }),
      }),
    );
  }
  const asked: string[] = [];
  await page.route("**/api/v1/fpl/**", (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    const path = pathname.replace("/api/v1/fpl", "");
    asked.push(`${path}${searchParams.size > 0 ? `?${searchParams}` : ""}`);
    const bundle = path.match(/^\/entry\/(\d+)\/bundle$/);
    if (bundle !== null && XRAY_ENTRIES.includes(Number(bundle[1]))) {
      const document = xrayBundle(Number(bundle[1]), Number(searchParams.get("gw")));
      return route.fulfill({ headers: MARKED, body: JSON.stringify(document) });
    }
    if (path === "/squads") {
      // Each entry's picks of the week, as its bundle of the table gameweek after names them.
      const gameweek = Number(searchParams.get("gw"));
      const squads = searchParams
        .get("entries")!
        .split(",")
        .map((entry) => ({
          entry: Number(entry),
          status: "ok",
          copy: "hit",
          picks: xrayBundle(Number(entry), gameweek + 1).picks[0],
        }));
      return route.fulfill({
        headers: MARKED,
        body: JSON.stringify({
          contract_version: "fpl_week_squads_v1",
          gameweek,
          source_time: "2026-08-25T10:00:00Z",
          squads,
        }),
      });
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

async function chooseTab(page: Page, name: string) {
  // The tab is kept in the address, so the radio is checked a turn after the click.
  const radio = page
    .getByRole("group", { name: copy.tabsLegend })
    .getByRole("radio", { name, exact: true });
  await radio.click();
  await expect(radio).toBeChecked();
}

test("the sidebar opens the page on the ownership list of the latest gameweek", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const asked = await serve(page);
  await page.goto(`/league/${LEAGUE}/members`);
  const link = page.getByRole("navigation").getByRole("link", { name: shell.shell.xray });
  await link.click();
  await expect(page).toHaveURL(new RegExp(`${ADDRESS}$`));
  await expect(link).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeVisible();

  const list = page.locator('[data-zone="xray-ownership"]');
  await expect(list.locator("tbody tr")).toHaveCount(20);
  await expect(page.locator('[data-zone="xray-header"]')).toContainText(
    shell.common.gameweekShort(XRAY_LATEST),
  );
  // The first row is the dearest of the players all ten teams hold.
  const first = list.locator("tbody tr").first();
  await expect(first).toContainText("Player 1");
  await expect(first).toContainText(copy.teamsOf(10, 10));

  // Each member's fifteen of the week shown and of the week before, the ten members in one
  // request for each week, and the week's points.
  await expect
    .poll(() => asked.filter((path) => path.startsWith(`/squads?gw=${XRAY_LATEST - 1}&`)).length)
    .toBe(1);
  expect(asked.filter((path) => path.startsWith(`/squads?gw=${XRAY_LATEST}&`))).toHaveLength(1);
  expect(asked.filter((path) => path.includes("/bundle"))).toEqual([]);
  expect(asked.filter((path) => path.startsWith("/live/"))).toEqual([`/live/${XRAY_LATEST}`]);

  // A player outside the twenty is found by name, whatever the case or the accents.
  await list.getByRole("searchbox", { name: copy.search }).fill("ISIK");
  await expect(list.locator("tbody tr")).toHaveCount(1);
  const found = list.locator("tbody tr").first();
  await expect(found).toContainText("Demir");
  await found.getByRole("button").click();
  await expect(list.getByRole("heading", { name: copy.holders })).toBeVisible();
  await expect(list.getByRole("heading", { name: copy.notHolding })).toBeVisible();

  // What the table expects of him in its own gameweek, his price and, from the capture's
  // player figures, the share of the game's teams. The points he scored are not listed here
  // (the owner's choice of 2026-12-18).
  const expected = `${copy.expected} ${shell.common.gameweekShort(XRAY_LATEST + 1)}`;
  await expect(list.getByRole("columnheader", { name: expected })).toBeVisible();
  await expect(found).toContainText("2,00");
  await expect(list.getByRole("columnheader", { name: copy.season })).toHaveCount(0);
  await expect(list.getByRole("columnheader", { name: copy.gameOwnership })).toBeVisible();
  await expect(found).toContainText("%11,2");

  await chooseTab(page, copy.favourites);
  const favourites = page.locator('[data-zone="xray-favourites"]');
  await expect(favourites).toContainText(copy.favouriteEleven);
  await expect(favourites).toContainText(shell.live.points(49));
  await expect(favourites.locator("ol").first().getByRole("listitem")).toHaveCount(10);
  // Nobody holds Player 17 in the latest week.
  const unheld = favourites.getByRole("heading", { name: copy.heldByNoOne }).locator("..");
  await expect(unheld.getByRole("listitem")).toHaveCount(1);
  await expect(unheld).toContainText("Player 17");

  await chooseTab(page, copy.niche);
  const niche = page.locator('[data-zone="xray-niche"]');
  await expect(niche.getByRole("heading", { name: copy.nicheRanking })).toBeVisible();
  await expect(niche).toContainText(copy.nicheCount(2));

  // A week back: every team held the same fifteen but one, and the eleven scored less.
  await page.getByRole("button", { name: copy.previousWeek }).click();
  await chooseTab(page, copy.favourites);
  await expect(page.locator('[data-zone="xray-favourites"]')).toContainText(shell.live.points(38));
});

for (const [palette, colorScheme] of [
  ["day", "light"],
  ["night", "dark"],
] as const) {
  test(`axe finds nothing on any tab on a desktop (${palette})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width: 1280, height: 900 });
    await serve(page);
    await page.goto(ADDRESS);
    const list = page.locator('[data-zone="xray-ownership"]');
    await expect(list.locator("tbody tr")).toHaveCount(20);
    await list.locator("tbody tr").first().getByRole("button").click();
    expect(await blocking(page)).toEqual([]);
    await chooseTab(page, copy.favourites);
    await expect(page.locator('[data-zone="xray-favourites"]')).toBeVisible();
    expect(await blocking(page)).toEqual([]);
    await chooseTab(page, copy.niche);
    await expect(page.locator('[data-zone="xray-niche"]')).toBeVisible();
    expect(await blocking(page)).toEqual([]);
  });

  for (const width of [320, 390, 768]) {
    test(`at ${width} px every tab reads as cards (${palette})`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 844 });
      await serve(page);
      await page.goto(ADDRESS);
      const list = page.locator('[data-zone="xray-ownership"]');
      // Below a desktop there is no table: each player is a card.
      await expect(list.locator("table")).toHaveCount(0);
      await expect(list.locator("ul > li").filter({ has: page.getByRole("button") })).toHaveCount(
        20,
      );
      await list.getByRole("button").first().click();
      await expect(list.getByRole("heading", { name: copy.holders })).toBeVisible();
      await expectNoSidewaysOverflow(page);
      expect(await blocking(page)).toEqual([]);

      // On a phone every control of the page takes a thumb.
      await atRest(page);
      const controls =
        width < 600
          ? [
              page.getByRole("button", { name: copy.previousWeek }),
              page.getByRole("button", { name: copy.nextWeek }),
              list.getByRole("searchbox", { name: copy.search }),
              list.getByRole("button").first(),
              ...(await page.locator("main fieldset label").all()),
            ]
          : [];
      for (const control of controls) {
        const box = (await control.boundingBox())!;
        expect(box.height, await control.textContent()).toBeGreaterThanOrEqual(44);
      }

      await chooseTab(page, copy.favourites);
      await expect(page.locator('[data-zone="xray-favourites"]')).toBeVisible();
      await expectNoSidewaysOverflow(page);
      expect(await blocking(page)).toEqual([]);

      await chooseTab(page, copy.niche);
      await expect(page.locator('[data-zone="xray-niche"]')).toBeVisible();
      await expectNoSidewaysOverflow(page);
      expect(await blocking(page)).toEqual([]);
    });
  }
}

test("a site without the capture's player figures draws the page without them", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await serve(page, { figures: false });
  await page.goto(ADDRESS);
  const list = page.locator('[data-zone="xray-ownership"]');
  await expect(list.locator("tbody tr")).toHaveCount(20);
  await expect(list.getByRole("columnheader", { name: copy.price })).toBeVisible();
  await expect(list.getByRole("columnheader", { name: copy.season })).toHaveCount(0);
  await expect(list.getByRole("columnheader", { name: copy.gameOwnership })).toHaveCount(0);
  await chooseTab(page, copy.favourites);
  const favourites = page.locator('[data-zone="xray-favourites"]');
  await expect(favourites.getByRole("listitem")).toHaveCount(10);
  await expect(favourites.getByRole("heading", { name: copy.heldByNoOne })).toHaveCount(0);
});
