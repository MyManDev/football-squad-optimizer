/**
 * Lig Röntgeni's arithmetic on the synthetic league (`testSupport/xrayLeague.ts`): the counts
 * over each fifteen, the change since the week before, the list's cut and its search, the
 * favourite eleven and the niche picks.
 */

import { describe, expect, it } from "vitest";

import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import {
  XRAY_ENTRIES,
  XRAY_CAPTURE,
  xrayBundle,
  xrayFigures,
  xrayLive,
  xraySquad,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { bundleGameweek, squadOfWeek } from "../forwarder/squadReads";
import { foldedName } from "../pages/memberSearch";
import { readPlayerFigures } from "./playerFigures";
import {
  elevenPoints,
  favouriteEleven,
  LARGE_LEAGUE_TEAMS,
  listedNiche,
  listedRanking,
  listedRows,
  NICHE_CARDS,
  NICHE_RANKS,
  nicheRanking,
  nicheRows,
  nicheTeams,
  OWNERSHIP_ROWS,
  ownershipRows,
  playersByElement,
  teamCount,
  UNHELD_CARDS,
  unheldPlayers,
  type WeekSquads,
  type XrayMember,
} from "./xrayModel";

const members: XrayMember[] = mockLeagueMembersEnvelope.payload.members.flatMap((member) =>
  member.member_kind === "human"
    ? [{ entryId: member.entry_id, managerName: member.manager_name, teamName: member.team_name }]
    : [],
);
const table = xrayTable();
const players = playersByElement(table)!;
const squadsOf = (week: number): WeekSquads =>
  new Map(XRAY_ENTRIES.map((entry, index) => [entry, xraySquad(index, week)]));
const points = (week: number) =>
  new Map(xrayLive(week).elements.map((row) => [row.element_id, row.points]));

const rows = ownershipRows({
  members,
  squads: squadsOf(2),
  previous: squadsOf(1),
  players,
  viewer: XRAY_ENTRIES[0]!,
  weekPoints: points(2),
});
const row = (element: number) => rows.find((held) => held.player.elementId === element)!;

describe("a week's squad in a bundle", () => {
  it("is the picks frozen at that week's deadline, asked for as the week after's table", () => {
    expect(bundleGameweek(2)).toBe(3);
    expect(squadOfWeek(xrayBundle(XRAY_ENTRIES[9]!, 3), 2)).toEqual(xraySquad(9, 2));
  });

  it("is the current week's fifteen for the season's last week, which has no week after", () => {
    expect(bundleGameweek(38)).toBe(38);
    const bundle = xrayBundle(XRAY_ENTRIES[0]!, 38);
    const fifteen = xraySquad(0, 2);
    const current = {
      entry_id: XRAY_ENTRIES[0]!,
      gameweek: 38,
      pick_order: fifteen,
      captain: fifteen[0]!,
      vice: fifteen[1]!,
      active_chip: null,
      transfer_cost: 0,
    };
    expect(squadOfWeek({ ...bundle, current_week: current }, 38)).toEqual(fifteen);
  });

  it("is nothing for a week the bundle does not hold", () => {
    expect(squadOfWeek(xrayBundle(XRAY_ENTRIES[0]!, 3), 1)).toBeNull();
  });
});

describe("the capture's table", () => {
  it("names every player by element id, with the price and the expected points", () => {
    expect(players.get(16)).toEqual({
      elementId: 16,
      name: "Işık Demir",
      shortName: "Demir",
      team: "Spurs",
      position: "DEF",
      priceTenths: 114,
      expectedPoints: 2,
    });
  });

  it("is refused without element ids, as the league tree's own copy is", () => {
    const copy = {
      ...table,
      players: table.players.map(({ element_id: _element, ...player }) => player),
    };
    expect(playersByElement(copy)).toBeNull();
  });
});

describe("the ownership rows", () => {
  it("count each player over the fifteen, bench included, most teams first", () => {
    expect(rows).toHaveLength(21);
    expect(rows[0]!.player.elementId).toBe(1);
    expect(row(1).count).toBe(10);
    // Element 15 sits on the bench of the seven squads that hold it.
    expect(row(15).count).toBe(7);
    expect(row(16).count).toBe(3);
    expect(rows.map((held) => held.count)).toEqual(
      [...rows.map((held) => held.count)].sort((a, b) => b - a),
    );
    expect(teamCount(members, squadsOf(2))).toBe(10);
  });

  it("order equal counts by price, the dearer first", () => {
    const single = rows.filter((held) => held.count === 1).map((held) => held.player.elementId);
    expect(single).toEqual([3, 26, 27, 35]);
  });

  it("name who holds a player and who does not, in the member list's order", () => {
    expect(row(16).holders.map((member) => member.entryId)).toEqual(XRAY_ENTRIES.slice(7));
    expect(row(16).others.map((member) => member.entryId)).toEqual(XRAY_ENTRIES.slice(0, 7));
  });

  it("state the change since the week before, and none where that week is not read", () => {
    // Nine squads held element 15 the week before, seven hold it now.
    expect(row(15).change).toBe(-2);
    expect(row(16).change).toBe(3);
    expect(row(1).change).toBe(0);
    const alone = ownershipRows({
      members,
      squads: squadsOf(2),
      previous: null,
      players,
      viewer: null,
      weekPoints: null,
    });
    expect(alone.every((held) => held.change === null && held.weekPoints === null)).toBe(true);
    expect(alone.some((held) => held.mine)).toBe(false);
  });

  it("carry the week's points and mark the viewer's own fifteen", () => {
    expect(row(25).weekPoints).toBe(7);
    expect(rows.filter((held) => held.mine).map((held) => held.player.elementId)).toEqual(
      expect.arrayContaining(xraySquad(0, 2)),
    );
    expect(rows.filter((held) => held.mine)).toHaveLength(15);
    expect(row(16).mine).toBe(false);
  });

  it("count only the members with a squad that week as the league's teams", () => {
    const squads = new Map(squadsOf(2));
    squads.delete(XRAY_ENTRIES[9]!);
    const fewer = ownershipRows({
      members,
      squads,
      previous: null,
      players,
      viewer: null,
      weekPoints: null,
    });
    expect(teamCount(members, squads)).toBe(9);
    const held = fewer.find((one) => one.player.elementId === 1)!;
    expect(held.count).toBe(9);
    expect(held.others).toEqual([]);
  });

  it("leave out an element the table does not name", () => {
    const squads = new Map(squadsOf(2));
    squads.set(XRAY_ENTRIES[0]!, [...xraySquad(0, 2).slice(0, 14), 999]);
    const listed = ownershipRows({
      members,
      squads,
      previous: null,
      players,
      viewer: null,
      weekPoints: null,
    });
    expect(listed.some((held) => held.player.elementId === 999)).toBe(false);
  });
});

describe("the list as drawn", () => {
  it("is the twenty most held, whatever the position", () => {
    const listed = listedRows(rows, "all", "", foldedName);
    expect(listed).toHaveLength(OWNERSHIP_ROWS);
    expect(listed.some((held) => held.player.elementId === 35)).toBe(false);
  });

  it("is the most held of a position when one is chosen", () => {
    const keepers = listedRows(rows, "GK", "", foldedName);
    expect(keepers.map((held) => held.player.elementId)).toEqual([1, 2, 3]);
  });

  it("finds a held player outside the twenty by name, without case or accents", () => {
    const found = (typed: string) =>
      listedRows(rows, "all", typed, foldedName).map((held) => held.player.elementId);
    expect(found("QUILL")).toEqual([35]);
    expect(found("isik")).toEqual([16]);
    expect(listedRows(rows, "GK", "quill", foldedName)).toEqual([]);
  });
});

describe("the favourite eleven", () => {
  it("is the most-held legal eleven: one goalkeeper and every line within its bounds", () => {
    const eleven = favouriteEleven(rows, table.rules)!;
    expect(eleven.map((held) => held.player.elementId).sort((a, b) => a - b)).toEqual([
      1, 11, 12, 13, 14, 21, 22, 23, 24, 25, 31,
    ]);
    expect(elevenPoints(eleven)).toBe(49);
  });

  it("fills a line to its least before the most held of the other lines", () => {
    // Two forwards at most: the eleven still fields the one the rules ask for.
    const eleven = favouriteEleven(
      rows.filter((held) => held.player.position !== "FWD" || held.player.elementId === 35),
      table.rules,
    )!;
    expect(eleven.map((held) => held.player.elementId)).toContain(35);
  });

  it("is nothing where the held players cannot fill an eleven, and has no points unread", () => {
    expect(favouriteEleven(rows.slice(0, 8), table.rules)).toBeNull();
    const unread = rows.map((held) => ({ ...held, weekPoints: null }));
    expect(elevenPoints(favouriteEleven(unread, table.rules)!)).toBeNull();
  });
});

describe("the niche picks", () => {
  it("are held by two in fifteen of the league's teams or fewer, and never by fewer than one", () => {
    expect([1, 10, 14, 15, 20, 22, 30, 50].map(nicheTeams)).toEqual([1, 1, 1, 2, 2, 2, 4, 6]);
  });

  it("are the players two teams or fewer hold in a league of fifteen, the rarest first", () => {
    expect(nicheRows(rows, 15).map((held) => held.player.elementId)).toEqual([3, 26, 27, 35, 34]);
  });

  it("leave out a player three of fifteen teams hold", () => {
    const held = rows.find((row) => row.player.elementId === 16)!;
    expect(held.count).toBe(3);
    expect(nicheRows(rows, 15)).not.toContain(held);
  });

  it("are the players one team holds in a league of ten", () => {
    expect(nicheRows(rows, 10).map((held) => held.player.elementId)).toEqual([3, 26, 27, 35]);
  });

  it("rank the members by how many they hold, equals in the member list's order", () => {
    // Ten teams: a niche pick is one a single team holds.
    const ranking = nicheRanking(members, squadsOf(2), rows);
    expect(ranking.slice(0, 4).map((rank) => [rank.member.entryId, rank.count])).toEqual([
      [XRAY_ENTRIES[9], 2],
      [XRAY_ENTRIES[7], 1],
      [XRAY_ENTRIES[8], 1],
      [XRAY_ENTRIES[0], 0],
    ]);
    expect(ranking).toHaveLength(10);
  });
});

describe("a large league's niche tab", () => {
  const picks = Array.from({ length: NICHE_CARDS + 5 }, (_, at) => ({
    ...rows[0]!,
    player: { ...rows[0]!.player, elementId: 500 + at },
    count: 1,
    // The first two have no season points read; the rest have more the later they come.
    seasonPoints: at < 2 ? null : at,
  }));
  const ranking = Array.from({ length: LARGE_LEAGUE_TEAMS + 10 }, (_, at) => ({
    member: { entryId: 9000 + at, managerName: `Manager ${at}`, teamName: null },
    count: 40 - at,
  }));

  it("draws every pick as it comes in a league of twenty teams", () => {
    expect(listedNiche(picks, LARGE_LEAGUE_TEAMS)).toEqual(picks);
  });

  it("draws the twenty picks with the most season points in a larger league", () => {
    const listed = listedNiche(picks, LARGE_LEAGUE_TEAMS + 1);
    expect(listed).toHaveLength(NICHE_CARDS);
    expect(listed.map((held) => held.seasonPoints)).toEqual(
      Array.from({ length: NICHE_CARDS }, (_, at) => NICHE_CARDS + 4 - at),
    );
  });

  it("keeps the picks' own order where no season points are read", () => {
    const unread = picks.map((held) => ({ ...held, seasonPoints: null }));
    expect(listedNiche(unread, 50)).toEqual(unread.slice(0, NICHE_CARDS));
  });

  it("draws the whole ranking in a league of twenty teams", () => {
    expect(listedRanking(ranking, 9025, LARGE_LEAGUE_TEAMS)).toEqual(ranking);
  });

  it("draws the first ten of a larger league's ranking, and the viewer's row after them", () => {
    const listed = listedRanking(ranking, 9025, 30);
    expect(listed.map((rank) => rank.member.entryId)).toEqual([
      ...ranking.slice(0, NICHE_RANKS).map((rank) => rank.member.entryId),
      9025,
    ]);
    // A viewer among the first ten is drawn once, and a visitor without a team adds no row.
    expect(listedRanking(ranking, 9003, 30)).toEqual(ranking.slice(0, NICHE_RANKS));
    expect(listedRanking(ranking, null, 30)).toEqual(ranking.slice(0, NICHE_RANKS));
  });
});

describe("the capture's player figures", () => {
  const figures = readPlayerFigures(xrayFigures(), XRAY_CAPTURE)!;
  const inputs = {
    members,
    squads: squadsOf(2),
    previous: null,
    players,
    viewer: null,
    weekPoints: null,
  };

  it("give a held player his season points and his share of the game's teams", () => {
    const withFigures = ownershipRows({ ...inputs, figures });
    const demir = withFigures.find((held) => held.player.elementId === 16)!;
    expect(demir.seasonPoints).toBe(152);
    expect(demir.gameOwnedTenths).toBe(112);
    // The order is the league's own counts, with or without the figures.
    expect(withFigures.map((held) => held.player.elementId)).toEqual(
      rows.map((held) => held.player.elementId),
    );
  });

  it("are left out where the site publishes none, or names no row for a player", () => {
    expect(row(16).seasonPoints).toBeNull();
    expect(row(16).gameOwnedTenths).toBeNull();
    const partial = new Map([...figures].filter(([element]) => element !== 16));
    const withPartial = ownershipRows({ ...inputs, figures: partial });
    expect(withPartial.find((held) => held.player.elementId === 16)!.seasonPoints).toBeNull();
    expect(withPartial.find((held) => held.player.elementId === 15)!.seasonPoints).toBe(155);
  });

  it("rank the players nobody holds by season points", () => {
    expect(unheldPlayers(players, squadsOf(2), figures)).toEqual([
      { player: players.get(17)!, seasonPoints: 149 },
    ]);
    expect(
      unheldPlayers(players, squadsOf(1), figures).map((unheld) => unheld.player.elementId),
    ).toEqual([3, 16, 26, 27, 34, 35]);
    // With no squad read every player is unheld, and the list stops at its length.
    const all = unheldPlayers(players, new Map(), figures);
    expect(all).toHaveLength(UNHELD_CARDS);
    expect(all[0]!.player.elementId).toBe(1);
    expect(unheldPlayers(players, squadsOf(2), null)).toEqual([]);
  });

  it("put the dearer of two unheld players with the same points first", () => {
    const level = new Map(
      [...figures].map(([element, figure]) => [element, { ...figure, totalPoints: 50 }]),
    );
    expect(
      unheldPlayers(players, squadsOf(1), level).map((unheld) => unheld.player.elementId),
    ).toEqual([3, 16, 26, 27, 34, 35]);
  });
});
