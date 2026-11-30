/**
 * The member's page between a week's deadline and the next publish: the published week stays
 * on the page, and its top bar names the week LIVE names. A figure of a week other than the
 * one before the bar's is named by its own week, the passed-deadline notice names the
 * published week, the latest-week card stays the published one, and the live card calls its
 * points the week's only once FPL has finished the member's matches. A tool that waits for an
 * open week names the next one and leads back to the member's page; the squad card draws the
 * squad as played that week and keeps its drawing while the page renders it again.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import fixture from "../../../fixtures/device-plan/instances.json";
import {
  exampleBundle,
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
} from "../../../fixtures/forwarder";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { deadlineLong } from "../../../lib/format";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { EXAMPLE_LEAGUE, withLeague } from "../../../testSupport/league";
import { livePhase, liveWindow } from "../../liveScore/liveWindow";
import type { AdviceClient } from "../advice/adviceClient";
import { COMPUTE_COPY } from "../advice/computeCopy";
import type { DevicePlanEntry } from "../device/types";
import type { ForwarderClient } from "../forwarder/client";
import type { MemberLiveDependencies } from "../live/useMemberLiveScore";
import type { EntrySquad, LeagueViewEnvelope, Scoreboard, ScoreboardGameweek } from "../types";
import { LeagueMemberView } from "./LeagueMemberPage";
import type { LeagueMemberViewProps } from "./memberPageTypes";

// The card is drawn on the test's own canvas, which keeps what it is asked to draw.
const drawn = vi.hoisted(() => ({ svgs: [] as string[] }));
vi.mock("../card/drawCard", () => ({
  drawCard: async (svg: string) => {
    drawn.svgs.push(svg);
    return new Blob(["png"], { type: "image/png" });
  },
}));

beforeEach(() => {
  drawn.svgs = [];
  let made = 0;
  Object.defineProperty(URL, "createObjectURL", {
    value: vi.fn(() => `blob:card-${(made += 1)}`),
    configurable: true,
  });
  Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
});

afterEach(() => {
  cleanup();
  for (const name of ["canShare", "share"] as const) Reflect.deleteProperty(navigator, name);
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

/** The member's own page, where a tool's way back leads. */
const memberPage = `/league/${EXAMPLE_LEAGUE.leagueId}/members/${ENTRY}`;
const nextWeekLine = (week = gameweek + 1, deadline = NEXT_DEADLINE) =>
  copy.toolNextWeek(week, deadlineLong(deadline, "tr-TR"));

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

  it("says the published week's deadline has passed, naming that week", () => {
    renderPage({ liveDependencies: dependencies() });
    const notice = screen.getByTestId("deadline-passed");
    expect(notice).toHaveTextContent(COMPUTE_COPY.tr.deadlinePassedTitle(gameweek));
    expect(notice).toHaveTextContent(`${gameweek}. haftanın son kararı geçti`);
  });
});

