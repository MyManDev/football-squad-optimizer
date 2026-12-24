/**
 * The chip calendar of one member, from what the page already holds: the capture's table, the
 * fifteens the device solved beside the plain plan, the chips the member holds and the
 * published fixture list.
 *
 * A player's forecast for a later week is this week's points times the matches his club plays
 * then against the matches it plays now, the rule the longer plans read later weeks by
 * (`squadopt/live/horizon.py`). A club with no match now is read from one match: its players'
 * `next_match_expected_points` times its matches then. What he is worth in it also weighs whom
 * the club meets and where, as the table's own `club_weeks` state it
 * (`squadopt/application/club_weeks.py`); a table without them counts the matches alone.
 *
 * A first half's calendar starts once its last week is in reach, and gives every chip a week.
 * A second half's starts with the half: a chip can be kept for a week past its own
 * (`secondHalf.ts`).
 */

import type { FixturesPayload } from "../../../fixtures/types";
import { heldChips, LAST_GAMEWEEK } from "../../chipShape";
import type { EntrySquad } from "../../types";
import type { DevicePlanDocument, DevicePlanPlayer } from "../types";
import {
  fifteenWorth,
  ratedPlans,
  type CalendarInputs,
  type ChipPlan,
  type Position,
  type RatedPlan,
} from "./calendar";
import { calendarSolves, wayTo, type CalendarFifteens, type CalendarQuery } from "./fifteens";
import { clubMatches, oddClubs } from "./fixtureWeeks";
import { keptChips, outlook, type Outlook } from "./secondHalf";

/** The most gameweeks one calendar looks at: the longest window the site plans for. */
export const CALENDAR_REACH = 5;
/**
 * The most solves it makes where it can look at fewer weeks instead: weeks that differ from one
 * another each need their own. Four weeks never take more.
 */
const MOST_SOLVES = 45;

/**
 * What to ask the device for: every chip the member holds, over the weeks to place them in.
 * Null with no chip to place, while the last week to play them is further than a calendar
 * reaches and nothing is known to keep them for (placing them all inside its weeks would spend
 * chips the season still has time for), and without a fixture list that holds every one of the
 * weeks. A club with no match this week is `idle`: its players are worth nothing now, and a
 * later week reads them from their next match, by the club's matches in it.
 */
export function calendarQuery(
  squad: Pick<EntrySquad, "chips" | "gameweek" | "season">,
  fixtures: FixturesPayload | null | undefined,
): CalendarQuery | null {
  const { gameweek, season } = squad;
  const held = heldChips(squad.chips, gameweek);
  if (held === null || held.length === 0) return null;
  if (!fixtures || fixtures.season !== season) return null;
  const until = Math.min(...held.map((chip) => chip.lastGameweek));
  const closed = held.filter((chip) => chip.opens !== undefined);

  const over = (last: number): CalendarQuery | null => {
    const weeks = Array.from({ length: last - gameweek + 1 }, (_, index) => gameweek + index);
    if (!weeks.every((week) => fixtures.gameweeks.some((item) => item.gameweek === week))) {
      return null;
    }
    const matches = [...clubMatches(fixtures, weeks)];
    const idle = matches.filter(([, counts]) => counts[0] === 0);
    const uneven = matches.filter(
      ([, counts]) => counts[0] !== 0 && counts.some((count) => count !== counts[0]),
    );
    const shares = Object.fromEntries([
      ...uneven.map(([club, counts]) => [club, counts.map((count) => count / counts[0]!)]),
      // One match is what an idle club's players are read from, so its weeks are its matches.
      ...idle.map(([club, counts]) => [club, [...counts]]),
    ]) as Record<string, number[]>;
    return {
      chips: held.map((chip) => chip.name),
      weeks,
      ...(Object.keys(shares).length > 0 ? { shares } : {}),
      ...(idle.length > 0 ? { idle: idle.map(([club]) => club) } : {}),
      ...(closed.length > 0
        ? { opens: Object.fromEntries(closed.map(({ name, opens }) => [name, opens])) }
        : {}),
    };
  };

  const reached = until - gameweek < CALENDAR_REACH;
  const ahead = outlook(season, gameweek, fixtures);
  if (ahead === null) return reached ? over(until) : null;
  // A week the fixture list will still change looks like any other in it, so the calendar
  // stops before the first. Nor does it end between the week a Wildcard waits for and the
  // double one after it: what that Wildcard is for would be left out of its worth.
  const { expected, waits } = ahead;
  const [rebuild, double] = [waits.wildcard?.[0] ?? 0, waits.bboost?.[0] ?? 0];
  const between = (last: number) => gameweek < rebuild && last >= rebuild && last < double;
  const furthest = reached
    ? until
    : Math.min(gameweek + CALENDAR_REACH - 1, ...[...expected.keys()].map((week) => week - 1));
  // Where no chip can wait there are weeks enough for each.
  const fewest = reached ? Math.min(held.length, until - gameweek + 1) : 1;
  let last = furthest;
  let query = over(last);
  while (
    query !== null &&
    query.weeks.length > fewest &&
    (between(last) || calendarSolves(query) > MOST_SOLVES)
  ) {
    last -= 1;
    query = over(last);
  }
  return query;
}

/** What the device solved for a calendar, and the question it answers. */
export interface SolvedCalendar {
  table: DevicePlanDocument;
  query: CalendarQuery;
  fifteens: CalendarFifteens;
}

/** A gameweek chips can still be played in. */
export interface CalendarWeek {
  gameweek: number;
  deadline: string;
  /** How many clubs play twice in it, and how many have no match. */
  twice: number;
  blank: number;
  /** What the cups may make of it, while the fixture list does not show it. */
  expected: "double" | "blank" | null;
}

