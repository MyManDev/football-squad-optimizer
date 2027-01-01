/**
 * LIVE's reads and what they draw, with the forwarder and the table injected: the page opens
 * with one read of each document, Yenile reads the live document alone, an older copy and a
 * read that is not answered keep the board shown, the week is the bundle's current week
 * however far the published squad has moved on, a team on its own has no rival, and a
 * head-to-head league sets the live week's opponent beside the member.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  mockDefaultRival,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { useLanguage } from "../../../i18n/context";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { PHONE_QUERY } from "../../../design/shell/layout";
import { MOTION_MS, REDUCED_MOTION_QUERY } from "../../../design/motion";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import { liveBeat, type BeatName } from "../../../testSupport/liveBeats";
import {
  testActivity,
  testFixtures,
  testPicks,
  testWeek,
  TEST_WEEK,
} from "../../../testSupport/liveWeek";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { MODEL_POP } from "../advice/modelSwitch";
import type { LivePhase } from "../../liveScore/liveWindow";
import type { WeekActivity } from "../../liveScore/weekActivity";
import type { MemberWeek } from "../../liveScore/weekLive";
import { PUBLISHED_HOLDINGS, type LeagueTree } from "../data";
import { FORWARDED_HOLDINGS } from "../forwarded/forwardedTree";
import { leagueKeys } from "../queries";
import type { PublishedLeague } from "../directory";
import { ForwardedLeagueContext, type ForwardedLeague } from "../forwarded/ForwardedLeagueContext";
import type { ForwarderResult, LiveReason } from "../forwarder/client";
import type { FplEntryBundle, FplH2hMatches } from "../forwarder/documents";
import { LeagueContext } from "../LeagueContext";
import type { EntrySquad, LeagueViewEnvelope } from "../types";
import { advanceRecap, liveBoard } from "../live/liveBoard";
import { liveDuel } from "../live/liveDuel";
import { LivePage } from "./LivePage";
import { signedWhole } from "../live/liveFormat";
import { forgetLooks, keepLook, readLook } from "../live/liveLooks";
import { APPEAR, FLASH, forgetLiveMotion, lookKey, lookOf } from "../live/liveMotion";
import type { LiveForwarder } from "../live/liveSources";
import { WIDE_QUERY } from "../live/useWide";

// The week is being played unless a test says otherwise: the gate itself is `livePhase`'s,
// tested in liveWindow.test.ts, and the state it opens is tested under "outside a played week".
const ON: LivePhase = { on: true, nextGameweek: null, nextKickoff: null, changesIn: null };
const phase = vi.hoisted(() => ({ current: null as LivePhase | null }));
vi.mock("../live/useLivePhase", () => ({ useLivePhase: () => phase.current ?? ON }));

beforeEach(() => {
  // Static boards open after the last fixture. Follow and live-light cases set their own match time.
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(Date.parse("2026-11-21T21:00:00Z"));
});

afterEach(() => {
  phase.current = null;
  cleanup();
  vi.useRealTimers();
  sessionStorage.clear();
  // What one test's visitor saw is not the next one's last look.
  localStorage.clear();
  forgetLooks();
  forgetLiveMotion();
  forgetIdentity();
  delete (window as { matchMedia?: unknown }).matchMedia;
});

/** The screen as media queries answer it: `matching` holds and no other query does. */
function screenWhere(matching: string) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      media: query,
      matches: query === matching,
      addEventListener() {},
      removeEventListener() {},
    }),
  });
}

const copy = MESSAGES.tr;
const ENTRY = 35249001;
const RIVAL = 35249002;
const LEAGUE: PublishedLeague = {
  leagueId: 352490,
  leagueName: "SquadOpt Classic League",
  season: "2026-27",
  gameweek: TEST_WEEK,
  path: "league",
};

const week = testWeek({
  picks: testPicks().map((pick) => (pick.id === 4 ? { ...pick, points: 3, minutes: 40 } : pick)),
});

function squad(gameweek: number, leagueId = LEAGUE.leagueId): LeagueViewEnvelope<EntrySquad> {
  const envelope = mockEntrySquadEnvelopes[ENTRY]!;
  return {
    ...envelope,
    payload: {
      ...envelope.payload,
      league_id: leagueId,
      season: "2026-27",
      gameweek,
      source_snapshot_id: week.table.source_snapshot_id,
    },
  };
}

const bundle = (entryId: number, current: MemberWeek): FplEntryBundle => ({
  contract_version: "fpl_entry_bundle_v1",
  entry_id: entryId,
  gameweek: current.gameweek,
  source_time: "2026-11-21T15:00:00Z",
  entry: { id: entryId, name: "Synthetic XI", started_event: 1 },
  history: { current: [], chips: [] },
  transfers: [],
  picks: [],
  current_week: current,
});

/** The live document at `sourceTime`, Player 4 with `points` and `goals`. */
function live(sourceTime: string, points = 3, goals = 0): WeekActivity {
  const input = testWeek({
    sourceTime,
    picks: testPicks().map((pick) => (pick.id === 4 ? { ...pick, points, minutes: 40 } : pick)),
  });
  return {
    contract_version: "week_activity_v1",
    week: input.live,
    activity: testActivity(input, { inPlay: [102], goals: { 4: goals } }),
  };
}

/** The live document at `sourceTime`: Players 4 and 8, both picked by the member and the rival, score. */
function liveTwoGoals(sourceTime: string): WeekActivity {
  const input = testWeek({
    sourceTime,
    picks: testPicks().map((pick) =>
      pick.id === 4
        ? { ...pick, points: 9, minutes: 40 }
        : pick.id === 8
          ? { ...pick, points: 6, minutes: 40 }
          : pick,
    ),
  });
  return {
    contract_version: "week_activity_v1",
    week: input.live,
    activity: testActivity(input, { inPlay: [102], goals: { 4: 1, 8: 1 } }),
  };
}

type LiveAnswer = ForwarderResult<WeekActivity, LiveReason>;
const answered = (document: WeekActivity): LiveAnswer => ({ ok: true, copy: null, document });

