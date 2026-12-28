/**
 * The league's race: a member's week read from their picks, with FPL's own substitutions
 * undone, the hit and the total before from their season, and the lanes, the mean and the
 * members who moved.
 */

import { describe, expect, it } from "vitest";

import { testWeek } from "../../../testSupport/liveWeek";
import type { FplEntrySeason, FplWeekPicks } from "../forwarder/documents";
import { liveBoard, type LiveBoard } from "./liveBoard";
import { barShare, leagueRace, memberWeekOf, seasonWeek } from "./leagueRace";

const ENTRY = 35249001;
const WEEK = 10;

/** Picks 1 to 15 in their places, 6 captain and 10 vice. */
function picks(change: Partial<FplWeekPicks> = {}): FplWeekPicks {
  return {
    active_chip: null,
    automatic_subs: [],
    entry_history: { event: WEEK, bank: 0, value: 1000 },
    picks: Array.from({ length: 15 }, (_, index) => ({
      element: index + 1,
      position: index + 1,
      multiplier: index + 1 === 6 ? 2 : index < 11 ? 1 : 0,
      is_captain: index + 1 === 6,
      is_vice_captain: index + 1 === 10,
    })),
    ...change,
  };
}

describe("a member's week from their picks", () => {
  it("states the order, the armband, the chip and the hit", () => {
    expect(memberWeekOf(ENTRY, WEEK, picks({ active_chip: "bboost" }), 4)).toEqual({
      entry_id: ENTRY,
      gameweek: WEEK,
      pick_order: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
      captain: 6,
      vice: 10,
      active_chip: "bboost",
      transfer_cost: 4,
    });
  });

  it("undoes the substitutions FPL has made, so the scorer makes its own", () => {
    // FPL took 13 on for 5: the picks now hold 13 in place 5 and 5 in place 13.
    const moved = picks({
      automatic_subs: [{ entry: ENTRY, event: WEEK, element_in: 13, element_out: 5 }],
    });
    moved.picks = moved.picks.map((row) =>
      row.element === 5
        ? { ...row, position: 13 }
        : row.element === 13
          ? { ...row, position: 5 }
          : row,
    );
    moved.picks.sort((a, b) => a.position - b.position);
    expect(memberWeekOf(ENTRY, WEEK, moved, 0)?.pick_order).toEqual([
      1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
    ]);
  });

  it("refuses picks it cannot state: another chip, another entry's substitution, no captain, a hit that is no count", () => {
    expect(memberWeekOf(ENTRY, WEEK, picks({ active_chip: "manager" }), 0)).toBeNull();
    expect(
      memberWeekOf(
        ENTRY,
        WEEK,
        picks({ automatic_subs: [{ entry: 7, event: WEEK, element_in: 13, element_out: 5 }] }),
        0,
      ),
    ).toBeNull();
    const headless = picks();
    headless.picks = headless.picks.map((row) => ({ ...row, is_captain: false }));
    expect(memberWeekOf(ENTRY, WEEK, headless, 0)).toBeNull();
    expect(memberWeekOf(ENTRY, WEEK, picks(), -4)).toBeNull();
    expect(
      memberWeekOf(ENTRY, WEEK, { ...picks(), picks: picks().picks.slice(0, 14) }, 0),
    ).toBeNull();
  });
});

describe("a week in a member's season", () => {
  const season = (events: [number, number, number][]): FplEntrySeason => ({
    contract_version: "fpl_entry_season_v1",
    entry_id: ENTRY,
    source_time: "2026-11-21T15:00:00Z",
    weeks: events.map(([event, total, cost]) => ({
      event,
      points: 50,
      total_points: total,
      rank: null,
      overall_rank: null,
      event_transfers: 0,
      event_transfers_cost: cost,
      bank: 0,
      value: 1000,
    })),
    chips: [],
  });

  it("gives the week's hit and the total after the week before", () => {
    expect(
      seasonWeek(
        season([
          [8, 400, 0],
          [9, 460, 0],
          [10, 500, 8],
        ]),
        10,
      ),
    ).toEqual({ transferCost: 8, totalBefore: 460 });
  });

  it("starts a member who joined this week from nothing, and gives none before the week is held", () => {
    expect(seasonWeek(season([[10, 40, 0]]), 10)).toEqual({ transferCost: 0, totalBefore: 0 });
    expect(seasonWeek(season([[9, 460, 0]]), 10)).toBeNull();
  });
});

describe("the race", () => {
  const board = (net: number): LiveBoard => {
    const input = testWeek();
    return { ...liveBoard(input)!, net };
  };
  const member = (entryId: number, net: number, totalBefore: number) => ({
    entryId,
    name: `Team ${entryId}`,
    board: board(net),
    totalBefore,
  });

  it("stands the members by their week, shares a place between two level, and measures the bars to the ten above the best", () => {
    const race = leagueRace([member(1, 31, 500), member(2, 47, 480), member(3, 31, 520)])!;
    expect(race.lanes.map((lane) => [lane.entryId, lane.place])).toEqual([
      [2, 1],
      [3, 2],
      [1, 2],
    ]);
    expect(race.scale).toBe(50);
    expect(race.mean).toBe(36);
    expect(race.gameweek).toBe(10);
  });

  it("names the members whose place in the totals changed, top first, with the total now", () => {
    const race = leagueRace([member(1, 20, 500), member(2, 47, 480), member(3, 31, 520)])!;
    // Before: 3, 1, 2. Now: 3 on 551, 2 on 527, 1 on 520.
    expect(
      race.moved.map((lane) => [lane.entryId, lane.placeBefore, lane.placeNow, lane.total]),
    ).toEqual([
      [2, 3, 2, 527],
      [1, 2, 3, 520],
    ]);
  });

  it("names nobody as moved where every member stood level before the week", () => {
    const race = leagueRace([member(1, 20, 0), member(2, 47, 0), member(3, 31, 0)])!;
    expect(race.moved).toEqual([]);
    expect(race.lanes.map((lane) => lane.placeNow)).toEqual([1, 2, 3]);
  });

  it("is none with no member scored, and a bar never leaves its track", () => {
    expect(leagueRace([])).toBeNull();
    expect(barShare(25, 50)).toBe(0.5);
    expect(barShare(-4, 50)).toBe(0);
    expect(barShare(80, 50)).toBe(1);
    expect(leagueRace([member(1, -4, 0)])!.scale).toBe(10);
  });
});
