/**
 * The league race's places (#1135): one timeline with a rank change, ties sharing a place,
 * unsettled weeks left out, the latest eight settled weeks kept and the ones before them
 * left out, and the shipped tree's last settled week matching the league table the tree
 * publishes, place for place.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { shippedTrees } from "../../../testSupport/shippedTrees";
import {
  RACE_SYSTEM,
  raceMember,
  raceScoreboard,
  raceWeek,
} from "../../../testSupport/raceScoreboard";
import type { LeagueMembers, LeagueViewEnvelope, Scoreboard } from "../types";
import { leagueRace, placesMoved, RACE_WEEKS } from "./leagueRace";

const MEMBERS = [raceMember(11), raceMember(22), raceMember(33), RACE_SYSTEM];

describe("the league race", () => {
  it("takes N once its row is finished, checked or not, and keeps C while N has no member total row", () => {
    const prior = [raceWeek(1, { 11: 70, 22: 60 }), raceWeek(2, { 11: 120, 22: 125 })];
    const n = { ...raceWeek(3, { 11: 180, 22: 185 }), data_checked: false };
    expect(leagueRace(raceScoreboard([...prior, n]), MEMBERS)!.gameweeks).toEqual([1, 2, 3]);
    expect(
      leagueRace(raceScoreboard([...prior, { ...n, finished: false }]), MEMBERS)!.gameweeks,
    ).toEqual([1, 2]);
    expect(
      leagueRace(raceScoreboard([...prior, { ...n, data_checked: true, members: [] }]), MEMBERS)!
        .gameweeks,
    ).toEqual([1, 2]);
    expect(
      leagueRace(raceScoreboard([...prior, { ...n, data_checked: true }]), MEMBERS)!.gameweeks,
    ).toEqual([1, 2, 3]);
  });

  it("keeps the latest eight settled weeks, and places and marks each member on those alone", () => {
    // Twelve settled weeks: 44 has rows up to week 4 only, and 33 passes 22 in week 5.
    const members = [...MEMBERS, raceMember(44)];
    const weeks = Array.from({ length: 12 }, (_, index) => {
      const gameweek = index + 1;
      const totals: Record<number, number> = {
        11: gameweek * 60,
        22: gameweek * 50,
        33: gameweek * (gameweek < 5 ? 40 : 52),
      };
      if (gameweek < 5) totals[44] = gameweek * 10;
      return raceWeek(gameweek, totals);
    });
    const race = leagueRace(raceScoreboard(weeks), members)!;
    expect(race.gameweeks).toHaveLength(RACE_WEEKS);
    expect(race.gameweeks).toEqual([5, 6, 7, 8, 9, 10, 11, 12]);
    const byId = new Map(race.lines.map((line) => [line.entryId, line]));
    expect(byId.get(33)!.ranks).toEqual(Array(RACE_WEEKS).fill(2));
    // The first week shown has no week before it in the race, so no place is gained in it.
    expect(placesMoved(byId.get(33)!, 0)).toBeNull();
    expect(byId.get(44)!.ranks).toEqual(Array(RACE_WEEKS).fill(null));
    expect(race.places).toBe(3);
  });

  it("places each member by the week's total and marks the week a place changed hands", () => {
    // Week 2: 22 overtakes 11. Week 3 is not settled and is left out.
    const race = leagueRace(
      raceScoreboard([
        raceWeek(1, { 11: 70, 22: 60, 33: 50 }),
        raceWeek(2, { 11: 120, 22: 125, 33: 90 }),
        raceWeek(3, { 11: 200, 22: 130, 33: 100 }, false),
      ]),
      MEMBERS,
    )!;
    expect(race.gameweeks).toEqual([1, 2]);
    expect(race.lines.map((line) => line.entryId)).toEqual([22, 11, 33]);
    const byId = new Map(race.lines.map((line) => [line.entryId, line]));
    expect(byId.get(22)!.ranks).toEqual([2, 1]);
    expect(byId.get(11)!.ranks).toEqual([1, 2]);
    expect(byId.get(33)!.ranks).toEqual([3, 3]);
    expect(placesMoved(byId.get(22)!, 1)).toBe(1);
    expect(placesMoved(byId.get(11)!, 1)).toBe(-1);
    expect(placesMoved(byId.get(33)!, 1)).toBe(0);
    expect(placesMoved(byId.get(22)!, 0)).toBeNull();
    expect(race.places).toBe(3);
  });

  it("lets an equal total share the place, the next one counting the members ahead", () => {
    const race = leagueRace(
      raceScoreboard([
        raceWeek(1, { 11: 70, 22: 70, 33: 50 }),
        raceWeek(2, { 11: 90, 22: 80, 33: 80 }),
      ]),
      MEMBERS,
    )!;
    const byId = new Map(race.lines.map((line) => [line.entryId, line.ranks]));
    expect(byId.get(11)).toEqual([1, 1]);
    expect(byId.get(22)).toEqual([1, 2]);
    expect(byId.get(33)).toEqual([3, 2]);
  });

  it("takes the table's places where it publishes them, so a tie reads as the table breaks it", () => {
    // Week 2: 11 and 22 are level on 120; the table, from the standings, puts 11 first.
    // Week 1: 22 and 33 are level on 60; the table's movement puts 33 second and 22 third.
    const table = [
      { ...raceMember(11), rank: 1, movement: "same" as const, movement_places: 0 },
      { ...raceMember(22), rank: 2, movement: "up" as const, movement_places: 1 },
      { ...raceMember(33), rank: 3, movement: "down" as const, movement_places: 1 },
      RACE_SYSTEM,
    ];
    const board = raceScoreboard([
      raceWeek(1, { 11: 70, 22: 60, 33: 60 }),
      raceWeek(2, { 11: 120, 22: 120, 33: 90 }),
    ]);
    const race = leagueRace(board, table, 2)!;
    const byId = new Map(race.lines.map((line) => [line.entryId, line.ranks]));
    expect(byId.get(11)).toEqual([1, 1]);
    expect(byId.get(22)).toEqual([3, 2]);
    expect(byId.get(33)).toEqual([2, 3]);
    // Without the table's scored week the totals alone decide, and the ties share.
    const alone = new Map(
      leagueRace(board, table)!.lines.map((line) => [line.entryId, line.ranks]),
    );
    expect(alone.get(22)).toEqual([2, 1]);
    expect(alone.get(33)).toEqual([2, 3]);
  });

  it("keeps a member who did not move in the place the table gives it the week before", () => {
    // Week 1: 22 and 33 are level on 60. None of the three moved, so the table's places for
    // week 1 are its places for week 2, and 33 is third in both, not level second.
    const table = [
      { ...raceMember(11), rank: 1, movement: "same" as const, movement_places: 0 },
      { ...raceMember(22), rank: 2, movement: "same" as const, movement_places: 0 },
      { ...raceMember(33), rank: 3, movement: "same" as const, movement_places: 0 },
      RACE_SYSTEM,
    ];
    const race = leagueRace(
      raceScoreboard([
        raceWeek(1, { 11: 70, 22: 60, 33: 60 }),
        raceWeek(2, { 11: 120, 22: 110, 33: 90 }),
      ]),
      table,
      2,
    )!;
    const byId = new Map(race.lines.map((line) => [line.entryId, line.ranks]));
    expect(byId.get(11)).toEqual([1, 1]);
    expect(byId.get(22)).toEqual([2, 2]);
    expect(byId.get(33)).toEqual([3, 3]);
  });

  it("keeps the shared place for a week the table's movement cannot reach", () => {
    const table = [
      { ...raceMember(11), rank: 1, movement: "unknown" as const, movement_places: null },
      { ...raceMember(22), rank: 2, movement: "new" as const, movement_places: null },
      RACE_SYSTEM,
    ];
    const race = leagueRace(
      raceScoreboard([raceWeek(1, { 11: 60, 22: 60 }), raceWeek(2, { 11: 120, 22: 120 })]),
      table,
      2,
    )!;
    const byId = new Map(race.lines.map((line) => [line.entryId, line.ranks]));
    expect(byId.get(11)).toEqual([1, 1]);
    expect(byId.get(22)).toEqual([1, 2]);
  });

  it("leaves a member out of a week the scoreboard has no row for", () => {
    const race = leagueRace(
      raceScoreboard([raceWeek(1, { 11: 70, 22: 60 }), raceWeek(2, { 11: 90, 22: 95, 33: 10 })]),
      MEMBERS,
    )!;
    expect(race.lines.find((line) => line.entryId === 33)!.ranks).toEqual([null, 3]);
    expect(
      placesMoved(
        race.lines.find((line) => line.entryId === 33)!,
        1,
      ),
    ).toBeNull();
  });

  it("draws no race without two settled weeks", () => {
    expect(leagueRace(raceScoreboard([raceWeek(1, { 11: 70 })]), MEMBERS)).toBeNull();
    expect(
      leagueRace(
        raceScoreboard([raceWeek(1, { 11: 70 }), raceWeek(2, { 11: 90 }, false)]),
        MEMBERS,
      ),
    ).toBeNull();
  });
});

describe("the shipped trees", () => {
  for (const { path, root } of shippedTrees()) {
    const scoreboardPath = join(root, "scoreboard.json");
    it(`${path}: the last settled week's places are the published table's`, () => {
      if (!existsSync(scoreboardPath)) return;
      const board = (
        JSON.parse(readFileSync(scoreboardPath, "utf-8")) as LeagueViewEnvelope<Scoreboard>
      ).payload;
      const table = (
        JSON.parse(
          readFileSync(join(root, "members.json"), "utf-8"),
        ) as LeagueViewEnvelope<LeagueMembers>
      ).payload;
      const race = leagueRace(board, table.members, table.scored_gameweek);
      if (race === null || race.gameweeks[race.gameweeks.length - 1] !== table.scored_gameweek)
        return;
      for (const row of table.members.filter((item) => item.member_kind === "human")) {
        const line = race.lines.find((item) => item.entryId === row.entry_id)!;
        expect([row.entry_id, line.ranks[line.ranks.length - 1]]).toEqual([row.entry_id, row.rank]);
      }
    });
  }
});