function fakeForwarder(answers: LiveAnswer[], { opponent }: { opponent?: number } = {}) {
  let reads = 0;
  const forwarder = {
    entryBundle: vi.fn(async (entryId: number) => ({
      ok: true as const,
      copy: null,
      document: bundle(
        entryId,
        entryId === ENTRY
          ? week.member
          : { ...week.member, entry_id: entryId, captain: 7, vice: 10 },
      ),
    })),
    liveActivity: vi.fn(async () => answers[Math.min(reads++, answers.length - 1)]!),
    liveWeek: vi.fn(async () => ({ ok: false as const, reason: "not_found" as const })),
    h2hMatches: vi.fn(
      async (league: number, gameweek: number, page: number) =>
        ({
          ok: true,
          copy: null,
          document: {
            contract_version: "fpl_h2h_matches_v1",
            league: { id: league, scoring: "h2h" },
            gameweek,
            page,
            has_next: false,
            source_time: "2026-11-21T15:00:00Z",
            results: [
              {
                id: 1,
                entry_1: { entry: ENTRY, name: "North Stand Notes", player_name: "x", points: 0 },
                entry_2: {
                  entry: gameweek === TEST_WEEK ? (opponent ?? null) : RIVAL,
                  name: "Paired",
                  player_name: "y",
                  points: 0,
                },
                winner: null,
                started: true,
                finished: false,
              },
            ],
          },
        }) satisfies ForwarderResult<FplH2hMatches, never>,
    ),
  } satisfies LiveForwarder;
  return forwarder;
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

/**
 * The league's members document, scored through `gameweek`: North Stand Notes on 132 in all
 * (74 that week), Half Space on 127 (68 that week).
 */
const membersScored = (gameweek: number | null) => ({
  ...mockLeagueMembersEnvelope,
  payload: { ...mockLeagueMembersEnvelope.payload, scored_gameweek: gameweek },
});

/** Toplam fark as the duel shows it, or null where it shows none. */
function shownGap(): string | null {
  return screen.queryByText(copy.live.totalGap)?.nextElementSibling?.textContent ?? null;
}

/** A figure the page shows, as a number. */
const figure = (text: string | null | undefined) => Number((text ?? "").replace("−", "-"));

function renderLive({
  forwarder,
  path = `/league/${LEAGUE.leagueId}/members/${ENTRY}/live`,
  page = squad(TEST_WEEK),
  league = LEAGUE,
  forwardedLeague = null,
  members = membersScored(TEST_WEEK - 1),
  language = "tr",
  heldSquad = false,
  calendar = week.fixtures,
  strict = false,
  extra = null,
}: {
  forwarder: LiveForwarder;
  path?: string;
  page?: LeagueViewEnvelope<EntrySquad>;
  league?: PublishedLeague;
  forwardedLeague?: ForwardedLeague | null;
  members?: ReturnType<typeof membersScored>;
  language?: "tr" | "en";
  /** The squad is held from ten minutes ago, and the read of it again fails. */
  heldSquad?: boolean;
  calendar?: typeof week.fixtures;
  /** Rendered under React's strict check, which mounts every part twice. */
  strict?: boolean;
  /** Something more beside the page, inside its language. */
  extra?: ReactNode;
}) {
  const loadTable = vi.fn(async () => ({
    contract_version: "provisional_league_ui_v1" as const,
    generated_at_utc: "2026-11-20T09:00:00Z",
    source_kind: "live" as const,
    payload: week.table,
  }));
  const tree = {
    league,
    entrySquad: vi.fn(async () => {
      if (heldSquad) throw new Error("The squad could not be read.");
      return page;
    }),
    members: vi.fn(async () => members),
    entryAdviceIndex: vi.fn(async (entryId: number) => mockEntryAdviceIndex(entryId)),
    holds:
      forwardedLeague !== null || league.leagueId === 0 ? FORWARDED_HOLDINGS : PUBLISHED_HOLDINGS,
  } as unknown as LeagueTree;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(FIXTURES_QUERY.queryKey, calendar);
  if (heldSquad) {
    const key = leagueKeys.entrySquad(league.leagueId, page.payload.entry.entry_id);
    client.setQueryData(key, page, { updatedAt: Date.now() - 10 * 60_000 });
  }
  const element = <LivePage dependencies={{ forwarder, loadTable }} />;
  const user = userEvent.setup(
    vi.isFakeTimers() ? { advanceTimers: vi.advanceTimersByTime.bind(vi) } : {},
  );
  const view = (
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage={language}>
        {extra}
        <MemoryRouter initialEntries={[path]}>
          <ForwardedLeagueContext.Provider value={forwardedLeague}>
            <LeagueContext.Provider value={{ league, tree }}>
              <Routes>
                <Route path="/league/:leagueId/members/:entryId/live" element={element} />
                <Route path="/entry/:entryId/live" element={element} />
              </Routes>
            </LeagueContext.Provider>
          </ForwardedLeagueContext.Provider>
          <LocationProbe />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>
  );
  render(strict ? <StrictMode>{view}</StrictMode> : view);
  return { user, loadTable, tree };
}

const rows = () =>
  screen.findAllByRole("listitem", { name: /, (Oynuyor|Oynayacak|Bitti|Yedekler)/ });
const net = () => document.querySelector("[data-live-total]")?.textContent;
const recapRegion = () => screen.queryByRole("region", { name: copy.live.sinceLastLook });

/** The GOL board raised for `kind`, once it is up. */
const raised = (kind: "goal" | "assist") =>
  vi.waitFor(() => {
    const board = document.querySelector<HTMLElement>(`[data-goal-board='${kind}']`);
    expect(board).not.toBeNull();
    return board!;
  });

describe("the LIVE page's reads", () => {
  it("opens with one read of each document and the week the bundle names", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    const { loadTable } = renderLive({ forwarder });
    expect(await rows()).toHaveLength(15);
    expect(screen.getByRole("heading", { level: 1, name: copy.live.title })).toBeInTheDocument();
    expect(
      screen.getByText(`North Stand Notes · ${copy.suggestionHistory.gameweek(TEST_WEEK)}`),
    ).toBeInTheDocument();
    await screen.findByText(copy.live.totalGap);
    // The league's totals after the week before, 132 and 127, each with its live net.
    const net = figure(document.querySelector("[data-live-total]")?.textContent);
    const rivalNet = figure(document.querySelector("[data-live-rival-net]")?.textContent);
    expect(shownGap()).toBe(signedWhole(132 + net - (127 + rivalNet), "tr-TR"));
    expect(forwarder.entryBundle.mock.calls.map(([entryId]) => entryId).sort()).toEqual([
      ENTRY,
      RIVAL,
    ]);
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
    expect(loadTable).toHaveBeenCalledTimes(1);
    expect(forwarder.h2hMatches).not.toHaveBeenCalled();
    // The member's matches are on, so the points are live.
    expect(document.querySelector("[data-live-head]")).toHaveAttribute(
      "aria-label",
      copy.live.livePoints,
    );
    // Labels and values only.
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });

  it("reads the live document and the rival on Yenile, keeps a newer board over an older copy, and says what changed", async () => {
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:30:00Z", 3)),
      answered(live("2026-11-21T15:20:00Z", 9)),
      answered(live("2026-11-21T15:31:00Z", 9, 1)),
    ]);
    const { user } = renderLive({ forwarder });
    await rows();
    // The first read is a starting point: no board.
    expect(document.querySelector("[data-goal-board]")).toBeNull();
    const before = net();
    const refresh = screen.getByRole("button", { name: copy.live.refresh });
    await user.click(refresh);
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: copy.live.refresh })).not.toHaveAttribute(
      "aria-disabled",
    );
    // The older copy changes nothing.
    expect(net()).toBe(before);
    expect(recapRegion()).toBeNull();
    expect(document.querySelector("[data-goal-board]")).toBeNull();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    // The newer read raises the board for P4's goal; what it changed is told once it lands.
    const board = await raised("goal");
    expect(board).toHaveTextContent("P4");
    expect(net()).toBe(before);
    expect(recapRegion()).toBeNull();
    fireEvent.click(board);
    const recap = await screen.findByRole("region", { name: copy.live.sinceLastLook });
    expect(within(recap).getByRole("listitem")).toHaveAccessibleName("P4, Gol 1, +6");
    expect(net()).not.toBe(before);
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(3);
    // The member's bundle once; the rival's at first and again on each Yenile.
    const bundles = forwarder.entryBundle.mock.calls.map(([entryId]) => entryId);
    expect(bundles.filter((entryId) => entryId === ENTRY)).toHaveLength(1);
    expect(bundles.filter((entryId) => entryId !== ENTRY)).toHaveLength(3);
  });

  it("keeps the board and its time when a refresh is not answered", async () => {
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:30:00Z")),
      { ok: false, reason: "upstream_unavailable" },
    ]);
    const { user } = renderLive({ forwarder });
    await rows();
    const time = screen.getByText(copy.live.updated).querySelector("time")?.dateTime;
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    expect(await rows()).toHaveLength(15);
    expect(screen.getByText(copy.live.updated).querySelector("time")?.dateTime).toBe(time);
  });

  it("keeps drawing the squad it holds when a later read of it fails", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    const { tree } = renderLive({ forwarder, heldSquad: true });
    await vi.waitFor(() => expect(tree.entrySquad).toHaveBeenCalledTimes(1));
    expect(await rows()).toHaveLength(15);
    expect(screen.queryByText(copy.leagueMembers.toolEmpty)).toBeNull();
  });

  it("says there is nothing here when the first read is not answered", async () => {
    const forwarder = fakeForwarder([{ ok: false, reason: "upstream_unavailable" }]);
    renderLive({ forwarder });
    expect(await screen.findByText(copy.leagueMembers.toolEmpty)).toBeInTheDocument();
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });

  it("keeps the published heading and names the upcoming week in its waiting panel", async () => {
    phase.current = {
      on: false,
      nextGameweek: TEST_WEEK + 1,
      nextKickoff: Date.parse("2026-11-21T12:30:00Z"),
      changesIn: 60_000,
    };
    const forwarder = fakeForwarder([answered(live("2026-11-21T19:30:00Z"))]);
    renderLive({ forwarder });
    const waiting = await screen.findByText(copy.live.notStarted(TEST_WEEK + 1));
    const heading = screen.getByRole("heading", { level: 1 }).closest("header");
    expect(heading).toHaveTextContent(copy.leagueMembers.weekLabel(TEST_WEEK));
    expect(heading).toHaveTextContent(copy.leagueMembers.deadlineForWeek(TEST_WEEK + 1, false));
    expect(waiting.closest("[role=status]")).toHaveTextContent(copy.live.firstMatch);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(copy.live.title);
    expect(document.querySelectorAll("[data-live-row]")).toHaveLength(0);
    expect(forwarder.liveActivity).not.toHaveBeenCalled();
  });

  it("says the week has not started where the calendar names no next match", async () => {
    phase.current = { on: false, nextGameweek: null, nextKickoff: null, changesIn: null };
    renderLive({ forwarder: fakeForwarder([]) });
    const waiting = await screen.findByText(copy.live.notStarted(null));
    expect(waiting).toHaveTextContent("Hafta daha başlamadı");
    expect(screen.queryByText(copy.live.firstMatch, { exact: false })).toBeNull();
  });

  it("reads nothing more by itself between weeks", async () => {
    vi.setSystemTime(Date.parse("2026-11-23T10:00:00Z"));
    const forwarder = fakeForwarder([answered(live("2026-11-21T19:30:00Z"))]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30 * 60_000);
    });
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
  });

  it("follows the live week once a minute while one of the member's matches is played", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
    ]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("img", { name: copy.live.matchInProgress })).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    // The followed read is the live document alone, scored for both sides.
    expect(forwarder.entryBundle).toHaveBeenCalledTimes(2);
    // Its goal raises the board, and the recap tells it once the board lands.
    const board = await raised("goal");
    expect(board).toHaveTextContent("P4");
    expect(recapRegion()).toBeNull();
    fireEvent.click(board);
    await vi.waitFor(() => expect(recapRegion()).toBeInTheDocument());
  });

  it("puts the heading's light out at the bound that ends the member's match, though FPL has not finished it", async () => {
    // The 15:00 match, two hours and sixteen minutes on: FPL still has it unfinished.
    vi.setSystemTime(Date.parse("2026-11-21T17:16:00Z"));
    const forwarder = fakeForwarder([answered(live("2026-11-21T17:16:00Z"))]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    // Its rows are in Bitti, and nothing of the member's is being played.
    expect(screen.queryByRole("heading", { name: copy.live.groups.playing })).toBeNull();
    expect(screen.getByRole("listitem", { name: /^P4, / })).toHaveAccessibleName(
      expect.stringContaining(copy.live.groups.finished),
    );
    // The reads still follow the match FPL has not finished, but the light is out.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("img", { name: copy.live.matchInProgress })).toBeNull();
  });

  it("reads nothing more by itself while only other clubs play", async () => {
    // The member's three matches are over; clubs 7 and 8, none of the member's, kicked off
    // half an hour ago.
    vi.setSystemTime(Date.parse("2026-11-21T20:00:00Z"));
    const fixtures = [
      ...testFixtures().map((fixture) => ({ ...fixture, finished: true })),
      { id: 104, home: 7, away: 8, kickoff: "2026-11-21T19:30:00Z", finished: false },
    ];
    const input = testWeek({ sourceTime: "2026-11-21T20:00:00Z", fixtures });
    const forwarder = fakeForwarder([
      answered({
        contract_version: "week_activity_v1",
        week: input.live,
        activity: testActivity(input, { inPlay: [104] }),
      }),
    ]);
    renderLive({ forwarder, calendar: input.fixtures });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3 * 60_000);
    });
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("img", { name: copy.live.matchInProgress })).toBeNull();
    // The member's matches are over, so the week's points are no longer called live.
    const head = document.querySelector<HTMLElement>("[data-live-head]")!;
    expect(head).toHaveAttribute("aria-label", copy.live.weekPoints);
    expect(within(head).getByText(copy.live.weekPoints, { exact: true })).toBeInTheDocument();
    expect(within(head).queryByText(copy.live.livePoints)).toBeNull();
  });

  it.each(["tr", "en"] as const)(
    "says the bonus is added beside the week's points while another club's match is on, in %s",
    async (language) => {
      // FPL has finished the member's three matches; clubs 7 and 8, none of the member's, play.
      vi.setSystemTime(Date.parse("2026-11-21T20:00:00Z"));
      const fixtures = [
        ...testFixtures().map((fixture) => ({ ...fixture, finished: true })),
        { id: 104, home: 7, away: 8, kickoff: "2026-11-21T19:30:00Z", finished: false },
      ];
      const input = testWeek({ sourceTime: "2026-11-21T20:00:00Z", fixtures });
      const forwarder = fakeForwarder([
        answered({
          contract_version: "week_activity_v1",
          week: input.live,
          activity: testActivity(input, { inPlay: [104] }),
        }),
      ]);
      renderLive({ forwarder, calendar: input.fixtures, language });
      await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
      const words = MESSAGES[language].live;
      const head = document.querySelector<HTMLElement>("[data-live-head]")!;
      expect(within(head).getByText(words.weekPoints, { exact: true })).toBeInTheDocument();
      const fresh = document.querySelector<HTMLElement>('[data-zone="live-refresh"]')!;
      expect(fresh.textContent).not.toMatch(/Bonus/);
      // The week itself is not over, so it can still be read again.
      expect(within(fresh).getByRole("button", { name: words.refresh })).toBeInTheDocument();
    },
  );

  it("holds what changed through a quiet followed read, until the visitor looks again", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
      answered(live("2026-11-21T15:31:00Z", 9, 1)),
      answered(live("2026-11-21T15:32:00Z", 9, 1)),
    ]);
    const { user } = renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    for (const reads of [2, 3]) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000);
      });
      await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(reads));
      // The goal's read raises the board; the quiet read after it raises none.
      if (reads === 2) fireEvent.click(await raised("goal"));
    }
    expect(document.querySelector("[data-goal-board]")).toBeNull();
    // The goal stays told after the read that brought nothing.
    await vi.waitFor(() =>
      expect(within(recapRegion()!).getByRole("listitem")).toHaveAccessibleName("P4, Gol 1, +6"),
    );
    // Yenile is the visitor looking: what was told goes, and the quiet read tells nothing.
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(4));
    await vi.waitFor(() => expect(recapRegion()).toBeNull());
  });
});

