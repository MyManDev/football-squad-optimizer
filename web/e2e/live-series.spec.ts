import { expect, test, type Page } from "@playwright/test";
import { installLeagueMocks } from "./leagueMocks";
import AxeBuilder from "@axe-core/playwright";
import { atRest } from "./atRest";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import { mockSuggestionOverview } from "../src/fixtures/weeklySuggestionOverview";
import type { Scoreboard } from "../src/features/league/types";
import { MESSAGES, type Language } from "../src/i18n/messages";

/**
 * Two finished weeks, GW4 and GW5. The Top-100 capture exists for GW5 only and the cumulative
 * row has no figure, so the table draws its five columns with empty cells in them.
 */
function weeklyScoreboard() {
  const history = mockSuggestionOverview();
  history.payload.weeks = history.payload.weeks.slice(0, 2);
  const view: Scoreboard = {
    season: history.payload.season,
    league_id: 352490,
    source_snapshot_id: history.payload.as_of_snapshot_id,
    captured_at_utc: history.generated_at_utc,
    cohort_snapshot_id: null,
    cohort_picks_snapshot_id: null,
    gameweeks: history.payload.weeks.map((week) => ({
      gameweek: week.gameweek,
      deadline_utc: week.deadline_utc!,
      finished: true,
      data_checked: true,
      average_entry_score: 50,
      highest_score: 120,
      ours: {
        net: 26,
        xi: 26,
        hits: 0,
        projected: 50,
        scoring_basis:
          week.gameweek === 4 ? "named_eleven_no_autosubs" : "official_autosub_captain_v2",
        vice_captain_named: week.gameweek !== 4,
      },
      // The Top-100 capture exists for the later week only; its column stays for it.
      top100:
        week.gameweek === 4
          ? null
          : {
              gameweek: week.gameweek,
              basis: "net",
              mean_score: 60,
              cohort_size: 100,
              final: true,
            },
      members: [
        {
          entry_id: 101,
          points: week.actual!.gross_points,
          net: week.actual!.net_points,
          hit_cost: week.actual!.transfer_hit_points,
          total_points: week.actual!.net_points,
        },
      ],
      members_mean_net: week.actual!.net_points,
      members_counted: 1,
    })),
    cumulative: {
      through_gameweek: 5,
      gameweeks: [4, 5],
      members_mean_total_points: null,
      members_counted: 1,
      average_entry_score: null,
    },
  };
  return {
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: history.generated_at_utc,
    source_kind: "live",
    payload: view,
  };
}

/** The League page in `language`, its weekly scoreboard drawn from `weeklyScoreboard()`. */
async function openScoreboard(page: Page, language: Language) {
  await page.addInitScript((value) => localStorage.setItem("squadopt.language", value), language);
  await installLeagueMocks(page);
  await page.route("**/data/league/scoreboard.json", (route) =>
    route.fulfill({ json: weeklyScoreboard() }),
  );
  await page.goto("/league/352490/members");
}

/** The table is named by the four figures it shows. */
function tableName(language: Language) {
  const { caption, figures } = MESSAGES[language].leagueScoreboard;
  return caption([figures.members, figures.top100, figures.average, figures.highest]);
}

/**
 * What axe finds in the scoreboard's region, named `name`. The scoreboard stands at the bottom
 * of the League page, whose other parts have their own specs.
 */
async function scoreboardViolations(page: Page, name: string) {
  const region = `[role="region"][aria-label="${name}"]`;
  return (await new AxeBuilder({ page }).include(region).analyze()).violations;
}

for (const language of ["en", "tr"] as const) {
  test(`the weekly scoreboard draws its five columns and fits a 390 px phone in ${language}`, async ({
    page,
  }) => {
    await openScoreboard(page, language);
    const copy = MESSAGES[language];
    const name = tableName(language);
    const scoreboard = page.getByRole("table", { name });
    await expect(scoreboard.getByRole("columnheader")).toHaveText([
      copy.leagueScoreboard.gameweek,
      copy.leagueScoreboard.members,
      copy.leagueScoreboard.top100,
      copy.leagueScoreboard.average,
      copy.leagueScoreboard.highest,
    ]);
    await expect(scoreboard.getByRole("rowheader")).toHaveText([
      "4",
      "5",
      copy.leagueScoreboard.cumulative(5),
    ]);
    // The week without a Top-100 figure has an empty cell, which a screen reader names.
    const firstWeek = scoreboard.locator("tbody tr").first().locator("td");
    await expect(firstWeek).toHaveText([
      language === "tr" ? "22,0" : "22.0",
      copy.leagueScoreboard.noFigure,
      "50",
      "120",
    ]);
    await expect(firstWeek.nth(1).locator(".visually-hidden")).toHaveText(
      copy.leagueScoreboard.noFigure,
    );
    await atRest(page);
    expect(await scoreboardViolations(page, name)).toEqual([]);
    await page.setViewportSize({ width: 390, height: 844 });
    const scrollRegion = page.getByRole("region", { name });
    // Resizing returns before the responsive layout and focus scrolling settle.
    await scrollRegion.scrollIntoViewIfNeeded();
    await expect(scrollRegion).toBeInViewport();
    await expect
      .poll(() => scrollRegion.evaluate((region) => region.scrollWidth - region.clientWidth))
      .toBe(0);
    await expect(scoreboard.getByRole("columnheader").last()).toBeInViewport();
    await atRest(page);
    expect(await scoreboardViolations(page, name)).toEqual([]);
    await expectNoSidewaysOverflow(page);
  });

  test(`the weekly scoreboard scrolls inside its region and never widens a 320 px page in ${language}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 740 });
    await openScoreboard(page, language);
    const region = page.getByRole("region", { name: tableName(language) });
    const scoreboard = region.getByRole("table");
    await expect(scoreboard.getByRole("rowheader").last()).toHaveText(
      MESSAGES[language].leagueScoreboard.cumulative(5),
    );
    // Measured in the page's own fonts, never in a fallback that happens to be narrower.
    await page.evaluate(async () => {
      await Promise.allSettled([...document.fonts].map((face) => face.load()));
      await document.fonts.ready;
    });
    await atRest(page);
    // The table is wider than the phone, so it scrolls in its region, and the words a screen
    // reader hears for the cumulative row's empty cells lie past the region's right edge.
    const table = await region.evaluate((node) => {
      const edge = node.getBoundingClientRect().right;
      const words = [...node.querySelectorAll("tfoot .visually-hidden")];
      return {
        overflow: node.scrollWidth - node.clientWidth,
        pastEdge: words.filter((word) => word.getBoundingClientRect().left >= edge).length,
      };
    });
    expect(table.overflow).toBeGreaterThan(0);
    expect(table.pastEdge).toBeGreaterThan(0);
    // Those words scroll with the table; nothing else on the page crosses the screen's edge.
    await expectNoSidewaysOverflow(page);
    // Scrolled to its end, the region shows the last column and the page stays where it was.
    // The scoreboard closes the League page, so the page first brings it into view.
    await region.scrollIntoViewIfNeeded();
    await region.evaluate((node) => {
      node.scrollLeft = node.scrollWidth;
    });
    await expect(scoreboard.getByRole("columnheader").last()).toBeInViewport();
    await expectNoSidewaysOverflow(page);
    expect(await page.evaluate(() => window.scrollX)).toBe(0);
  });
}
