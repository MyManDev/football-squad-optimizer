import { expect, test, type Page } from "@playwright/test";

import history from "../src/fixtures/weeklySuggestionHistory.json" with { type: "json" };
import {
  exampleBundle,
  exampleMember,
  forwardedLive,
  STANDINGS_EXAMPLES,
} from "../src/fixtures/forwarder";
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { FIRST_DRAW_WAIT_MS } from "../src/features/league/pages/firstDraw";
import { installLeagueMocks } from "./leagueMocks";
import {
  closedWeek,
  exampleWeek,
  FIFTEEN,
  forwardedActivity,
  forwardedBundle,
  forwardedCalendar,
  forwardedSite,
  MARKED,
  serveCalendar,
} from "./liveWeek";

/**
 * The member page is drawn once and stays where it was drawn while its later reads arrive.
 * Its first draw waits, at most FIRST_DRAW_WAIT_MS after the squad, for the calendar that
 * closes the week and, on a published league, the scoreboard and history the latest week's card
 * is drawn from; a forwarded league's scoreboard, one read per member, is never waited for. The
 * live week's card has its place kept while its first read is on its way, where what the page
 * holds says a card is coming. Before this, measured on the site itself on 30 Nov 2026, the
 * live card, the calendar and the latest week's card arriving above the decision brought the
 * Cumulative Layout Shift of the member page and /entry to 0.17 to 0.68; the guard here is the
 * metric's own "good" bound.
 */

const ENTRY = 35249001;
const { gameweek, season } = mockEntrySquadEnvelopes[ENTRY]!.payload;
/** Cumulative Layout Shift a page may have and still be called good. */
const GOOD_CLS = 0.1;
const DECISION = "section[aria-labelledby='entry-advice-title']";

interface LayoutRecord {
  shifts: number[];
  decisionAt: number | null;
  decisionY: number | null;
  holdSeen: boolean;
}

/**
 * Records every layout shift no input caused, from the first paint; when and where the
 * decision was first drawn; and whether the live card's kept place was ever drawn.
 */
async function recordShifts(page: Page) {
  await page.addInitScript((selector) => {
    const record = {
      shifts: [] as number[],
      decisionAt: null as number | null,
      decisionY: null as number | null,
      holdSeen: false,
    };
    (window as unknown as { __layout: typeof record }).__layout = record;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & {
        value: number;
        hadRecentInput: boolean;
      })[]) {
        if (!entry.hadRecentInput) record.shifts.push(entry.value);
      }
    }).observe({ type: "layout-shift", buffered: true });
    new MutationObserver(() => {
      if (document.querySelector("[data-member-live-hold]")) record.holdSeen = true;
      const decision = document.querySelector(selector);
      if (decision !== null && record.decisionAt === null) {
        record.decisionAt = performance.now();
        record.decisionY = decision.getBoundingClientRect().top + window.scrollY;
      }
    }).observe(document, { subtree: true, childList: true });
  }, DECISION);
}

const layout = (page: Page) =>
  page.evaluate(() => (window as unknown as { __layout: LayoutRecord }).__layout);

const cumulativeShift = async (page: Page) =>
  (await layout(page)).shifts.reduce((sum, value) => sum + value, 0);

/** Where the decision stands on the page now. */
const decisionY = (page: Page) =>
  page
    .locator(DECISION)
    .evaluate((section) => section.getBoundingClientRect().top + window.scrollY);

/** Holds a read of `pattern` back by `ms`, then lets the routes before it answer. */
async function slow(page: Page, pattern: string, ms: number) {
  await page.route(pattern, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, ms));
    await route.fallback();
  });
}

/** A read the spec answers when it says so. */
function gate() {
  let open: () => void = () => undefined;
  const opened = new Promise<void>((resolve) => (open = resolve));
  return { open, opened };
}

/** A forwarder answer. */
const answer = (status: number, body: unknown) => ({
  status,
  headers: MARKED,
  body: JSON.stringify(body),
});

