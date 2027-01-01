import { expect, test, type Page } from "@playwright/test";

import { MESSAGES } from "../src/i18n/messages";
import {
  BUNDLE,
  ENTRY,
  FIRST,
  HEAD_TO_HEAD,
  LAST,
  LEAGUE,
  MARKED,
  member,
  ONE_PAGE,
  openFromSidebar,
  PUBLISHED,
  sayWhoYouAre,
  serveSite,
  TABLE,
  typeLeague,
} from "./forwardedSite";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * #983 step 4 with a mocked FPL forwarder: a classic league the site does not publish, typed
 * on the entry page, asks who the visitor is from the forwarder's standings, as a published
 * league does, and then opens their own page with the plan the device solves (the real worker
 * and solver) from the newest capture table the directory names; its League page, the table,
 * opens from the sidebar. A head-to-head league takes the same steps to its own table. With
 * the forwarder down, a typed league cannot be opened and the listed league still opens from
 * the published tree. `/entry/<id>` opens one team on its own.
 */

const copy = MESSAGES.tr;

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

/** The device's plan on the page: the real worker solved it, and its moves are named. */
async function expectDevicePlan(page: Page) {
  await page.locator("[data-device-compute]").click();
  await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 60_000 });
  const names = new Map(TABLE.players.map((player) => [player.id, player.name]));
  for (const move of member.reference.moves) {
    await expect(page.getByText(names.get(move.in!)!).first()).toBeVisible();
  }
}

