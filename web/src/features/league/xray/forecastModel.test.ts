/**
 * The forecast tab's arithmetic on the synthetic record (`testSupport/xrayLeague.ts`): which
 * gameweeks count, where a week's points come from, the totals, the viewer's own team and the
 * figures as they are printed.
 */

import { describe, expect, it } from "vitest";

import type { MemberWeek } from "../../liveScore/weekLive";
import { readEntryBundle } from "../forwarder/documents";
import {
  XRAY_ENTRIES,
  xrayBundle,
  xrayForecastDocument,
  xrayLive,
  xrayForwarderBundle,
} from "../../../testSupport/xrayLeague";
import {
  axisMarks,
  differenceTenths,
  expectedTenths,
  FIRST_ORDER,
  lineupsOf,
  listedSeasons,
  orderedSeasons,
  playerSeasons,
  pressedOrder,
  squadSeason,
  weekActuals,
  weekTotals,
  type WeekPoints,
} from "./forecastModel";
import { readForecastRecord } from "./forecastRecord";

const record = readForecastRecord(xrayForecastDocument())!;
const livePoints = (week: number): WeekPoints =>
  new Map(xrayLive(week).elements.map((row) => [row.element_id, row.points]));
const fold = (text: string) => text.toLowerCase();

describe("a gameweek's points", () => {
  it("are the record's own where it holds them, and the live read's where it does not", () => {
    const actuals = weekActuals(record, new Map([[2, livePoints(2)]]));
    expect([...actuals.keys()]).toEqual([1, 2]);
    // Element 1 is the first player: its last digit and the week.
    expect(actuals.get(1)![0]).toBe(2);
    expect(actuals.get(2)![0]).toBe(3);
  });

  it("never take the live read over the record's column", () => {
    const other = new Map([[1, new Map([[1, 99]])]]);
    expect(weekActuals(record, other).get(1)![0]).toBe(2);
  });

  it("are absent for a week neither holds, and null for a player the live read does not name", () => {
    expect(weekActuals(record, new Map()).has(2)).toBe(false);
    const partial = weekActuals(record, new Map([[2, new Map([[1, 3]])]]));
    expect(partial.get(2)!.slice(0, 2)).toEqual([3, null]);
  });
});

