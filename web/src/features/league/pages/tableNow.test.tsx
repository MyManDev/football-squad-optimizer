/**
 * A published league's table while its week is being played: the published rows stop at
 * the week before, so the game's own table is laid over them once the deadline has passed.
 * The rank, the total, the movement and the week so far (the total's advance) are then the
 * table's, on the member list and on the member's top bar. Where the arithmetic does not
 * hold, and while the week is open, the published rows stand as they are and nothing is read.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { exampleCalendar } from "../../../fixtures/forwarder";
import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { EXAMPLE_LEAGUE, exampleTree, withLeague } from "../../../testSupport/league";
import { forwardedKeys } from "../forwarded/reads";
import { LeagueContext } from "../LeagueContext";
import { STANDINGS_CONTRACT, type FplLeagueStandings } from "../forwarder/documents";
import type { HumanEntryView } from "../types";
import { LeagueMembersView } from "./LeagueMembersPage";
import { MemberTopBar } from "./MemberTopBar";
import { membersWithTable, useTableNow } from "./tableNow";

afterEach(cleanup);

const VIEW = mockLeagueMembersEnvelope.payload;
const { season, gameweek, league_id: LEAGUE } = VIEW;
const HUMANS = VIEW.members.filter(
  (member): member is HumanEntryView => member.member_kind === "human",
);
const [FIRST, SECOND, ...OTHERS] = HUMANS as [HumanEntryView, HumanEntryView, ...HumanEntryView[]];
const COPY = MESSAGES.tr;
const DEADLINE = "2026-08-21T17:30:00Z";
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

  it("uses no table in a forwarded league, whose rows are the table's already", () => {
    render(
      <QueryClientProvider client={held()}>
        <LeagueContext.Provider
          value={{ league: EXAMPLE_LEAGUE, tree: exampleTree, forwarded: true }}
        >
          <Probe closed />
        </LeagueContext.Provider>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("published");
  });
});
