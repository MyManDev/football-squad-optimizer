/**
 * A published league's table while its week is being played: the published rows stop at
 * the week before, so the game's own table is laid over them once the deadline has passed.
 * The rank, the total, the movement and the week so far (the total's advance) are then the
 * table's, on the member list and on the member's top bar. Where the arithmetic does not
 * hold, and while the week is open, the published rows stand as they are and nothing is read.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { exampleCalendar } from "../../../fixtures/forwarder";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { raceScoreboard, raceWeek } from "../../../testSupport/raceScoreboard";
import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { EXAMPLE_LEAGUE, exampleTree, stubTree, withLeague } from "../../../testSupport/league";
import { FORWARDED_HOLDINGS } from "../forwarded/forwardedTree";
import { eventsQuery, forwardedKeys } from "../forwarded/reads";
import { forwarder } from "../forwarder/client";
import { LEAGUE_READ, leagueKeys } from "../queries";
import { leagueRace } from "../race/leagueRace";
import { LeagueContext } from "../LeagueContext";
import {
  EVENTS_CONTRACT,
  STANDINGS_CONTRACT,
  type FplLeagueStandings,
} from "../forwarder/documents";
import type { HumanEntryView, Scoreboard } from "../types";
import { LeagueMembersPage, LeagueMembersView } from "./LeagueMembersPage";
import { MemberTopBar } from "./MemberTopBar";
import { forwardedTableNow, membersWithTable, useTableNow } from "./tableNow";
import { playedBoard } from "./playedBoard";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const VIEW = mockLeagueMembersEnvelope.payload;
const { season, gameweek, league_id: LEAGUE } = VIEW;
const HUMANS = VIEW.members.filter(
  (member): member is HumanEntryView => member.member_kind === "human",
);
const [FIRST, SECOND, ...OTHERS] = HUMANS as [HumanEntryView, HumanEntryView, ...HumanEntryView[]];
const COPY = MESSAGES.tr;
const DEADLINE = "2026-08-21T17:30:00Z";
/** The week before's deadline, so a board's last week stands before this one's. */
const LAST_DEADLINE = "2026-08-14T17:30:00Z";
const AFTER = Date.parse(DEADLINE) + 3 * 3_600_000;

// The week so far has turned the top of the published order round: the second member has
// scored 30 and the leader 12 after a hit, so the second now leads. The others keep their
// places with 5 each.
const row = (member: HumanEntryView, rank: number, last: number, total: number) => ({
  entry: member.entry_id,
  entry_name: member.team_name ?? "",
  player_name: member.manager_name ?? "",
  rank,
  rank_sort: rank,
  last_rank: last,
  total,
  event_total: 0,
});
const TABLE: FplLeagueStandings = {
  contract_version: STANDINGS_CONTRACT,
  league: { id: LEAGUE, name: VIEW.league_name, scoring: "classic" },
  page: 1,
  has_next: false,
  last_updated_data: "2026-08-22T16:00:00Z",
  source_time: "2026-08-22T16:00:30Z",
  results: [
    row(SECOND, 1, 2, SECOND.total_points! + 30),
    row(FIRST, 2, 1, FIRST.total_points! + 12),
    ...OTHERS.map((member, index) =>
      row(member, index + 3, index + 3, (member.total_points ?? 40) + 5),
    ),
  ],
};
const WEEK = { gameweek, scored_gameweek: gameweek - 1 };

