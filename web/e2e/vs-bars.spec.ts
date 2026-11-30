import { expect, test } from "@playwright/test";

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
