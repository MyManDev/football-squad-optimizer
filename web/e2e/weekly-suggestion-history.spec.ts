import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { atRest } from "./atRest";
import fixture from "../src/fixtures/weeklySuggestionHistory.json" with { type: "json" };
import recordedPlans from "../src/fixtures/recordedPlanRows.json" with { type: "json" };
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import { mockSuggestionOverview } from "../src/fixtures/weeklySuggestionOverview";

// Every test reads the example league, never the shipped tree: the history it routes is
// read through the tree the gate finds, which moves when the site publishes a directory.
test.beforeEach(async ({ page }) => {
  await installLeagueMocks(page);
});

/** A week's button in the overview, which opens the week under the table. */
function weekButton(page: Page, language: "tr" | "en", gameweek: number) {
  const { common, suggestionHistory } = MESSAGES[language];
  return page.getByRole("button", {
    name: `${common.gameweekShort(gameweek)}, ${suggestionHistory.gameweek(gameweek)}`,
    exact: true,
  });
}

/** The opened week's own card, under the overview. */
const openedWeek = (page: Page) => page.locator('[data-zone="history-week"]');

for (const language of ["tr", "en"] as const) {
  test(`the suggested move expands without inventing settled scores in ${language}`, async ({
    page,
  }) => {
    const historyDocument = structuredClone(fixture);
    const [plain, , chip] = recordedPlans;
    // The fixture's Top 100 record without the manager's word.
    const settingOnly: Record<string, unknown> = { ...recordedPlans[1] };
    delete settingOnly.managers_word;
    Object.assign(historyDocument.payload.weeks[0], {
      status: "unsettled",
      reason: "not_settled",
      suggested: null,
      actual: null,
      net_difference: null,
      players: [],
      outcome_snapshot_id: null,
      outcome_captured_at_utc: null,
      // The plain plan stands last, behind the week's plans under a setting, a word, a chip and
      // a rival, each with a captain of its own, so the card cannot show one of them unseen.
      recorded_plans: [
        {
          ...settingOnly,
          published_path: "advice/101/saf-puan/1/top100-30.json",
          top100_weight: 30,
          captain: "Player 3",
        },
        {
          ...plain,
          published_path: "advice/101/saf-puan/1/hoca-sozu.json",
          managers_word: true,
          captain: "Player 4",
        },
        { ...chip, captain: "Player 5" },
        {
          ...plain,
          published_path: "advice/101/ortak-koru/1/vs-102.json",
          strategy: "ortak-koru",
          rival_entry_id: 102,
          captain: "Player 6",
        },
        { ...plain, moves: [{ player_out: "Player 2", player_in: "#18" }] },
      ],
    });
    // An earlier week whose plain plan moves nobody.
    historyDocument.payload.weeks.push(
      Object.assign({}, historyDocument.payload.weeks[0], { gameweek: 3, recorded_plans: [plain] }),
    );
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.route("**/data/league/history/101.json", (route) =>
      route.fulfill({ json: historyDocument }),
    );
    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto("/league/352490/members/101/history");
    await weekButton(page, language, 4).click();
    const { suggestionHistory: copy, leagueMembers, decision } = MESSAGES[language];
    const details = page
      .locator("details")
      .filter({ has: page.getByText(copy.recordedPlans, { exact: true }) });
    await expect(details).not.toHaveAttribute("open");
    await expect(openedWeek(page).getByRole("table")).toHaveCount(0);
    await details.locator("summary").click();
    await expect(
      details.getByText(`${leagueMembers.strategies["saf-puan"].name}, ${decision.week(1)}`),
    ).toBeVisible();
    await expect(details.getByText(`${copy.captain}: Player 8`)).toBeVisible();
    await expect(details.getByRole("listitem")).toHaveText([
      `${leagueMembers.out}: Player 2; ${leagueMembers.in}: #18`,
    ]);
    await expect(details).not.toContainText(copy.noRecordedMoves);
    for (const other of ["Player 1", "#17", "Player 3", "Player 4", "Player 5", "Player 6"]) {
      await expect(details).not.toContainText(other);
    }
    await expectNoSidewaysOverflow(page);
    await page.reload();
    await weekButton(page, language, 4).click();
    await expect(details).not.toHaveAttribute("open");
    await weekButton(page, language, 3).click();
    await details.locator("summary").click();
    await expect(details.getByText(copy.noRecordedMoves, { exact: true })).toBeVisible();
    await expect(details.getByRole("listitem")).toHaveCount(0);
  });
}

