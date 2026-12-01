import AxeBuilder from "@axe-core/playwright";
import { atRest } from "./atRest";
import { expect, test, type Page } from "@playwright/test";
import { MESSAGES } from "../src/i18n/messages";
import { mockEntryAdviceEnvelope, mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { adviceNotStored, installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

const apiOrigin = process.env.VITE_ADVICE_API_ORIGIN;

async function blocking(page: Page) {
  await atRest(page);
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations.filter((v) => ["serious", "critical"].includes(v.impact ?? ""));
}

const ENTRY = 35249001;

/**
 * A calendar for the mocked member's week and the two after it, in which every club of
 * the example squad and plan plays: at home in the first week, away in the second, and
 * the first club twice in the third (a double week). `alsoPlaying` adds clubs from outside
 * the eleven.
 */
function calendar(alsoPlaying: readonly string[] = []) {
  const squad = mockEntrySquadEnvelopes[ENTRY]!.payload;
  const plan = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1).payload;
  const clubs = [
    ...new Set([
      ...[...squad.starting_xi, ...(plan.starting_xi ?? [])].map((p) => p.team),
      ...alsoPlaying,
    ]),
  ];
  const side = (name: string, index: number) => ({
    team_id: index + 1,
    name,
    short_name: name.slice(0, 3).toUpperCase(),
  });
  const rival = { team_id: 99, name: "Visitors", short_name: "VIS" };
  const match = (id: number, home: ReturnType<typeof side>, away: ReturnType<typeof side>) => ({
    fixture_id: id,
    kickoff_utc: null,
    home,
    away,
    finished: false,
    home_score: null,
    away_score: null,
  });
  const teams = clubs.map(side);
  return {
    contract_version: "fixtures_v1",
    generated_at_utc: "2026-08-20T00:00:00Z",
    payload: {
      season: squad.season,
      source_snapshot_id: "fpl-live-mock",
      captured_at_utc: "2026-08-20T00:00:00Z",
      current_gameweek: squad.gameweek,
      unscheduled_count: 0,
      gameweeks: [
        {
          gameweek: squad.gameweek,
          deadline_utc: "2999-01-01T00:00:00Z",
          fixtures: teams.map((team, index) => match(index + 1, team, rival)),
        },
        {
          gameweek: squad.gameweek + 1,
          deadline_utc: "2999-01-08T00:00:00Z",
          fixtures: teams.map((team, index) => match(100 + index, rival, team)),
        },
        {
          gameweek: squad.gameweek + 2,
          deadline_utc: "2999-01-15T00:00:00Z",
          fixtures: [
            ...teams.map((team, index) => match(200 + index, team, rival)),
            match(300, rival, teams[0]!),
          ],
        },
      ],
    },
  };
}

test("a bench row cut on the narrowest phone ends in an ellipsis", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 812 });
  await installLeagueMocks(page);
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "en"));
  await page.goto(`/league/352490/members/${ENTRY}/current-squad`);
  await expect(
    page.getByRole("heading", { level: 2, name: MESSAGES.en.leagueMembers.memberSquad }),
  ).toBeVisible();
  // The longest of the mock's clubs beside the longest position word runs past its column.
  const ends = await page
    .locator("[class*='heldMeta']")
    .evaluateAll((rows) =>
      rows
        .filter((row) => row.scrollWidth > row.clientWidth)
        .map((row) => getComputedStyle(row).textOverflow),
    );
  expect(new Set(ends)).toEqual(new Set(["ellipsis"]));
});

test("the page's skeleton fits the narrowest phone while the squad is read", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 812 });
  await installLeagueMocks(page);
  // The squad's read is left unanswered, so the page stays on its skeleton.
  await page.route(new RegExp(`/data/league/entries/${ENTRY}\\.json(?:\\?.*)?$`), () => undefined);
  await page.goto(`/league/352490/members/${ENTRY}`);
  const waiting = MESSAGES.tr.leagueMembers.loadingEntry;
  await expect(page.getByRole("status").filter({ hasText: waiting })).toBeVisible();
  await expectNoSidewaysOverflow(page);
});

