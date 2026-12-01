import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

import {
  RACE_COLUMN,
  RACE_LEFT,
  RACE_RIGHT,
  raceColumn,
} from "../src/features/league/race/leagueRace";
import { MESSAGES } from "../src/i18n/messages";
import { shippedTrees } from "../src/testSupport/shippedTrees";
import { atRest } from "./atRest";
import { shippedClaim } from "./identity";
import { installLeagueMocks } from "./leagueMocks";

const COPY = MESSAGES.tr.leagueMembers;

/** The shipped tree's member table: the one the shipped scoreboard the mocks serve belongs to. */
function shippedMembers() {
  return JSON.parse(readFileSync(join(shippedTrees()[0]!.root, "members.json"), "utf-8"));
}

/**
 * Serves `table` as the league's member list in place of the example league's, whose members
 * the shipped scoreboard does not name: without it the page has no race to draw.
 */
async function serveMembers(page: Page, table: unknown) {
  await page.route("**/data/league/members.json", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(table) }),
  );
}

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
    const table = shippedMembers();
    const first = table.payload.members.find(
      (member: { member_kind: string }) => member.member_kind === "human",
    );
    expect(LONG).toHaveLength(64);
    first.manager_name = LONG;
    await serveMembers(page, table);
    await page.goto("/league/352490/members");
    const race = page.getByRole("region", { name: COPY.raceTitle });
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

// On a desktop the chart's weeks stretch across its region instead of stopping at the left
// half, and the chart is drawn one to one, so every label is 12 px on screen. The band of the
// week shown opens where it belongs: it slides only when the visitor steps to another week.
for (const width of [1024, 1440]) {
  test(`the race chart fills its region at ${width} px and opens without moving`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    // Every transition an SVG shape starts, from the page's first frame on.
    await page.addInitScript(() => {
      const runs: string[] = [];
      Object.assign(window, { shapeTransitions: runs });
      document.addEventListener("transitionrun", (event) => {
        if (event.target instanceof SVGRectElement) runs.push(event.propertyName);
      });
    });
    await installLeagueMocks(page, { claim: shippedClaim() });
    await serveMembers(page, shippedMembers());
    await page.goto("/league/352490/members");
    const race = page.getByRole("region", { name: COPY.raceTitle });
    await expect(race).toBeVisible();
    const svg = race.locator("svg[role=img]");
    // The chart: the place numbers and, beside them, the weeks that scroll.
    const chart = svg.locator("xpath=../..");
    // The drawn width, the numbers' and the weeks' together, against the one the chart's
    // region allows, both read on every poll.
    const layout = () =>
      chart.evaluate((element) => ({
        drawn: [...element.querySelectorAll("svg")].reduce(
          (sum, drawing) => sum + Number(drawing.getAttribute("width")),
          0,
        ),
        region: element.clientWidth,
        weeks: element.querySelectorAll("text:not([data-place])").length,
      }));
    await expect
      .poll(async () => {
        const { drawn, region, weeks } = await layout();
        return drawn - (RACE_LEFT + (weeks - 1) * raceColumn(weeks, region) + RACE_RIGHT);
      })
      .toBe(0);
    const { region, weeks } = await layout();
    expect(raceColumn(weeks, region)).toBeGreaterThan(RACE_COLUMN);
    // Every text at its 12 px on screen, at rest: its size times the drawing's scale.
    await atRest(page);
    const sizes = await chart.evaluate((element) =>
      [...element.querySelectorAll("text")].map(
        (text) => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM()!.a,
      ),
    );
    expect(sizes.length).toBeGreaterThan(weeks);
    for (const size of sizes) expect(size).toBeCloseTo(12, 3);
    // Nothing slid while the chart opened; a step to the week before slides the band.
    const transitions = () =>
      page.evaluate(() => (window as unknown as { shapeTransitions: string[] }).shapeTransitions);
    expect(await transitions()).toEqual([]);
    await race.getByRole("button", { name: COPY.racePrevious }).click();
    await expect.poll(transitions).toEqual(["transform"]);
  });
}