describe("every player's season", () => {
  const seasons = playerSeasons(record, weekActuals(record, new Map([[2, livePoints(2)]])));

  it("counts the gameweeks with both figures, the one who scored the most first", () => {
    expect(seasons).toHaveLength(22);
    expect(seasons.slice(0, 2).map((row) => row.player.name)).toEqual(["Player 17", "Player 27"]);
    const first = seasons[0]!;
    // Last digit 7: expected 7.5 and 2, scored 8 and 9. Gameweek 3 is not played.
    expect(first.weeks).toEqual([
      { gameweek: 1, expectedScaled: 7500, actual: 8 },
      { gameweek: 2, expectedScaled: 2000, actual: 9 },
    ]);
    expect(first.expectedScaled).toBe(9500);
    expect(first.actual).toBe(17);
    expect(seasons.map((row) => row.actual)).toEqual(
      [...seasons.map((row) => row.actual)].sort((a, b) => b - a),
    );
  });

  it("counts only the record's gameweek until the live week is read", () => {
    const early = playerSeasons(record, weekActuals(record, new Map()));
    expect(early[0]!.weeks.map((week) => week.gameweek)).toEqual([1]);
  });

  it("leaves out a player with no compared gameweek, and a gameweek with one figure", () => {
    const document = xrayForecastDocument();
    document.payload.gameweeks[0]!.expected_scaled[0] = null as unknown as number;
    document.payload.gameweeks[0]!.actual![1] = null as unknown as number;
    const holed = readForecastRecord(document)!;
    const rows = playerSeasons(holed, weekActuals(holed, new Map()));
    expect(rows).toHaveLength(20);
    expect(rows.some((row) => [1, 2].includes(row.player.elementId!))).toBe(false);
  });

  it("counts a gameweek the player scored nothing in as it is", () => {
    const blank = new Map(livePoints(2));
    blank.set(17, 0);
    const rows = playerSeasons(record, weekActuals(record, new Map([[2, blank]])));
    const player = rows.find((row) => row.player.elementId === 17)!;
    expect(player.weeks[1]).toEqual({ gameweek: 2, expectedScaled: 2000, actual: 0 });
    expect(player.actual).toBe(8);
  });

  it("adds each gameweek over all players", () => {
    expect(weekTotals(seasons)).toEqual([
      { gameweek: 1, expectedScaled: 95_000, actual: 99 },
      { gameweek: 2, expectedScaled: 44_000, actual: 121 },
    ]);
  });

  it("prints expected to a tenth and takes the difference from the printed figure", () => {
    const row = { expectedScaled: 2025, actual: 3 };
    expect(expectedTenths(row, 1000)).toBe(20);
    expect(differenceTenths(row, 1000)).toBe(10);
    expect(differenceTenths({ expectedScaled: 3960, actual: 2 }, 1000)).toBe(-20);
  });

  it("lists a position's players whose name carries what is typed, a page at a time", () => {
    expect(listedSeasons(seasons, null, "", fold, 5)).toMatchObject({ more: true });
    expect(listedSeasons(seasons, null, "", fold, 5).rows).toHaveLength(5);
    const keepers = listedSeasons(seasons, "GK", "", fold, 50);
    expect(keepers.rows.map((row) => row.player.elementId)).toEqual([3, 2, 1]);
    expect(keepers.more).toBe(false);
    expect(
      listedSeasons(seasons, null, "QUI", fold, 50).rows.map((row) => row.player.name),
    ).toEqual(["Quill"]);
    expect(listedSeasons(seasons, "GK", "qui", fold, 50).rows).toEqual([]);
  });

  it("orders by a figure as it is printed, highest first and then lowest", () => {
    const scale = record.scale;
    const figures = {
      expected: (row: (typeof seasons)[number]) => expectedTenths(row, scale),
      actual: (row: (typeof seasons)[number]) => row.actual,
      difference: (row: (typeof seasons)[number]) => differenceTenths(row, scale),
    };
    for (const column of ["expected", "actual", "difference"] as const) {
      for (const descending of [true, false]) {
        const ordered = orderedSeasons(seasons, { column, descending }, scale);
        expect(ordered).toHaveLength(seasons.length);
        const values = ordered.map(figures[column]);
        const sorted = [...values].sort((a, b) => (descending ? b - a : a - b));
        expect(values).toEqual(sorted);
      }
    }
    // The first order is the one the seasons come in, and the list is not changed in place.
    expect(orderedSeasons(seasons, FIRST_ORDER, scale)).toEqual(seasons);
    expect(seasons.slice(0, 2).map((row) => row.player.name)).toEqual(["Player 17", "Player 27"]);
  });

  it("keeps the most points first among equal figures", () => {
    const scale = record.scale;
    const ordered = orderedSeasons(seasons, { column: "expected", descending: false }, scale);
    for (let at = 1; at < ordered.length; at += 1) {
      const [before, after] = [ordered[at - 1]!, ordered[at]!];
      if (expectedTenths(before, scale) === expectedTenths(after, scale)) {
        expect(seasons.indexOf(before)).toBeLessThan(seasons.indexOf(after));
      }
    }
  });

  it("turns a figure over when its heading is pressed again, and starts a new one highest first", () => {
    expect(FIRST_ORDER).toEqual({ column: "actual", descending: true });
    const lowest = pressedOrder(FIRST_ORDER, "actual");
    expect(lowest).toEqual({ column: "actual", descending: false });
    expect(pressedOrder(lowest, "actual")).toEqual(FIRST_ORDER);
    expect(pressedOrder(lowest, "difference")).toEqual({ column: "difference", descending: true });
  });
});