describe("each row's match", () => {
  /** The matches view of `live`: 12:30 over at 2-1, 15:00 at 40 minutes and 0-1, 17:30 to come. */
  const withMatches = (document: WeekActivity) => ({
    ok: true as const,
    copy: null,
    document: {
      ...document,
      contract_version: "week_matches_v1" as const,
      matches: [
        { id: 101, started: true, full_time: true, minute: 90, home_score: 2, away_score: 1 },
        { id: 102, started: true, full_time: false, minute: 40, home_score: 0, away_score: 1 },
        {
          id: 103,
          started: false,
          full_time: false,
          minute: 0,
          home_score: null,
          away_score: null,
        },
      ],
    },
  });

  it("names the score with the pick's own club in weight, and the minute while it is played", async () => {
    const forwarder = {
      ...fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]),
      liveMatches: vi.fn(async () => withMatches(live("2026-11-21T15:30:00Z"))),
    };
    renderLive({ forwarder });
    await rows();
    const row = document.querySelector<HTMLElement>("[data-live-row='4']")!;
    await vi.waitFor(() => expect(row.textContent).toContain("C3 0-1 C4"));
    expect(row.querySelector("strong")?.textContent).toBe("C3");
    expect(row.querySelector("[data-live-minute]")?.textContent).toBe(copy.live.matchMinute("40"));
    expect(row).toHaveAccessibleName(
      expect.stringContaining(`C3 0-1 C4, ${copy.live.matchMinuteSpoken("40")}`),
    );
    // A match to come keeps its kickoff; the activity view is not read beside the matches.
    const later = document.querySelector<HTMLElement>("[data-live-row='9']")!;
    expect(later.textContent).not.toMatch(/\d-\d/);
    expect(forwarder.liveMatches).toHaveBeenCalledTimes(1);
    expect(forwarder.liveActivity).not.toHaveBeenCalled();
  });

  it("keeps each row's line as it was where the forwarder has no matches view", async () => {
    const forwarder = {
      ...fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]),
      liveMatches: vi.fn(async () => ({ ok: false as const, reason: "not_found" as const })),
    };
    renderLive({ forwarder });
    await rows();
    const row = document.querySelector<HTMLElement>("[data-live-row='4']")!;
    await vi.waitFor(() => expect(row.textContent).toContain("C4"));
    expect(row.textContent).not.toMatch(/\d-\d/);
    expect(forwarder.liveMatches).toHaveBeenCalledTimes(1);
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
  });
});