describe("the weekly scoreboard and race", () => {
  const next = "2026-08-28T17:30:00Z";
  const calendar = exampleCalendar({ season, gameweek, deadline: DEADLINE });
  const prior = raceWeek(
    gameweek - 1,
    Object.fromEntries(HUMANS.map((member) => [member.entry_id, member.total_points ?? 0])),
  );
  const board = {
    ...raceScoreboard([prior]),
    league_id: LEAGUE,
    cumulative: {
      through_gameweek: gameweek - 1,
      gameweeks: [gameweek - 1],
      members_mean_total_points: 50,
      members_counted: HUMANS.length,
      average_entry_score: 42,
    },
  };
  const scores = {
    contract_version: EVENTS_CONTRACT,
    source_time: new Date(AFTER).toISOString(),
    events: [
      {
        id: gameweek,
        finished: false,
        data_checked: false,
        average_entry_score: 36,
        highest_score: 113,
      },
    ],
  } as const;
  function boardPage(now: number, scoreboard: Scoreboard = board, client = new QueryClient()) {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(now);
    client.setQueryData(FIXTURES_QUERY.queryKey, {
      ...calendar,
      gameweeks: [
        ...calendar.gameweeks,
        { gameweek: gameweek + 1, deadline_utc: next, fixtures: [] },
      ],
    });
    client.setQueryData(leagueKeys.members(LEAGUE), mockLeagueMembersEnvelope);
    client.setQueryData(leagueKeys.scoreboard(LEAGUE), {
      ...mockLeagueMembersEnvelope,
      payload: scoreboard,
    });
    // The League page's table reads each team's season for the chips it has left: here the
    // game has none of them, and nothing is asked of the network for it.
    vi.spyOn(forwarder, "entrySeason").mockResolvedValue({ ok: false, reason: "entry_not_found" });
    page(<LeagueMembersPage />, client);
  }

  it("draws the game's advance and total with one read of standings and no bundles", async () => {
    const standings = vi
      .spyOn(forwarder, "standings")
      .mockResolvedValue({ ok: true, copy: "miss", document: TABLE });
    const bundle = vi.spyOn(forwarder, "entryBundle");
    const events = vi.spyOn(forwarder, "events").mockResolvedValue({
      ok: true,
      copy: "miss",
      document: { ...scores, events: [...scores.events] },
    });
    boardPage(AFTER);
    const row = (
      await screen.findByRole("rowheader", { name: new RegExp(COPY.leagueMembers.liveWeek) })
    ).closest("tr")!;
    const overlay = playedBoard(board, VIEW, membersWithTable(VIEW.members, WEEK, TABLE), true)!;
    expect(row).toHaveTextContent(
      new Intl.NumberFormat("tr", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(
        overlay.week.members_mean_net!,
      ),
    );
    expect(
      screen.getByRole("rowheader", { name: COPY.leagueScoreboard.cumulative(gameweek) }),
    ).toBeInTheDocument();
    const race = leagueRace(board, VIEW.members, gameweek - 1, overlay)!;
    expect(race.gameweeks).toEqual([gameweek - 1, gameweek]);
    expect(race.lines[0]).toMatchObject({ entryId: SECOND.entry_id, ranks: [2, 1] });
    expect(standings).toHaveBeenCalledTimes(1);
    await within(row).findByText("36");
    expect(within(row).getByText("113")).toBeVisible();
    expect(events).toHaveBeenCalledTimes(1);
    expect(bundle).not.toHaveBeenCalled();
  });

  it("keeps the live member row and published figures when the events read fails", async () => {
    vi.spyOn(forwarder, "standings").mockResolvedValue({ ok: true, copy: "miss", document: TABLE });
    const read = vi.spyOn(forwarder, "events").mockResolvedValue({ ok: false, reason: "network" });
    const current = {
      ...raceWeek(gameweek, {}, false),
      average_entry_score: 24,
      highest_score: 91,
    };
    boardPage(AFTER, { ...board, gameweeks: [prior, current] });
    const row = (
      await screen.findByRole("rowheader", { name: new RegExp(COPY.leagueMembers.liveWeek) })
    ).closest("tr")!;
    await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
    expect(within(row).getByText("24")).toBeVisible();
    expect(within(row).getByText("91")).toBeVisible();
  });

  it.each([
    { id: gameweek, at: AFTER, average: 0, expected: "0" },
    { id: gameweek - 1, at: AFTER, average: 36, expected: "24" },
    { id: gameweek, at: Date.parse(DEADLINE) - 1, average: 36, expected: "24" },
  ])(
    "uses the shared cached scores only for the played week ($id, $at)",
    async ({ id, at, average, expected }) => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(AFTER);
      const read = vi.spyOn(forwarder, "events").mockResolvedValue({
        ok: true,
        copy: "hit",
        document: {
          ...scores,
          source_time: new Date(at).toISOString(),
          events: [{ ...scores.events[0], id, average_entry_score: average, highest_score: null }],
        },
      });
      const client = new QueryClient();
      await client.fetchQuery({ ...eventsQuery(season), ...LEAGUE_READ });
      vi.spyOn(forwarder, "standings").mockResolvedValue({
        ok: true,
        copy: "miss",
        document: TABLE,
      });
      const current = {
        ...raceWeek(gameweek, {}, false),
        average_entry_score: 24,
        highest_score: 91,
      };
      boardPage(AFTER, { ...board, gameweeks: [prior, current] }, client);
      const row = (
        await screen.findByRole("rowheader", { name: new RegExp(COPY.leagueMembers.liveWeek) })
      ).closest("tr")!;
      expect(within(row).getByText(expected)).toBeVisible();
      expect(within(row).getByText("91")).toBeVisible();
      expect(read).toHaveBeenCalledTimes(1);
    },
  );

  it.each([Date.parse(DEADLINE) - 1, Date.parse(next)])(
    "keeps the publication and makes zero reads outside the window",
    (now) => {
      const reads = vi.spyOn(globalThis, "fetch");
      const events = vi.spyOn(forwarder, "events");
      boardPage(now);
      expect(
        screen.getByRole("rowheader", { name: COPY.leagueScoreboard.cumulative(gameweek - 1) }),
      ).toBeInTheDocument();
      expect(screen.queryByText(COPY.leagueMembers.liveWeek)).toBeNull();
      expect(reads).not.toHaveBeenCalled();
      expect(events).not.toHaveBeenCalled();
    },
  );

  it("keeps the publication after a failed standings read", async () => {
    const standings = vi.spyOn(forwarder, "standings").mockRejectedValue(new Error("unavailable"));
    boardPage(AFTER);
    await waitFor(() => expect(standings).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(COPY.leagueMembers.liveWeek)).toBeNull();
    expect(
      screen.getByRole("rowheader", { name: COPY.leagueScoreboard.cumulative(gameweek - 1) }),
    ).toBeInTheDocument();
  });

  it("uses an unfinished forwarded season row without another standings read", () => {
    const current = {
      ...raceWeek(gameweek, {}, false),
      members: [{ entry_id: FIRST.entry_id, points: 29, hit_cost: 4, net: 25, total_points: 100 }],
    };
    const played = playedBoard({ ...board, gameweeks: [prior, current] }, VIEW, null, true, true);
    expect(played?.week.members_mean_net).toBe(25);
    expect(played?.total.members_mean_total_points).toBe(100);
    expect(
      playedBoard(
        { ...board, gameweeks: [prior, { ...current, gameweek: gameweek + 1 }] },
        VIEW,
        null,
        true,
        true,
      ),
    ).toBeNull();
  });
});