for (const width of [375, 1280]) {
  test(`the member page does not move when its later reads arrive at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await recordShifts(page);
    await closedWeek(page);
    // The reads that decide what stands above the decision arrive after the squad.
    await slow(page, "**/data/fixtures.json", 400);
    await slow(page, "**/data/league/scoreboard.json", 400);
    // The live week's first read answers only when the spec lets it.
    const bundle = gate();
    await page.route("**/api/v1/fpl/**", async (route) => {
      const { pathname } = new URL(route.request().url());
      if (pathname === `/api/v1/fpl/entry/${ENTRY}/bundle`) {
        await bundle.opened;
        return route.fulfill(
          answer(200, exampleBundle(ENTRY, gameweek, exampleMember(ENTRY, gameweek))),
        );
      }
      if (pathname === `/api/v1/fpl/live/${gameweek}`) {
        return route.fulfill(
          answer(200, {
            contract_version: "week_activity_v1",
            week: forwardedLive("finished", gameweek),
            activity: null,
          }),
        );
      }
      return route.fulfill(answer(404, { error: "not_found" }));
    });
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
    await page.goto(`/league/352490/members/${ENTRY}`);

    // The week has kicked off, so the card is expected: its place is kept above the decision
    // while the first read is on its way.
    const hold = page.locator("[data-member-live-hold]");
    await expect(hold).toBeVisible();
    const before = await decisionY(page);

    bundle.open();
    await expect(page.locator("[data-member-live-score]")).toBeVisible();
    await expect(hold).toHaveCount(0);
    // The decision may move by less than 64 px, a little more than a row of players with its
    // margin and gap: the kept place has room for one row of players and no substitution, and
    // this read lists no players and two substitutions, so the decision moves up by about
    // 46 px. Without the kept place this card pushed it down by its whole height and a gap,
    // about 465 px on a desktop and 525 px on a phone.
    expect(Math.abs((await decisionY(page)) - before)).toBeLessThan(64);
    expect(await cumulativeShift(page)).toBeLessThan(GOOD_CLS);
  });

  for (const [status, error] of [
    [503, "upstream_unavailable"],
    [404, "entry_not_found"],
  ] as const) {
    test(`a first live read refused with ${status} moves nothing at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await recordShifts(page);
      // Half an hour past the deadline, an hour before the first kickoff: FPL is still being
      // updated, and nothing the page holds says a card is coming.
      const kickoff = new Date(Date.now() + 60 * 60_000).toISOString();
      await closedWeek(page, exampleWeek(gameweek, [kickoff, kickoff, kickoff]));
      await page.route("**/api/v1/fpl/**", async (route) => {
        const { pathname } = new URL(route.request().url());
        if (pathname === `/api/v1/fpl/entry/${ENTRY}/bundle`) {
          // A refusal comes after a round trip, not at once.
          await new Promise((resolve) => setTimeout(resolve, 600));
          return route.fulfill(answer(status, { error }));
        }
        return route.fulfill(answer(404, { error: "not_found" }));
      });
      await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
      const refused = page.waitForResponse((response) => response.url().includes("/bundle?gw="));
      await page.goto(`/league/352490/members/${ENTRY}`);
      await expect(page.getByTestId("deadline-passed")).toBeVisible();
      const before = await decisionY(page);
      await refused;
      await page.waitForLoadState("networkidle");
      await expect(page.locator("[data-member-live-score]")).toHaveCount(0);
      expect((await layout(page)).holdSeen).toBe(false);
      expect(Math.abs((await decisionY(page)) - before)).toBeLessThan(1);
      expect(await cumulativeShift(page)).toBeLessThan(GOOD_CLS);
    });
  }

  test(`the place kept during matches has room for the picks being played at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await recordShifts(page);
    // One team on its own, half an hour into the live week's afternoon matches: its gate holds
    // the team's bundle and the capture's table before the page is drawn.
    const now = Date.now();
    const kickoff = now - 30 * 60_000;
    const entry = STANDINGS_EXAMPLES.first_page.results[0]!.entry;
    await forwardedSite(page, null, 7);
    await serveCalendar(page, forwardedCalendar(7, kickoff));
    const live = gate();
    await page.route("**/api/v1/fpl/**", async (route) => {
      const { pathname, search } = new URL(route.request().url());
      if (pathname === `/api/v1/fpl/entry/${entry}/bundle` && search === "?gw=7") {
        return route.fulfill(answer(200, forwardedBundle(entry, 7, 7, FIFTEEN)));
      }
      if (pathname === "/api/v1/fpl/live/7" && search === "?view=activity") {
        await live.opened;
        return route.fulfill(
          answer(200, forwardedActivity(7, kickoff, new Date(now - 60_000).toISOString())),
        );
      }
      return route.fulfill(answer(404, { error: "not_found" }));
    });
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
    await page.goto(`/entry/${entry}`);

    const hold = page.locator("[data-member-live-hold]");
    await expect(hold).toBeVisible();
    await expect(hold.locator("[data-hold-players]")).toBeAttached();
    const before = await decisionY(page);

    live.open();
    const card = page.locator("[data-member-live-score]");
    await expect(card.getByRole("img", { name: "Maç sürüyor" }).first()).toBeVisible();
    await expect(hold).toHaveCount(0);
    // The same bound as above: the kept place counts the eleven's picks whose matches are on
    // by the calendar, and the read lists those who have played in them, and the scorers.
    expect(Math.abs((await decisionY(page)) - before)).toBeLessThan(64);
    expect(await cumulativeShift(page)).toBeLessThan(GOOD_CLS);
  });

  test(`the latest week's card is drawn whole, its suggestion in it, at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await recordShifts(page);
    // The mocked league's open week, so nothing of the live week stands above the decision; the
    // scoreboard holds the member's net for the finished week before it, and the history its
    // suggestion's score.
    const scored = gameweek - 1;
    await installLeagueMocks(page);
    await page.route("**/data/league/scoreboard.json", (route) =>
      route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          contract_version: "provisional_league_ui_v1",
          generated_at_utc: "2026-08-22T04:10:00Z",
          source_kind: "live",
          payload: {
            season,
            league_id: 352490,
            source_snapshot_id: "fpl-live-20260822T040000Z-0123456789ab",
            captured_at_utc: "2026-08-22T04:00:00Z",
            cohort_snapshot_id: null,
            cohort_picks_snapshot_id: null,
            gameweeks: [
              {
                gameweek: scored,
                deadline_utc: "2026-08-15T17:30:00Z",
                finished: true,
                data_checked: true,
                average_entry_score: 57,
                highest_score: 113,
                ours: null,
                top100: null,
                members: [{ entry_id: ENTRY, points: 78, hit_cost: 4, net: 74, total_points: 132 }],
                members_mean_net: 61.4,
                members_counted: 12,
              },
            ],
            cumulative: {
              through_gameweek: scored,
              gameweeks: [scored],
              members_mean_total_points: 61.4,
              members_counted: 12,
              average_entry_score: 57,
            },
          },
        }),
      }),
    );
    // The history comes a second late, still inside the first draw's wait.
    await page.route(`**/data/league/history/${ENTRY}.json`, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1_000));
      const document = structuredClone(history);
      document.payload.entry_id = ENTRY;
      document.payload.weeks[0]!.gameweek = scored;
      return route.fulfill({ contentType: "application/json", body: JSON.stringify(document) });
    });
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
    await page.goto(`/league/352490/members/${ENTRY}`);

    await expect(page.locator(`[data-last-week="${scored}"]`)).toContainText(
      MESSAGES.tr.leagueMembers.lastWeekSuggested("20"),
    );
    await page.waitForLoadState("networkidle");
    const first = (await layout(page)).decisionY!;
    expect(Math.abs((await decisionY(page)) - first)).toBeLessThan(1);
    expect(await cumulativeShift(page)).toBeLessThan(GOOD_CLS);
  });
}

