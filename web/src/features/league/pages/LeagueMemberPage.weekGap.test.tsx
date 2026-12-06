/**
 * The member's page between a week's deadline and the next publish: the published week stays
 * on the page, and its top bar names the week LIVE names. A figure of a week other than the
 * one before the bar's is named by its own week, the passed-deadline notice names the
 * published week, the latest-week card stays the published one, and the live card calls its
 * points the week's only once FPL has finished the member's matches. A tool with nothing for
 * the member says so, whatever the week.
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
import { EXAMPLE_LEAGUE, withLeague } from "../../../testSupport/league";
import { livePhase, liveWindow } from "../../liveScore/liveWindow";
import type { AdviceClient } from "../advice/adviceClient";
import type { ForwarderClient } from "../forwarder/client";
import type { MemberLiveDependencies } from "../live/useMemberLiveScore";
import type { Scoreboard, ScoreboardGameweek } from "../types";
import { LeagueMemberView } from "./LeagueMemberPage";
import type { LeagueMemberViewProps } from "./memberPageTypes";

afterEach(() => {
  cleanup();
});

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;
const { season, gameweek, source_snapshot_id: capture, league_id: league } = SQUAD.payload;
const SCORED = SQUAD.payload.scored_gameweek!;
const DEADLINE = "2026-08-21T17:30:00Z";
const NEXT_DEADLINE = "2026-08-28T17:30:00Z";
// Four days on: the week's matches, all kicked off at its deadline, are long over.
const NOW = Date.parse("2026-08-25T12:00:00Z");
// An hour after those kickoffs: the week's matches are being played.
const PLAYING = Date.parse(DEADLINE) + 60 * 60_000;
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

/** The member's live week: finished by FPL, or still being played. */
function dependencies(state: "finished" | "in_progress" = "finished") {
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
    gameweek: SCORED,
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

function page(props: Partial<LeagueMemberViewProps>) {
  return (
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
    </LanguageProvider>
  );
}

const renderPage = (props: Partial<LeagueMemberViewProps>) => render(page(props));

/** The week LIVE names from the same calendar and clock, as its header names it. */
function liveNames(now: number) {
  const phase = livePhase(CALENDAR, now);
  return phase.on ? liveWindow(CALENDAR, now).gameweek : phase.nextGameweek;
}

const bar = () => document.querySelector<HTMLElement>('header[data-zone="topbar"]')!;

describe("the top bar between the deadline and the next publish", () => {
  it("names the published week while its matches are played, as LIVE does", () => {
    renderPage({ liveDependencies: dependencies("in_progress"), now: PLAYING });
    expect(liveNames(PLAYING)).toBe(gameweek);
    expect(within(bar()).getByText(copy.weekLabel(gameweek))).toBeInTheDocument();
    expect(bar()).toHaveTextContent(copy.deadlinePassedLabel);
    expect(within(bar()).queryByTestId("deadline-countdown")).toBeNull();
    // The scored week is the one before the bar's, so it is last week.
    expect(within(bar()).getByText(copy.lastWeekLabel)).toBeInTheDocument();
  });

  it("names the coming week and counts down to its deadline once LIVE waits for it", () => {
    renderPage({ liveDependencies: dependencies() });
    expect(liveNames(NOW)).toBe(gameweek + 1);
    expect(within(bar()).getByText(copy.weekLabel(gameweek + 1))).toBeInTheDocument();
    expect(bar()).not.toHaveTextContent(copy.deadlinePassedLabel);
    expect(within(bar()).getByTestId("deadline-countdown")).toHaveAttribute(
      "datetime",
      NEXT_DEADLINE,
    );
    // Beside a bar on the coming week the scored week is named by itself, not as last week.
    expect(within(bar()).queryByText(copy.lastWeekLabel)).toBeNull();
    const cell = within(bar()).getByText(MESSAGES.tr.common.gameweekShort(SCORED));
    const entry = SQUAD.payload.entry;
    expect(cell.nextElementSibling).toHaveTextContent(
      String(entry.gameweek_points! - entry.transfer_cost!),
    );
  });

  it("marks the page as the published week's, closed", () => {
    renderPage({ liveDependencies: dependencies() });
    expect(document.querySelector("[data-closed-week]")).toHaveAttribute(
      "data-closed-week",
      String(gameweek),
    );
  });
});

describe("the latest-week card between the deadline and the next publish", () => {
  it("replaces the week before with the played week's net from the LIVE card", async () => {
    for (const options of [
      { liveDependencies: dependencies("in_progress"), now: PLAYING, scoreboard: scoreboard() },
      { liveDependencies: dependencies(), scoreboard: scoreboard() },
    ]) {
      renderPage(options);
      await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
      const result = document.querySelector(`[data-last-week="${gameweek}"]`);
      expect(result).toHaveTextContent(copy.liveWeek);
      const liveNet = document.querySelector("[data-member-live-score] [data-live-total]");
      expect(result?.querySelector("p .num")?.textContent).toBe(liveNet?.textContent);
      expect(document.querySelector(`[data-last-week="${gameweek - 1}"]`)).toBeNull();
      cleanup();
    }
  });

  it("keeps the settled card before the deadline without a played-week read", () => {
    const liveDependencies = dependencies();
    renderPage({
      deadlinePassed: null,
      now: Date.parse(DEADLINE) - 1,
      liveDependencies,
      scoreboard: scoreboard(),
    });
    expect(document.querySelector(`[data-last-week="${SCORED}"]`)).toBeVisible();
    expect(document.querySelector("[data-last-week] [data-live]")).toBeNull();
    expect(liveDependencies.forwarder.entryBundle).not.toHaveBeenCalled();
    expect(liveDependencies.forwarder.liveWeek).not.toHaveBeenCalled();
  });

  it.each(["other week", "failed read"])(
    "keeps the published closed view for %s",
    async (reason) => {
      const liveDependencies = dependencies();
      if (reason === "other week") {
        liveDependencies.forwarder.entryBundle.mockResolvedValue({
          ok: true,
          document: exampleBundle(ENTRY, gameweek - 1, exampleMember(ENTRY, gameweek - 1)),
          copy: "miss",
        });
      } else {
        liveDependencies.forwarder.entryBundle.mockResolvedValue({
          ok: false,
          reason: "upstream_unavailable",
        });
      }
      renderPage({ liveDependencies, scoreboard: scoreboard() });
      await waitFor(() => expect(liveDependencies.forwarder.entryBundle).toHaveBeenCalledOnce());
      expect(document.querySelector("[data-last-week]")).toBeNull();
    },
  );

  it("is not drawn where nothing is published, though the week has been played", async () => {
    renderPage({ liveDependencies: dependencies(), scoreboard: null });
    await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
    expect(document.querySelector("[data-last-week]")).toBeNull();
  });
});

describe("the live card between the deadline and the next publish", () => {
  const liveCard = async () => {
    await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
    return document.querySelector<HTMLElement>("[data-member-live-score]")!;
  };

  it("calls the points the week's once FPL has finished the member's matches", async () => {
    renderPage({ liveDependencies: dependencies() });
    const card = await liveCard();
    expect(within(card).getByText(MESSAGES.tr.live.weekPoints, { exact: true })).toBeVisible();
    expect(within(card).queryByText(MESSAGES.tr.live.livePoints)).toBeNull();
  });

  it("keeps the live label while FPL has not finished them, past their windows or not", async () => {
    renderPage({ liveDependencies: dependencies("in_progress") });
    const card = await liveCard();
    expect(within(card).getByText(MESSAGES.tr.live.livePoints, { exact: true })).toBeVisible();
    expect(within(card).queryByText(MESSAGES.tr.live.weekPoints, { exact: true })).toBeNull();
  });
});

describe("the member's tools between the deadline and the next publish", () => {
  it("keeps the empty line on the duel where no rival can be chosen, whatever the week", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "duel", members: [] });
    expect(await screen.findByText(copy.toolEmpty)).toBeInTheDocument();
  });
});