describe("the viewer's own team", () => {
  const seasons = playerSeasons(record, weekActuals(record, new Map([[2, livePoints(2)]])));
  const viewer = XRAY_ENTRIES[0]!;

  it("is read a gameweek at a time: a bundle holds the week before its own and gameweek 1", () => {
    const bundle = xrayForwarderBundle(viewer, 4);
    expect(readEntryBundle(bundle, viewer, 4)).not.toBeNull();
    expect([...lineupsOf(bundle).keys()]).toEqual([1, 3]);
    expect([...lineupsOf(xrayForwarderBundle(viewer, 2)).keys()]).toEqual([1]);
  });

  it("takes a Free Hit week's own fifteen, not the squad the bundle walks back to", () => {
    // The forwarder walks back past a Free Hit week and keeps every week it passes.
    const freeHit = { ...xrayBundle(XRAY_ENTRIES[9]!, 4).picks[0]!, active_chip: "freehit" };
    const bundle = {
      ...xrayBundle(viewer, 4),
      picks: [xrayBundle(viewer, 2).picks[0]!, xrayBundle(viewer, 3).picks[0]!, freeHit],
    };
    expect(readEntryBundle(bundle, viewer, 4)).not.toBeNull();
    const lineups = lineupsOf(bundle);
    // The Free Hit fifteen holds 16 for 15; the squad before it holds 15.
    expect(lineups.get(3)!.has(16)).toBe(true);
    expect(lineups.get(3)!.has(15)).toBe(false);
    expect(lineups.get(2)!.has(15)).toBe(true);
    expect([...lineups.get(3)!.keys()]).toEqual(freeHit.picks.map((pick) => pick.element));
  });

  it("counts each named player as many times as his points counted", () => {
    const lineups = new Map(
      [1, 2].map((week) => [week, lineupsOf(xrayForwarderBundle(viewer, week + 1)).get(week)!]),
    );
    const squad = squadSeason(seasons, lineups)!;
    // The captain twice, ten more once, the bench not at all.
    expect(squad.weeks).toEqual([
      { gameweek: 1, expectedScaled: 31_000, actual: 37 },
      { gameweek: 2, expectedScaled: 24_000, actual: 49 },
    ]);
    expect(squad).toMatchObject({ expectedScaled: 55_000, actual: 86 });
  });

  it("covers only the gameweeks a team is known for", () => {
    const squad = squadSeason(seasons, lineupsOf(xrayBundle(viewer, 3)))!;
    expect(squad.weeks.map((week) => week.gameweek)).toEqual([2]);
    expect(squadSeason(seasons, new Map())).toBeNull();
  });

  it("reads the member's current week where the bundle carries it apart from the picks", () => {
    const bundle = xrayBundle(viewer, 2);
    const fifteen = bundle.picks[0]!.picks.map((pick) => pick.element);
    const current: MemberWeek = {
      entry_id: viewer,
      gameweek: 2,
      pick_order: fifteen,
      captain: fifteen[1]!,
      vice: fifteen[0]!,
      active_chip: null,
      transfer_cost: 0,
    };
    const lineup = lineupsOf({ ...bundle, current_week: current }).get(2)!;
    expect(fifteen.map((element) => lineup.get(element))).toEqual([
      1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0,
    ]);
    const tripled = lineupsOf({ ...bundle, current_week: { ...current, active_chip: "3xc" } });
    expect(tripled.get(2)!.get(fifteen[1]!)).toBe(3);
    const boosted = lineupsOf({ ...bundle, current_week: { ...current, active_chip: "bboost" } });
    expect(fifteen.map((element) => boosted.get(2)!.get(element))).toEqual([
      1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    ]);
    // The picks of a week the bundle holds stand over its current week.
    expect(
      lineupsOf({ ...bundle, current_week: { ...current, gameweek: 1 } })
        .get(1)!
        .get(1),
    ).toBe(2);
  });
});

describe("an axis's marks", () => {
  it("are round numbers that hold both ends", () => {
    expect(axisMarks(0, 17)).toEqual([0, 5, 10, 15, 20]);
    expect(axisMarks(0, 100)).toEqual([0, 25, 50, 75, 100]);
    expect(axisMarks(-3, 92).at(0)).toBeLessThanOrEqual(-3);
    expect(axisMarks(-3, 92).at(-1)).toBeGreaterThanOrEqual(92);
    expect(axisMarks(968, 1104, 3)).toEqual([950, 1000, 1050, 1100, 1150]);
  });

  it("are never closer than a point", () => {
    expect(axisMarks(0, 1)).toEqual([0, 1]);
    expect(axisMarks(4, 4)).toEqual([4, 5]);
  });
});
