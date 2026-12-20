import { createHash } from "node:crypto";

import { expect, test, type Page } from "@playwright/test";

import fixture from "../src/fixtures/device-plan/instances.json" with { type: "json" };
import { bundleHolding, fixtureCaptureTable, STANDINGS_EXAMPLES } from "../src/fixtures/forwarder";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * #983 step 4 with a mocked FPL forwarder: a classic league the site does not publish, typed
 * on the entry page, opens from the forwarder's standings, and a member chosen from it opens
 * with the plan the device solves (the real worker and solver) from the newest capture table
 * the directory names. A head-to-head id is named. With the forwarder down, a typed league
 * cannot be opened and the listed league still opens from the published tree. `/entry/<id>`
 * opens one team on its own.
 */

const copy = MESSAGES.tr;
const CAPTURE = "fpl-live-20261016T060000Z-0123456789ab";
const TABLE = fixtureCaptureTable(CAPTURE);
const TABLE_BYTES = `${JSON.stringify({
  contract_version: "provisional_league_ui_v1",
  generated_at_utc: "2026-10-16T08:00:00Z",
  source_kind: "live",
  payload: TABLE,
})}\n`;
const TABLE_SHA = createHash("sha256").update(TABLE_BYTES, "utf8").digest("hex");
const FIRST = STANDINGS_EXAMPLES.first_page;
const LAST = STANDINGS_EXAMPLES.last_page;
const LEAGUE = FIRST.league.id;
const HEAD_TO_HEAD = 4242;
const PUBLISHED = mockLeagueMembersEnvelope.payload;
const ENTRY = FIRST.results[0]!.entry;
const member = fixture.members[2]!;
// The parity fixture member's fifteen, the first eleven a legal formation.
const FIFTEEN = [101, 111, 114, 115, 116, 131, 132, 136, 139, 154, 155, 105, 123, 148, 156];
const WORTH = Object.values(member.entry.sell_tenths).reduce((sum, price) => sum + price, 0);
const BUNDLE = bundleHolding(ENTRY, TABLE.gameweek, FIFTEEN, {
  bank: member.entry.bank_tenths,
  value: member.entry.bank_tenths + WORTH,
  captain: 132,
  vice: 139,
});
const MARKED = { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" };
/** A head-to-head league's table, as the forwarder serves it (fpl_h2h_standings_v1). */
const CUP = {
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
async function serveSite(page: Page, forwarder: "up" | "down", closed = false) {
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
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

for (const width of [375, 1280]) {
  test(`a closed public team keeps its squad and locked calculation panel at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const writes: string[] = [];
    page.on("request", (request) => {
      if (!["GET", "HEAD", "OPTIONS"].includes(request.method())) writes.push(request.url());
    });
    await serveSite(page, "up", true);
    await typeLeague(page, LEAGUE);
    await page.getByRole("link", { name: FIRST.results[0]!.entry_name }).click();
    await sayWhoYouAre(page);
    await expect(page.locator("[data-closed-week]")).toBeVisible();
    await expect(page.getByRole("heading", { name: copy.leagueMembers.memberSquad })).toBeVisible();
    await expect(page.locator("#kadro [data-player-motion]")).toHaveCount(15);
    // A closed week has no calculation to ask for, as on a published league's page.
    await expect(page.getByRole("button", { name: copy.leagueMembers.computeButton })).toHaveCount(
      0,
    );
    await expect(page.locator("[data-device-compute]")).toHaveCount(0);
    await expect(page.locator("[data-member-live-score]")).toHaveCount(0);
    await expectNoSidewaysOverflow(page);
    expect(writes).toEqual([]);
  });
}

/** Types a league number on the entry page and asks for it. */
async function typeLeague(page: Page, league: number) {
  await page.goto("/");
  await page.getByLabel(copy.leagueEntry.label, { exact: true }).fill(String(league));
  await page.getByRole("button", { name: copy.leagueEntry.submit, exact: true }).click();
}

/**
 * The member step a forwarded league has like a published one: the visitor says they are
 * the member whose row they opened, from the standings page's names.
 */
async function sayWhoYouAre(page: Page) {
  await page.getByRole("button", { name: new RegExp(FIRST.results[0]!.entry_name) }).click();
}

/** The device's plan on the page: the real worker solved it, and its moves are named. */
async function expectDevicePlan(page: Page) {
  await page.locator("[data-device-compute]").click();
  await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 60_000 });
  const names = new Map(TABLE.players.map((player) => [player.id, player.name]));
  for (const move of member.reference.moves) {
    await expect(page.getByText(names.get(move.in!)!).first()).toBeVisible();
  }
}

test("a typed unlisted league opens from the forwarder, and a member opens with a device plan", async ({
  page,
}) => {
  const asked = await serveSite(page, "up");
  // This test measures successful read caching. Transient failures may now be retried.
  await page.route("**/api/v1/fpl/events", (route) => {
    asked.push("/api/v1/fpl/events");
    return route.fulfill({
      headers: MARKED,
      json: {
        contract_version: "fpl_events_v1",
        source_time: "2026-10-19T17:30:00.000Z",
        events: [],
      },
    });
  });
  await typeLeague(page, LEAGUE);
  await expect(page).toHaveURL(`/league/${LEAGUE}`);
  await expect(page.getByRole("heading", { level: 1, name: FIRST.league.name! })).toBeVisible();
  await page.getByRole("button", { name: copy.forwarded.nextPage }).click();
  await expect(page.getByRole("link", { name: LAST.results[0]!.entry_name })).toBeVisible();
  await expect(page.getByRole("button", { name: copy.forwarded.nextPage })).toBeDisabled();
  // The league's own tree stands above the table: its scoreboard reads the game's events and,
  // in one request, the page's members' seasons, and nothing of them again for the second page.
  expect(asked).toEqual([
    `/api/v1/fpl/standings/${LEAGUE}?page=1`,
    "/api/v1/fpl/events",
    `/api/v1/fpl/seasons?entries=${FIRST.results.map((row) => row.entry).join(",")}`,
    `/api/v1/fpl/standings/${LEAGUE}?page=2`,
  ]);
  // The visitor's league stays the published one: a forwarded league is never chosen.
  expect(await page.evaluate(() => localStorage.getItem("squadopt.league"))).toBe(
    String(PUBLISHED.league_id),
  );

  await page.getByRole("button", { name: copy.forwarded.previousPage }).click();
  await page.getByRole("link", { name: FIRST.results[0]!.entry_name }).click();
  await expect(page).toHaveURL(`/league/${LEAGUE}/members/${ENTRY}`);
  await sayWhoYouAre(page);
  await expect(
    page.getByRole("heading", { level: 1, name: FIRST.results[0]!.entry_name }),
  ).toBeVisible();
  await expectDevicePlan(page);
  expect(asked).toContain(`/api/v1/fpl/entry/${ENTRY}/bundle?gw=${TABLE.gameweek}`);
  // The member page is the same one a published league draws: its history has an address in
  // the menu, while the forwarded league's history itself is not published yet.
  await expect(
    page.locator("#sidebar nav").getByRole("link", { name: copy.shell.history, exact: true }),
  ).toHaveAttribute("href", `/league/${LEAGUE}/members/${ENTRY}/history`);
});

test("forwarded history recovers through Retry after a transient season failure", async ({
  page,
}) => {
  await serveSite(page, "up");
  // The league's page asks for its members' seasons together, and the game answers for none.
  await page.route(/\/api\/v1\/fpl\/seasons\?/, (route) =>
    route.fulfill({ status: 503, headers: MARKED, json: { error: "upstream_unavailable" } }),
  );
  let healthy = false;
  let reads = 0;
  await page.route(`**/api/v1/fpl/entry/${ENTRY}/season`, (route) => {
    reads += 1;
    return route.fulfill({
      status: healthy ? 200 : 502,
      headers: MARKED,
      body: JSON.stringify(
        healthy
          ? {
              contract_version: "fpl_entry_season_v1",
              entry_id: ENTRY,
              source_time: "2026-10-19T17:30:00.000Z",
              weeks: [],
              chips: [],
            }
          : { error: "upstream_error" },
      ),
    });
  });
  await typeLeague(page, LEAGUE);
  await page.getByRole("link", { name: FIRST.results[0]!.entry_name }).click();
  await sayWhoYouAre(page);
  await page
    .locator("#sidebar nav")
    .getByRole("link", { name: copy.shell.history, exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: copy.suggestionHistory.unreadable }),
  ).toBeVisible();
  const failedReads = reads;
  healthy = true;
  await page.getByRole("button", { name: copy.suggestionHistory.retry, exact: true }).click();
  await expect(page.locator("[data-zone='history-header']")).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 1, name: copy.suggestionHistory.title }),
  ).toBeVisible();
  expect(reads).toBe(failedReads + 1);
});

test("a typed head-to-head league opens from its own table", async ({ page }) => {
  await serveSite(page, "up");
  await typeLeague(page, HEAD_TO_HEAD);
  await expect(page).toHaveURL(`/league/${HEAD_TO_HEAD}`);
  await expect(page.getByRole("heading", { level: 1, name: "Synthetic Cup" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Cup Team 1" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "9-0-0", exact: true })).toBeVisible();
});

test("with the forwarder down a typed league is not opened, and the listed league still is", async ({
  page,
}) => {
  const asked = await serveSite(page, "down");
  await typeLeague(page, LEAGUE);
  await expect(page.getByRole("status")).toHaveText(copy.leagueEntry.cannotOpen(LEAGUE));
  const listed = page.getByRole("navigation", { name: copy.leagueEntry.listedLeagues });
  await listed.getByRole("link", { name: PUBLISHED.league_name }).click();
  await expect(page).toHaveURL(`/league/${PUBLISHED.league_id}/members`);
  await expect(page.getByText(copy.leagueEntry.cannotOpen(LEAGUE))).toHaveCount(0);
  // The League page asks the forwarder for the members' seasons, for the chips they have left:
  // together first, then once each, as nothing here answers for several. The forwarder being
  // down, each answer is nothing.
  const members = PUBLISHED.members.filter((row) => row.member_kind === "human");
  await expect
    .poll(() => asked.filter((path) => path.endsWith("/season")).length)
    .toBe(members.length);

  // The published member page reads the published tree, and asks the forwarder only for each
  // player's newest flag and price, once (its live week only once a deadline has passed). The
  // forwarder being down, that read gives nothing and the page is the published tree's.
  const before = asked.length;
  const human = PUBLISHED.members.find((row) => row.member_kind === "human")!;
  await page.goto(`/league/${PUBLISHED.league_id}/members/${human.entry_id}`);
  await expect(page.getByRole("heading", { level: 1, name: human.team_name! })).toBeVisible();
  await expect.poll(() => asked.slice(before)).toEqual(["/api/v1/fpl/players"]);
  await expect(page.locator("[data-player-flag]")).toHaveCount(0);
});

test("/entry/<id> opens one team on its own with a device plan", async ({ page }) => {
  const asked = await serveSite(page, "up");
  await page.goto(`/entry/${ENTRY}`);
  await expect(page.getByRole("heading", { level: 1, name: BUNDLE.entry.name })).toBeVisible();
  await expectDevicePlan(page);
  // The team's own documents, and each player's newest flag and price, read once: the plan
  // takes the read the page made, which this forwarder answers with nothing.
  expect([...asked].sort()).toEqual(
    [`/api/v1/fpl/entry/${ENTRY}/bundle?gw=${TABLE.gameweek}`, "/api/v1/fpl/players"].sort(),
  );
  await expect(page.getByRole("link", { name: copy.forwarded.backToLeague })).toHaveCount(0);
});

test("a phone opens a team by ID and keeps the plan and navigation usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await serveSite(page, "up");
  await page.goto("/");
  await page.getByRole("button", { name: copy.leagueEntry.entryMode, exact: true }).click();
  await page.getByLabel(copy.leagueEntry.entryLabel, { exact: true }).fill(String(ENTRY));
  await page.getByRole("button", { name: copy.leagueEntry.entrySubmit, exact: true }).click();
  await expect(page).toHaveURL(`/entry/${ENTRY}`);
  await expectDevicePlan(page);
  await expectNoSidewaysOverflow(page);
  await page.getByRole("button", { name: copy.shell.openMenu, exact: true }).click();
  await page
    .locator("#sidebar")
    .getByRole("link", { name: copy.shell.fixtures, exact: true })
    .click();
  await expect(page).toHaveURL("/fixtures");
  await expect(page.getByRole("button", { name: copy.shell.openMenu, exact: true })).toBeVisible();
});

for (const width of [375, 1280]) {
  test(`Turkey reaches a distant page and returns to it from a device plan at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await serveSite(page, "up");
    const pages: number[] = [];
    await page.route("**/api/v1/fpl/standings/239?*", (route) => {
      const number = Number(new URL(route.request().url()).searchParams.get("page"));
      pages.push(number);
      return route.fulfill({
        headers: MARKED,
        body: JSON.stringify({
          ...FIRST,
          league: { ...FIRST.league, id: 239, name: "Turkey" },
          page: number,
          has_next: number < 406,
          results: number === 1 ? FIRST.results : [{ ...FIRST.results[0], rank: 20300 }],
        }),
      });
    });
    await page.goto("/");
    await page.getByRole("link", { name: copy.leagueEntry.turkey, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Turkey" })).toBeVisible();
    const field = page.getByRole("textbox", { name: copy.forwarded.page, exact: true });
    await field.fill("406");
    await page.getByRole("button", { name: copy.forwarded.go, exact: true }).click();
    await expect(page).toHaveURL("/league/239?page=406");
    await expect(page.getByRole("cell", { name: "20300", exact: true })).toBeVisible();
    await expect(page.getByRole("row")).toHaveCount(2);
    await expect(page.getByRole("button", { name: copy.forwarded.nextPage })).toBeDisabled();
    expect(pages).toEqual([1, 406]);
    await expectNoSidewaysOverflow(page);
    const controls = page
      .getByRole("form", { name: copy.forwarded.pagination })
      .locator("button, input");
    for (const control of await controls.all()) {
      const box = await control.boundingBox();
      expect(box!.height).toBeGreaterThanOrEqual(44);
      expect(box!.width).toBeGreaterThanOrEqual(44);
    }
    await page.getByRole("link", { name: FIRST.results[0]!.entry_name }).click();
    await sayWhoYouAre(page);
    await expectDevicePlan(page);
    // The sidebar's league link, as on a published league's page (behind the phone's menu
    // button); the table opens at the page the tab last read.
    if (width < 768) {
      await page.getByRole("button", { name: copy.shell.openMenu, exact: true }).click();
    }
    await page.getByRole("link", { name: copy.shell.league, exact: true }).click();
    await expect(page).toHaveURL("/league/239/members?page=406");
    await expect(page.getByRole("cell", { name: "20300", exact: true })).toBeVisible();
    expect(pages).toEqual([1, 406]);
  });
}