test("a typed unlisted league asks who you are, then opens your page with a device plan", async ({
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
  // Its members list, as for a published league: who the visitor is comes first, and the
  // table is not drawn before they have said.
  await expect(page).toHaveURL(`/league/${LEAGUE}/members`);
  await expect(
    page.getByRole("heading", { level: 1, name: copy.memberPicker.title }),
  ).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await sayWhoYouAre(page);
  // Then their own page, which the device plans for.
  await expect(page).toHaveURL(`/league/${LEAGUE}/members/${ENTRY}`);
  await expect(
    page.getByRole("heading", { level: 1, name: FIRST.results[0]!.entry_name }),
  ).toBeVisible();
  await expectDevicePlan(page);
  expect(asked).toContain(`/api/v1/fpl/entry/${ENTRY}/bundle?gw=${TABLE.gameweek}`);
  // The typed league is the visitor's league now, as a published league entered by its number.
  expect(await page.evaluate(() => localStorage.getItem("squadopt.league"))).toBe(String(LEAGUE));
  // The member page is the same one a published league draws, and so is the menu, save the
  // two pages that read the suggestions the site recorded: a league it does not publish keeps
  // none, so VS SQUADOPT and the weekly history are not listed.
  const menu = page.locator("#sidebar nav");
  await expect(menu.getByRole("link", { name: copy.shell.league, exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: copy.shell.history, exact: true })).toHaveCount(0);
  await expect(menu.getByRole("link", { name: copy.shell.vsSquadopt, exact: true })).toHaveCount(0);

  // The League page from the sidebar, as in a published league: the table, read page by page.
  await openFromSidebar(page, copy.shell.league);
  await expect(page).toHaveURL(`/league/${LEAGUE}/members`);
  await expect(page.getByRole("heading", { level: 1, name: FIRST.league.name! })).toBeVisible();
  await page.getByRole("button", { name: copy.forwarded.nextPage }).click();
  await expect(page.getByRole("link", { name: LAST.results[0]!.entry_name })).toBeVisible();
  await expect(page.getByRole("button", { name: copy.forwarded.nextPage })).toBeDisabled();
  // Each page of the table, the game's events and the page's members' seasons are read once,
  // the seasons together, whichever page asked first.
  const reads = (prefix: string) => asked.filter((path) => path.startsWith(prefix));
  expect(reads("/api/v1/fpl/standings/")).toEqual([
    `/api/v1/fpl/standings/${LEAGUE}?page=1`,
    `/api/v1/fpl/standings/${LEAGUE}?page=2`,
  ]);
  expect(reads("/api/v1/fpl/events")).toEqual(["/api/v1/fpl/events"]);
  expect(reads("/api/v1/fpl/seasons")).toEqual([
    `/api/v1/fpl/seasons?entries=${FIRST.results.map((row) => row.entry).join(",")}`,
  ]);
});

test("a forwarded league's history and VS addresses open the member's own page", async ({
  page,
}) => {
  await serveSite(page, "up");
  await typeLeague(page, LEAGUE);
  await sayWhoYouAre(page);
  await expect(page).toHaveURL(`/league/${LEAGUE}/members/${ENTRY}`);
  // Both pages read the suggestions the site recorded, which a league it does not publish has
  // none of: a link kept from before opens the member's own page instead.
  for (const tool of ["history", "vs"]) {
    await page.goto(`/league/${LEAGUE}/members/${ENTRY}/${tool}`);
    await expect(page).toHaveURL(`/league/${LEAGUE}/members/${ENTRY}`);
    await expect(
      page.getByRole("heading", { level: 1, name: FIRST.results[0]!.entry_name }),
    ).toBeVisible();
  }
});

/** A team `serveSite` has no document for: the example squad under the row's own number. */
async function serveTeam(page: Page, row: { entry: number; entry_name: string }) {
  await page.route(`**/api/v1/fpl/entry/${row.entry}/bundle?*`, (route) =>
    route.fulfill({
      headers: MARKED,
      json: {
        ...BUNDLE,
        entry_id: row.entry,
        entry: { ...BUNDLE.entry, id: row.entry, name: row.entry_name },
      },
    }),
  );
}

test("a visitor from page 1 is not asked again on a team opened from page 2", async ({ page }) => {
  const theirs = LAST.results[0]!;
  await serveSite(page, "up");
  await serveTeam(page, theirs);
  await typeLeague(page, LEAGUE);
  await sayWhoYouAre(page);
  await openFromSidebar(page, copy.shell.league);
  await page.getByRole("button", { name: copy.forwarded.nextPage }).click();
  await page.getByRole("link", { name: theirs.entry_name }).click();
  const team = page.getByRole("heading", { level: 1, name: theirs.entry_name });
  await expect(team).toBeVisible();
  // Opened again, the page reads its league afresh, and the visitor is still the one they said.
  await page.reload();
  await expect(team).toBeVisible();
  await expect(page.getByRole("heading", { name: copy.memberPicker.title })).toHaveCount(0);
  expect(await page.evaluate(() => sessionStorage.getItem("squadopt.member"))).toContain(
    `"entryId":${ENTRY}`,
  );
});

test("a one-page league asks who you are, and its League page is the one a published league has", async ({
  page,
}) => {
  await serveSite(page, "up");
  await typeLeague(page, ONE_PAGE);
  await expect(page).toHaveURL(`/league/${ONE_PAGE}/members`);
  // Every name is on the step's list, so the step links no table.
  await expect(page.getByRole("link", { name: copy.memberPicker.findInTable })).toHaveCount(0);
  await sayWhoYouAre(page);
  await expect(page).toHaveURL(`/league/${ONE_PAGE}/members/${ENTRY}`);
  await expect(
    page.getByRole("heading", { level: 1, name: FIRST.results[0]!.entry_name }),
  ).toBeVisible();
  await openFromSidebar(page, copy.shell.league);
  await expect(page).toHaveURL(`/league/${ONE_PAGE}/members`);
  await expect(page.getByRole("heading", { level: 1, name: "Synthetic Five" })).toBeVisible();
  // The published League page: its own table, with the visitor's row marked.
  const table = page.locator("#league-member-list");
  await expect(table).toBeVisible();
  await expect(table.locator("tr[aria-current='true']")).toContainText(
    FIRST.results[0]!.entry_name,
  );
  await expectNoSidewaysOverflow(page);
});

test("a typed head-to-head league asks who you are, and its League page is its own table", async ({
  page,
}) => {
  await serveSite(page, "up");
  await typeLeague(page, HEAD_TO_HEAD);
  await expect(page).toHaveURL(`/league/${HEAD_TO_HEAD}/members`);
  await expect(
    page.getByRole("heading", { level: 1, name: copy.memberPicker.title }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Cup Team 1/ }).click();
  await expect(page).toHaveURL(`/league/${HEAD_TO_HEAD}/members/7001`);
  await openFromSidebar(page, copy.shell.league);
  await expect(page).toHaveURL(`/league/${HEAD_TO_HEAD}/members`);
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
  await page.goto("/optimizer");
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
  test(`a long league reaches a distant page and returns to it from a device plan at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await serveSite(page, "up");
    // The visitor stands on the table's last page, far past the pages the step reads.
    const far = {
      ...FIRST.results[0]!,
      entry: 920300,
      entry_name: "Far Example Team",
      player_name: "Far Example Manager",
      rank: 20300,
    };
    await serveTeam(page, far);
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
          results: number === 1 ? FIRST.results : number === 406 ? [far] : [],
        }),
      });
    });
    await typeLeague(page, 239);
    // Entered as any league is: who the visitor is first. The step lists the first names of a
    // league this long, and links its open table for a visitor further down.
    await expect(page).toHaveURL("/league/239/members");
    await expect(
      page.getByRole("heading", { level: 1, name: copy.memberPicker.title }),
    ).toBeVisible();
    await page.getByRole("link", { name: copy.memberPicker.findInTable, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Turkey" })).toBeVisible();
    const field = page.getByRole("textbox", { name: copy.forwarded.page, exact: true });
    await field.fill("406");
    await page.getByRole("button", { name: copy.forwarded.go, exact: true }).click();
    await expect(page).toHaveURL("/league/239/members?page=406");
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
    // The visitor's own row on that page, then who they are, asked on their own page, whose
    // list holds the names of the page they came from.
    await page.getByRole("link", { name: far.entry_name }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: copy.memberPicker.title }),
    ).toBeVisible();
    await page.getByRole("button", { name: new RegExp(far.entry_name) }).click();
    const team = page.getByRole("heading", { level: 1, name: far.entry_name });
    await expect(team).toBeVisible();
    await expect(page).toHaveURL(`/league/239/members/${far.entry}`);
    await expectDevicePlan(page);
    // The sidebar's league link, as on a published league's page (behind the phone's menu
    // button); the table opens at the page the tab last read, with the visitor still named.
    await openFromSidebar(page, copy.shell.league);
    await expect(page).toHaveURL("/league/239/members?page=406");
    await expect(page.getByRole("cell", { name: "20300", exact: true })).toBeVisible();
    // The menu's other pages stand behind the step too: it still knows the visitor there, and
    // reads no page of the table to look for them.
    await openFromSidebar(page, copy.shell.xray);
    await expect(page.getByRole("heading", { level: 1, name: copy.shell.xray })).toBeVisible();
    await openFromSidebar(page, copy.shell.thisWeek);
    await expect(team).toBeVisible();
    expect(await page.evaluate(() => sessionStorage.getItem("squadopt.member"))).toContain(
      `"entryId":${far.entry}`,
    );
    expect(pages).toEqual([1, 406]);
  });
}
