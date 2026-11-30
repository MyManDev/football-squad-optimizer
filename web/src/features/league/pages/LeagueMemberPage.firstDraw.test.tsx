/**
 * The member page's first draw: behind its skeleton it waits, until each has answered once,
 * for the reads it makes itself that decide what stands above the decision (the calendar, and
 * on a published league's decision page the scoreboard and the history the latest week's card
 * is drawn from), so the page is drawn once and nothing on it moves down when they arrive. It
 * never waits for a read it does not make, for a forwarded league's scoreboard or on a tool's
 * page, nor longer than FIRST_DRAW_WAIT_MS once the squad is held, nor at all for a squad that
 * cannot be read; and once drawn for a member it never goes back to the skeleton, whatever a
 * read made again or a prefetch does.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import fixture from "../../../fixtures/weeklySuggestionHistory.json";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { memberAddress, memberToolAddress } from "../../../lib/leagueAddresses";
import { EXAMPLE_LEAGUE, stubTree, withLeague } from "../../../testSupport/league";
import { LeagueDataMissing, type LeagueTree } from "../data";
import type { SuggestionHistory } from "../history/historyData";
import { LeagueContext } from "../LeagueContext";
import { leagueKeys } from "../queries";
import type { LeagueViewEnvelope, Scoreboard, ScoreboardGameweek } from "../types";
import { FIRST_DRAW_WAIT_MS } from "./firstDraw";
import { LeagueMemberPage } from "./LeagueMemberPage";

const ENTRY = 35249001;
const LEAGUE = EXAMPLE_LEAGUE.leagueId;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;
const SCORED = SQUAD.payload.scored_gameweek!;
const copy = MESSAGES.tr.leagueMembers;

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  // A read failed before anything asks for it is not an unhandled rejection; whatever asks
  // for it still sees the failure.
  void promise.catch(() => undefined);
  return { promise, resolve, reject };
}

/** The scored week, finished and checked, with the member's net unless `members` says else. */
function week(members: ScoreboardGameweek["members"]): ScoreboardGameweek {
  return {
    gameweek: SCORED,
    deadline_utc: "2026-08-15T17:30:00Z",
    finished: true,
    data_checked: true,
    average_entry_score: 57,
    highest_score: 113,
    ours: null,
    top100: null,
    members,
    members_mean_net: 61.4,
    members_counted: 12,
  };
}

/** The league's scoreboard; with `mine`, its finished week holds the member's net. */
function scoreboard(mine = true): LeagueViewEnvelope<Scoreboard> {
  return {
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-08-22T04:10:00Z",
    source_kind: "live",
    payload: {
      season: SQUAD.payload.season,
      league_id: SQUAD.payload.league_id,
      source_snapshot_id: "fpl-live-20260822T040000Z-0123456789ab",
      captured_at_utc: "2026-08-22T04:00:00Z",
      cohort_snapshot_id: null,
      cohort_picks_snapshot_id: null,
      gameweeks: [
        week(
          mine
            ? [{ entry_id: ENTRY, points: 78, hit_cost: 4, net: 74, total_points: 132 }]
            : [{ entry_id: 35249002, points: 61, hit_cost: 0, net: 61, total_points: 120 }],
        ),
      ],
      cumulative: {
        through_gameweek: SCORED,
        gameweeks: [SCORED],
        members_mean_total_points: 61.4,
        members_counted: 12,
        average_entry_score: 57,
      },
    },
  };
}

/** The member's suggestion history with the scored week settled. */
function history(): SuggestionHistory {
  const value = structuredClone(fixture) as SuggestionHistory;
  value.payload.entry_id = ENTRY;
  value.payload.weeks[0]!.gameweek = SCORED;
  return value;
}

