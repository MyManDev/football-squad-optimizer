import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

import { MESSAGES } from "../src/i18n/messages";
import { shippedTrees } from "../src/testSupport/shippedTrees";
import { shippedClaim } from "./identity";
import { installLeagueMocks } from "./leagueMocks";

// The league race (#1135) on the narrowest phones of the matrix, with a manager name of 64
// characters, the longest a published name may be: the card stays inside its column, so every
// place-change count is on screen. A shorter name fits a 360 px
// column without the card's width rules, so only the longest one holds them at both widths.
// The shell clips sideways overflow, so the page's own scroll width cannot show a card that
// runs past it; the card's can.
const LONG = "Abdurrahman Alparslan Karamanoğlu Sezgin Büyükkaraağaçlıoğulları";

for (const width of [320, 360]) {
  test(`the race card fits its column at ${width} px with a long manager name`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    // The viewer is the shipped league's first member, the table served below being its own.
    await installLeagueMocks(page, { claim: shippedClaim() });
    // The shipped tree's table, the one the shipped scoreboard the mocks serve belongs to.
    const root = shippedTrees()[0]!.root;
    const table = JSON.parse(readFileSync(join(root, "members.json"), "utf-8"));
    const first = table.payload.members.find(
      (member: { member_kind: string }) => member.member_kind === "human",
    );
    expect(LONG).toHaveLength(64);
    first.manager_name = LONG;
    await page.route("**/data/league/members.json", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(table) }),
    );
    await page.goto("/league/352490/members");
    const race = page.getByRole("region", { name: MESSAGES.tr.leagueMembers.raceTitle });
    await expect(race).toBeVisible();
    const sizes = await race.evaluate((element) => ({
      scroll: element.scrollWidth,
      client: element.clientWidth,
    }));
    expect(sizes.scroll).toBe(sizes.client);
    const card = (await race.boundingBox())!;
    // The long name is the viewer's, so the card opens on it and the rank table names it.
    await expect(race.locator("caption")).toContainText(LONG);
    // The race lists no point gaps to the neighbours.
    expect(await race.locator("[data-gap]").count()).toBe(0);
    for (const count of await race.locator("li[data-move] span:last-child").all()) {
      const box = (await count.boundingBox())!;
      expect(box.x + box.width).toBeLessThanOrEqual(card.x + card.width + 0.5);
    }
  });
}

// On a desktop the chart's weeks stretch across the content column instead of stopping at
// its left half, each between 48 and 96 px wide (RACE_COLUMN, RACE_COLUMN_MAX); the labels
// keep their 12 px.
const column = (weeks: number, chart: number) =>
  weeks < 2 ? 48 : Math.min(96, Math.max(48, Math.floor((chart - 50) / (weeks - 1))));

test("the race chart fills the content column at 1440 px", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await installLeagueMocks(page, { claim: shippedClaim() });
  await page.goto("/league/352490/members");
  const race = page.getByRole("region", { name: MESSAGES.tr.leagueMembers.raceTitle });
  await expect(race).toBeVisible();
  const svg = race.locator("svg[role=img]");
  const measured = await svg.evaluate((element) => ({
    chart: element.parentElement!.clientWidth,
    weeks: element.querySelectorAll("text:not([data-place])").length,
    label: getComputedStyle(element.querySelector("text")!).fontSize,
  }));
  await expect
    .poll(() => svg.evaluate((element) => Number(element.getAttribute("width"))))
    .toBe(32 + (measured.weeks - 1) * column(measured.weeks, measured.chart) + 18);
  expect(measured.label).toBe("12px");
});
