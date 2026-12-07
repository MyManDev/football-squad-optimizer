/**
 * The arithmetic of Lig Röntgeni's forecast tab: for every player of the game, the points the
 * record expected of him beside the points he scored, gameweek by gameweek and over the
 * season; the same for all players together in each gameweek, and for the viewer's own team.
 *
 * A gameweek's points are the record's own column, or, where the record does not hold it yet,
 * the points the live read names by element id. A gameweek counts for a player where both
 * figures are known, whether he played or not. Expected points stay in the record's whole
 * units until they are printed, so a sum is exact; a printed figure is rounded to a tenth,
 * and a difference is taken from the rounded figure, so the three printed numbers add up.
 */

import type { Position } from "../../liveScore/weekLive";
import type { FplEntryBundle } from "../forwarder/documents";
import type { ForecastPlayer, ForecastRecord } from "./forecastRecord";

/** How many players the list shows at first, and how many more each press adds. */
export const FORECAST_ROWS = 50;

/** A week's points by element id. */
export type WeekPoints = ReadonlyMap<number, number>;
/** A team's week: how many times each element's points count (0 on the bench, 2 a captain). */
export type Lineup = ReadonlyMap<number, number>;

export interface Compared {
  /** Expected points in the record's units. */
  expectedScaled: number;
  /** Points scored. */
  actual: number;
}

export interface ComparedWeek extends Compared {
  gameweek: number;
}

export interface PlayerSeason extends Compared {
  player: ForecastPlayer;
  /** The gameweeks with both figures, in order. */
  weeks: ComparedWeek[];
}

export interface SquadSeason extends Compared {
  weeks: ComparedWeek[];
}

/** Expected points as the page prints them, in tenths of a point. */
export function expectedTenths(row: Compared, scale: number): number {
  return Math.round((row.expectedScaled * 10) / scale);
}

/** Scored less expected, in tenths of a point, from the figures as printed. */
export function differenceTenths(row: Compared, scale: number): number {
  return row.actual * 10 - expectedTenths(row, scale);
}

/**
 * Each gameweek's points by the record's player order: the record's column where it holds
 * one, otherwise the live read's where `live` has the week. A week with neither is absent.
 */
export function weekActuals(
  record: ForecastRecord,
  live: ReadonlyMap<number, WeekPoints>,
): Map<number, readonly (number | null)[]> {
  const actuals = new Map<number, readonly (number | null)[]>();
  for (const week of record.gameweeks) {
    if (week.actual !== null) {
      actuals.set(week.gameweek, week.actual);
      continue;
    }
    const points = live.get(week.gameweek);
    if (points === undefined) continue;
    actuals.set(
      week.gameweek,
      record.players.map((player) =>
        player.elementId === null ? null : (points.get(player.elementId) ?? null),
      ),
    );
  }
  return actuals;
}

function total(weeks: readonly ComparedWeek[]): Compared {
  let expectedScaled = 0;
  let actual = 0;
  for (const week of weeks) {
    expectedScaled += week.expectedScaled;
    actual += week.actual;
  }
  return { expectedScaled, actual };
}

/** Most points first; among equals the higher expectation, then the name, then the code. */
function byPoints(a: PlayerSeason, b: PlayerSeason): number {
  return (
    b.actual - a.actual ||
    b.expectedScaled - a.expectedScaled ||
    a.player.name.localeCompare(b.player.name, "en") ||
    a.player.id - b.player.id
  );
}

/** Every player with a compared gameweek, the one who scored the most first. */
export function playerSeasons(
  record: ForecastRecord,
  actuals: ReadonlyMap<number, readonly (number | null)[]>,
): PlayerSeason[] {
  const seasons: PlayerSeason[] = [];
  record.players.forEach((player, index) => {
    const weeks: ComparedWeek[] = [];
    for (const week of record.gameweeks) {
      const expectedScaled = week.expectedScaled[index] ?? null;
      const actual = actuals.get(week.gameweek)?.[index] ?? null;
      if (expectedScaled === null || actual === null) continue;
      weeks.push({ gameweek: week.gameweek, expectedScaled, actual });
    }
    if (weeks.length > 0) seasons.push({ player, weeks, ...total(weeks) });
  });
  return seasons.sort(byPoints);
}

/** Each compared gameweek's figures over all players together, in gameweek order. */
export function weekTotals(seasons: readonly PlayerSeason[]): ComparedWeek[] {
  const totals = new Map<number, ComparedWeek>();
  for (const season of seasons) {
    for (const week of season.weeks) {
      const sum = totals.get(week.gameweek);
      if (sum === undefined) totals.set(week.gameweek, { ...week });
      else {
        sum.expectedScaled += week.expectedScaled;
        sum.actual += week.actual;
      }
    }
  }
  return [...totals.values()].sort((a, b) => a.gameweek - b.gameweek);
}