/** The page's reads; each test makes the one it is about wait, fail or answer. */
const reads = {
  squad: vi.fn<LeagueTree["entrySquad"]>(),
  scoreboard: vi.fn<LeagueTree["scoreboard"]>(),
  raw: vi.fn<LeagueTree["raw"]>(),
};
/** The calendar's read: the site's fetch of fixtures.json. */
let calendar: () => Promise<Response>;
let tree: LeagueTree;
const clients: QueryClient[] = [];

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"],
  });
  reads.squad.mockReset().mockResolvedValue(SQUAD);
  reads.scoreboard.mockReset().mockResolvedValue(scoreboard());
  reads.raw.mockReset().mockImplementation(async (relative) => {
    if (relative === `history/${ENTRY}.json`) return history();
    throw new LeagueDataMissing(relative);
  });
  calendar = async () => new Response("", { status: 404 });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("data/fixtures.json") ? calendar() : new Response("", { status: 404 }),
    ),
  );
  tree = stubTree({
    members: async () => mockLeagueMembersEnvelope,
    entrySquad: reads.squad,
    entryAdviceIndex: async () => mockEntryAdviceIndex(ENTRY),
    entryAdvice: async () => mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1),
    scoreboard: reads.scoreboard,
    raw: reads.raw,
  });
});

afterEach(() => {
  cleanup();
  for (const client of clients.splice(0)) client.clear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Opens the member's page at `path`, under the published league or a forwarded tree. */
function open({
  path = memberAddress(LEAGUE, ENTRY),
  forwarded = false,
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
}: { path?: string; forwarded?: boolean; client?: QueryClient } = {}) {
  clients.push(client);
  const routes = (
    <Routes>
      <Route path="/league/:leagueId/members/:entryId/:tool?" element={<LeagueMemberPage />} />
    </Routes>
  );
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[path]}>
          {forwarded ? (
            <LeagueContext.Provider value={{ league: EXAMPLE_LEAGUE, tree, forwarded: true }}>
              {routes}
            </LeagueContext.Provider>
          ) : (
            withLeague(routes)
          )}
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return client;
}

/**
 * Lets the reads that have answered reach the page. The fake clock puts a zero timer set while
 * timers run a millisecond ahead, so each turn moves it on by one: a few milliseconds in all,
 * far short of FIRST_DRAW_WAIT_MS.
 */
async function settle() {
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
  }
}

async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

const skeleton = () => screen.queryByText(copy.loadingEntry);
const decision = () => screen.queryByRole("region", { name: copy.decisionTitle });
/** The latest week's card, drawn from the scoreboard. */
const lastWeekCard = () => document.querySelector(`[data-last-week="${SCORED}"]`);

/** Makes one of the page's reads wait for the test, and returns how to answer it. */
function holdBack(read: "calendar" | "scoreboard" | "history") {
  if (read === "calendar") {
    const answer = deferred<Response>();
    calendar = () => answer.promise;
    return {
      answer: () => answer.resolve(new Response("", { status: 404 })),
      fail: () => answer.reject(new TypeError("Failed to fetch")),
    };
  }
  if (read === "scoreboard") {
    const answer = deferred<LeagueViewEnvelope<Scoreboard>>();
    reads.scoreboard.mockImplementation(() => answer.promise);
    return {
      answer: () => answer.resolve(scoreboard()),
      fail: () => answer.reject(new Error("The scoreboard could not be read.")),
    };
  }
  const answer = deferred<unknown>();
  reads.raw.mockImplementation((relative) => {
    if (relative === `history/${ENTRY}.json`) return answer.promise;
    return Promise.reject(new LeagueDataMissing(relative));
  });
  return {
    answer: () => answer.resolve(history()),
    fail: () => answer.reject(new Error("The history could not be read.")),
  };
}