describe("the GOL board on LIVE", () => {
  it("rises for the member's goal, and Canlı puan takes its points when they land", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
    ]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    // The first read is a starting point: no board.
    expect(document.querySelector("[data-goal-board]")).toBeNull();
    const before = Number(net());
    const scorer = () => document.querySelector("[data-live-row='4']")!;
    const duel = () => document.querySelector("[data-live-rival]")!;
    await vi.waitFor(() => expect(duel()).toHaveTextContent(`North Stand Notes ${before}`));
    expect(scorer()).toHaveAccessibleName(expect.stringContaining(copy.live.points("3")));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const board = await raised("goal");
    expect(board).toHaveTextContent("P4");
    // The defender's six points wait on the board: Canlı puan, the duel, the rows and the
    // recap stand as the read before left them.
    expect(Number(net())).toBe(before);
    expect(duel()).toHaveTextContent(`North Stand Notes ${before}`);
    expect(scorer()).toHaveAccessibleName(expect.stringContaining(copy.live.points("3")));
    expect(recapRegion()).toBeNull();
    fireEvent.click(board);
    await vi.waitFor(() => expect(Number(net())).toBe(before + 6));
    expect(duel()).toHaveTextContent(`North Stand Notes ${before + 6}`);
    expect(scorer()).toHaveAccessibleName(expect.stringContaining(copy.live.points("9")));
    expect(scorer()).toHaveAccessibleName(expect.stringContaining(`${copy.live.goal} 1`));
    expect(within(recapRegion()!).getByRole("listitem")).toHaveAccessibleName("P4, Gol 1, +6");
  });

  it("keeps the rival's points and the duel as the read before left them while the board waits", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
    ]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    const rivalNet = () => Number(document.querySelector("[data-live-rival-net]")?.textContent);
    const status = () => document.querySelector("[data-live-rival] p")?.textContent;
    await vi.waitFor(() => expect(rivalNet()).toBeGreaterThan(0));
    const before = { rival: rivalNet(), status: status() };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const board = await raised("goal");
    // The rival fields the scorer too: the read brings both sides his six, and the rival's
    // side and the duel wait for the board as the member's own points do.
    expect(rivalNet()).toBe(before.rival);
    expect(status()).toBe(before.status);
    fireEvent.click(board);
    await vi.waitFor(() => expect(rivalNet()).toBe(before.rival + 6));
  });

  it("keeps the whole duel on the read before between the landings of a read's two goals", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(liveTwoGoals("2026-11-21T15:30:00Z")),
    ]);
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    const rivalNet = () => Number(document.querySelector("[data-live-rival-net]")?.textContent);
    const status = () => document.querySelector("[data-live-rival] p")?.textContent;
    await vi.waitFor(() => expect(rivalNet()).toBeGreaterThan(0));
    const before = { net: Number(net()), rival: rivalNet(), status: status() };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    fireEvent.click(await raised("goal"));
    // The first goal has landed in Canlı puan; the duel, its ends and the rival wait for the second.
    await vi.waitFor(() => expect(Number(net())).toBeGreaterThan(before.net));
    expect(rivalNet()).toBe(before.rival);
    expect(status()).toBe(before.status);
    expect(document.querySelector("[data-live-rival]")).toHaveTextContent(
      `North Stand Notes ${before.net}`,
    );
    fireEvent.click(await raised("goal"));
    // Both sides field both scorers: the duel takes the read whole, its Fark where it was.
    await vi.waitFor(() => expect(rivalNet()).toBeGreaterThan(before.rival));
    expect(status()).toBe(before.status);
  });

  it("keeps a rival picked while the board plays out of sight until the board has played", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
    ]);
    const { user } = renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    await vi.waitFor(() => expect(document.querySelector("[data-live-rival-net]")).not.toBeNull());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const board = await raised("goal");
    await user.selectOptions(screen.getByRole("combobox", { name: copy.live.rival }), "35249005");
    await vi.waitFor(() =>
      expect(forwarder.entryBundle.mock.calls.map(([entryId]) => entryId)).toContain(35249005),
    );
    // The new rival's duel would mix the read before with the newest: it keeps its room, unseen.
    const block = document.querySelector("[data-live-rival]")!;
    await vi.waitFor(() =>
      expect(block.querySelector(":scope > [data-pending]")).toHaveAttribute("aria-hidden", "true"),
    );
    expect(block.querySelector("[data-live-rival-net]")).toHaveAttribute("data-pending");
    fireEvent.click(board);
    await vi.waitFor(() => expect(block.querySelector("[data-pending]")).toBeNull());
    expect(block).toHaveTextContent(copy.live.margin);
  });

  it("keeps the duel's room while the first rival's bundle answers under the board", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:29:00Z")),
      answered(live("2026-11-21T15:30:00Z", 9, 1)),
    ]);
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const read = forwarder.entryBundle.getMockImplementation()!;
    forwarder.entryBundle.mockImplementation(async (entryId: number) => {
      if (entryId !== ENTRY) await gate;
      return read(entryId);
    });
    renderLive({ forwarder });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    const block = document.querySelector("[data-live-rival]")!;
    expect(block.querySelector(":scope > [data-pending]")).not.toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const board = await raised("goal");
    // The rival answers while the board plays: the room stays, unseen, until it has played.
    await act(async () => {
      release();
      await gate;
      // The answer is taken and drawn.
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(block.querySelector(":scope > [data-pending]")).toHaveAttribute("aria-hidden", "true");
    fireEvent.click(board);
    await vi.waitFor(() => expect(block.querySelector("[data-pending]")).toBeNull());
    expect(block).toHaveTextContent(copy.live.margin);
  });

  it("runs the board's points into Canlı puan, which pops as they land", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    // jsdom has no Web Animations: each one here finishes at once, and the totals it moves
    // are noted.
    const popped: Element[] = [];
    Object.defineProperty(Element.prototype, "animate", {
      configurable: true,
      writable: true,
      value(this: Element) {
        if (this.matches("[data-live-total]")) popped.push(this);
        // Over at once, as a count (Canlı puan's own figure, inside the total) reads it.
        return {
          finished: Promise.resolve(),
          playState: "finished",
          effect: { getComputedTiming: () => ({ progress: null }) },
          addEventListener(type: string, listener: () => void) {
            if (type === "finish") queueMicrotask(listener);
          },
          cancel() {},
        } as unknown as Animation;
      },
    });
    try {
      const forwarder = fakeForwarder([
        answered(live("2026-11-21T15:29:00Z")),
        answered(live("2026-11-21T15:30:00Z", 9, 1)),
      ]);
      renderLive({ forwarder });
      await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
      const before = Number(net());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000);
      });
      fireEvent.click(await raised("goal"));
      await vi.waitFor(() => expect(Number(net())).toBe(before + 6));
      // The run found LIVE's own total, in its score's head, and popped it once it landed.
      const total = document.querySelector("[data-live-total]")!;
      expect(total.closest("[data-live-head]")).not.toBeNull();
      expect(popped).toEqual([total]);
    } finally {
      delete (Element.prototype as { animate?: unknown }).animate;
    }
  });

  it("follows nothing while ?replay=1 plays, though a match is on", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T15:30:00Z"));
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:29:00Z", 9, 1))]);
    renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?replay=1`,
    });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    // The page's first read and the replay's own read, then nothing for two minutes.
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2 * 60_000);
    });
    expect(forwarder.liveActivity).toHaveBeenCalledTimes(2);
  });
});

describe("the heading", () => {
  it("keeps the heading the shell focused while the squad, the read and the board arrive beside the page", async () => {
    // From 1024 px the page stands in two columns.
    screenWhere(WIDE_QUERY);
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    renderLive({ forwarder });
    // The shell focuses the page's heading on arrival, before anything below it is read.
    const heading = screen.getByRole("heading", { level: 1, name: copy.live.title });
    heading.setAttribute("tabindex", "-1");
    heading.focus();
    expect(await rows()).toHaveLength(15);
    expect(document.querySelector("[data-live-page]")).toHaveAttribute("data-wide");
    expect(screen.getByRole("heading", { level: 1 })).toBe(heading);
    expect(document.activeElement).toBe(heading);
  });
});

describe("the week and the rival", () => {
  it("shows the live week when the squad's own week is the next one", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    // The next week's table was scored through the live week.
    renderLive({ forwarder, page: squad(TEST_WEEK + 1), members: membersScored(TEST_WEEK) });
    await rows();
    expect(
      screen.getByText(`North Stand Notes · ${copy.suggestionHistory.gameweek(TEST_WEEK)}`),
    ).toBeInTheDocument();
    expect(forwarder.entryBundle).toHaveBeenCalledWith(ENTRY, TEST_WEEK + 1, expect.anything());
    // The totals before the live week are the table's less that week's own: 132 − 74 and
    // 127 − 68, each with its live net, so the week is never counted twice.
    await screen.findByText(copy.live.totalGap);
    const net = figure(document.querySelector("[data-live-total]")?.textContent);
    const rivalNet = figure(document.querySelector("[data-live-rival-net]")?.textContent);
    expect(shownGap()).toBe(signedWhole(132 - 74 + net - (127 - 68 + rivalNet), "tr-TR"));
  });

  it("gives no total gap where the league's table is not the week's", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    // A forwarded classic league: FPL's table moves while the week is played.
    renderLive({
      forwarder,
      forwardedLeague: { leagueId: LEAGUE.leagueId, leagueName: null, scoring: "classic" },
      members: membersScored(null),
    });
    await rows();
    const block = await vi.waitFor(() => {
      const found = document.querySelector("[data-live-rival]");
      expect(found).toHaveTextContent(copy.live.margin);
      return found!;
    });
    expect(block).not.toHaveTextContent(copy.live.totalGap);
  });

  it("sets no rival beside a team on its own", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    renderLive({
      forwarder,
      path: `/entry/${ENTRY}/live`,
      page: squad(TEST_WEEK, 0),
      league: { ...LEAGUE, leagueId: 0 },
    });
    expect(await rows()).toHaveLength(15);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(forwarder.entryBundle).toHaveBeenCalledTimes(1);
  });

  it("sets the live week's head-to-head opponent, not the next week's, with no total gap", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))], {
      opponent: 35249004,
    });
    renderLive({
      forwarder,
      page: squad(TEST_WEEK + 1),
      forwardedLeague: { leagueId: LEAGUE.leagueId, leagueName: null, scoring: "h2h" },
    });
    await rows();
    const select = await screen.findByRole("combobox", { name: copy.live.opponent });
    await vi.waitFor(() => expect(select).toHaveValue("35249004"));
    expect(screen.getByText(copy.live.h2h)).toBeInTheDocument();
    expect(forwarder.h2hMatches.mock.calls.map(([, gameweek]) => gameweek)).toEqual([TEST_WEEK]);
    const block = document.querySelector("[data-live-rival]")!;
    await vi.waitFor(() => expect(block).toHaveTextContent(copy.live.margin));
    expect(block).not.toHaveTextContent(copy.live.totalGap);
  });

  it.each([
    ["the week's head-to-head opponent", "h2h", 35249004, "Opponent", 1],
    ["a head-to-head league's member in a week without a pairing", "h2h", undefined, "Rival", 0],
    ["a classic league's member", "classic", undefined, "Rival", 0],
  ] as const)("names %s so in English", async (_, scoring, opponent, label, badges) => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))], { opponent });
    renderLive({
      forwarder,
      forwardedLeague: { leagueId: LEAGUE.leagueId, leagueName: null, scoring },
      language: "en",
    });
    await vi.waitFor(() => expect(document.querySelectorAll("[data-live-row]")).toHaveLength(15));
    const select = await screen.findByRole("combobox", { name: label });
    if (opponent !== undefined)
      await vi.waitFor(() => expect(select).toHaveValue(String(opponent)));
    expect(screen.queryAllByText(MESSAGES.en.live.h2h, { exact: true })).toHaveLength(badges);
  });

  it.each([
    ["the visitor's own", ENTRY, ["Sen", copy.live.yours, copy.live.theirs]],
    ["another member's", 35249003, ["North Stand Notes", "Half Space"]],
  ] as const)("names the sides of %s page", async (_, claimed, names) => {
    claimIn(claimed, LEAGUE.leagueId);
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    renderLive({ forwarder });
    await rows();
    const block = await vi.waitFor(() => {
      const found = document.querySelector("[data-live-rival]");
      expect(found).toHaveTextContent(copy.live.margin);
      return found!;
    });
    const differentials = document.querySelector("[data-live-differentials]")!;
    const sides = [
      ...block.querySelectorAll("p:last-of-type span"),
      ...differentials.querySelectorAll("h3"),
    ].map((node) => node.textContent ?? "");
    for (const name of names) expect(sides.join(" | ")).toContain(name);
    if (claimed !== ENTRY) expect(sides.join(" | ")).not.toContain(copy.live.yours);
  });

  it("puts the rival ?duel= names first, and a choice writes it to the address", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    const { user } = renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?duel=35249003&rival=35249004`,
    });
    await rows();
    const select = screen.getByRole("combobox", { name: copy.live.rival });
    expect(select).toHaveValue("35249003");
    await user.selectOptions(select, "35249005");
    expect(screen.getByTestId("location")).toHaveTextContent("duel=35249005");
    await vi.waitFor(() =>
      expect(forwarder.entryBundle.mock.calls.map(([entryId]) => entryId)).toContain(35249005),
    );
  });

  it("draws no state, edge or arrow, for a reserve the scorer does not count", async () => {
    // Everyone has played, so no reserve comes on; Player 4 and reserve 14 have scored.
    const input = testWeek({
      sourceTime: "2026-11-21T15:30:00Z",
      picks: testPicks().map((pick) => ({
        ...pick,
        minutes: 90,
        points: pick.id === 14 || pick.id === 4 ? 9 : 2,
      })),
    });
    const document_: WeekActivity = {
      contract_version: "week_activity_v1",
      week: input.live,
      activity: testActivity(input, { inPlay: [102], goals: { 4: 1, 14: 1 } }),
    };
    renderLive({ forwarder: fakeForwarder([answered(document_)]) });
    await rows();
    const counted = document.querySelector("[data-live-row='4']")!;
    expect(counted).toHaveAttribute("data-state", "up");
    expect(counted.querySelector(".arrow")?.childElementCount).toBe(1);
    const reserve = document.querySelector("[data-live-row='14']")!;
    expect(reserve).not.toHaveAttribute("data-counted");
    expect(reserve).not.toHaveAttribute("data-state");
    expect(reserve.querySelector(".arrow")?.childElementCount ?? 0).toBe(0);
  });

  it("reads a refused rival again at the next read, until its duel can be drawn", async () => {
    const forwarder = fakeForwarder([
      answered(live("2026-11-21T15:30:00Z")),
      answered(live("2026-11-21T15:31:00Z")),
    ]);
    const read = forwarder.entryBundle.getMockImplementation()!;
    let rivalReads = 0;
    // The second read of the rival is answered when the test lets it go.
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    forwarder.entryBundle.mockImplementation(async (entryId: number) => {
      if (entryId === RIVAL && rivalReads === 1) {
        rivalReads += 1;
        await gate;
        return read(entryId);
      }
      if (entryId === RIVAL && rivalReads++ === 0) {
        return { ok: false, reason: "upstream_unavailable" } as unknown as Awaited<
          ReturnType<typeof read>
        >;
      }
      return read(entryId);
    });
    const { user } = renderLive({ forwarder });
    await rows();
    await vi.waitFor(() => expect(rivalReads).toBe(1));
    // The refusal taken, the first read's room goes, and no duel is drawn.
    await vi.waitFor(() =>
      expect(document.querySelector("[data-live-rival] [data-pending]")).toBeNull(),
    );
    expect(document.querySelector("[data-live-rival-net]")).toBeNull();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(rivalReads).toBe(2));
    // A read made again holds no room: an empty one would come and go with each try.
    expect(document.querySelector("[data-live-rival] [data-pending]")).toBeNull();
    release();
    await vi.waitFor(() => expect(document.querySelector("[data-live-rival-net]")).not.toBeNull());
    // Drawn now beside a level duel, its line says so: Berabere, Fark 0.
    expect(document.querySelector("[data-live-status]")).toHaveTextContent(copy.live.status.level);
    expect(document.querySelector("[data-live-margin]")).toHaveTextContent(/^0$/);
  });

  it("keeps the duel's place, out of sight, while the first rival's bundle is read", async () => {
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    // The rival's bundle is answered after the member's board, when the test lets it go.
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const read = forwarder.entryBundle.getMockImplementation()!;
    forwarder.entryBundle.mockImplementation(async (entryId: number) => {
      if (entryId !== ENTRY) await gate;
      return read(entryId);
    });
    renderLive({ forwarder });
    await rows();
    const block = await vi.waitFor(() => {
      const found = document.querySelector("[data-live-rival]");
      expect(found).not.toBeNull();
      return found!;
    });
    const parts = () => block.querySelectorAll("p, dl, dd").length;
    const held = block.querySelector(":scope > [data-pending]");
    expect(held).toHaveAttribute("aria-hidden", "true");
    const reserved = parts();
    release();
    await vi.waitFor(() => expect(block.querySelector("[data-pending]")).toBeNull());
    expect(block).toHaveTextContent(copy.live.margin);
    // The duel took the room kept for it: nothing below it moved.
    expect(parts()).toBe(reserved);
  });

  it("keeps Farklar as the member left it and the duel's place while the next rival is read", async () => {
    screenWhere(PHONE_QUERY);
    const forwarder = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    // The next rival's bundle is answered when the test lets it go.
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const read = forwarder.entryBundle.getMockImplementation()!;
    forwarder.entryBundle.mockImplementation(async (entryId: number) => {
      if (entryId === 35249005) await gate;
      return read(entryId);
    });
    const { user } = renderLive({ forwarder });
    await rows();
    const differentials = await vi.waitFor(() => {
      const found = document.querySelector<HTMLDetailsElement>("[data-live-differentials]");
      expect(found).not.toBeNull();
      return found!;
    });
    // A heading of its own, so its two lists are not read as the last group's.
    expect(
      within(differentials).getByRole("heading", { level: 2, name: copy.live.differentials }),
    ).toBeInTheDocument();
    // Closed on a phone, until the member opens it.
    expect(differentials.open).toBe(false);
    await user.click(within(differentials).getByText(copy.live.differentials));
    expect(differentials.open).toBe(true);
    const block = document.querySelector("[data-live-rival]")!;
    const height = block.querySelectorAll("p, dl, [aria-hidden]").length;
    await user.selectOptions(screen.getByRole("combobox", { name: copy.live.rival }), "35249005");
    // The last duel and the last rival's points hold their places out of sight; Farklar stays
    // open, its lists unseen.
    const held = block.querySelector("[data-pending]");
    expect(held).toHaveAttribute("aria-hidden", "true");
    expect(block.querySelector("[data-live-rival-net]")).toHaveAttribute("data-pending");
    expect(block.querySelectorAll("p, dl, [aria-hidden]").length).toBe(height + 2);
    expect(document.querySelector("[data-live-differentials]")).toBe(differentials);
    expect(differentials.open).toBe(true);
    expect(differentials.querySelector("[data-pending]")).toHaveAttribute("aria-hidden", "true");
    release();
    await vi.waitFor(() => expect(document.querySelector("[data-pending]")).toBeNull());
    expect(block).toHaveTextContent(copy.live.margin);
    expect(document.querySelector("[data-live-differentials]")).toBe(differentials);
    expect(differentials.open).toBe(true);
  });
});