/**
 * The team a bundle names for each gameweek it holds: every pick's element with the times its
 * points count, as the game states them. The member's current week, where the bundle carries
 * it apart from the picks, counts its first eleven once and its captain twice (three times
 * under the triple captain, the whole fifteen under the bench boost).
 */
export function lineupsOf(bundle: FplEntryBundle): Map<number, Lineup> {
  const lineups = new Map<number, Lineup>();
  for (const document of bundle.picks) {
    lineups.set(
      document.entry_history.event,
      new Map(document.picks.map((pick) => [pick.element, pick.multiplier])),
    );
  }
  const current = bundle.current_week;
  if (current !== null && !lineups.has(current.gameweek)) {
    const fielded = current.active_chip === "bboost" ? current.pick_order.length : 11;
    lineups.set(
      current.gameweek,
      new Map(
        current.pick_order.map((element, at) => [
          element,
          at >= fielded
            ? 0
            : element !== current.captain
              ? 1
              : current.active_chip === "3xc"
                ? 3
                : 2,
        ]),
      ),
    );
  }
  return lineups;
}

/**
 * The viewer's own team against the record: in each compared gameweek, the players the team
 * named, each as many times as his points counted. Null where no gameweek has a team.
 */
export function squadSeason(
  seasons: readonly PlayerSeason[],
  lineups: ReadonlyMap<number, Lineup>,
): SquadSeason | null {
  const weeks = new Map<number, ComparedWeek>();
  for (const season of seasons) {
    const element = season.player.elementId;
    if (element === null) continue;
    for (const week of season.weeks) {
      const lineup = lineups.get(week.gameweek);
      if (lineup === undefined) continue;
      const sum = weeks.get(week.gameweek) ?? {
        gameweek: week.gameweek,
        expectedScaled: 0,
        actual: 0,
      };
      const times = lineup.get(element) ?? 0;
      sum.expectedScaled += times * week.expectedScaled;
      sum.actual += times * week.actual;
      weeks.set(week.gameweek, sum);
    }
  }
  if (weeks.size === 0) return null;
  const ordered = [...weeks.values()].sort((a, b) => a.gameweek - b.gameweek);
  return { weeks: ordered, ...total(ordered) };
}

/** A figure the list can be ordered by. */
export type ForecastColumn = "expected" | "actual" | "difference";

/** The list's order: the figure, and whether the highest comes first. */
export interface ForecastOrder {
  column: ForecastColumn;
  descending: boolean;
}

/** The list's first order: the most points first, as `playerSeasons` leaves it. */
export const FIRST_ORDER: ForecastOrder = { column: "actual", descending: true };

/** The order after a figure's heading is pressed: highest first, and pressed again, lowest. */
export function pressedOrder(order: ForecastOrder, column: ForecastColumn): ForecastOrder {
  return order.column === column
    ? { column, descending: !order.descending }
    : { column, descending: true };
}

/**
 * The players in `order`, by the figure as the page prints it. Among equals they keep the
 * order they came in, the most points first.
 */
export function orderedSeasons(
  seasons: readonly PlayerSeason[],
  order: ForecastOrder,
  scale: number,
): PlayerSeason[] {
  const figure = (season: PlayerSeason): number =>
    order.column === "expected"
      ? expectedTenths(season, scale)
      : order.column === "actual"
        ? season.actual
        : differenceTenths(season, scale);
  const sign = order.descending ? -1 : 1;
  return [...seasons].sort((a, b) => sign * (figure(a) - figure(b)));
}

/**
 * The list as the page draws it: the players of the chosen position whose name carries what
 * is typed, the first `shown` of them, and whether more stand behind. `fold` is how a name is
 * compared.
 */
export function listedSeasons(
  seasons: readonly PlayerSeason[],
  position: Position | null,
  sought: string,
  fold: (text: string) => string,
  shown: number,
): { rows: PlayerSeason[]; more: boolean } {
  const text = fold(sought);
  const matching = seasons.filter(
    (season) =>
      (position === null || season.player.position === position) &&
      (text === "" || fold(season.player.name).includes(text)),
  );
  return { rows: matching.slice(0, shown), more: matching.length > shown };
}

/**
 * The marks of an axis from `low` to `high`: round numbers, at most `most` steps apart, the
 * first at or under `low` and the last at or over `high`. There are always two or more.
 */
export function axisMarks(low: number, high: number, most = 4): number[] {
  const span = Math.max(high - low, 1);
  const rough = span / most;
  const power = 10 ** Math.floor(Math.log10(rough));
  // A point is the smallest step: the marks are whole numbers.
  const step = Math.max(
    1,
    // A quarter of a hundred is a round step; a quarter of ten is not a whole number.
    (power >= 10 ? [1, 2, 2.5, 5, 10] : [1, 2, 5, 10])
      .map((factor) => factor * power)
      .find((size) => size >= rough)!,
  );
  const first = Math.floor(low / step) * step;
  const marks: number[] = [];
  for (let mark = first; mark < high + step || marks.length < 2; mark += step) marks.push(mark);
  return marks;
}
