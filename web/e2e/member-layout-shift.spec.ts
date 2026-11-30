import { expect, test, type Page } from "@playwright/test";

import { exampleBundle, exampleMember, forwardedLive } from "../src/fixtures/forwarder";
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { closedWeek, MARKED } from "./liveWeek";

/**
 * The member page is drawn once and stays where it was drawn while its later reads arrive:
 * the calendar that closes the week, the scoreboard, and the live week's card, whose place is
 * kept while its first read is on its way. Measured on the live site on 30 Nov 2026, the card
 * arriving over the decision moved the page by 0.39 to 0.59 of the Cumulative Layout Shift;
 * the guard is the metric's own "good" bound.
 */

const ENTRY = 35249001;
const { gameweek } = mockEntrySquadEnvelopes[ENTRY]!.payload;
/** Cumulative Layout Shift a page may have and still be called good. */
const GOOD_CLS = 0.1;

/** Records every layout shift no input caused, from the first paint. */
async function recordShifts(page: Page) {
  await page.addInitScript(() => {
    const shifts: number[] = [];
    (window as unknown as { __shifts: number[] }).__shifts = shifts;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & {
        value: number;
        hadRecentInput: boolean;
      })[]) {
        if (!entry.hadRecentInput) shifts.push(entry.value);
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
}

const cumulativeShift = (page: Page) =>
  page.evaluate(() =>
    (window as unknown as { __shifts: number[] }).__shifts.reduce((sum, value) => sum + value, 0),
  );

/** Holds a read of `pattern` back by `ms`, then lets the routes before it answer. */
async function slow(page: Page, pattern: string, ms: number) {
  await page.route(pattern, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, ms));
    await route.fallback();
  });
}

for (const width of [375, 1280]) {
  test(`the member page does not move when its later reads arrive at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await recordShifts(page);
    await closedWeek(page);
    // The reads that decide what stands above the decision arrive after the squad.
    await slow(page, "**/data/fixtures.json", 400);
    await slow(page, "**/data/league/scoreboard.json", 400);
    // The live week's first read answers only when the spec lets it.
    let answer: () => void = () => undefined;
    const answered = new Promise<void>((resolve) => (answer = resolve));
    await page.route("**/api/v1/fpl/**", async (route) => {
      const { pathname } = new URL(route.request().url());
      if (pathname === `/api/v1/fpl/entry/${ENTRY}/bundle`) {
        await answered;
        return route.fulfill({
          headers: MARKED,
          body: JSON.stringify(exampleBundle(ENTRY, gameweek, exampleMember(ENTRY, gameweek))),
        });
      }
      if (pathname === `/api/v1/fpl/live/${gameweek}`) {
        return route.fulfill({
          headers: MARKED,
          body: JSON.stringify({
            contract_version: "week_activity_v1",
            week: forwardedLive("finished", gameweek),
            activity: null,
          }),
        });
      }
      return route.fulfill({ status: 404, headers: MARKED, body: '{"error":"not_found"}' });
    });
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
    await page.goto(`/league/352490/members/${ENTRY}`);

    // While the first read is on its way, the card's place is kept above the decision.
    const hold = page.locator("[data-member-live-hold]");
    await expect(hold).toBeVisible();
    const decision = page.locator("section[aria-labelledby='entry-advice-title']");
    const before = (await decision.boundingBox())!.y;

    answer();
    await expect(page.locator("[data-member-live-score]")).toBeVisible();
    await expect(hold).toHaveCount(0);
    // The decision stands where it was drawn, give or take what this read holds that the kept
    // place does not (no players' row, one substitution): far from the card's whole height.
    expect(Math.abs((await decision.boundingBox())!.y - before)).toBeLessThan(64);
    expect(await cumulativeShift(page)).toBeLessThan(GOOD_CLS);
  });
}

test("a first live read that brings no week gives the card's place back", async ({ page }) => {
  await closedWeek(page);
  await page.route("**/api/v1/fpl/**", (route) =>
    route.fulfill({ status: 404, headers: MARKED, body: '{"error":"not_found"}' }),
  );
  await page.goto(`/league/352490/members/${ENTRY}`);
  await expect(page.getByTestId("deadline-passed")).toBeVisible();
  await expect(page.locator("[data-member-live-hold]")).toHaveCount(0);
  await expect(page.locator("[data-member-live-score]")).toHaveCount(0);
});