export interface ChipCalendar {
  /** Every one left for these chips; a second half's go on past the calendar's own. */
  weeks: CalendarWeek[];
  inputs: CalendarInputs;
  /** Every plan there is, the best first. */
  plans: RatedPlan[];
  best: ChipPlan;
  /** A second half's calendar says what is special about its weeks. */
  second: boolean;
}

/** Every gameweek from the calendar's first to the last the chips can be played in. */
function weeksAhead(
  gameweeks: readonly number[],
  fixtures: FixturesPayload,
  ahead: Outlook | null,
): CalendarWeek[] {
  const until = ahead === null ? gameweeks.at(-1)! : LAST_GAMEWEEK;
  return fixtures.gameweeks
    .filter(({ gameweek }) => gameweek >= gameweeks[0]! && gameweek <= until)
    .map(({ gameweek, deadline_utc }) => ({
      gameweek,
      deadline: deadline_utc,
      ...oddClubs(fixtures, gameweek),
      expected: ahead?.expected.get(gameweek) ?? null,
    }));
}

/** The calendar, or null where the fixture list does not hold every week of it. */
export function memberChipCalendar(
  { table, query, fifteens }: SolvedCalendar,
  fixtures: FixturesPayload | null | undefined,
): ChipCalendar | null {
  if (!fixtures || fixtures.season !== table.season) return null;
  const later = outlook(table.season, query.weeks[0]!, fixtures);
  const weeks = weeksAhead(query.weeks, fixtures, later);
  if (!query.weeks.every((week) => weeks.some(({ gameweek }) => gameweek === week))) return null;
  const { rules } = table;
  const players = new Map(table.players.map((player) => [player.id, player]));
  const rated = query.weeks.every((week) => table.club_weeks?.gameweeks.includes(week))
    ? table.club_weeks
    : undefined;
  const ahead = weeks.map(({ gameweek }) => gameweek);
  const matches = clubMatches(fixtures, ahead);
  const idle = new Set(query.idle ?? []);
  /**
   * A club's matches in a week over its matches now, as the device solved the calendar's own;
   * an idle club's matches in it, since one match is what its players are read from.
   */
  const shareOf = (club: string, gameweek: number): number => {
    const index = query.weeks.indexOf(gameweek);
    if (index >= 0) return query.shares?.[club]?.[index] ?? 1;
    const counts = matches.get(club);
    if (idle.has(club)) return counts?.[ahead.indexOf(gameweek)] ?? 0;
    return counts?.[0] ? counts[ahead.indexOf(gameweek)]! / counts[0] : 0;
  };
  /** What a share multiplies: this week's points, or an idle club's next match. */
  const basis = (player: DevicePlanPlayer): number =>
    idle.has(player.team) ? (player.next_match_expected_points ?? 0) : player.expected_points;
  const forecast: CalendarInputs["forecast"] = (id, gameweek) => {
    const player = players.get(id);
    return player === undefined ? 0 : basis(player) * shareOf(player.team, gameweek);
  };
  const points: CalendarInputs["points"] = (id, gameweek) => {
    const player = players.get(id);
    const share =
      player && rated?.clubs[player.team]?.[player.position]?.[rated.gameweeks.indexOf(gameweek)];
    return share === undefined ? forecast(id, gameweek) : basis(player!) * share;
  };
  const positions = new Map(
    table.players.map((player) => [player.id, player.position as Position]),
  );
  const way = wayTo(query);
  const held = new Map(fifteens.held.map((one) => [one.way, one]));
  const [freehit, wildcard, wildcardBoost] = [
    fifteens.freehit,
    fifteens.wildcard,
    fifteens.wildcardBoost,
  ].map((list) => new Map(list)) as [
    Map<number, number[]>,
    Map<number, number[]>,
    Map<number, number[]>,
  ];
  /**
   * What the captain brings in a week after these, with the fifteen of this week or the one
   * they end with: a week without his match on the way sells a captain who is back by then.
   */
  const captain = (gameweek: number) =>
    Math.max(
      0,
      ...[query.weeks[0]!, query.weeks.at(-1)!].flatMap((week) => {
        const own = held.get(way(week, null, null));
        return own === undefined || !ahead.includes(gameweek)
          ? []
          : fifteenWorth(
              own.fifteen,
              positions,
              (id) => forecast(id, gameweek),
              (id) => points(id, gameweek),
            ).captain;
      }),
    );
  const inputs: CalendarInputs = {
    weeks: query.weeks,
    chips: query.chips,
    ...(later ? { kept: keptChips(table.season, later, query, captain) } : {}),
    ...(query.opens ? { opens: query.opens } : {}),
    positions,
    forecast,
    points,
    fifteens: {
      held: (week, freehit, bboost) => held.get(way(week, freehit, bboost)),
      freehit: (week) => freehit.get(week),
      rebuilt: (week, bboost) =>
        [wildcard.get(week), bboost === null ? undefined : wildcardBoost.get(bboost)].filter(
          (fifteen) => fifteen !== undefined,
        ),
    },
    transfers: {
      now: fifteens.free,
      most: rules.max_free_transfers,
      worth: (left) =>
        (rules.banked_values_scaled ?? []).slice(0, left).reduce((sum, value) => sum + value, 0) /
        rules.expected_points_scale,
    },
  };
  const plans = ratedPlans(inputs);
  return {
    weeks,
    inputs,
    plans,
    best: plans[0]!.plan,
    second: later !== null,
  };
}