test("member can open recorded history and inspect the Python-scored result on mobile", async ({
  page,
}, testInfo) => {
  const historyDocument = structuredClone(fixture);
  historyDocument.payload.entry_id = 35249001;
  await page.route("**/data/league/history/35249001.json", (route) =>
    route.fulfill({ json: historyDocument }),
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/league/352490/members/35249001");
  // The history is in the menu.
  await page.getByRole("button", { name: "Menüyü aç" }).click();
  await page
    .getByRole("dialog", { name: "Menü" })
    .getByRole("link", { name: "Haftalık geçmiş", exact: true })
    .click();
  await expect(page).toHaveURL(/\/35249001\/history$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Haftalık öneri geçmişi");
  await weekButton(page, "tr", 4).click();
  await expect(openedWeek(page).getByText("Fark:")).toContainText("−2,0");
  // The suggested players stand closed until a tap opens them.
  await expect(page.getByRole("row", { name: /Player 8 MID/ })).toBeHidden();
  await page.getByText("Önerilen oyuncular", { exact: true }).click();
  await expect(page.getByRole("row", { name: /Player 8 MID/ })).toContainText("Kaptan (x2)");
  await expectNoSidewaysOverflow(page);
  await atRest(page);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("history-mobile.png"), fullPage: true });
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Haftalık öneri geçmişi");
});

test("unsettled, missing and invalid publications never display an invented comparison", async ({
  page,
}) => {
  const pending = structuredClone(fixture);
  Object.assign(pending.payload.weeks[0], {
    status: "unsettled",
    reason: "not_settled",
    suggested: null,
    actual: null,
    net_difference: null,
    players: [],
    outcome_snapshot_id: null,
    outcome_captured_at_utc: null,
  });
  await page.route("**/data/league/history/101.json", (route) => route.fulfill({ json: pending }));
  await page.goto("/league/352490/members/101/history");
  await weekButton(page, "tr", 4).click();
  await expect(openedWeek(page).getByText("Sonuç kesinleşmedi", { exact: true })).toBeVisible();
  await expect(openedWeek(page).getByRole("table")).toHaveCount(0);
  await page.unroute("**/data/league/history/101.json");
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ status: 404, body: "{}" }),
  );
  await page.reload();
  await expect(page.getByText("Kayıt yok", { exact: true })).toBeVisible();
  await page.unroute("**/data/league/history/101.json");
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ json: { ...fixture, contract_version: "bad" } }),
  );
  await page.reload();
  await expect(page.getByText("Geçmiş okunamadı", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Yeniden dene" })).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});

test("overview accumulates weeks, preserves totals while scrolling and opens weekly detail", async ({
  page,
}, testInfo) => {
  await page.route("**/data/league/history/101.json", (route) =>
    route.fulfill({ json: mockSuggestionOverview() }),
  );
  await page.goto("/league/352490/members/101/history");
  const overview = page.getByRole("region", { name: "Genel bakış" });
  await expect(overview.getByRole("row", { name: /^Toplam/ })).toContainText("624,0");
  await expect(overview.getByRole("row", { name: /^Toplam/ })).toContainText("610,0");
  await expect(overview.getByRole("row", { name: /^Toplam/ })).toContainText("+14,0");
  // The week buttons print a short word, and their names start with it (WCAG 2.5.3). The rule
  // is experimental, so axe runs it only when asked.
  await atRest(page);
  expect(
    (await new AxeBuilder({ page }).withRules(["label-content-name-mismatch"]).analyze())
      .violations,
  ).toEqual([]);
  await expect(
    overview
      .getByRole("row")
      .filter({ has: page.getByRole("button", { name: "OH4, Oyun haftası 4", exact: true }) }),
  ).toContainText("−2,0");
  await expect(
    overview
      .getByRole("row")
      .filter({ has: page.getByRole("button", { name: "OH5, Oyun haftası 5", exact: true }) }),
  ).toContainText("+4,0");
  expect(await overview.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(
    true,
  );
  await overview.scrollIntoViewIfNeeded();
  await overview.evaluate((element) => {
    element.scrollTop = element.scrollHeight;
  });
  await expect(overview.getByRole("button", { name: "Oyun haftası 14" })).toBeVisible();
  await expect(overview.getByRole("rowheader", { name: "Toplam", exact: true })).toBeInViewport();
  await page.screenshot({ path: testInfo.outputPath("overview-desktop.png"), fullPage: true });
  // A tap on a week's row, here on a figure, opens the week under the table, which stays,
  // and brings the week's name into view.
  const five = overview
    .getByRole("row")
    .filter({ has: weekButton(page, "tr", 5) })
    .getByRole("cell")
    .first();
  await five.click();
  const heading = openedWeek(page).getByRole("heading", { name: "Oyun haftası 5", exact: true });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  await expect(openedWeek(page).getByText("Fark:")).toContainText("+6,0");
  await expect(weekButton(page, "tr", 5)).toHaveAttribute("aria-pressed", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  await overview.evaluate((element) => {
    element.scrollTop = 0;
    element.scrollLeft = element.scrollWidth;
  });
  await overview.scrollIntoViewIfNeeded();
  await expect(
    overview.getByRole("button", { name: "OH4, Oyun haftası 4", exact: true }),
  ).toBeInViewport();
  await expectNoSidewaysOverflow(page);
  await atRest(page);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("overview-mobile.png"), fullPage: true });
});
