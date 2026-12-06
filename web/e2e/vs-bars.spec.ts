import { expect, test, type Locator } from "@playwright/test";

import fixture from "../src/fixtures/weeklySuggestionHistory.json" with { type: "json" };
import { atRest } from "./atRest";
import { installLeagueMocks } from "./leagueMocks";

/** The fixture's week with the member's side in detail, so the page draws both bar charts. */
function detailedHistory() {
  const document = structuredClone(fixture);
  Object.assign(document.payload.weeks[0]!.actual!, {
    details: {
      source_snapshot_id: "fpl-live-outcome",
      captain: { player_id: 9, name: "Player 9", points: 6, multiplier: 2, counted_points: 12 },
      transfers: [
        {
          player_out: "Player 21",
          player_in: {
            player_id: 3,
            name: "Player 3",
            points: 2,
            multiplier: 1,
            counted_points: 2,
          },
        },
      ],
    },
  });
  return document;
}

/** Twelve settled weeks, the fixture's week as each of gameweeks 1 to 12. */
function seasonHistory() {
  const document = structuredClone(fixture);
  const week = document.payload.weeks[0]!;
  document.payload.weeks = Array.from({ length: 12 }, (_, index) => ({
    ...structuredClone(week),
    gameweek: index + 1,
  }));
  return document;
}

/** Whether the strip scrolls sideways and holds its pressed week wholly, and the page's scroll. */
function stripPlace(strip: Locator) {
  return strip.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const week = element.querySelector('[aria-pressed="true"]')!.getBoundingClientRect();
    return {
      scrolls: element.scrollWidth > element.clientWidth,
      inside: week.left >= box.left - 0.5 && week.right <= box.right + 0.5,
      scrollY: window.scrollY,
    };
  });
}

/**
 * Scrolls the page until the strip's top is cut off, where bringing a week in by moving the
 * page would move it, and returns how far the page is scrolled.
 */
async function cutStripTop(strip: Locator) {
  const top = await strip.evaluate(
    (element) => element.getBoundingClientRect().top + window.scrollY,
  );
  await strip.page().evaluate((y) => window.scrollTo({ top: y, behavior: "instant" }), top + 20);
  const scrollY = await strip.page().evaluate(() => window.scrollY);
  expect(scrollY).toBeGreaterThan(0);
  return scrollY;
}

// At 320 px the twelve weeks are wider than the strip, which scrolls sideways. It opens with
// the chosen week, the latest, inside its box, and brings a newly chosen week in; it scrolls
// itself, never the page.
test("at 320 px the week strip opens on its chosen week and brings a new choice into view without moving the page", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await installLeagueMocks(page);
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ json: seasonHistory() }),
  );
  await page.goto("/league/352490/members/101/vs");
  const strip = page.getByTestId("vs-week-strip");
  const chosen = strip.getByRole("button", { pressed: true });
  await expect(chosen).toHaveText("12");
  expect(await stripPlace(strip)).toEqual({ scrolls: true, inside: true, scrollY: 0 });

  // The click is dispatched: Playwright's own click scrolls its target into view first.
  const scrollY = await cutStripTop(strip);
  await strip.getByRole("button").first().dispatchEvent("click");
  await expect(chosen).toHaveText("1");
  await expect.poll(async () => (await stripPlace(strip)).inside).toBe(true);
  expect((await stripPlace(strip)).scrollY).toBe(scrollY);
});

// A phone turned from landscape, where all twelve weeks fit, to portrait, where they do not:
// the strip brings its chosen week back into its box by scrolling itself, never the page.
test("the week strip brings its chosen week back into view when a phone turns to portrait, without moving the page", async ({
  page,
}) => {
  await page.setViewportSize({ width: 568, height: 320 });
  await installLeagueMocks(page);
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ json: seasonHistory() }),
  );
  await page.goto("/league/352490/members/101/vs");
  const strip = page.getByTestId("vs-week-strip");
  await expect(strip.getByRole("button", { pressed: true })).toHaveText("12");
  expect(await stripPlace(strip)).toEqual({ scrolls: false, inside: true, scrollY: 0 });

  const scrollY = await cutStripTop(strip);
  await page.setViewportSize({ width: 320, height: 568 });
  await expect.poll(() => stripPlace(strip)).toEqual({ scrolls: true, inside: true, scrollY });
});

// VS SQUADOPT's two bar charts are drawn one to one at the width the page gives them. On a
// 360 px phone and on a desktop every text in them is at least 12 px on screen (its size
// times the drawing's scale) and inside its chart, both charts set their text at the same
// sizes, and the figures are never smaller than when the bars were a 320 px drawing with
// 12 px figures scaled to the chart's width.
for (const language of ["tr", "en"] as const) {
  for (const width of [360, 1440]) {
    test(`the VS bars set every text at 12 px or more at ${width} px, in ${language}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("squadopt.language", value),
        language,
      );
      await installLeagueMocks(page);
      await page.route("**/data/league/history/101.json", (route) =>
        route.fulfill({ json: detailedHistory() }),
      );
      await page.goto("/league/352490/members/101/vs");
      await expect(page.getByTestId("vs-difference-bars")).toBeVisible();
      await atRest(page);
      const charts = [page.getByTestId("vs-net-bars"), page.getByTestId("vs-difference-bars")];
      const sizes: number[][] = [];
      for (const chart of charts) {
        await expect(chart).toBeVisible();
        const drawn = await chart.evaluate((svg) => {
          const box = svg.getBoundingClientRect();
          return {
            width: box.width,
            texts: [...svg.querySelectorAll("text")].map((text) => {
              const ink = text.getBoundingClientRect();
              return {
                text: text.textContent,
                size: parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM()!.a,
                inside: ink.left >= box.left - 0.5 && ink.right <= box.right + 0.5,
              };
            }),
          };
        });
        expect(drawn.texts.length).toBeGreaterThan(0);
        for (const text of drawn.texts) {
          expect(text.size, text.text ?? "").toBeGreaterThanOrEqual(12);
          expect(text.inside, text.text ?? "").toBe(true);
        }
        const figures = Math.max(...drawn.texts.map((text) => text.size));
        expect(figures).toBeGreaterThanOrEqual((12 * drawn.width) / 320 - 0.01);
        sizes.push(
          [...new Set(drawn.texts.map((text) => Math.round(text.size * 100) / 100))].sort(
            (a, b) => a - b,
          ),
        );
      }
      expect(sizes[0]).toEqual(sizes[1]);
    });
  }
}