describe("the first draw", () => {
  it.each(["calendar", "scoreboard", "history"] as const)(
    "waits for the %s, then draws the page once with the latest week's card in it",
    async (read) => {
      const held = holdBack(read);
      open();
      await settle();
      expect(reads.scoreboard).toHaveBeenCalled();
      expect(skeleton()).not.toBeNull();
      expect(decision()).toBeNull();
      held.answer();
      await settle();
      expect(skeleton()).toBeNull();
      expect(decision()).not.toBeNull();
      expect(lastWeekCard()).not.toBeNull();
    },
  );

  it.each(["calendar", "scoreboard", "history"] as const)(
    "draws the page as soon as the %s fails",
    async (read) => {
      const held = holdBack(read);
      open();
      await settle();
      expect(skeleton()).not.toBeNull();
      held.fail();
      await settle();
      expect(skeleton()).toBeNull();
      expect(decision()).not.toBeNull();
    },
  );

  it("does not wait for a history it does not read, though another read of it is on its way", async () => {
    reads.scoreboard.mockResolvedValue(scoreboard(false));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    // The league gate starts the member's history before the page knows it will not read it.
    void client.prefetchQuery({
      queryKey: leagueKeys.suggestionHistory(LEAGUE, ENTRY),
      queryFn: () => new Promise<never>(() => undefined),
    });
    open({ client });
    await settle();
    expect(skeleton()).toBeNull();
    expect(decision()).not.toBeNull();
    expect(lastWeekCard()).toBeNull();
  });

  it("draws with what has arrived once it has waited its longest after the squad", async () => {
    holdBack("scoreboard");
    open();
    await settle();
    await wait(FIRST_DRAW_WAIT_MS - 100);
    expect(skeleton()).not.toBeNull();
    await wait(200);
    expect(skeleton()).toBeNull();
    expect(decision()).not.toBeNull();
    expect(lastWeekCard()).toBeNull();
  });

  it("does not wait for a forwarded league's scoreboard or history", async () => {
    holdBack("scoreboard");
    open({ forwarded: true });
    await settle();
    expect(reads.scoreboard).toHaveBeenCalled();
    expect(skeleton()).toBeNull();
    expect(decision()).not.toBeNull();
  });

  it("does not wait for the scoreboard on a tool's page", async () => {
    holdBack("scoreboard");
    open({ path: memberToolAddress(LEAGUE, ENTRY, "chips") });
    await settle();
    expect(skeleton()).toBeNull();
    expect(screen.getByRole("region", { name: copy.chipsAndTransfers })).toBeInTheDocument();
  });

  const failures: [string, () => Error, string][] = [
    ["not published", () => new LeagueDataMissing(`entries/${ENTRY}.json`), copy.entryNotAvailable],
    ["unreadable", () => new Error("The squad could not be read."), copy.entryUnreadable],
  ];
  it.each(failures)(
    "says at once that the squad is %s, while the calendar and the scoreboard are on their way",
    async (_, failure, title) => {
      holdBack("calendar");
      reads.squad.mockRejectedValue(failure());
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      // The league gate's read of the scoreboard, on its way.
      void client.prefetchQuery({
        queryKey: leagueKeys.scoreboard(LEAGUE),
        queryFn: () => new Promise<never>(() => undefined),
      });
      open({ client });
      await settle();
      expect(skeleton()).toBeNull();
      expect(screen.getByText(title)).toBeInTheDocument();
    },
  );
});

describe("once drawn", () => {
  it("never goes back to the skeleton when a failed read is read again or prefetched", async () => {
    reads.scoreboard.mockRejectedValueOnce(new Error("The scoreboard could not be read."));
    const client = open();
    await settle();
    const drawn = decision();
    expect(drawn).not.toBeNull();
    expect(lastWeekCard()).toBeNull();

    // The scoreboard read again (a connection back, say), and the history prefetched again
    // (the league gate does it when the address changes): neither answers yet.
    const again = holdBack("scoreboard");
    const historyAgain = holdBack("history");
    await act(async () => {
      void client.refetchQueries({ queryKey: leagueKeys.scoreboard(LEAGUE) });
      void client.prefetchQuery({
        queryKey: leagueKeys.suggestionHistory(LEAGUE, ENTRY),
        queryFn: () => tree.raw(`history/${ENTRY}.json`),
      });
    });
    await settle();
    expect(skeleton()).toBeNull();
    expect(decision()).toBe(drawn);

    // The scoreboard answers first. Its finished week makes the history wanted while that
    // read is still on its way, so only the page's own latch keeps the decision drawn.
    again.answer();
    await settle();
    expect(skeleton()).toBeNull();
    expect(decision()).toBe(drawn);

    historyAgain.answer();
    await settle();
    expect(skeleton()).toBeNull();
    expect(decision()).toBe(drawn);
    expect(lastWeekCard()).not.toBeNull();
  });
});