// On a phone the weeks scroll sideways and the chart opens on the latest of them. The place
// numbers stand beside the weeks, not among them: they are on screen on opening and wherever
// the weeks are scrolled back to, and no week passes under them.
for (const width of [390, 320]) {
  test(`the race chart opens on the latest week with its places in view at ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await installLeagueMocks(page, { claim: shippedClaim() });
    await serveMembers(page, shippedMembers());
    await page.goto("/league/352490/members");
    const race = page.getByRole("region", { name: COPY.raceTitle });
    await expect(race).toBeVisible();
    const svg = race.locator("svg[role=img]");
    // The whole chart in the middle of the screen, so what is on top at each label can be read.
    await svg.evaluate((element) =>
      element.parentElement!.parentElement!.scrollIntoView({ block: "center" }),
    );
    // The screen's width, the box the weeks are seen in, how far they are scrolled out of how
    // far they go, and the sides of the chart, of each place number and of the latest week's
    // label, with whether a label is the topmost thing at its middle, so nothing covers it.
    const view = () =>
      svg.evaluate((element) => {
        const weeks = element.parentElement!;
        const chart = weeks.parentElement!;
        const sides = (node: Element) => {
          const { left, right } = node.getBoundingClientRect();
          return { left, right };
        };
        const label = (node: Element) => {
          const { left, right, top, bottom } = node.getBoundingClientRect();
          const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
          return { left, right, seen: hit === node };
        };
        const seen = weeks.getBoundingClientRect().left + weeks.clientLeft;
        return {
          screen: window.innerWidth,
          chart: sides(chart),
          weeks: { left: seen, right: seen + weeks.clientWidth },
          scrolled: weeks.scrollLeft,
          end: weeks.scrollWidth - weeks.clientWidth,
          places: [...chart.querySelectorAll("text[data-place]")].map(label),
          latest: label([...element.querySelectorAll("text")].at(-1)!),
        };
      });
    const placesInView = async () => {
      const { screen, chart, weeks, places } = await view();
      expect(chart.left).toBeGreaterThanOrEqual(0);
      expect(chart.right).toBeLessThanOrEqual(screen);
      expect(places.length).toBeGreaterThan(1);
      for (const place of places) {
        // On screen, inside the chart, left of the weeks' visible box and under nothing.
        expect(place.left).toBeGreaterThanOrEqual(Math.max(0, chart.left - 0.5));
        expect(place.right).toBeLessThanOrEqual(Math.min(screen, weeks.left + 0.5));
        expect(place.seen).toBe(true);
      }
    };
    const opened = await view();
    expect(opened.scrolled).toBeCloseTo(opened.end, 0);
    expect(opened.latest.left).toBeGreaterThanOrEqual(opened.weeks.left - 0.5);
    expect(opened.latest.right).toBeLessThanOrEqual(opened.weeks.right + 0.5);
    expect(opened.latest.seen).toBe(true);
    await placesInView();
    for (const share of [0.5, 0]) {
      await svg.evaluate((element, part) => {
        const weeks = element.parentElement!;
        weeks.scrollLeft = part * (weeks.scrollWidth - weeks.clientWidth);
      }, share);
      await placesInView();
    }
  });
}

// The keyboard reaches the weeks, which scroll, and its ring goes round the whole chart: the
// place numbers stand inside it as they did when they scrolled with the weeks, and no ring runs
// between the numbers and the weeks.
for (const width of [390, 1440]) {
  test(`the race chart's focus ring takes in its place numbers at ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await installLeagueMocks(page, { claim: shippedClaim() });
    await serveMembers(page, shippedMembers());
    await page.goto("/league/352490/members");
    const race = page.getByRole("region", { name: COPY.raceTitle });
    await expect(race).toBeVisible();
    const weeks = race.locator("svg[role=img]").locator("xpath=..");
    // Reached from the keyboard, whatever the page was last touched with.
    await weeks.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    await expect(weeks).toBeFocused();
    // Whether the weeks and the chart around them draw a ring, the box the chart's is drawn
    // round, and the sides of every place number.
    const ring = await weeks.evaluate((element) => {
      const chart = element.parentElement!;
      const outline = (node: Element) => {
        const style = getComputedStyle(node);
        return {
          style: style.outlineStyle,
          width: parseFloat(style.outlineWidth),
          offset: parseFloat(style.outlineOffset),
        };
      };
      const box = (node: Element) => {
        const { left, right, top, bottom } = node.getBoundingClientRect();
        return { left, right, top, bottom };
      };
      return {
        keyboard: element.matches(":focus-visible"),
        weeks: outline(element).style,
        chart: { ...outline(chart), ...box(chart) },
        screen: window.innerWidth,
        places: [...chart.querySelectorAll("text[data-place]")].map(box),
      };
    });
    expect(ring.keyboard).toBe(true);
    // The weeks draw no ring of their own; the chart draws one outside its box, on screen.
    expect(ring.weeks).toBe("none");
    expect(ring.chart.style).toBe("solid");
    expect(ring.chart.width).toBeGreaterThanOrEqual(2);
    expect(ring.chart.offset).toBeGreaterThanOrEqual(0);
    const reach = ring.chart.offset + ring.chart.width;
    expect(ring.chart.left - reach).toBeGreaterThanOrEqual(0);
    expect(ring.chart.right + reach).toBeLessThanOrEqual(ring.screen);
    // Every number inside the box the ring goes round, so clear of the ring.
    expect(ring.places.length).toBeGreaterThan(1);
    for (const place of ring.places) {
      expect(place.left).toBeGreaterThanOrEqual(ring.chart.left);
      expect(place.right).toBeLessThanOrEqual(ring.chart.right);
      expect(place.top).toBeGreaterThanOrEqual(ring.chart.top);
      expect(place.bottom).toBeLessThanOrEqual(ring.chart.bottom);
    }
  });
}