describe("the game's table laid over the published rows", () => {
  it("takes the table's rank, total, movement and order, and the week as the total's advance", () => {
    const now = membersWithTable(VIEW.members, WEEK, TABLE)!;
    expect(now.scored_gameweek).toBe(gameweek);
    const [lead, chase] = now.members;
    expect(lead).toMatchObject({
      entry_id: SECOND.entry_id,
      rank: 1,
      total_points: SECOND.total_points! + 30,
      gameweek_points: 30,
      transfer_cost: 0,
      movement: "up",
      movement_places: 1,
    });
    expect(chase).toMatchObject({
      entry_id: FIRST.entry_id,
      rank: 2,
      total_points: FIRST.total_points! + 12,
      gameweek_points: 12,
      movement: "down",
      movement_places: 1,
    });
    // The system's own row is not a row of the game's table and stays as published, last.
    expect(now.members.slice(HUMANS.length)).toEqual(
      VIEW.members.filter((member) => member.member_kind !== "human"),
    );
  });

  it("is not laid over a list that is not scored through the week before", () => {
    expect(membersWithTable(VIEW.members, { gameweek, scored_gameweek: null }, TABLE)).toBeNull();
    expect(
      membersWithTable(VIEW.members, { gameweek, scored_gameweek: gameweek - 2 }, TABLE),
    ).toBeNull();
  });

  it("is not laid over when a member is not on the table's page", () => {
    expect(
      membersWithTable(VIEW.members, WEEK, { ...TABLE, results: TABLE.results.slice(0, 1) }),
    ).toBeNull();
  });

  it("gives a member with no published total the table's total and no week", () => {
    const untotalled = VIEW.members.map((member) =>
      member === FIRST ? { ...member, total_points: null } : member,
    );
    const now = membersWithTable(untotalled, WEEK, TABLE)!;
    expect(now.members.find((member) => member.entry_id === FIRST.entry_id)).toMatchObject({
      rank: 2,
      total_points: FIRST.total_points! + 12,
      gameweek_points: null,
      transfer_cost: null,
    });
  });
});

