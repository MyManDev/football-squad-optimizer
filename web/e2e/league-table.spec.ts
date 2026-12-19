import AxeBuilder from "@axe-core/playwright";
import { atRest } from "./atRest";
import { expect, test, type Page } from "@playwright/test";

import { installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import { CHIP_CALENDAR_COPY } from "../src/features/league/chips/chipCalendarCopy";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";

const copy = MESSAGES.tr.leagueMembers;
const humans = mockLeagueMembersEnvelope.payload.members.filter(
  (member) => member.member_kind === "human",
);
// The mocked visitor has said they are the first member (e2e/identity.ts).
const first = humans[0]!;
const second = humans[1]!;
const LEAGUE_NAME = mockLeagueMembersEnvelope.payload.league_name;

/** What each team has played this season, as the forwarder answers for one; `release` sends it. */
async function holdSeasons(page: Page, played: Record<number, { name: string; event: number }[]>) {
  let release!: () => void;
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/fpl/entry/*/season", async (route) => {
    await released;
    const entry = Number(/entry\/(\d+)\/season/.exec(route.request().url())![1]);
    await route.fulfill({
      headers: { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" },
      body: JSON.stringify({
        contract_version: "fpl_entry_season_v1",
        entry_id: entry,
        source_time: "2026-08-24T08:00:00Z",
        weeks: [],
        chips: played[entry] ?? [],
      }),
    });
  });
  return release;
}

test.beforeEach(async ({ page }) => {
  await installLeagueMocks(page);
});

test("at 1440 the table shows the chips each team has left, and who is behind", async ({
  page,
}) => {
  const release = await holdSeasons(page, { [second.entry_id!]: [{ name: "bboost", event: 1 }] });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/league/352490/members");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(LEAGUE_NAME);

  // The viewer's own row is the lime one, and the only one.
  const own = page.locator('#league-member-list tr[aria-current="true"]');
  await expect(own).toHaveCount(1);
  await expect(own).toContainText(first.team_name!);
  await expect(own.locator("td").first()).toHaveCSS("background-color", "rgb(198, 255, 61)");

  // The score bug is the viewer's published row.
  const bug = page.locator("main header dl");
  await expect(bug).toContainText(`1/${humans.length}`);
  await expect(bug).toContainText(String(first.total_points));

  // The system's record is gone from beside the table.
  await expect(page.locator('main [data-mark="karne"]')).toHaveCount(0);

  // The chips arrive in places held for them, so no row or column moves.
  const table = page.locator("#league-member-list");
  await expect(page.getByRole("columnheader", { name: CHIP_CALENDAR_COPY.tr.left })).toBeVisible();
  await atRest(page);
  const before = await table.boundingBox();
  release();
  const left = (name: string) =>
    table.getByRole("row", { name: new RegExp(name) }).locator("[data-left]");
  await expect(left(first.team_name!)).toHaveText(["WC", "FH", "BB", "TC"]);
  await expect(left(second.team_name!)).toHaveText(["WC", "FH", "TC"]);
  expect(await table.boundingBox()).toEqual(before);
  const chaser = page.getByText(copy.followerLabel);
  await expect(chaser).toContainText(second.manager_name!);
  await expect(chaser).toContainText(
    copy.followerBehind(String(first.total_points! - second.total_points!)),
  );

  expect(await page.locator("main").textContent()).not.toContain("%");
  await atRest(page);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

for (const width of [390, 820, 1179]) {
  test(`at ${width} the table fits without scrolling sideways`, async ({ page }) => {
    (await holdSeasons(page, {}))();
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/league/352490/members");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(LEAGUE_NAME);
    // Every chip of every team is still to play: the most the table ever holds.
    await expect(page.locator("#league-member-list [data-left]")).toHaveCount(4 * humans.length);
    // A row carries one control of its own only where its figures fold, on a phone.
    await expect(page.locator("#league-member-list button")).toHaveCount(
      width < 600 ? humans.length : 0,
    );
    // No sideways scroll, in the page or in the table: on a phone the gap to the leader
    // gives way instead.
    await expectNoSidewaysOverflow(page);
    const fit = await page.locator("#league-member-list").evaluate((table) => ({
      table: table.scrollWidth,
      column: table.parentElement!.clientWidth,
    }));
    expect(fit.table).toBeLessThanOrEqual(fit.column);
    await expect(page.getByRole("columnheader", { name: copy.leaderGap })).toHaveCount(
      width < 600 ? 0 : 1,
    );

    // A row opens the member's page.
    await page
      .getByRole("row")
      .filter({ has: page.getByRole("link", { name: second.manager_name!, exact: true }) })
      .getByRole("link", { name: second.manager_name!, exact: true })
      .click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(second.team_name!);
  });
}
