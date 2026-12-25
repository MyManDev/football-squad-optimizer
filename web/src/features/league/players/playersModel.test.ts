import { describe, expect, it } from "vitest";

import { XRAY_ENTRIES, xraySquad, xrayTable } from "../../../testSupport/xrayLeague";
import type { DevicePlanDocument, DevicePlanPlayer } from "../device/types";
import { ownershipRows, playersByElement } from "../xray/xrayModel";
import {
  FIRST_ORDER,
  orderedPlayers,
  playerRows,
  type Ownership,
  type PlayerRow,
} from "./playersModel";

/** The synthetic table with some players' figures changed, by element id. */
function tableWith(changes: Record<number, Partial<DevicePlanPlayer>>): DevicePlanDocument {
  const table = xrayTable();
  return {
    ...table,
    players: table.players.map((player) => ({ ...player, ...changes[player.element_id!] })),
  };
}

const elements = (rows: readonly PlayerRow[]) => rows.map((row) => row.player.elementId);

/** The league's teams with each player in gameweek 2, as the page reads them. */
function teams(table: DevicePlanDocument): Map<number, Ownership> {
  const members = XRAY_ENTRIES.map((entryId) => ({ entryId, managerName: null, teamName: null }));
  const rows = ownershipRows({
    members,
    squads: new Map(XRAY_ENTRIES.map((entryId, index) => [entryId, xraySquad(index, 2)])),
    previous: null,
    players: playersByElement(table)!,
    viewer: XRAY_ENTRIES[0]!,
    weekPoints: null,
  });
  return new Map(rows.map((row) => [row.player.elementId, row]));
}

describe("the players' rows", () => {
  it("lists every player the table names, held or not, the most expected points first", () => {
    const rows = playerRows(tableWith({ 17: { expected_points: 6.5 }, 1: { expected_points: 0 } }));
    expect(rows).toHaveLength(xrayTable().players.length);
    // Element 17 is in nobody's fifteen in gameweek 2.
    expect(elements(rows)[0]).toBe(17);
    expect(elements(rows).at(-1)).toBe(1);
  });

  it("puts equals in the order of their names, then of their codes", () => {
    const rows = playerRows(
      tableWith({
        11: { short_name: "Zeta" },
        12: { short_name: "Alpha" },
        13: { short_name: "Alpha" },
      }),
    );
    expect(elements(rows).slice(0, 2)).toEqual([12, 13]);
    expect(elements(rows).at(-1)).toBe(11);
  });

  it("knows a player by FPL's code and by the season's number, each its own", () => {
    const row = playerRows(xrayTable()).find((one) => one.player.elementId === 16)!;
    expect(row.code).toBe(9016);
  });

  it("divides the expected points by the millions of his price, to two decimals", () => {
    const of = (expected_points: number, buy_tenths: number) =>
      playerRows(tableWith({ 16: { expected_points, buy_tenths } })).find(
        (row) => row.player.elementId === 16,
      )!.perMillion;
    expect(of(8.24, 159)).toBe(0.52);
    expect(of(4.43, 52)).toBe(0.85);
    expect(of(0, 45)).toBe(0);
  });

  it("carries the count of the top hundred's elevens, and none where the table has none", () => {
    const rows = playerRows(tableWith({ 16: { top100_count: 0 }, 21: { top100_count: 72 } }));
    const count = (element: number) => rows.find((row) => row.player.elementId === element)!.top100;
    expect(count(21)).toBe(72);
    expect(count(16)).toBe(0);
    expect(count(1)).toBeNull();
  });
});

describe("the list's order", () => {
  const table = tableWith({
    1: { expected_points: 5, buy_tenths: 50, top100_count: 10 },
    16: { expected_points: 4, buy_tenths: 80, top100_count: 90 },
    17: { expected_points: 3, buy_tenths: 50, top100_count: 10 },
  });
  const rows = playerRows(table).filter((row) => [1, 16, 17].includes(row.player.elementId));
  const ordered = (
    column: Parameters<typeof orderedPlayers>[1]["column"],
    descending: boolean,
    held: ReadonlyMap<number, Ownership> | null = teams(table),
  ) => elements(orderedPlayers(rows, { column, descending }, held));

  it("starts with the most expected points", () => {
    expect(elements(orderedPlayers(rows, FIRST_ORDER, null))).toEqual([1, 16, 17]);
  });

  it("runs both ways by every figure", () => {
    expect(ordered("expected", false)).toEqual([17, 16, 1]);
    expect(ordered("price", true)).toEqual([16, 1, 17]);
    expect(ordered("perMillion", true)).toEqual([1, 17, 16]);
    expect(ordered("top100", true)).toEqual([16, 1, 17]);
    // Element 1 is in all ten squads, 16 in three, 17 in none.
    expect(ordered("league", true)).toEqual([1, 16, 17]);
    expect(ordered("league", false)).toEqual([17, 16, 1]);
  });

  it("keeps equals with the most expected points first, whichever way the figure runs", () => {
    expect(ordered("price", false)).toEqual([1, 17, 16]);
    expect(ordered("top100", false)).toEqual([1, 17, 16]);
  });

  it("puts a player without the figure last both ways", () => {
    const uncounted = rows.map((row) =>
      row.player.elementId === 1 ? { ...row, top100: null } : row,
    );
    for (const descending of [true, false]) {
      expect(
        elements(orderedPlayers(uncounted, { column: "top100", descending }, null)).at(-1),
      ).toBe(1);
    }
  });

  it("stands as it was by the league's count until the squads are read", () => {
    expect(ordered("league", true, null)).toEqual([1, 16, 17]);
    expect(ordered("league", false, null)).toEqual([1, 16, 17]);
  });
});