describe("LIVE's motion", () => {
  type Started = {
    element: Element;
    /** On LIVE, and on which row, as it stood when the motion started. */
    live: boolean;
    row: string | null;
    keyframes: Keyframe[];
    options: KeyframeAnimationOptions;
    /** Held at its first frame, until played. */
    paused: boolean;
    animation: Animation;
  };

  /**
   * Every animate() call, noted as it is made. Each one is over at once, as a count and the GOL
   * board read it, unless it is held (paused) first; or, `running`, LIVE's own play on until
   * they are stopped or finished.
   */
  function recordMotion({ running = false } = {}): Started[] {
    const started: Started[] = [];
    Object.defineProperty(Element.prototype, "animate", {
      configurable: true,
      writable: true,
      value(this: Element, keyframes: Keyframe[], options: KeyframeAnimationOptions) {
        const listeners = new Map<string, () => void>();
        const live = this.closest("[data-live-page]") !== null;
        const runs = running && live;
        let playState: AnimationPlayState = "running";
        let settle: () => void = () => undefined;
        const finished = new Promise<void>((resolve) => {
          settle = resolve;
        });
        const end = () => {
          if (playState === "idle" || playState === "finished") return;
          playState = "finished";
          listeners.get("finish")?.();
          settle();
        };
        const over = () =>
          queueMicrotask(() => {
            if (playState === "running") end();
          });
        const animation = {
          finished,
          get playState() {
            return playState;
          },
          effect: {
            getComputedTiming: () => ({
              progress: playState === "running" || playState === "paused" ? 0 : null,
            }),
          },
          addEventListener(type: string, listener: () => void) {
            listeners.set(type, listener);
          },
          pause() {
            playState = "paused";
            record.paused = true;
          },
          play() {
            playState = "running";
            record.paused = false;
            if (!runs) over();
          },
          finish() {
            record.paused = false;
            end();
          },
          cancel() {
            playState = "idle";
            record.paused = false;
            listeners.get("cancel")?.();
            settle();
          },
        } as unknown as Animation;
        const record: Started = {
          element: this,
          live,
          row: this.closest("[data-live-row]")?.getAttribute("data-live-row") ?? null,
          keyframes,
          options,
          paused: false,
          animation,
        };
        started.push(record);
        if (!runs) over();
        return animation;
      },
    });
    return started;
  }

  /** The screen's media queries, each answered as the test sets it, and told when it changes. */
  function screenWith(matching: string[]) {
    const on = new Set(matching);
    const listeners = new Map<string, Set<() => void>>();
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: (query: string) => ({
        media: query,
        get matches() {
          return on.has(query);
        },
        addEventListener: (_type: string, listener: () => void) => {
          if (!listeners.has(query)) listeners.set(query, new Set());
          listeners.get(query)!.add(listener);
        },
        removeEventListener: (_type: string, listener: () => void) => {
          listeners.get(query)?.delete(listener);
        },
      }),
    });
    return (query: string, matches: boolean) =>
      act(() => {
        if (matches) on.add(query);
        else on.delete(query);
        for (const listener of listeners.get(query) ?? []) listener();
      });
  }

  /** A switch to English beside the page. */
  function English() {
    const { setLanguage } = useLanguage();
    return (
      <button type="button" onClick={() => setLanguage("en")}>
        English
      </button>
    );
  }

  afterEach(() => {
    delete (Element.prototype as { animate?: unknown }).animate;
    document.querySelectorAll("[data-opening-mark]").forEach((cover) => cover.remove());
  });

  const beat = (name: BeatName) => answered(liveBeat(name).document);
  const onLive = (started: Started[]) => started.filter((motion) => motion.live);
  const movedRows = (started: Started[]) =>
    [
      ...new Set(started.map((motion) => motion.row).filter((row): row is string => row !== null)),
    ].sort();
  /** The total's own figure counted: Canlı puan's count, not the GOL board's pop. */
  const totalCounted = (started: Started[]) =>
    started.some(({ element }) => element.matches("[data-live-total] [data-live-number]"));
  const rolled = (started: Started[]) =>
    started.some(({ element }) => element.matches("[data-live-lane]"));

  /** Lands the GOL board's moments of a read, in order. */
  async function landBoards(kinds: ("goal" | "assist")[]) {
    for (const kind of kinds) fireEvent.click(await raised(kind));
  }

  /** The goal's read, after the kickoff's, landed and moved. */
  async function goalAfterKickoff(
    started: Started[],
    forwarder = fakeForwarder([beat("kickoff"), beat("goal")]),
  ) {
    const rendered = renderLive({ forwarder });
    await rows();
    await rendered.user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    return { ...rendered, forwarder };
  }

  /** A moment for what a render starts to have started. */
  const settle = () =>
    act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

  /** The page's markup, with what differs between two renders taken out (ids React makes). */
  const markup = () =>
    document
      .querySelector("[data-live-page]")!
      .outerHTML.replace(/ (id|for|aria-labelledby|aria-describedby)="[^"]*"/g, "");

  /** The recap's names, in order. */
  const told = () =>
    within(recapRegion()!)
      .getAllByRole("listitem")
      .map((item) => item.getAttribute("aria-label")!.split(",")[0]);

  /** What the visitor saw: the look LIVE keeps of `name`'s read. */
  function seen(name: BeatName) {
    const board = liveBoard(liveBeat(name).input)!;
    keepLook(lookOf(board, null), advanceRecap(null, board));
    forgetLooks();
    return board;
  }

  it("moves nothing on the first read, then the rows a newer read changed, once its board has landed", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal"), beat("goal")]);
    const { user } = renderLive({ forwarder });
    await rows();
    expect(onLive(started)).toEqual([]);
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    // The board holds the read: nothing on LIVE moves under it.
    const board = await raised("goal");
    expect(onLive(started)).toEqual([]);
    fireEvent.click(board);
    await landBoards(["assist"]);
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    // The captain's goal puts the member ahead: Önde comes, and pops once, as the figures land.
    const pops = () =>
      onLive(started).filter(({ element }) => element.matches("[data-live-status]"));
    await vi.waitFor(() => expect(pops()).toHaveLength(1));
    expect(pops()[0]!.keyframes).toEqual(MODEL_POP);
    expect(pops()[0]!.options).toMatchObject({ duration: MOTION_MS.data });
    expect(pops()[0]!.options.delay ?? 0).toBe(0);
    expect(document.querySelector("[data-live-status]")).toHaveTextContent(copy.live.status.ahead);
    expect(rolled(started)).toBe(true);
    // The recap was not there: it comes in whole, its heading with its names, once what stood
    // there has slid away.
    const recap = onLive(started).find(({ element }) => element === recapRegion());
    expect(recap?.keyframes).toEqual(APPEAR);
    expect(recap?.options).toMatchObject({ duration: MOTION_MS.ui, delay: MOTION_MS.ui });
    // Only transform and opacity, and nothing without end.
    for (const { keyframes, options } of onLive(started)) {
      for (const frame of keyframes) {
        for (const key of Object.keys(frame)) {
          expect(["transform", "opacity", "offset"]).toContain(key);
        }
      }
      expect(options.iterations ?? 1).not.toBe(Infinity);
    }
    // The same read again moves nothing.
    const before = started.length;
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(3));
    await settle();
    expect(onLive(started.slice(before))).toEqual([]);
  });

  it("moves nothing for the read's copy with event detail, at the same source time", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const detailed = forwarder.liveActivity.getMockImplementation()!;
    let reads = 0;
    // The goal's read comes first without its detail, then with it.
    forwarder.liveActivity.mockImplementation(async () => {
      reads += 1;
      return reads === 2 ? { ok: false as const, reason: "not_found" as const } : detailed();
    });
    // The plain read answers with the week alone (the fake types it as a refusal only).
    forwarder.liveWeek.mockImplementation((async () => ({
      ok: true as const,
      copy: null,
      document: liveBeat("goal").document.week,
    })) as never);
    const { user } = renderLive({ forwarder });
    await rows();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() =>
      expect(document.querySelector("[data-live-page] time")).toHaveAttribute(
        "datetime",
        liveBeat("goal").at,
      ),
    );
    await vi.waitFor(() => expect(movedRows(started)).toContain("10"));
    await settle();
    const before = started.length;
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(reads).toBe(3));
    await settle();
    expect(onLive(started.slice(before))).toEqual([]);
  });

  it("draws the same page under reduced motion, where nothing moves at all", async () => {
    await goalAfterKickoff(recordMotion());
    const withMotion = markup();
    cleanup();
    localStorage.clear();
    forgetLooks();
    forgetLiveMotion();
    const still = recordMotion();
    screenWith([REDUCED_MOTION_QUERY]);
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const { user } = renderLive({ forwarder });
    await rows();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() =>
      expect(document.querySelector("[data-live-page] time")).toHaveAttribute(
        "datetime",
        liveBeat("goal").at,
      ),
    );
    await settle();
    expect(still).toEqual([]);
    expect(markup()).toBe(withMotion);
  });

  it("holds a return at its start while the opening cover stands, then moves what changed since the last look", async () => {
    const kickoff = seen("kickoff");
    const cover = document.createElement("div");
    cover.setAttribute("data-opening-mark", "");
    document.body.append(cover);
    const started = recordMotion();
    renderLive({ forwarder: fakeForwarder([beat("goal")]) });
    await rows();
    await settle();
    // Under the cover the page shows what the visitor last saw: the captain's points and
    // Canlı puan as they were, his ball held before it drops in, nothing lit, nothing running.
    const captain = () => document.querySelector("[data-live-row='10'] [data-live-number]");
    expect(figure(captain()?.textContent)).toBe(2);
    expect(figure(net())).toBe(kickoff.net);
    expect(onLive(started).length).toBeGreaterThan(0);
    expect(onLive(started).every(({ paused }) => paused)).toBe(true);
    expect(
      onLive(started).some(({ element }) =>
        element.matches("[data-live-row='10'] [data-live-glyph='goal']"),
      ),
    ).toBe(true);
    expect(onLive(started).some(({ keyframes }) => keyframes === FLASH)).toBe(false);
    await act(async () => {
      cover.remove();
    });
    await vi.waitFor(() => expect(figure(captain()?.textContent)).toBe(10));
    expect(movedRows(started)).toEqual(["10", "7"]);
    expect(onLive(started).some(({ keyframes }) => keyframes === FLASH)).toBe(true);
    expect(totalCounted(started)).toBe(true);
    await vi.waitFor(() => expect(figure(net())).toBe(liveBoard(liveBeat("goal").input)!.net));
    // No GOL board for what happened while away: the recap tells it.
    expect(document.querySelector("[data-goal-board]")).toBeNull();
    expect(told()).toEqual(["P10", "P7"]);
  });

  it("holds a return drawn in a hidden tab until it is seen, and tells what changed then", async () => {
    seen("kickoff");
    const key = lookKey(liveBoard(liveBeat("goal").input)!);
    let state: DocumentVisibilityState = "hidden";
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    try {
      const started = recordMotion();
      renderLive({ forwarder: fakeForwarder([beat("goal")]) });
      await rows();
      await settle();
      // Drawn unseen: held at what was last seen, and not yet the look the visitor last saw.
      expect(onLive(started).length).toBeGreaterThan(0);
      expect(onLive(started).every(({ paused }) => paused)).toBe(true);
      expect(readLook(key)!.look.sourceTime).toBe(liveBeat("kickoff").at);
      state = "visible";
      await act(async () => {
        document.dispatchEvent(new Event("visibilitychange"));
      });
      await vi.waitFor(() =>
        expect(onLive(started).some(({ keyframes }) => keyframes === FLASH)).toBe(true),
      );
      expect(movedRows(started)).toEqual(["10", "7"]);
      // Coming back is its first sight, not a look again: what changed since is told.
      expect(told()).toEqual(["P10", "P7"]);
      await vi.waitFor(() => expect(readLook(key)!.look.sourceTime).toBe(liveBeat("goal").at));
    } finally {
      delete (document as { visibilityState?: unknown }).visibilityState;
    }
  });

  /** What the visitor saw at `name`: the look LIVE keeps, the duel with the default rival beside it. */
  function seenWithDuel(name: BeatName) {
    const rivalId = mockDefaultRival(ENTRY)!;
    const input = liveBeat(name).input;
    const member = liveBoard(input)!;
    const rival = liveBoard({
      ...input,
      member: { ...input.member, entry_id: rivalId, captain: 7, vice: 10 },
    })!;
    const margin = liveDuel(member, rival, null).margin;
    keepLook(
      lookOf(member, { rivalId, rivalNet: rival.net, memberNet: member.net, margin }),
      advanceRecap(null, member),
    );
    forgetLooks();
    return { member, rival, margin };
  }

  /** A figure of the duel's ends, as a number. */
  const end = (side: "member" | "rival") =>
    figure(document.querySelector(`[data-live-end='${side}'] [data-live-number]`)?.textContent);

  it("holds the duel at the last look while the opening cover stands, then rolls it", async () => {
    const kickoff = seenWithDuel("kickoff");
    const cover = document.createElement("div");
    cover.setAttribute("data-opening-mark", "");
    document.body.append(cover);
    const started = recordMotion();
    renderLive({ forwarder: fakeForwarder([beat("goal")]) });
    await rows();
    await vi.waitFor(() =>
      expect(document.querySelector("[data-live-rival-net]:not([data-pending])")).not.toBeNull(),
    );
    await settle();
    // Under the cover the duel stands as it was last seen: its ends, its line, its ball.
    const lanes = () =>
      onLive(started).filter(({ element }) => element.matches("[data-live-lane]"));
    expect(end("member")).toBe(kickoff.member.net);
    expect(end("rival")).toBe(kickoff.rival.net);
    expect(document.querySelector("[data-live-margin]")).toHaveTextContent(
      signedWhole(kickoff.margin, "tr-TR"),
    );
    expect(lanes()).toHaveLength(1);
    expect(lanes()[0]!.paused).toBe(true);
    await act(async () => {
      cover.remove();
    });
    const goal = liveBoard(liveBeat("goal").input)!;
    await vi.waitFor(() => expect(end("member")).toBe(goal.net));
    expect(lanes()[0]!.paused).toBe(false);
  });

  it("lets a roll held under the cover give way to the next read's, held in the same wait", async () => {
    seenWithDuel("card");
    const cover = document.createElement("div");
    cover.setAttribute("data-opening-mark", "");
    document.body.append(cover);
    const started = recordMotion();
    const { user } = renderLive({ forwarder: fakeForwarder([beat("over"), beat("bonus")]) });
    await rows();
    const lanes = () =>
      onLive(started).filter(({ element }) => element.matches("[data-live-lane]"));
    await vi.waitFor(() => expect(lanes()).toHaveLength(1));
    expect(lanes()[0]!.paused).toBe(true);
    // A second read drawn while the cover still stands: its roll is held, the first one ends.
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(lanes()).toHaveLength(2));
    expect(lanes()[0]!.animation.playState).toBe("idle");
    expect(lanes()[1]!.paused).toBe(true);
    await act(async () => {
      cover.remove();
    });
    await vi.waitFor(() => expect(lanes()[1]!.paused).toBe(false));
    expect(lanes()[0]!.animation.playState).toBe("idle");
  });

  it("rolls the duel on a return though the rival answers after the member", async () => {
    seenWithDuel("kickoff");
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("goal")]);
    const bundleOf = forwarder.entryBundle.getMockImplementation()!;
    let answerRival: () => void = () => undefined;
    forwarder.entryBundle.mockImplementation(async (entryId: number, ...rest) => {
      if (entryId !== ENTRY) {
        await new Promise<void>((resolve) => {
          answerRival = resolve;
        });
      }
      return bundleOf(entryId, ...rest);
    });
    renderLive({ forwarder });
    await rows();
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    expect(rolled(started)).toBe(false);
    await act(async () => {
      answerRival();
    });
    await vi.waitFor(() => expect(rolled(started)).toBe(true));
    // The member's end counts from the total last seen, as Canlı puan does.
    const end = started.find(({ element }) =>
      element.matches("[data-live-end='member'] [data-live-number]"),
    );
    expect(end).toBeDefined();
  });

  it("keeps the duel's line on the read before while its figures count, then pops the new word", async () => {
    const started = recordMotion({ running: true });
    await goalAfterKickoff(started);
    const word = () => document.querySelector("[data-live-status]");
    const gap = () => document.querySelector("[data-live-margin]");
    const figures = started.filter(({ element }) =>
      element.matches(
        "[data-live-end] [data-live-number], [data-live-rival-net] [data-live-number]",
      ),
    );
    expect(figures).toHaveLength(3);
    // The captain's goal puts the member ahead; while the figures count to it, the line says
    // the level duel they still show.
    expect(word()).toHaveTextContent(copy.live.status.level);
    expect(gap()).toHaveTextContent("0");
    expect(onLive(started).some(({ element }) => element.matches("[data-live-status]"))).toBe(
      false,
    );
    await act(async () => {
      for (const { animation } of figures) animation.finish();
    });
    await vi.waitFor(() => expect(word()).toHaveTextContent(copy.live.status.ahead));
    expect(gap()).not.toHaveTextContent(/^0$/);
    expect(
      onLive(started).filter(({ element }) => element.matches("[data-live-status]")),
    ).toHaveLength(1);
  });

  it("counts Canlı puan from the last look, as the rows, when the page opens again in sight", async () => {
    seen("kickoff");
    const started = recordMotion();
    renderLive({ forwarder: fakeForwarder([beat("goal")]) });
    await rows();
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    expect(totalCounted(started)).toBe(true);
  });

  it("moves nothing when the page opens again on the read last seen", async () => {
    seen("goal");
    const started = recordMotion();
    renderLive({ forwarder: fakeForwarder([beat("goal")]) });
    await rows();
    await settle();
    expect(onLive(started)).toEqual([]);
    expect(recapRegion()).toBeNull();
  });

  it("keeps what changed until the read a look started lands, then shows that read's alone", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal"), beat("card")]);
    const answer = forwarder.liveActivity.getMockImplementation()!;
    let release: () => void = () => undefined;
    let calls = 0;
    forwarder.liveActivity.mockImplementation(async () => {
      calls += 1;
      if (calls === 3) {
        await new Promise<void>((resolve) => {
          release = resolve;
        });
      }
      return answer();
    });
    await goalAfterKickoff(started, forwarder);
    expect(told()).toEqual(["P10", "P7"]);
    // Yenile: the recap stands while its read is on its way...
    await userEvent.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(calls).toBe(3));
    expect(told()).toEqual(["P10", "P7"]);
    // ...and while the card that read brought is told...
    await act(async () => {
      release();
    });
    const line = await vi.waitFor(() => {
      const found = document.querySelector<HTMLElement>("[data-goal-line]");
      expect(found).not.toBeNull();
      return found!;
    });
    expect(told()).toEqual(["P10", "P7"]);
    // ...then changes once, to what that read brought.
    fireEvent.click(line);
    await vi.waitFor(() => expect(told()).toEqual(["P2"]));
  });

  it("keeps what changed until the read made on coming back lands", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T13:05:00Z"));
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal"), beat("card")]);
    const answer = forwarder.liveActivity.getMockImplementation()!;
    let release: () => void = () => undefined;
    let calls = 0;
    forwarder.liveActivity.mockImplementation(async () => {
      calls += 1;
      if (calls === 3) {
        await new Promise<void>((resolve) => {
          release = resolve;
        });
      }
      return answer();
    });
    await goalAfterKickoff(started, forwarder);
    expect(told()).toEqual(["P10", "P7"]);
    // Back on the page two minutes later: one read at once, and the look waits for it.
    vi.setSystemTime(Date.parse("2026-11-21T13:07:30Z"));
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await vi.waitFor(() => expect(calls).toBe(3));
    expect(told()).toEqual(["P10", "P7"]);
    await act(async () => {
      release();
    });
    fireEvent.click(
      await vi.waitFor(() => {
        const found = document.querySelector<HTMLElement>("[data-goal-line]");
        expect(found).not.toBeNull();
        return found!;
      }),
    );
    await vi.waitFor(() => expect(told()).toEqual(["P2"]));
  });

  it("moves nothing for another rival, nor again when the first comes back", async () => {
    const started = recordMotion({ running: true });
    const { user } = await goalAfterKickoff(started);
    const before = started.length;
    const select = screen.getByRole("combobox", { name: copy.live.rival });
    const first = (select as HTMLSelectElement).value;
    await user.selectOptions(select, "35249005");
    await settle();
    await user.selectOptions(select, first);
    await settle();
    expect(onLive(started.slice(before))).toEqual([]);
  });

  it("moves no rival's first duel, then rolls it with the next read", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const bundleOf = forwarder.entryBundle.getMockImplementation()!;
    let answerRival: () => void = () => undefined;
    forwarder.entryBundle.mockImplementation(async (entryId: number, ...rest) => {
      if (entryId !== ENTRY) {
        await new Promise<void>((resolve) => {
          answerRival = resolve;
        });
      }
      return bundleOf(entryId, ...rest);
    });
    const { user } = renderLive({ forwarder });
    await rows();
    // The rival answers after the member's first board: its duel is drawn as it stands.
    await act(async () => {
      answerRival();
    });
    await vi.waitFor(() =>
      expect(document.querySelector("[data-live-rival-net]:not([data-pending])")).not.toBeNull(),
    );
    await settle();
    expect(rolled(started)).toBe(false);
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() => expect(rolled(started)).toBe(true));
  });

  it("plays nothing again when the page turns at 1024 px, though the read's motion still runs", async () => {
    const turn = screenWith([PHONE_QUERY]);
    const started = recordMotion({ running: true });
    await goalAfterKickoff(started);
    const before = started.length;
    await turn(WIDE_QUERY, true);
    await settle();
    expect(document.querySelector("[data-live-page]")).toHaveAttribute("data-wide");
    await turn(WIDE_QUERY, false);
    await settle();
    expect(onLive(started.slice(before))).toEqual([]);
  });

  it("plays each part once under React's strict check", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const { user } = renderLive({ forwarder, strict: true });
    await rows();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    await settle();
    const drops = onLive(started).filter(({ element }) =>
      element.matches("[data-live-row='10'] [data-live-glyph='goal']"),
    );
    expect(drops).toHaveLength(1);
    expect(
      onLive(started).filter(({ element }) => element.matches("[data-live-lane]")),
    ).toHaveLength(1);
  });

  it("writes its figures again in another language, moving nothing", async () => {
    const started = recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const rendered = renderLive({ forwarder, extra: <English /> });
    await rows();
    await rendered.user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    await settle();
    const before = started.length;
    await rendered.user.click(screen.getByRole("button", { name: "English" }));
    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: MESSAGES.en.live.refresh })).toBeInTheDocument(),
    );
    await settle();
    expect(onLive(started.slice(before))).toEqual([]);
    expect(figure(net())).toBe(liveBoard(liveBeat("goal").input)!.net);
  });

  it("says a held duel line in the language switched to while its figures count", async () => {
    const started = recordMotion({ running: true });
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const { user } = renderLive({ forwarder, extra: <English /> });
    await rows();
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() => expect(movedRows(started)).toEqual(["10", "7"]));
    const word = () => document.querySelector("[data-live-status]");
    expect(word()).toHaveTextContent(copy.live.status.level);
    // The language changes while the figures still count: the held line takes it at once.
    await user.click(screen.getByRole("button", { name: "English" }));
    await vi.waitFor(() => expect(word()).toHaveTextContent(MESSAGES.en.live.status.level));
    const figures = started.filter(({ element }) =>
      element.matches(
        "[data-live-end] [data-live-number], [data-live-rival-net] [data-live-number]",
      ),
    );
    await act(async () => {
      for (const { animation } of figures) animation.finish();
    });
    await vi.waitFor(() => expect(word()).toHaveTextContent(MESSAGES.en.live.status.ahead));
  });

  it("breathes for a return's read whose own matches open the follow window a render later", async () => {
    // 101 kicked off at 12:30, so its 135 minutes end at 14:45; the read, a minute old, still
    // has it played, and its own matches give it the longer bound one render after its board.
    vi.setSystemTime(Date.parse("2026-11-21T14:45:30Z"));
    seen("kickoff");
    recordMotion();
    const card = liveBeat("card").document;
    const late = { ...card, week: { ...card.week, source_time: "2026-11-21T14:44:30Z" } };
    renderLive({ forwarder: fakeForwarder([answered(late)]) });
    const light = () =>
      within(document.querySelector<HTMLElement>("[data-live-page] h1")!).queryByRole("img", {
        name: copy.live.matchInProgress,
      });
    await vi.waitFor(() => expect(light()).not.toBeNull());
    await vi.waitFor(() =>
      expect(light()).toHaveAttribute("data-breath", expect.stringContaining("14:44:30")),
    );
  });

  it("breathes the heading's light for a newer read while a match is played, never for the first", async () => {
    vi.setSystemTime(Date.parse("2026-11-21T13:05:00Z"));
    recordMotion();
    const forwarder = fakeForwarder([beat("kickoff"), beat("goal")]);
    const { user } = renderLive({ forwarder });
    const light = () =>
      within(document.querySelector<HTMLElement>("[data-live-page] h1")!).queryByRole("img", {
        name: copy.live.matchInProgress,
      });
    await vi.waitFor(() => expect(light()).not.toBeNull());
    expect(light()).not.toHaveAttribute("data-breath");
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await landBoards(["goal", "assist"]);
    await vi.waitFor(() =>
      expect(light()).toHaveAttribute("data-breath", expect.stringContaining(liveBeat("goal").at)),
    );
  });
});

