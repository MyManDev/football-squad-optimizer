/**
 * The member's page between a week's deadline and the next publish: the published week stays
 * on the page, but its tools do not dead-end, the latest-week card moves to the week just
 * played once the member's matches are over, and the top bar names the coming week.
 */
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  exampleBundle,
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
} from "../../../fixtures/forwarder";
import {
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { deadlineLong } from "../../../lib/format";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { EXAMPLE_LEAGUE, withLeague } from "../../../testSupport/league";
import type { AdviceClient } from "../advice/adviceClient";
import type { ForwarderClient } from "../forwarder/client";
import type { FplEvents } from "../forwarder/documents";
import type { MemberLiveDependencies } from "../live/useMemberLiveScore";
import type { Scoreboard, ScoreboardGameweek } from "../types";
import { LeagueMemberView } from "./LeagueMemberPage";
import type { LeagueMemberViewProps } from "./memberPageTypes";

afterEach(cleanup);

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;
const { season, gameweek, source_snapshot_id: capture, league_id: league } = SQUAD.payload;
const DEADLINE = "2026-08-21T17:30:00Z";
const NEXT_DEADLINE = "2026-08-28T17:30:00Z";
const NOW = Date.parse("2026-08-25T12:00:00Z");
const ONE_WEEK = exampleCalendar({ season, gameweek, deadline: DEADLINE });
const CALENDAR = {
  ...ONE_WEEK,
  gameweeks: [
    ...ONE_WEEK.gameweeks,
    { gameweek: gameweek + 1, deadline_utc: NEXT_DEADLINE, fixtures: [] },
  ],
};
const copy = MESSAGES.tr.leagueMembers;

const QUIET: AdviceClient = {
  readAdvice: async () => ({ kind: "not-computed" }),
  readPublished: async () => ({ kind: "not-computed" }),
  requestAdvice: () => Promise.reject(new Error("nothing is requested")),
  readJob: () => Promise.reject(new Error("nothing is polled")),
};

function events(finished: boolean): FplEvents {
  return {
    contract_version: "fpl_events_v1",
    source_time: "2026-08-24T08:00:00Z",
    events: [
      {
        id: gameweek - 1,
        finished: true,
        data_checked: true,
        average_entry_score: 50,
        highest_score: 100,
      },
      { id: gameweek, finished, data_checked: false, average_entry_score: 47, highest_score: 98 },
    ],
  };
}

/** The member's live week: over (every match finished) or still being played. */
function dependencies(state: "finished" | "in_progress" = "finished", fplFinished = true) {
  const member = exampleMember(ENTRY, gameweek);
  const forwarder = {
    entryBundle: vi.fn<ForwarderClient["entryBundle"]>(async () => ({
      ok: true,
      document: exampleBundle(ENTRY, gameweek, member),
      copy: "miss",
    })),
    liveWeek: vi.fn<ForwarderClient["liveWeek"]>(async () => ({
      ok: true,
      document: forwardedLive(state, gameweek),
      copy: "miss",
    })),
    events: vi.fn<ForwarderClient["events"]>(async () => ({
      ok: true,
      document: events(fplFinished),
      copy: "miss",
    })),
  };
  const loadTable = vi.fn<NonNullable<MemberLiveDependencies["loadTable"]>>(async () => ({
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: DEADLINE,
    source_kind: "live",
    payload: exampleTable({ season, gameweek, capture: capture! }),
  }));
  return { forwarder, loadTable };
}

/** The published scoreboard as the tree before the deadline holds it: the week before only. */
function scoreboard(): Scoreboard {
  const week: ScoreboardGameweek = {
    gameweek: gameweek - 1,
    deadline_utc: "2026-08-15T17:30:00Z",
    finished: true,
    data_checked: true,
    average_entry_score: 50,
    highest_score: 100,
    ours: null,
    top100: null,
    members: [{ entry_id: ENTRY, points: 61, hit_cost: 0, net: 61, total_points: 61 }],
    members_mean_net: 55,
    members_counted: 10,
  };
  return {
    season,
    league_id: league,
    source_snapshot_id: "fpl-live-test",
    captured_at_utc: "2026-08-21T04:00:00Z",
    cohort_snapshot_id: null,
    cohort_picks_snapshot_id: null,
    gameweeks: [week],
    cumulative: {
      through_gameweek: null,
      gameweeks: [],
      members_mean_total_points: null,
      members_counted: 0,
      average_entry_score: null,
    },
  };
}

function renderPage(props: Partial<LeagueMemberViewProps>) {
  return render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/${EXAMPLE_LEAGUE.leagueId}/members/${ENTRY}`]}>
        {withLeague(
          <LeagueMemberView
            index={mockEntryAdviceIndex(ENTRY).payload}
            squad={SQUAD}
            advice={null}
            client={QUIET}
            members={mockLeagueMembersEnvelope.payload.members}
            deadlinePassed={DEADLINE}
            now={NOW}
            fixtures={CALENDAR}
            {...props}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

const nextWeekLine = () => copy.toolNextWeek(gameweek + 1, deadlineLong(NEXT_DEADLINE, "tr-TR"));

describe("the member's tools between the deadline and the next publish", () => {
  it("draws the squad card from the squad played that week", async () => {
    const live = dependencies();
    renderPage({ liveDependencies: live, tool: "card" });
    await screen.findByRole("button", { name: copy.cardCreate });
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    // The played week states no transfers or points, so neither is offered.
    expect(screen.getByRole("checkbox", { name: copy.cardFieldNames.lineup })).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: copy.cardFieldNames.transfers })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: copy.cardFieldNames.points })).toBeNull();
    expect(live.forwarder.entryBundle).toHaveBeenCalledWith(ENTRY, gameweek, expect.anything());
  });

  it("names the coming week's deadline on the card tool when the played week cannot be read", async () => {
    const live = dependencies();
    live.forwarder.liveWeek.mockResolvedValue({ ok: false, reason: "upstream_unavailable" });
    renderPage({ liveDependencies: live, tool: "card" });
    const line = await screen.findByText(nextWeekLine());
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    const link = within(line.closest('[role="status"]')!).getByRole("link", {
      name: MESSAGES.tr.shell.live,
    });
    expect(link).toHaveAttribute(
      "href",
      `/league/${EXAMPLE_LEAGUE.leagueId}/members/${ENTRY}/live`,
    );
  });

  it("names the coming week's deadline on the what-if tool, with the way to LIVE", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "what-if" });
    const line = await screen.findByText(nextWeekLine());
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    expect(
      within(line.closest('[role="status"]')!).getByRole("link", { name: MESSAGES.tr.shell.live }),
    ).toBeInTheDocument();
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });

  it("keeps the empty line where the calendar names no coming week", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "what-if", fixtures: ONE_WEEK });
    expect(await screen.findByText(copy.toolEmpty)).toBeInTheDocument();
  });
});

describe("the top bar between the deadline and the next publish", () => {
  it("names the coming week and its deadline, as LIVE does", async () => {
    renderPage({ liveDependencies: dependencies() });
    const bar = document.querySelector<HTMLElement>('header[data-zone="topbar"]')!;
    expect(within(bar).getByText(copy.weekLabel(gameweek + 1))).toBeInTheDocument();
    expect(bar).not.toHaveTextContent(copy.deadlinePassedLabel);
    expect(within(bar).getByTestId("deadline-countdown")).toHaveAttribute(
      "datetime",
      NEXT_DEADLINE,
    );
    // The page's own statement still says the published week's deadline has passed.
    expect(screen.getByTestId("deadline-passed")).toBeInTheDocument();
  });
});

describe("the latest-week card between the deadline and the next publish", () => {
  it("moves to the week just played once the member's matches are over", async () => {
    const live = dependencies();
    renderPage({ liveDependencies: live, scoreboard: scoreboard() });
    const card = await waitFor(() => {
      const found = document.querySelector<HTMLElement>(`[data-last-week="${gameweek}"]`);
      expect(found).not.toBeNull();
      return found!;
    });
    // The week is the one before the coming week, so the card calls it last week.
    expect(within(card).getByText(copy.lastWeekTitle)).toBeInTheDocument();
    const net = document.querySelector("[data-live-total]")!.textContent;
    expect(within(card).getByText(net!, { exact: true })).toBeInTheDocument();
    // FPL's own average once it calls the week finished; the league's mean waits for the
    // publish, so neither its line nor the badge against it is drawn.
    await waitFor(() => expect(card.querySelector('[data-fact="average"]')).not.toBeNull());
    expect(card.querySelector('[data-fact="average"]')).toHaveTextContent("47");
    expect(card.querySelector('[data-fact="mean"]')).toBeNull();
    expect(card.querySelector('[data-line="suggested"]')).toBeNull();
    expect(live.forwarder.events).toHaveBeenCalledTimes(1);
  });

  it("leaves the game's average out while FPL has not finished the week", async () => {
    const live = dependencies("finished", false);
    renderPage({ liveDependencies: live, scoreboard: scoreboard() });
    const card = await waitFor(() => {
      const found = document.querySelector<HTMLElement>(`[data-last-week="${gameweek}"]`);
      expect(found).not.toBeNull();
      return found!;
    });
    await waitFor(() => expect(live.forwarder.events).toHaveBeenCalledTimes(1));
    expect(card.querySelector('[data-fact="average"]')).toBeNull();
  });

  it("stays on the published week while one of the member's matches is still on", async () => {
    const live = dependencies("in_progress");
    // The week in progress at its source time, its kickoffs an hour before.
    const playing = forwardedLive("in_progress", gameweek);
    const kickoff = new Date(Date.parse(playing.source_time) - 60 * 60_000).toISOString();
    const calendar = {
      ...CALENDAR,
      gameweeks: CALENDAR.gameweeks.map((week) =>
        week.gameweek === gameweek
          ? {
              ...week,
              fixtures: week.fixtures.map((fixture) => ({ ...fixture, kickoff_utc: kickoff })),
            }
          : week,
      ),
    };
    renderPage({ liveDependencies: live, scoreboard: scoreboard(), fixtures: calendar });
    await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
    expect(screen.getByText(MESSAGES.tr.live.livePoints, { exact: true })).toBeInTheDocument();
    expect(document.querySelector(`[data-last-week="${gameweek - 1}"]`)).not.toBeNull();
    expect(document.querySelector(`[data-last-week="${gameweek}"]`)).toBeNull();
    expect(live.forwarder.events).not.toHaveBeenCalled();
  });
});