describe("the latest-week card between the deadline and the next publish", () => {
  it("is the published week's, called last week while the bar names the published week", async () => {
    renderPage({
      liveDependencies: dependencies("in_progress"),
      now: PLAYING,
      scoreboard: scoreboard(),
    });
    await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
    const card = document.querySelector<HTMLElement>(`[data-last-week="${SCORED}"]`)!;
    expect(within(card).getByRole("heading", { level: 2 })).toHaveTextContent(copy.lastWeekTitle);
  });

  it("stays the published week, named by itself, once the bar names the coming week", async () => {
    renderPage({ liveDependencies: dependencies(), scoreboard: scoreboard() });
    // The live read holds the week just played, and the card does not take it.
    await screen.findByRole("heading", { name: `${gameweek}. hafta puanın` });
    expect(document.querySelector(`[data-last-week="${gameweek}"]`)).toBeNull();
    const card = document.querySelector<HTMLElement>(`[data-last-week="${SCORED}"]`)!;
    const heading = within(card).getByRole("heading", { level: 2 });
    expect(heading).toHaveTextContent(copy.weekResultTitle(SCORED));
    expect(heading).not.toHaveTextContent(copy.lastWeekTitle);
    // Its figures are the published ones, the league's mean among them.
    expect(card.querySelector('[data-fact="mean"]')).not.toBeNull();
  });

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
  function offerShare() {
    Object.defineProperty(navigator, "canShare", { value: vi.fn(() => true), configurable: true });
    Object.defineProperty(navigator, "share", {
      value: vi.fn(async () => undefined),
      configurable: true,
    });
  }

  it("draws the squad card from the squad played that week, and keeps it as the page renders again", async () => {
    offerShare();
    const live = dependencies();
    const shown = renderPage({ liveDependencies: live, tool: "card" });
    const make = await screen.findByRole("button", { name: copy.cardCreate });
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    // The played week states no transfers or points, so neither is offered.
    expect(screen.getByRole("checkbox", { name: copy.cardFieldNames.lineup })).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: copy.cardFieldNames.transfers })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: copy.cardFieldNames.points })).toBeNull();
    expect(live.forwarder.entryBundle).toHaveBeenCalledWith(ENTRY, gameweek, expect.anything());

    await act(async () => {
      fireEvent.click(make);
    });
    const preview = await screen.findByRole("img", { name: copy.cardPreviewAlt(gameweek) });
    expect(drawn.svgs).toHaveLength(1);
    const svg = drawn.svgs[0]!;
    // The week's squad as the live read names it, not the published plan or squad.
    expect(svg).toContain(copy.cardPlayedTitle(gameweek));
    expect(svg).not.toContain(copy.cardWeekTitle(gameweek));
    expect(svg).toContain(`${copy.captainLabel}: Player 7`);
    const published = SQUAD.payload.starting_xi.find((row) => row.is_captain)!;
    expect(svg).not.toContain(published.short_name || published.name);

    // The page's minute clock, then a return to the tab: the card, Kaydet and Paylaş stay.
    shown.rerender(page({ liveDependencies: live, tool: "card", now: NOW + 60_000 }));
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(screen.getByRole("img", { name: copy.cardPreviewAlt(gameweek) })).toHaveAttribute(
      "src",
      preview.getAttribute("src")!,
    );
    expect(screen.getByRole("link", { name: copy.cardSave })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.cardShare })).toBeInTheDocument();
    expect(drawn.svgs).toHaveLength(1);
  });

  it("names the next week's deadline on the card tool when the played week cannot be read", async () => {
    const live = dependencies();
    live.forwarder.liveWeek.mockResolvedValue({ ok: false, reason: "upstream_unavailable" });
    renderPage({ liveDependencies: live, tool: "card" });
    const line = await screen.findByText(nextWeekLine());
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    const link = within(line.closest('[role="status"]')!).getByRole("link", {
      name: MESSAGES.tr.suggestionHistory.back,
    });
    expect(link).toHaveAttribute("href", memberPage);
    expect(link).toHaveClass("tap-target");
  });

  it("names the next week's deadline on the what-if tool, with the way back to the member", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "what-if" });
    const line = await screen.findByText(nextWeekLine());
    expect(screen.queryByText(copy.toolEmpty)).toBeNull();
    // The day keeps its month and the time the weekday before it, so a phone breaks the line
    // between the date and the weekday, never after the dot.
    const [day, month, weekday, dot, time] = deadlineLong(NEXT_DEADLINE, "tr-TR").split(" ");
    expect(dot).toBe("·");
    expect(line.textContent).toContain(`${day}\u00a0${month} ${weekday}\u00a0·\u00a0${time}.`);
    const status = line.closest<HTMLElement>('[role="status"]')!;
    const link = within(status).getByRole("link", { name: MESSAGES.tr.suggestionHistory.back });
    expect(link).toHaveAttribute("href", memberPage);
    expect(link).toHaveClass("tap-target");
    expect(within(status).queryByRole("link", { name: MESSAGES.tr.shell.live })).toBeNull();
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });

  it("offers no squad to try for the closed week, even with its plan on screen", async () => {
    // The member's device block and a solved one-week plan: before the deadline, the panel.
    const withBlock: LeagueViewEnvelope<EntrySquad> = {
      ...SQUAD,
      payload: {
        ...SQUAD.payload,
        device_plan: fixture.members[0]!.entry as unknown as DevicePlanEntry,
      },
    };
    const example = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
    const advice = {
      ...example,
      payload: { ...example.payload, solver_status: "OPTIMAL" as const },
    };
    const open = renderPage({
      squad: withBlock,
      advice,
      deadlinePassed: null,
      now: Date.parse(DEADLINE) - 60 * 60_000,
      tool: "what-if",
    });
    expect(await screen.findByRole("button", { name: copy.whatIfStart })).toBeInTheDocument();
    open.unmount();
    renderPage({ squad: withBlock, advice, liveDependencies: dependencies(), tool: "what-if" });
    expect(await screen.findByText(nextWeekLine())).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: copy.whatIfStart })).toBeNull();
  });

  it("names the week after once the next deadline has passed before the publish", async () => {
    const later = "2026-09-01T17:30:00Z";
    const calendar = {
      ...CALENDAR,
      gameweeks: [
        ...ONE_WEEK.gameweeks,
        { gameweek: gameweek + 1, deadline_utc: "2026-08-24T17:30:00Z", fixtures: [] },
        { gameweek: gameweek + 2, deadline_utc: later, fixtures: [] },
      ],
    };
    renderPage({ liveDependencies: dependencies(), tool: "what-if", fixtures: calendar });
    expect(await screen.findByText(nextWeekLine(gameweek + 2, later))).toBeInTheDocument();
  });

  it("keeps the empty line on the duel where no rival can be chosen, whatever the week", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "duel", members: [] });
    expect(await screen.findByText(copy.toolEmpty)).toBeInTheDocument();
    expect(screen.queryByText(nextWeekLine())).toBeNull();
  });

  it("keeps the empty line where the calendar names no week ahead", async () => {
    renderPage({ liveDependencies: dependencies(), tool: "what-if", fixtures: ONE_WEEK });
    expect(await screen.findByText(copy.toolEmpty)).toBeInTheDocument();
  });
});
