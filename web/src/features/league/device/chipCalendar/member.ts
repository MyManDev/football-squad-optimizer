/**
 * The chip calendar of one member, from what the page already holds: the capture's table, the
 * fifteens the device solved beside the plain plan, the chips the member holds and the
 * published fixture list.
 *
 * A player's forecast for a later week is this week's points times the matches his club plays
 * then against the matches it plays now, the rule the longer plans read later weeks by
 * (`squadopt/live/horizon.py`). What he is worth in it also weighs whom the club meets and
 * where, as the table's own `club_weeks` state it (`squadopt/application/club_weeks.py`); a
 * table without them counts the matches alone.
 */

import type { FixturesPayload } from "../../../fixtures/types";
import { heldChips } from "../../chipShape";
import type { EntrySquad } from "../../types";
import type { DevicePlanDocument } from "../types";
import { bestPlan, type CalendarInputs, type ChipPlan, type Position } from "./calendar";
import { wayTo, type CalendarFifteens, type CalendarQuery } from "./fifteens";

/** The most gameweeks one calendar looks at: the longest window the site plans for. */
export const CALENDAR_REACH = 5;

/** Each club's matches in each of the weeks, by the name the game displays it under. */
function clubMatches(fixtures: FixturesPayload, weeks: readonly number[]): Map<string, number[]> {
  const matches = new Map<string, number[]>();
  for (const { gameweek, fixtures: played } of fixtures.gameweeks) {
    for (const club of played.flatMap(({ home, away }) => [home.name, away.name])) {
      const counts = matches.get(club) ?? weeks.map(() => 0);
      const index = weeks.indexOf(gameweek);
      if (index >= 0) counts[index]! += 1;
      matches.set(club, counts);
    }
  }
  return matches;
}

/**
 * What to ask the device for: every chip the member holds, over the weeks left to play them.
 * Null with no chip to place, while the last week to play them is further than a calendar
 * reaches (placing them all inside its weeks would spend chips the season still has time for),
 * without a fixture list that holds every one of the weeks, and while a club has no match
 * this week: its players have no points now for a later week to be read from.
 */
export function calendarQuery(
  squad: Pick<EntrySquad, "chips" | "gameweek" | "season">,
  fixtures: FixturesPayload | null | undefined,
): CalendarQuery | null {
  const { gameweek } = squad;
  const held = heldChips(squad.chips, gameweek);
  if (held === null || held.length === 0) return null;
  const last = Math.min(...held.map((chip) => chip.lastGameweek));
  const length = last - gameweek + 1;
  if (length > CALENDAR_REACH || !fixtures || fixtures.season !== squad.season) return null;
  const weeks = Array.from({ length }, (_, index) => gameweek + index);
  if (!weeks.every((week) => fixtures.gameweeks.some((item) => item.gameweek === week))) {
    return null;
  }
  const matches = [...clubMatches(fixtures, weeks)];
  if (matches.some(([, counts]) => counts[0] === 0)) return null;
  const uneven = matches.filter(([, counts]) => counts.some((count) => count !== counts[0]));
  return {
    chips: held.map((chip) => chip.name),
    weeks,
    ...(uneven.length > 0
      ? {
          shares: Object.fromEntries(
            uneven.map(([club, counts]) => [club, counts.map((count) => count / counts[0]!)]),
          ),
        }
      : {}),
  };
}

/** What the device solved for a calendar, and the question it answers. */
export interface SolvedCalendar {
  table: DevicePlanDocument;
  query: CalendarQuery;
  fifteens: CalendarFifteens;
}

export interface ChipCalendar {
  weeks: { gameweek: number; deadline: string }[];
  inputs: CalendarInputs;
  best: ChipPlan;
}

/** The calendar, or null where the fixture list does not hold every week of it. */
export function memberChipCalendar(
  { table, query, fifteens }: SolvedCalendar,
  fixtures: FixturesPayload | null | undefined,
): ChipCalendar | null {
  if (!fixtures || fixtures.season !== table.season) return null;
  const weeks = query.weeks.flatMap((gameweek) => {
    const week = fixtures.gameweeks.find((item) => item.gameweek === gameweek);
    return week ? [{ gameweek, deadline: week.deadline_utc }] : [];
  });
  if (weeks.length !== query.weeks.length) return null;
  const { rules } = table;
  const players = new Map(table.players.map((player) => [player.id, player]));
  const rated = query.weeks.every((week) => table.club_weeks?.gameweeks.includes(week))
    ? table.club_weeks
    : undefined;
  const forecast: CalendarInputs["forecast"] = (id, gameweek) => {
    const player = players.get(id);
    const share = query.shares?.[player?.team ?? ""]?.[query.weeks.indexOf(gameweek)] ?? 1;
    return player === undefined ? 0 : player.expected_points * share;
  };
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
  const inputs: CalendarInputs = {
    weeks: query.weeks,
    chips: query.chips,
    positions: new Map(table.players.map((player) => [player.id, player.position as Position])),
    forecast,
    points: (id, gameweek) => {
      const player = players.get(id);
      const share =
        player && rated?.clubs[player.team]?.[player.position]?.[rated.gameweeks.indexOf(gameweek)];
      return share === undefined ? forecast(id, gameweek) : player!.expected_points * share;
    },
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
  return { weeks, inputs, best: bestPlan(inputs).plan };
}
