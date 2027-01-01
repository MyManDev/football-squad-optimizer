/**
 * A site with a mocked FPL forwarder, for the specs about leagues the site does not publish:
 * the published example league in a directory whose line names a capture's table, a calendar,
 * and a forwarder that serves a classic league of two pages, a one-page league, a
 * head-to-head league and one team's bundle, or answers nothing at all. With the steps a
 * visitor takes there: the league number, who they are, and the sidebar's links.
 */

import { createHash } from "node:crypto";

import { expect, type Page } from "@playwright/test";

import fixture from "../src/fixtures/device-plan/instances.json" with { type: "json" };
import { bundleHolding, fixtureCaptureTable, STANDINGS_EXAMPLES } from "../src/fixtures/forwarder";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES, type Language } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";

export const CAPTURE = "fpl-live-20261016T060000Z-0123456789ab";
export const TABLE = fixtureCaptureTable(CAPTURE);
export const TABLE_BYTES = `${JSON.stringify({
  contract_version: "provisional_league_ui_v1",
  generated_at_utc: "2026-10-16T08:00:00Z",
  source_kind: "live",
  payload: TABLE,
})}\n`;
export const TABLE_SHA = createHash("sha256").update(TABLE_BYTES, "utf8").digest("hex");
export const FIRST = STANDINGS_EXAMPLES.first_page;
export const LAST = STANDINGS_EXAMPLES.last_page;
export const LEAGUE = FIRST.league.id;
export const HEAD_TO_HEAD = 4242;
/** A classic league whose whole table is its first page: the example page's rows, and no more. */
export const ONE_PAGE = 5150;
export const PUBLISHED = mockLeagueMembersEnvelope.payload;
export const ENTRY = FIRST.results[0]!.entry;
export const member = fixture.members[2]!;
// The parity fixture member's fifteen, the first eleven a legal formation.
export const FIFTEEN = [101, 111, 114, 115, 116, 131, 132, 136, 139, 154, 155, 105, 123, 148, 156];
export const WORTH = Object.values(member.entry.sell_tenths).reduce((sum, price) => sum + price, 0);
export const BUNDLE = bundleHolding(ENTRY, TABLE.gameweek, FIFTEEN, {
  bank: member.entry.bank_tenths,
  value: member.entry.bank_tenths + WORTH,
  captain: 132,
  vice: 139,
});
export const MARKED = { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" };
/** A head-to-head league's table, as the forwarder serves it (fpl_h2h_standings_v1). */
export const CUP = {
  contract_version: "fpl_h2h_standings_v1",
  league: { id: HEAD_TO_HEAD, name: "Synthetic Cup", scoring: "h2h" },
  page: 1,
  has_next: false,
  source_time: "2026-10-19T17:30:00.000Z",
  results: [
    {
      entry: 7001,
      entry_name: "Cup Team 1",
      player_name: "Cup Manager 1",
      rank: 1,
      rank_sort: 1,
      last_rank: null,
      total: 27,
      matches_played: 9,
      matches_won: 9,
      matches_drawn: 0,
      matches_lost: 0,
      points_for: 600,
    },
  ],
};

/**
 * The published example league in a directory whose line names the capture's table, a
 * calendar with both weeks open, and the forwarder up or down. Returns what it was asked.
 */
export async function serveSite(
  page: Page,
  forwarder: "up" | "down",
  closed = false,
  language: Language = "tr",
) {
  await page.addInitScript((value) => localStorage.setItem("squadopt.language", value), language);
  await installLeagueMocks(page);
  await page.route("**/data/leagues.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        contract_version: "league_directory_v1",
        generated_at_utc: "2026-10-16T08:00:00Z",
        source_kind: "live",
        payload: {
          leagues: [
            {
              league_id: PUBLISHED.league_id,
              league_name: PUBLISHED.league_name,
              season: PUBLISHED.season,
              gameweek: PUBLISHED.gameweek,
              path: "league",
              device_plan: `device/${CAPTURE}/device-plan.json`,
              device_plan_sha256: TABLE_SHA,
            },
          ],
        },
      }),
    }),
  );
  await page.route(/\/data\/device\//, (route) =>
    route.fulfill({ contentType: "application/json", body: TABLE_BYTES }),
  );
  await page.route("**/data/fixtures.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        contract_version: "fixtures_v1",
        generated_at_utc: "2026-10-16T08:00:00Z",
        source_kind: "live",
        payload: {
          season: TABLE.season,
          source_snapshot_id: CAPTURE,
          captured_at_utc: "2026-10-16T06:00:00Z",
          current_gameweek: PUBLISHED.gameweek,
          unscheduled_count: 0,
          gameweeks: [PUBLISHED.gameweek, TABLE.gameweek].map((gameweek) => ({
            gameweek,
            deadline_utc: closed ? "2020-01-01T00:00:00Z" : "2999-01-01T00:00:00Z",
            fixtures: [],
          })),
        },
      }),
    }),
  );
  const asked: string[] = [];
  await page.route("**/api/v1/fpl/**", (route) => {
    const { pathname, search } = new URL(route.request().url());
    asked.push(`${pathname}${search}`);
    if (forwarder === "down") {
      // A forwarder that is not deployed: the site's shell answers its paths.
      return route.fulfill({ contentType: "text/html", body: "<!doctype html><html></html>" });
    }
    const answer = (status: number, value: unknown) =>
      route.fulfill({ status, headers: MARKED, body: JSON.stringify(value) });
    if (pathname === `/api/v1/fpl/standings/${LEAGUE}`) {
      return answer(200, search === "?page=1" ? FIRST : LAST);
    }
    if (pathname === `/api/v1/fpl/standings/${ONE_PAGE}`) {
      return answer(200, {
        ...FIRST,
        league: { ...FIRST.league, id: ONE_PAGE, name: "Synthetic Five" },
        has_next: false,
      });
    }
    if (pathname === `/api/v1/fpl/standings/${HEAD_TO_HEAD}`) {
      return answer(404, { error: "head_to_head_league", league: HEAD_TO_HEAD });
    }
    if (pathname === `/api/v1/fpl/h2h/${HEAD_TO_HEAD}/standings`) {
      return answer(200, CUP);
    }
    if (pathname === "/api/v1/fpl/seasons") {
      return answer(200, {
        contract_version: "fpl_entry_seasons_v1",
        source_time: "2026-10-19T17:30:00.000Z",
        seasons: new URL(route.request().url()).searchParams
          .get("entries")!
          .split(",")
          .map((entry) => ({
            entry: Number(entry),
            status: "not_found",
            copy: null,
            season: null,
          })),
      });
    }
    if (pathname === `/api/v1/fpl/entry/${ENTRY}/bundle` && search === `?gw=${TABLE.gameweek}`) {
      return answer(
        200,
        closed
          ? {
              ...BUNDLE,
              current_week: {
                entry_id: ENTRY,
                gameweek: TABLE.gameweek,
                pick_order: FIFTEEN,
                captain: 132,
                vice: 139,
                active_chip: null,
                transfer_cost: 0,
              },
            }
          : BUNDLE,
      );
    }
    return answer(404, { error: "not_found" });
  });
  return asked;
}

/** Types a league number on the entry page and asks for it. */
export async function typeLeague(page: Page, league: number, language: Language = "tr") {
  const copy = MESSAGES[language];
  await page.goto("/optimizer");
  await page.getByLabel(copy.leagueEntry.label, { exact: true }).fill(String(league));
  await page.getByRole("button", { name: copy.leagueEntry.submit, exact: true }).click();
}

/**
 * The member step a forwarded league has like a published one: the visitor says they are the
 * first member of the standings page, by the names the step lists.
 */
export async function sayWhoYouAre(page: Page, language: Language = "tr") {
  await expect(
    page.getByRole("heading", { level: 1, name: MESSAGES[language].memberPicker.title }),
  ).toBeVisible();
  await page.getByRole("button", { name: new RegExp(FIRST.results[0]!.entry_name) }).click();
}

/** The sidebar's link to a page, behind the phone's menu button below 768 px. */
export async function openFromSidebar(page: Page, name: string, language: Language = "tr") {
  const menu = page.getByRole("button", { name: MESSAGES[language].shell.openMenu, exact: true });
  if (await menu.isVisible()) await menu.click();
  await page.locator("#sidebar nav").getByRole("link", { name, exact: true }).click();
}
