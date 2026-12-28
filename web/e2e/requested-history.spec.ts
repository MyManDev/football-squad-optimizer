import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import fixture from "../src/fixtures/requestedSuggestionHistory.json" with { type: "json" };
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";
import { atRest } from "./atRest";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

const unrecorded = {
  ...fixture,
  payload: {
    ...fixture.payload,
    weeks: [
      {
        gameweek: 4,
        status: "unavailable",
        reason: "no_pre_deadline_record",
        deadline_utc: fixture.payload.weeks[0].deadline_utc,
        advice_snapshot_id: null,
        advice_captured_at_utc: null,
        advice_generated_at_utc: null,
        advice_sha256: null,
        outcome_snapshot_id: null,
        outcome_captured_at_utc: null,
        expected_own_points: null,
        suggested: null,
        actual: null,
        actual_reason: null,
        net_difference: null,
        players: [],
      },
    ],
  },
};

for (const [language, width, height] of [
  ["tr", 375, 812],
  ["en", 1280, 900],
] as const) {
  test(`requested server history renders the Python-scored result in ${language}`, async ({
    page,
  }, testInfo) => {
    await installLeagueMocks(page);
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.route("**/data/league/history/101.json", (route) => route.fulfill({ status: 404 }));
    await page.route("**/data/league/history/requested/101.json", (route) =>
      route.fulfill({ json: fixture }),
    );
    await page.setViewportSize({ width, height });
    await page.goto("/league/352490/members/101/history");
    const copy = MESSAGES[language].suggestionHistory;
    // The overview's button for week 4 opens the week under the table.
    const weekFour = page.getByRole("button", {
      name: `${MESSAGES[language].common.gameweekShort(4)}, ${copy.gameweek(4)}`,
      exact: true,
    });
    const week = page.locator('[data-zone="history-week"]');
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(copy.title);
    await expect(page.getByText(copy.requested)).toBeVisible();
    await weekFour.click();
    await expect(week.getByText(`${copy.difference}:`)).toContainText(/−2[,.]0/);
    await page.getByText(copy.players, { exact: true }).click();
    await expect(page.getByRole("row", { name: /Player 8 MID/ })).toContainText(
      `${copy.captain} (x2)`,
    );
    await expectNoSidewaysOverflow(page);
    await atRest(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.screenshot({
      path: testInfo.outputPath(`requested-history-${language}.png`),
      fullPage: true,
    });
    await page.route("**/data/league/history/101.json", (route) =>
      route.fulfill({ json: unrecorded }),
    );
    await page.reload();
    await expect(page.getByText(copy.requested)).toBeVisible();
    await weekFour.click();
    await expect(week.getByText(`${copy.difference}:`)).toContainText(/−2[,.]0/);
  });
}

test("the history page asks for a member's requested history only when the site's index lists it", async ({
  page,
}) => {
  await installLeagueMocks(page);
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  const copy = MESSAGES.tr.suggestionHistory;
  let listed: number[] = [101];
  await page.route("**/data/requested-histories.json", (route) =>
    route.fulfill({
      json: {
        contract_version: "requested_history_index_v1",
        generated_at_utc: "2026-12-23T02:01:05Z",
        payload: { trees: [{ path: "league", entry_ids: listed }] },
      },
    }),
  );
  await page.route("**/data/league/history/101.json", (route) => route.fulfill({ status: 404 }));
  await page.route("**/data/league/history/requested/101.json", (route) =>
    route.fulfill({ json: fixture }),
  );
  const asked: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.includes("/history/requested/")) asked.push(path);
  });

  // Listed: the page reads what the member asked for.
  await page.goto("/league/352490/members/101/history");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(copy.title);
  await expect(page.getByText(copy.requested)).toBeVisible();
  expect(asked).toEqual(["/data/league/history/requested/101.json"]);

  // Not listed: the published history is read and nothing is asked for that is not there.
  listed = [];
  asked.length = 0;
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ json: unrecorded }),
  );
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(copy.title);
  await expect(
    page.getByRole("button", {
      name: `${MESSAGES.tr.common.gameweekShort(4)}, ${copy.gameweek(4)}`,
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText(copy.requested)).toHaveCount(0);
  expect(asked).toEqual([]);
});
