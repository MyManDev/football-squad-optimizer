import { expect, test, type Page } from "@playwright/test";

import { MESSAGES } from "../src/i18n/messages";
import { axeViolations } from "./axeViolations";
import { installReplay, readReplay, scenario } from "./replay";

/**
 * LIVE's league side over the replay of 21 Dec 2026, 20:14 UTC, while the week's last match
 * was played: every member of the published league races on the one live read, the lanes
 * stand best first, a lane opens to the member's fifteen, and a phone never scrolls sideways.
 */
const SET = readReplay("2026-12-21");
const words = MESSAGES.tr;

async function openLeagueSide(page: Page) {
  const replay = await installReplay(page, SET);
  const league = scenario(SET, "published");
  await page.goto("/optimizer");
  await page.getByLabel(words.leagueEntry.label, { exact: true }).fill(String(league.league));
  await page.getByRole("button", { name: words.leagueEntry.submit, exact: true }).click();
  await page.getByRole("button", { name: new RegExp(`^${league.manager}`) }).click();
  await expect(page).toHaveURL(new RegExp(`/members/${league.member}$`), { timeout: 20_000 });
  await page.goto(`/league/${league.league}/members/${league.member}/live`);
  await page.getByRole("button", { name: words.live.league, exact: true }).click();
  await expect(page.locator("[data-race-lane]").first()).toBeVisible({ timeout: 20_000 });
  return { league, replay };
}

const nets = (page: Page) =>
  page
    .locator("[data-race-net]")
    .evaluateAll((cells) =>
      cells.map((cell) => Number((cell.lastChild?.textContent ?? "").replace("−", "-"))),
    );

test("the league's side races every member, best first, and opens a member's fifteen", async ({
  page,
}) => {
  const { league } = await openLeagueSide(page);
  await expect(page).toHaveURL(/view=league/);
  const lanes = page.locator("[data-race-lane]");
  // Every member the set holds a week for has a lane.
  expect(await lanes.count()).toBeGreaterThan(5);
  const week = await nets(page);
  expect(week).toEqual([...week].sort((a, b) => b - a));
  // The page's own member is one of the lanes, in the member's colour.
  await expect(page.locator(`[data-race-lane="${league.member}"]`)).toHaveAttribute(
    "data-viewer",
    "true",
  );
  // The member's lane states the figure their own side states.
  const own = await page
    .locator(`[data-race-lane="${league.member}"] [data-race-net]`)
    .evaluate((cell) => cell.lastChild?.textContent ?? "");
  const first = lanes.first().getByRole("button");
  await first.click();
  await expect(first).toHaveAttribute("aria-expanded", "true");
  await expect(lanes.first().getByRole("listitem")).toHaveCount(15);
  await expect(lanes.first().getByText(words.live.groups.bench)).toBeVisible();
  expect(await axeViolations(page)).toEqual([]);
  await page.getByRole("button", { name: words.live.mySquad, exact: true }).click();
  await expect(page.locator("[data-live-total]")).toHaveText(own);
});

test("the league's side fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openLeagueSide(page);
  await page.locator("[data-race-lane]").first().getByRole("button").click();
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(sideways).toBeLessThanOrEqual(0);
  await page.setViewportSize({ width: 320, height: 640 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(0);
});