describe("the league's side", () => {
  const HUMANS = mockLeagueMembersEnvelope.payload.members.flatMap((member) =>
    member.member_kind === "human" ? [member.entry_id] : [],
  );

  /** Every member holds the test fifteen; each second one captains 7, and `hit` took four. */
  function leagueForwarder({
    hit = 35249003,
    missing = [] as number[],
    totals = {} as Record<number, number>,
  } = {}) {
    const base = fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]);
    const weekPicks = vi.fn(async (entries: readonly number[], gameweek: number) => ({
      ok: true as const,
      copy: null,
      document: {
        contract_version: "fpl_week_squads_v1" as const,
        gameweek,
        source_time: "2026-11-21T15:00:00Z",
        squads: entries.map((entry) =>
          missing.includes(entry)
            ? { entry, status: "unavailable" as const, copy: null, picks: null }
            : {
                entry,
                status: "ok" as const,
                copy: "hit" as const,
                picks: {
                  active_chip: null,
                  automatic_subs: [],
                  entry_history: { event: gameweek, bank: 0, value: 1000 },
                  picks: week.member.pick_order.map((element, index) => {
                    const captain = entry % 2 === 0 ? 7 : week.member.captain;
                    return {
                      element,
                      position: index + 1,
                      multiplier: element === captain ? 2 : index < 11 ? 1 : 0,
                      is_captain: element === captain,
                      is_vice_captain: element === (captain === 7 ? 10 : week.member.vice),
                    };
                  }),
                },
              },
        ),
      },
    }));
    const entrySeason = vi.fn(async (entry: number) => ({
      ok: true as const,
      copy: null,
      document: {
        contract_version: "fpl_entry_season_v1" as const,
        entry_id: entry,
        source_time: "2026-11-21T15:00:00Z",
        weeks: [TEST_WEEK - 1, TEST_WEEK].map((event) => ({
          event,
          points: 50,
          // The totals before the week fall by ten a member, in the members' order.
          total_points: totals[entry] ?? 600 - HUMANS.indexOf(entry) * 10,
          rank: null,
          overall_rank: null,
          event_transfers: 0,
          event_transfers_cost: event === TEST_WEEK && entry === hit ? 4 : 0,
          bank: 0,
          value: 1000,
        })),
        chips: [],
      },
    }));
    return { ...base, weekPicks, entrySeason };
  }

  const lanes = () => [...document.querySelectorAll<HTMLElement>("[data-race-lane]")];
  const laneNet = (lane: HTMLElement) =>
    figure(lane.querySelector("[data-race-net]")?.lastChild?.textContent);

  it("offers both sides in a league, and none for a team on its own", async () => {
    const forwarder = leagueForwarder();
    const { user } = renderLive({ forwarder });
    expect(await rows()).toHaveLength(15);
    const mine = screen.getByRole("button", { name: copy.live.mySquad });
    const league = screen.getByRole("button", { name: copy.live.league });
    expect(mine).toHaveAttribute("aria-pressed", "true");
    // Nothing of the league is read until its side is opened.
    expect(forwarder.weekPicks).not.toHaveBeenCalled();
    await user.click(league);
    expect(league).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("location")).toHaveTextContent("view=league");
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    await user.click(mine);
    expect(screen.getByTestId("location")).not.toHaveTextContent("view=league");
    expect(await rows()).toHaveLength(15);
  });

  it("has no sides for a team on its own", async () => {
    renderLive({
      forwarder: leagueForwarder(),
      path: `/entry/${ENTRY}/live`,
      page: squad(TEST_WEEK, 0),
      league: { ...LEAGUE, leagueId: 0 },
    });
    expect(await rows()).toHaveLength(15);
    expect(screen.queryByRole("button", { name: copy.live.league })).toBeNull();
  });

  it("races every member on the read the member's own side shows, ten squads to a read", async () => {
    const forwarder = leagueForwarder();
    renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    expect(forwarder.weekPicks).toHaveBeenCalledTimes(Math.ceil(HUMANS.length / 10));
    expect(forwarder.weekPicks.mock.calls[0]![1]).toBe(TEST_WEEK);
    expect(forwarder.entrySeason).toHaveBeenCalledTimes(HUMANS.length);
    // The member's own lane states the board their own side states.
    const own = liveBoard({ ...week, live: live("2026-11-21T15:30:00Z").week })!;
    const mine = lanes().find((lane) => lane.dataset.raceLane === String(ENTRY))!;
    expect(mine).toHaveAttribute("data-viewer");
    expect(laneNet(mine)).toBe(own.net);
    // The member who took a hit stands four under a member with the same picks.
    const hit = lanes().find((lane) => lane.dataset.raceLane === "35249003")!;
    expect(laneNet(hit)).toBe(own.net - 4);
    // Best first.
    const nets = lanes().map(laneNet);
    expect(nets).toEqual([...nets].sort((a, b) => b - a));
    expect(screen.getByText(copy.live.leagueMean)).toBeInTheDocument();
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });

  it("opens a member's fifteen with their points under their lane, one at a time", async () => {
    const forwarder = leagueForwarder();
    const { user } = renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    const [first, second] = lanes();
    const open = (lane: HTMLElement) => within(lane).getByRole("button");
    expect(open(first!)).toHaveAttribute("aria-expanded", "false");
    await user.click(open(first!));
    expect(open(first!)).toHaveAttribute("aria-expanded", "true");
    const fold = first!.querySelector<HTMLElement>(
      `#${CSS.escape(open(first!).getAttribute("aria-controls")!)}`,
    )!;
    expect(within(fold).getAllByRole("listitem")).toHaveLength(15);
    expect(within(fold).getByText(copy.live.groups.bench)).toBeInTheDocument();
    // Player 4 (P4 by his short name) has three points in the read.
    expect(within(fold).getByText("P4").closest("li")).toHaveTextContent("3");
    await user.click(open(second!));
    expect(open(first!)).toHaveAttribute("aria-expanded", "false");
    expect(open(second!)).toHaveAttribute("aria-expanded", "true");
  });

  it("leaves out a member whose picks are not answered, and races the others", async () => {
    const forwarder = leagueForwarder({ missing: [35249004] });
    renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length - 1));
    expect(lanes().some((lane) => lane.dataset.raceLane === "35249004")).toBe(false);
  });

  it("says there is nothing to show where the forwarder has no squads to give", async () => {
    renderLive({
      forwarder: fakeForwarder([answered(live("2026-11-21T15:30:00Z"))]),
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    expect(await screen.findByText(copy.leagueMembers.toolEmpty)).toBeInTheDocument();
    expect(lanes()).toHaveLength(0);
  });

  it("names the members a classic league's week has moved in its table, and none in a head-to-head league", async () => {
    // 35249003 led 35249005 by a point before the week and took a hit of four on the same picks.
    const totals = { 35249003: 500, 35249005: 499 };
    renderLive({
      forwarder: leagueForwarder({ totals }),
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    const moved = document.querySelector<HTMLElement>("[data-live-moved]")!;
    expect(within(moved).getByRole("heading", { name: copy.live.tableMoves })).toBeInTheDocument();
    expect(within(moved).getAllByRole("listitem")).toHaveLength(2);
    cleanup();
    renderLive({
      forwarder: leagueForwarder({ totals }),
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
      page: squad(TEST_WEEK + 1),
      forwardedLeague: { leagueId: LEAGUE.leagueId, leagueName: null, scoring: "h2h" },
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    expect(document.querySelector("[data-live-moved]")).toBeNull();
  });

  it("reads the live week again on Yenile, and no picks that were answered", async () => {
    const forwarder = leagueForwarder();
    const { user } = renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length));
    const picksReads = forwarder.weekPicks.mock.calls.length;
    const seasonReads = forwarder.entrySeason.mock.calls.length;
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() => expect(forwarder.liveActivity).toHaveBeenCalledTimes(2));
    expect(forwarder.weekPicks).toHaveBeenCalledTimes(picksReads);
    expect(forwarder.entrySeason).toHaveBeenCalledTimes(seasonReads);
  });

  it("reads again on Yenile the picks of a member that were not answered", async () => {
    const forwarder = leagueForwarder({ missing: [35249004] });
    const { user } = renderLive({
      forwarder,
      path: `/league/${LEAGUE.leagueId}/members/${ENTRY}/live?view=league`,
    });
    await vi.waitFor(() => expect(lanes()).toHaveLength(HUMANS.length - 1));
    const picksReads = forwarder.weekPicks.mock.calls.length;
    await user.click(screen.getByRole("button", { name: copy.live.refresh }));
    await vi.waitFor(() =>
      expect(forwarder.weekPicks.mock.calls.length).toBeGreaterThan(picksReads),
    );
  });
});