test("a forwarded league's member page draws its decision while the league's season reads wait", async ({
  page,
}) => {
  // A league the site does not publish, thirty members on its first standings page: its
  // scoreboard reads one season per member, and the forwarder starts at most 25 reads in every
  // ten seconds.
  const page1 = STANDINGS_EXAMPLES.first_page;
  const rows = Array.from({ length: 30 }, (_, index) => ({
    ...page1.results[0]!,
    entry: page1.results[0]!.entry + index,
    entry_name: `Example Team ${index + 1}`,
    player_name: `Example Manager ${index + 1}`,
    rank: index + 1,
    rank_sort: index + 1,
    total: 600 - index,
  }));
  const member = rows[0]!;
  const league = page1.league.id;
  await forwardedSite(
    page,
    {
      leagueId: league,
      entryId: member.entry,
      managerName: member.player_name,
      teamName: member.entry_name,
      leagueName: null,
    },
    7,
  );
  // An open week: nothing of the live week is read.
  await serveCalendar(page, forwardedCalendar(7, Date.now() + 86_400_000));
  const seasons = gate();
  let askedSeasons = 0;
  let answeredSeasons = 0;
  await page.route("**/api/v1/fpl/**", async (route) => {
    const { pathname, search } = new URL(route.request().url());
    const path = pathname.replace("/api/v1/fpl", "");
    if (path === `/standings/${league}` && search === "?page=1") {
      return route.fulfill(answer(200, { ...page1, has_next: false, results: rows }));
    }
    if (path === `/entry/${member.entry}/bundle` && search === "?gw=7") {
      return route.fulfill(answer(200, forwardedBundle(member.entry, 7, 6, FIFTEEN)));
    }
    if (path === "/events") {
      return route.fulfill(
        answer(200, {
          contract_version: "fpl_events_v1",
          source_time: "2026-10-19T17:30:00.000Z",
          events: [],
        }),
      );
    }
    if (/^\/entry\/\d+\/season$/.test(path)) {
      askedSeasons += 1;
      await seasons.opened;
      answeredSeasons += 1;
      return route.fulfill(answer(404, { error: "not_found" })).catch(() => undefined);
    }
    return route.fulfill(answer(404, { error: "not_found" }));
  });
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  await recordShifts(page);
  await page.goto(`/league/${league}/members/${member.entry}`);

  await expect(page.locator(DECISION)).toBeVisible();
  const { decisionAt } = await layout(page);
  const bundleAnswered = await page.evaluate(
    () =>
      performance.getEntriesByType("resource").find((entry) => entry.name.includes("/bundle?gw="))
        ?.responseEnd ?? null,
  );
  // Drawn as soon as the gate has bound the squad, inside the first draw's longest wait, while
  // the scoreboard is still being read: some seasons asked, the rest held by the forwarder's
  // budget for the next ten seconds, and not one answered.
  expect(decisionAt! - bundleAnswered!).toBeLessThan(FIRST_DRAW_WAIT_MS);
  await expect.poll(() => askedSeasons).toBeGreaterThan(0);
  expect(askedSeasons).toBeLessThan(rows.length);
  expect(answeredSeasons).toBe(0);
  seasons.open();
});