function page(node: React.ReactNode, client = new QueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter>{withLeague(node)}</MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

describe("the member list under the table", () => {
  it("lists the members in the table's order with its totals and the week so far", () => {
    const now = membersWithTable(VIEW.members, WEEK, TABLE)!;
    page(<LeagueMembersView envelope={mockLeagueMembersEnvelope} tableNow={now} deadlinePassed />);
    const table = screen.getByRole("table");
    const [, lead, chase] = within(table).getAllByRole("row");
    expect(lead).toHaveTextContent(SECOND.team_name!);
    expect(lead).toHaveTextContent(String(SECOND.total_points! + 30));
    expect(lead).toHaveTextContent("30");
    expect(chase).toHaveTextContent(FIRST.team_name!);
    expect(chase).toHaveTextContent(String(FIRST.total_points! + 12));
    // The week's column names the week being played, not the one before.
    const headers = within(table).getAllByRole("columnheader");
    expect(headers.some((header) => header.textContent?.includes(`${gameweek}`))).toBe(true);
    expect(headers.some((header) => header.textContent === COPY.leagueMembers.lastWeekLabel)).toBe(
      false,
    );
  });

  it("stays as published without the table", () => {
    page(<LeagueMembersView envelope={mockLeagueMembersEnvelope} deadlinePassed />);
    const [, lead] = within(screen.getByRole("table")).getAllByRole("row");
    expect(lead).toHaveTextContent(FIRST.team_name!);
    expect(lead).toHaveTextContent(String(FIRST.total_points));
  });
});

describe("the member's top bar under the table", () => {
  const SQUAD = mockEntrySquadEnvelopes[FIRST.entry_id]!;
  const cells = () =>
    Object.fromEntries(
      [...document.querySelectorAll('[data-zone="topbar"] dl > div')].map((cell) => [
        cell.querySelector("dt")!.textContent,
        cell.querySelector("dd")!.textContent,
      ]),
    );

  it("shows the table's rank and total, and the week so far under the week's own name", () => {
    const now = membersWithTable(VIEW.members, WEEK, TABLE)!;
    page(
      <MemberTopBar
        squad={SQUAD}
        members={VIEW.members}
        fixtures={null}
        deadlinePassed={DEADLINE}
        tableNow={now}
      />,
    );
    expect(cells()).toEqual({
      [COPY.leagueMembers.rankLabel]: `2/${HUMANS.length}`,
      [COPY.leagueMembers.pointsLabel]: String(FIRST.total_points! + 12),
      [COPY.common.gameweekShort(gameweek)]: "12",
    });
  });

  it("shows the published figures under last week's name without the table", () => {
    page(
      <MemberTopBar
        squad={SQUAD}
        members={VIEW.members}
        fixtures={null}
        deadlinePassed={DEADLINE}
      />,
    );
    expect(cells()).toMatchObject({
      [COPY.leagueMembers.rankLabel]: `1/${HUMANS.length}`,
      [COPY.leagueMembers.pointsLabel]: String(FIRST.total_points),
    });
    expect(cells()).toHaveProperty(COPY.leagueMembers.lastWeekLabel);
  });
});

describe("reading the table", () => {
  const CALENDAR = exampleCalendar({ season, gameweek, deadline: DEADLINE });
  function Probe({ closed }: { closed: boolean }) {
    const now = useTableNow(VIEW.members, VIEW, closed, CALENDAR, AFTER);
    const lead = now?.members[0];
    return <output>{lead ? `${lead.entry_id} is ${lead.rank}` : "published"}</output>;
  }
  const held = () => {
    const client = new QueryClient();
    client.setQueryData(forwardedKeys.standings(LEAGUE, 1), TABLE);
    return client;
  };

  it("lays the held table over the rows once the deadline has passed", () => {
    page(<Probe closed />, held());
    expect(screen.getByRole("status")).toHaveTextContent(`${SECOND.entry_id} is 1`);
  });

  it("uses no table while the week is open", () => {
    page(<Probe closed={false} />, held());
    expect(screen.getByRole("status")).toHaveTextContent("published");
  });

  it("keeps the publication when the cached standings were read before this deadline", () => {
    const client = held();
    client.setQueryData(forwardedKeys.standings(LEAGUE, 1), {
      ...TABLE,
      source_time: new Date(Date.parse(DEADLINE) - 1).toISOString(),
    });
    page(<Probe closed />, client);
    expect(screen.getByRole("status")).toHaveTextContent("published");
  });

  const BEFORE = Date.parse(DEADLINE) - 3 * 3_600_000;

  /**
   * A forwarded league's page under a client holding the league's board, or none; with no
   * board held, the tree's own read never answers, so nothing arrives after the first look.
   */
  function forwardedPage(
    closed: boolean,
    board: Scoreboard | null,
    {
      now = AFTER,
      week = VIEW,
      calendar = CALENDAR,
    }: {
      now?: number;
      week?: typeof VIEW;
      calendar?: typeof CALENDAR | null;
    } = {},
  ) {
    const client = held();
    if (board !== null) client.setQueryData(leagueKeys.scoreboard(LEAGUE), { payload: board });
    function Week() {
      const table = useTableNow(week.members, week, closed, calendar, now);
      const own = table?.members.find((member) => member.entry_id === FIRST.entry_id);
      return (
        <output>
          {own
            ? `${table!.scored_gameweek}: ${own.gameweek_points} less ${own.transfer_cost}`
            : "none"}
        </output>
      );
    }
    const tree = {
      ...exampleTree,
      holds: FORWARDED_HOLDINGS,
      scoreboard: () => new Promise<never>(() => {}),
    };
    render(
      <QueryClientProvider client={client}>
        <LeagueContext.Provider value={{ league: EXAMPLE_LEAGUE, tree }}>
          <Week />
        </LeagueContext.Provider>
      </QueryClientProvider>,
    );
  }
  const boardWith = (members: Scoreboard["gameweeks"][number]["members"]): Scoreboard => ({
    ...raceScoreboard([{ ...raceWeek(gameweek, {}, false), members }]),
    league_id: LEAGUE,
    season,
  });
  /** A board holding last week (61 less a hit of 4 for the first member) and this one, settled
   * through `through`. */
  const settledThrough = (through: number | null): Scoreboard => {
    const board = raceScoreboard([
      {
        ...raceWeek(gameweek - 1, {}),
        deadline_utc: LAST_DEADLINE,
        members: [
          { entry_id: FIRST.entry_id, points: 61, hit_cost: 4, net: 57, total_points: 900 },
        ],
      },
      {
        ...raceWeek(gameweek, {}, false),
        members: [{ entry_id: FIRST.entry_id, points: 0, hit_cost: 0, net: 0, total_points: 900 }],
      },
    ]);
    return {
      ...board,
      league_id: LEAGUE,
      season,
      cumulative: { ...board.cumulative, through_gameweek: through },
    };
  };

  it("takes a forwarded league's week from its board once the deadline has passed", () => {
    forwardedPage(
      true,
      boardWith([
        { entry_id: FIRST.entry_id, points: 29, hit_cost: 4, net: 25, total_points: 100 },
      ]),
    );
    expect(screen.getByRole("status")).toHaveTextContent(`${gameweek}: 29 less 4`);
  });

  it("gives a forwarded league no week before its board is read", () => {
    forwardedPage(true, null);
    expect(screen.getByRole("status")).toHaveTextContent("none");
    cleanup();
    forwardedPage(false, null, { now: BEFORE });
    expect(screen.getByRole("status")).toHaveTextContent("none");
  });

  it("takes a forwarded league's last week from its board before the deadline, once checked", () => {
    forwardedPage(false, settledThrough(gameweek - 1), { now: BEFORE });
    expect(screen.getByRole("status")).toHaveTextContent(`${gameweek - 1}: 61 less 4`);
  });

  it("gives a forwarded league no last week the game has not checked, or its board does not hold", () => {
    forwardedPage(false, settledThrough(gameweek - 2), { now: BEFORE });
    expect(screen.getByRole("status")).toHaveTextContent("none");
    cleanup();
    forwardedPage(
      false,
      boardWith([
        { entry_id: FIRST.entry_id, points: 29, hit_cost: 4, net: 25, total_points: 100 },
      ]),
      { now: BEFORE },
    );
    expect(screen.getByRole("status")).toHaveTextContent("none");
  });

  it("gives a forwarded league no last week past the calendar's deadline, or with no calendar", () => {
    // A page whose week the calendar no longer holds open, though its own policy has not
    // closed it, or a page whose calendar is unread, is not before the deadline.
    forwardedPage(false, settledThrough(gameweek - 1), { now: AFTER });
    expect(screen.getByRole("status")).toHaveTextContent("none");
    cleanup();
    forwardedPage(false, settledThrough(gameweek - 1), { now: BEFORE, calendar: null });
    expect(screen.getByRole("status")).toHaveTextContent("none");
  });

  it("gives a forwarded league no last week in its first week", () => {
    const first = { ...VIEW, gameweek: 1, scored_gameweek: null };
    forwardedPage(false, settledThrough(gameweek - 1), {
      now: BEFORE,
      week: first,
      calendar: exampleCalendar({ season, gameweek: 1, deadline: DEADLINE }),
    });
    expect(screen.getByRole("status")).toHaveTextContent("none");
  });
});

describe("a forwarded league's rows while its week is played", () => {
  const week = (members: Scoreboard["gameweeks"][number]["members"]): Scoreboard => ({
    ...raceScoreboard([{ ...raceWeek(gameweek, {}, false), members }]),
    league_id: LEAGUE,
    season,
  });

  it("keeps each row's rank, total and order, and takes the week and its hit from the board", () => {
    const now = forwardedTableNow(
      VIEW.members,
      gameweek,
      week([
        { entry_id: FIRST.entry_id, points: 29, hit_cost: 4, net: 25, total_points: 100 },
        { entry_id: SECOND.entry_id, points: 40, hit_cost: 0, net: 40, total_points: 120 },
      ]),
    )!;
    expect(now.scored_gameweek).toBe(gameweek);
    expect(now.members.map((member) => member.entry_id)).toEqual(
      VIEW.members.map((member) => member.entry_id),
    );
    expect(now.members.find((member) => member.entry_id === FIRST.entry_id)).toMatchObject({
      rank: FIRST.rank,
      total_points: FIRST.total_points,
      gameweek_points: 29,
      transfer_cost: 4,
    });
    expect(now.members.find((member) => member.entry_id === SECOND.entry_id)).toMatchObject({
      gameweek_points: 40,
      transfer_cost: 0,
    });
    // The system's own row is not the board's and stays as it was.
    expect(now.members.filter((member) => member.member_kind !== "human")).toEqual(
      VIEW.members.filter((member) => member.member_kind !== "human"),
    );
  });

  it("leaves a member the board has no row for as the row was", () => {
    const now = forwardedTableNow(VIEW.members, gameweek, week([]))!;
    expect(now.members.find((member) => member.entry_id === FIRST.entry_id)).toEqual(FIRST);
  });

  it("is none without a board, or with no row for the week", () => {
    expect(forwardedTableNow(VIEW.members, gameweek, null)).toBeNull();
    expect(forwardedTableNow(VIEW.members, gameweek + 1, week([]))).toBeNull();
  });
});

describe("a forwarded league's last week before the deadline", () => {
  // The game's table states last week gross with no hit and names no scored week, so a
  // forwarded league's own rows hold no week figure: the board's row for that week does.
  const forwarded = {
    ...VIEW,
    scored_gameweek: null,
    members: VIEW.members.map((member) =>
      member.member_kind === "human" ? { ...member, transfer_cost: null } : member,
    ),
  };
  const board: Scoreboard = {
    ...raceScoreboard([
      {
        ...raceWeek(gameweek - 1, {}),
        deadline_utc: LAST_DEADLINE,
        members: [
          { entry_id: FIRST.entry_id, points: 61, hit_cost: 4, net: 57, total_points: 900 },
        ],
      },
    ]),
    league_id: LEAGUE,
    season,
  };
  const last = forwardedTableNow(forwarded.members, gameweek - 1, board)!;
  const SQUAD = mockEntrySquadEnvelopes[FIRST.entry_id]!;
  const squad = {
    ...SQUAD,
    payload: {
      ...SQUAD.payload,
      scored_gameweek: null,
      entry: { ...SQUAD.payload.entry, transfer_cost: null },
    },
  };
  const cells = () =>
    Object.fromEntries(
      [...document.querySelectorAll('[data-zone="topbar"] dl > div')].map((cell) => [
        cell.querySelector("dt")!.textContent,
        cell.querySelector("dd")!.textContent,
      ]),
    );
  const rowOf = (table: HTMLElement, team: string) =>
    within(table)
      .getAllByRole("row")
      .find((row) => row.textContent?.includes(team))!;
  const cellsOf = (row: HTMLElement) =>
    within(row)
      .getAllByRole("cell")
      .map((cell) => cell.textContent);

  it("lists last week net of its hit under last week's name", () => {
    page(
      <LeagueMembersView
        envelope={{ ...mockLeagueMembersEnvelope, payload: forwarded }}
        tableNow={last}
      />,
    );
    const table = screen.getByRole("table");
    const headers = within(table).getAllByRole("columnheader");
    const column = headers.findIndex((header) =>
      header.textContent?.includes(COPY.leagueMembers.lastWeekLabel),
    );
    expect(headers[column]).toHaveTextContent(
      COPY.leagueMembers.gameweekNetPointsFor(gameweek - 1),
    );
    expect(cellsOf(rowOf(table, FIRST.team_name!))[column]).toBe("57");
    // A member the board holds no row for keeps no week figure.
    expect(cellsOf(rowOf(table, SECOND.team_name!))[column]).toBe("—");
  });

  it("lists no week figure without the board", () => {
    page(<LeagueMembersView envelope={{ ...mockLeagueMembersEnvelope, payload: forwarded }} />);
    const table = screen.getByRole("table");
    const column = within(table)
      .getAllByRole("columnheader")
      .findIndex((header) => header.textContent?.includes(COPY.leagueMembers.gameweekNetPoints));
    expect(column).toBeGreaterThan(-1);
    expect(cellsOf(rowOf(table, FIRST.team_name!))[column]).toBe("—");
  });

  it("shows last week net of its hit on the member's top bar", () => {
    page(
      <MemberTopBar
        squad={squad}
        members={forwarded.members}
        fixtures={null}
        deadlinePassed={null}
        tableNow={last}
      />,
    );
    expect(cells()).toMatchObject({ [COPY.leagueMembers.lastWeekLabel]: "57" });
  });

  it("shows no week on the member's top bar without the board", () => {
    page(
      <MemberTopBar
        squad={squad}
        members={forwarded.members}
        fixtures={null}
        deadlinePassed={null}
      />,
    );
    // No cell names a week at all, under last week's name or a week's own.
    const weekLabels = new Set([
      COPY.leagueMembers.lastWeekLabel,
      ...Array.from({ length: 38 }, (_, index) => COPY.common.gameweekShort(index + 1)),
    ]);
    expect(Object.keys(cells()).filter((label) => weekLabels.has(label))).toEqual([]);
    expect(cells()).toHaveProperty(COPY.leagueMembers.rankLabel);
  });

  it("is what a forwarded League page lists before the deadline", async () => {
    // The page itself, under a forwarded tree before its deadline: the members' rows as the
    // game's table states them, and the board settled through last week.
    stubTree({ holds: FORWARDED_HOLDINGS });
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.parse(DEADLINE) - 3 * 3_600_000);
    // Every document was read before the deadline: the page's week policy never runs its
    // clock behind a capture, so a capture at the deadline would close the week.
    const read = new Date(Date.parse(DEADLINE) - 6 * 3_600_000).toISOString();
    const client = new QueryClient();
    client.setQueryData(FIXTURES_QUERY.queryKey, {
      ...exampleCalendar({ season, gameweek, deadline: DEADLINE }),
      captured_at_utc: read,
    });
    client.setQueryData(leagueKeys.members(LEAGUE), {
      ...mockLeagueMembersEnvelope,
      payload: forwarded,
    });
    client.setQueryData(leagueKeys.scoreboard(LEAGUE), {
      ...mockLeagueMembersEnvelope,
      payload: {
        ...board,
        captured_at_utc: read,
        cumulative: {
          through_gameweek: gameweek - 1,
          gameweeks: [gameweek - 1],
          members_mean_total_points: 900,
          members_counted: 1,
          average_entry_score: 42,
        },
      },
    });
    vi.spyOn(forwarder, "entrySeason").mockResolvedValue({ ok: false, reason: "entry_not_found" });
    page(<LeagueMembersPage />, client);
    // The member table, by its caption: the weekly scoreboard under it is a table as well.
    const table = await screen.findByRole("table", {
      name: COPY.leagueMembers.caption(VIEW.league_name),
    });
    const column = () =>
      within(table)
        .getAllByRole("columnheader")
        .findIndex((header) =>
          header.textContent?.includes(COPY.leagueMembers.gameweekNetPointsFor(gameweek - 1)),
        );
    await waitFor(() => expect(column()).toBeGreaterThan(-1));
    expect(within(table).getAllByRole("columnheader")[column()]).toHaveTextContent(
      COPY.leagueMembers.lastWeekLabel,
    );
    expect(cellsOf(rowOf(table, FIRST.team_name!))[column()]).toBe("57");
  });
});
