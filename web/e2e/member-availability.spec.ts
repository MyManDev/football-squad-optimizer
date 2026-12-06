import { expect, test } from "@playwright/test";
import { mockEntryAdviceIndex, mockEntryAdviceEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";

const ENTRY = 35249001;
const index = mockEntryAdviceIndex(ENTRY);

for (const language of ["tr", "en"] as const) {
  test(`no index cannot cause a guessed advice request or infinite loading in ${language}`, async ({
    page,
  }) => {
    const copy = MESSAGES[language].leagueMembers;
    const reads: string[] = [];
    await page.addInitScript((value) => localStorage.setItem("squadopt.language", value), language);
    await installLeagueMocks(page);
    await page.route(`**/data/league/advice/${ENTRY}/index.json`, (route) =>
      route.fulfill({ status: 404, body: "{}" }),
    );
    page.on("request", (request) => {
      if (
        /data\/league\/advice\/.*\.json/.test(request.url()) &&
        !request.url().endsWith("index.json")
      )
        reads.push(request.url());
    });
    await page.goto(`/league/352490/members/${ENTRY}`);
    await expect(page.getByText(copy.publicationStates["index-missing"].title)).toBeVisible();
    await expect(page.getByRole("button", { name: copy.computeButton })).toBeDisabled();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(reads).toEqual([]);
  });
}

// A link written while the page still offered rival strategies and play modes opens the
// most-points plan for the window it asks for. The strategy and the rival it names are not
// read: the published rival file is never asked for, and a rival number is never printed.
for (const { query, window } of [
  { query: "mode=fark-yarat&window=5&rival=99999999", window: 5 },
  { query: `mode=ortak-koru&rival=${index.payload.computed[0]!.rival_entry_id}`, window: 1 },
  { query: "mode=agresif&window=3", window: 3 },
] as const) {
  test(`an old link with ${query} shows the most-points plan over ${MESSAGES.en.decision.week(window)}`, async ({
    page,
  }) => {
    const { leagueMembers: copy, decision } = MESSAGES.tr;
    const reads: string[] = [];
    await installLeagueMocks(page);
    page.on("request", (request) => {
      if (
        /data\/league\/advice\/.*\.json/.test(request.url()) &&
        !request.url().endsWith("index.json")
      )
        reads.push(new URL(request.url()).pathname);
    });
    await page.goto(`/league/352490/members/${ENTRY}?${query}`);
    const plan = `${copy.strategies["saf-puan"].name} · ${decision.week(window)}`;
    const settings = page.getByRole("region", { name: copy.planTitle });
    await expect(settings.getByText(copy.planNow(plan), { exact: true })).toBeVisible();
    await expect(settings.locator(`input[name="window"][value="${window}"]`)).toBeChecked();
    await expect(page.getByTestId("member-selection-summary")).toHaveText(plan);
    const captain = mockEntryAdviceEnvelope(ENTRY, "saf-puan", window).payload.captain!;
    await expect(page.locator('[aria-labelledby="entry-advice-title"]')).toContainText(
      captain.name,
    );
    await expect(page.getByText(copy.publicationStates["not-listed"].title)).toHaveCount(0);
    expect(reads).toEqual([`/data/league/advice/${ENTRY}/saf-puan/${window}.json`]);
    await expect(page.locator("main")).not.toContainText("99999999");
  });
}

for (const [state, language] of (["tr", "en"] as const).flatMap((language) =>
  (["index-error", "empty", "declared", "wrong-path"] as const).map(
    (state) => [state, language] as const,
  ),
)) {
  test(`publication ${state} keeps the squad without a guessed advice read in ${language}`, async ({
    page,
  }) => {
    const reads: string[] = [];
    const pair = index.payload.computed[0]!;
    const copy = MESSAGES[language].leagueMembers;
    await page.addInitScript(
      (language) => localStorage.setItem("squadopt.language", language),
      language,
    );
    await installLeagueMocks(page);
    const payload =
      state === "empty"
        ? { ...index.payload, strategies: [], windows: {}, computed: [] }
        : state === "declared"
          ? {
              ...index.payload,
              computed: [],
              unavailable: [
                {
                  strategy: "saf-puan",
                  rival_entry_id: null,
                  reason: "Raw producer diagnostic: probability 97% chance",
                },
              ],
            }
          : state === "wrong-path"
            ? {
                ...index.payload,
                computed: [{ ...pair, path: "advice/999/fark-yarat/1/vs-999.json" }],
              }
            : index.payload;
    await page.route(`**/data/league/advice/${ENTRY}/index.json`, (route) =>
      route.fulfill({
        status: state === "index-error" ? 503 : 200,
        contentType: "application/json",
        body: JSON.stringify({ ...index, payload }),
      }),
    );
    page.on("request", (request) => {
      if (
        /data\/league\/advice\/.*\.json/.test(request.url()) &&
        !request.url().endsWith("index.json")
      )
        reads.push(request.url());
    });
    await page.goto(`/league/352490/members/${ENTRY}`);
    const issue =
      state === "index-error" || state === "wrong-path"
        ? "index-error"
        : state === "declared"
          ? "declared-unavailable"
          : "not-listed";
    await expect(page.getByText(copy.publicationStates[issue].title)).toBeVisible();
    await expect(page.getByRole("button", { name: copy.computeButton })).toBeDisabled();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    if (state === "declared") {
      await expect(page.getByText("Raw producer diagnostic: probability 97% chance")).toHaveCount(
        0,
      );
    }
    expect(reads).toEqual([]);
  });
}