for (const language of ["tr", "en"] as const) {
  test(`member page fits a phone, with all primary plan settings on the page, in ${language}`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await installLeagueMocks(page);
    await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto("/league/352490/members/35249001?mode=saf-puan&window=3");
    const copy = MESSAGES[language];
    const members = copy.leagueMembers;

    // The decision names the selection it shows.
    const summary = page.getByTestId("member-selection-summary");
    await expect(summary).toContainText(copy.decision.week(3));
    await expect(summary).not.toContainText(members.top100Weight(0));
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: testInfo.outputPath(`member-top-${language}.png`) });

    // The advanced settings wait closed, on a phone as on a desktop, and do not widen the
    // page when opened. The tools are pages of their own.
    for (const title of [members.memberSquad, members.chipsAndTransfers]) {
      await expect(page.locator("main summary", { hasText: title })).toHaveCount(0);
    }
    const advanced = page
      .locator("main details")
      .filter({ has: page.locator("summary", { hasText: members.advancedSettings }) });
    await expect(advanced).toHaveCount(1);
    await expect(advanced).not.toHaveAttribute("open");
    await advanced.locator(":scope > summary").click();
    await expect(advanced).toHaveAttribute("open", "");
    await expectNoSidewaysOverflow(page);
    await advanced.locator(":scope > summary").click();
    // The squad section draws the plan's eleven upright on a phone, with the bench under it.
    const pitch = page.getByRole("list", { name: copy.squad.pitchLabel });
    await pitch.scrollIntoViewIfNeeded();
    await expect(pitch).toBeVisible();
    await expect(page.getByRole("region", { name: members.bench })).toBeVisible();
    await expectNoSidewaysOverflow(page);

    // The window plan lays each week out as a block instead of scrolling sideways, and
    // stays a table with its column names for a screen reader.
    const plan = page.getByRole("region", { name: members.windowTitle(3) });
    await expect(plan.locator("tbody tr")).toHaveCount(3);
    await expect(plan.getByRole("columnheader", { name: members.windowHits })).toBeAttached();
    await plan.scrollIntoViewIfNeeded();
    expect(
      await plan.evaluate((section) => {
        const table = section.querySelector("table")!;
        const edge = section.getBoundingClientRect().right + 1;
        return (
          table.scrollWidth <= table.clientWidth + 1 &&
          table.getBoundingClientRect().right <= edge &&
          [...table.querySelectorAll("tbody th, tbody td")].every(
            (cell) =>
              cell.getBoundingClientRect().right <= edge &&
              cell.scrollWidth <= cell.clientWidth + 1,
          )
        );
      }),
    ).toBe(true);
    // Every week's names are whole words on a line, not one letter per line.
    for (const row of await plan.locator("tbody tr").all()) {
      expect((await row.boundingBox())!.height).toBeLessThan(120);
    }
    await expectNoSidewaysOverflow(page);
    await page.screenshot({ path: testInfo.outputPath(`member-window-${language}.png`) });

    const settings = page.getByRole("region", { name: members.planTitle });
    const compute = settings.getByRole("button", { name: members.computeButton, exact: true });
    await expect(settings.getByRole("radio", { name: /^3 / })).toBeChecked();
    // The presets head the plan, and the Top 100 influence stays in front beside it (#1248).
    await expect(settings.getByRole("group", { name: members.templatesTitle })).toBeVisible();
    await expect(settings.getByRole("group", { name: /Top 100/ })).toBeVisible();
    await compute.scrollIntoViewIfNeeded();
    await expect(compute).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(await blocking(page)).toEqual([]);
    await expectNoSidewaysOverflow(page);
    await page.screenshot({ path: testInfo.outputPath(`member-settings-${language}.png`) });

    // Resizing preserves the same controls and selection without a second instance.
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(settings.getByRole("radio", { name: /^3 / })).toBeChecked();
    await expect(
      page.getByRole("button", { name: members.computeButton, exact: true }),
    ).toHaveCount(1);
    await expect(advanced).not.toHaveAttribute("open");
  });

  test(`each of the member's tool pages fits a phone, in ${language}`, async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await installLeagueMocks(page);
    await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    const members = MESSAGES[language].leagueMembers;
    const titles = {
      "current-squad": members.memberSquad,
      "what-if": members.whatIfTitle,
      duel: members.duelTitle,
      chips: members.chipsAndTransfers,
      card: members.cardTitle,
    };
    for (const [tool, title] of Object.entries(titles)) {
      await page.goto(`/league/352490/members/35249001/${tool}?mode=saf-puan&window=1`);
      await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();
      await expectNoSidewaysOverflow(page);
    }
  });

  test(`the sheet's transfer rows cut no name on a phone under 390 px in ${language}`, async ({
    page,
  }) => {
    const plan = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
    // The mock's own names fit any row; beside the tag at 360 px this one would be cut.
    const moves = mockEntryAdviceEnvelope(ENTRY, "agresif", 1).payload.moves.map((move) => ({
      ...move,
      player_in: { ...move.player_in!, short_name: "Szoboszlai" },
    }));
    await installLeagueMocks(page);
    await page.route(`**/data/league/advice/${ENTRY}/saf-puan/1.json`, (route) =>
      route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({ ...plan, payload: { ...plan.payload, moves } }),
      }),
    );
    // Every moved player's club is in the calendar, so each row prints its three-letter code.
    const moved = moves.flatMap((move) => [move.player_out!.team, move.player_in.team]);
    await page.route("**/data/fixtures.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar(moved)) }),
    );
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.setViewportSize({ width: 320, height: 664 });
    await page.goto(`/league/352490/members/${ENTRY}`);
    const copy = MESSAGES[language];
    await page.getByRole("banner").getByRole("button", { name: copy.shell.fixtures }).click();
    const sheet = page.getByRole("dialog", { name: copy.shell.fixtures });
    const transfers = sheet.getByRole("region", { name: copy.leagueMembers.railTransfers });
    await expect(transfers.locator("tbody tr").first().locator("td")).toHaveCount(3);
    const names = transfers.locator("[class*='name']");
    await expect(names).toHaveCount(moves.length * 2);

    for (const width of [320, 340, 360, 375]) {
      await page.setViewportSize({ width, height: 664 });
      const cut = await names.evaluateAll((all) =>
        all.filter((name) => name.scrollWidth > name.clientWidth).map((name) => name.textContent),
      );
      expect(cut, `the names cut at ${width} px`).toEqual([]);
    }
  });

  test(`a short phone can reach and operate settings without a drawer in ${language}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 375, height: 548 });
    await installLeagueMocks(page);
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto("/league/352490/members/35249001?mode=saf-puan&window=3");
    const copy = MESSAGES[language].leagueMembers;
    const settings = page.getByRole("region", { name: copy.planTitle });
    const window = settings.getByRole("radio", { name: /^3 / });
    await window.focus();
    await page.keyboard.press("ArrowRight");
    await expect(settings.getByRole("radio", { name: /^5 / })).toBeChecked();
    await expect(page).toHaveURL(/window=5/);
    const compute = settings.getByRole("button", { name: copy.computeButton, exact: true });
    await compute.scrollIntoViewIfNeeded();
    await expect(compute).toBeInViewport({ ratio: 1 });
    expect(
      await compute.evaluate((button) => {
        const b = button.getBoundingClientRect();
        return button.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2));
      }),
    ).toBe(true);
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page)).toEqual([]);
  });

  test(`a waiting computation stays compact and is echoed on the page in ${language}`, async ({
    page,
  }, testInfo) => {
    test.skip(
      !apiOrigin,
      "The build has no VITE_ADVICE_API_ORIGIN; a static build cannot enter a compute job.",
    );
    await page.setViewportSize({ width: 375, height: 667 });
    await installLeagueMocks(page);
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    const submissions: unknown[] = [];
    const squad = mockEntrySquadEnvelopes[35249001]!.payload;
    await page.route("**/api/v1/**", async (route) => {
      const headers = {
        "access-control-allow-origin": new URL(page.url()).origin,
        "access-control-allow-methods": "GET, POST, OPTIONS",
        "access-control-allow-headers": "content-type, idempotency-key",
      };
      if (route.request().method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (route.request().method() === "POST") submissions.push(route.request().postDataJSON());
      const url = route.request().url();
      if (route.request().method() === "GET" && new URL(url).pathname.endsWith("/advice")) {
        await adviceNotStored(route, headers);
        return;
      }
      const [status, body] = url.endsWith("/capabilities")
        ? [
            200,
            {
              contract_version: "league_capabilities_v1",
              league_id: squad.league_id,
              season: squad.season,
              gameweek: squad.gameweek,
              capture_snapshot_id: squad.source_snapshot_id,
              strategies: { "saf-puan": { windows: [1, 3, 5], requires_rival: false } },
              top100: { available: true, weights: [0, 20] },
              managers_word: { available: false },
            },
          ]
        : url.includes("/advice-jobs/")
          ? [200, { job_id: "mobile-waiting", status: "running" }]
          : route.request().method() === "POST"
            ? [202, { job_id: "mobile-waiting" }]
            : [404, { error: { code: "NOT_COMPUTED" } }];
      await route.fulfill({
        status: status as number,
        contentType: "application/json",
        headers,
        body: JSON.stringify(body),
      });
    });
    await page.goto("/league/352490/members/35249001?window=3");
    const copy = MESSAGES[language].leagueMembers;
    const settings = page.getByRole("region", { name: copy.planTitle });
    await settings.getByRole("radio", { name: /^5 / }).click();
    await settings.getByRole("radio", { name: "20", exact: true }).click();
    await expect(settings.getByRole("radio", { name: /^5 / })).toBeChecked();
    await expect(settings.getByRole("radio", { name: "20", exact: true })).toBeChecked();
    await expect(page).toHaveURL(/window=5.*top100=20/);
    expect(submissions).toEqual([]);
    await settings.getByRole("button", { name: copy.computeButton, exact: true }).click();
    const dock = page.locator("[data-compute-dock]");
    await expect(dock.getByText(copy.computeRunning, { exact: true })).toBeVisible();
    await expect(dock.getByRole("progressbar", { name: copy.computeRunning })).toBeVisible();
    // The published plan stays on the page during the wait, and says that it is the baseline.
    await expect(
      page
        .locator('[data-mark="decision"]')
        .getByText(copy.adviceBaselineWhileComputing, { exact: true }),
    ).toBeVisible();
    expect(submissions).toEqual([expect.objectContaining({ window: 5, top100_weight: 20 })]);
    await settings.screenshot({
      path: testInfo.outputPath(`member-selected-settings-${language}.png`),
    });
    const box = (await dock.boundingBox())!;
    expect(box.height).toBeLessThanOrEqual(667 * 0.45 + 1);
    await dock.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`member-waiting-${language}.png`) });

    // The result heading also retains the running state when settings scroll away.
    await expect(
      page.locator("main").getByText(copy.computeEcho(copy.computeEchoStates.running), {
        exact: true,
      }),
    ).toBeVisible();
    await expectNoSidewaysOverflow(page);
  });

  test(`the fixtures open as a sheet over the page from the phone bar in ${language}`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 664 });
    await installLeagueMocks(page);
    await page.route("**/data/fixtures.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar()) }),
    );
    await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto(`/league/352490/members/${ENTRY}`);
    const copy = MESSAGES[language];
    await expect(page.getByTestId("member-selection-summary")).toBeVisible();

    // The sheet is off the screen until the phone bar's 'Fikstür' opens it.
    const open = page.getByRole("banner").getByRole("button", { name: copy.shell.fixtures });
    await expect(open).toHaveAttribute("aria-controls", "fixture-sheet");
    await expect(open).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("dialog", { name: copy.shell.fixtures })).toHaveCount(0);
    await expect(page.locator("#fixture-sheet")).toBeHidden();

    await open.click();
    const sheet = page.getByRole("dialog", { name: copy.shell.fixtures });
    await expect(sheet).toBeVisible();
    await expect(page.locator("#fixture-sheet")).toHaveCSS("transform", "none");
    await expect(sheet).toHaveAttribute("aria-modal", "true");
    await expect(open).toHaveAttribute("aria-expanded", "true");
    const close = sheet.getByRole("button", { name: copy.shell.closeFixtures });
    await expect(close).toBeFocused();
    // It comes from the right, 350 px wide at most, as tall as the screen, above the scrim.
    const box = (await sheet.boundingBox())!;
    expect(box.x + box.width).toBeCloseTo(390, 0);
    expect(box.width).toBeLessThanOrEqual(350);
    expect(box.height).toBeCloseTo(664, 0);
    expect(
      await page.evaluate(() => {
        const sheet = document.getElementById("fixture-sheet")!.getBoundingClientRect();
        const middle = sheet.top + sheet.height / 2;
        const inside = document.elementFromPoint(sheet.left + sheet.width / 2, middle);
        const beside = document.elementFromPoint(sheet.left / 2, middle);
        return [!!inside?.closest("#fixture-sheet"), String(beside?.className).includes("scrim")];
      }),
    ).toEqual([true, true]);
    // On a screen shorter than its tables it scrolls inside itself, up and down only, and keeps
    // its close button in view at either end.
    await page.setViewportSize({ width: 390, height: 520 });
    const sheetBody = page.locator("#fixture-sheet");
    expect(await sheetBody.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(
      true,
    );
    expect(await sheetBody.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(
      true,
    );
    for (const to of ["bottom", "top"] as const) {
      await sheetBody.evaluate((element, where) => {
        element.scrollTop = where === "top" ? 0 : element.scrollHeight;
      }, to);
      await expect(close).toBeInViewport({ ratio: 1 });
    }
    // The page behind is locked and out of reach.
    await expect(page.locator("main")).toHaveAttribute("inert", "");
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow)).toBe(
      "hidden",
    );
    // The eleven and the transfers, three gameweeks each, home filled and away outlined.
    const eleven = sheet.getByRole("region", { name: copy.leagueMembers.railXi });
    await expect(eleven.locator("tbody tr")).toHaveCount(11);
    await expect(eleven.locator("tbody tr").first().locator("td")).toHaveCount(3);
    await expect(eleven.locator('[data-venue="home"]').first()).toBeVisible();
    await expect(eleven.locator('[data-venue="away"]').first()).toBeVisible();
    // Tab stays in the sheet.
    for (let step = 0; step < 6; step += 1) {
      await page.keyboard.press("Tab");
      expect(
        await page.evaluate(
          () =>
            document.activeElement === document.body ||
            !!document.activeElement?.closest("#fixture-sheet"),
        ),
      ).toBe(true);
    }
    expect(await blocking(page)).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`member-sheet-${language}.png`) });

    // Escape closes it and gives focus back to the phone bar's button.
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
    await expect(open).toBeFocused();
    await expect(page.locator("main")).not.toHaveAttribute("inert");
    // So does its close button, and so does the scrim.
    await open.click();
    await expect(close).toBeFocused();
    await close.click();
    await expect(page.getByRole("dialog", { name: copy.shell.fixtures })).toHaveCount(0);
    await open.click();
    await expect(page.getByRole("dialog", { name: copy.shell.fixtures })).toBeVisible();
    await page.locator("[class*=scrim]").click({ position: { x: 16, y: 300 } });
    await expect(page.getByRole("dialog", { name: copy.shell.fixtures })).toHaveCount(0);
    await expectNoSidewaysOverflow(page);
  });
}
