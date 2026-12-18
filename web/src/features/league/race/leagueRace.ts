import { availableWeek, calendarClock, weekState } from "../../../lib/weekState";
import type { EntryView, HumanEntryView, Scoreboard } from "../types";
import type { PlayedBoard } from "../pages/playedBoard";

/** One member's place after each gameweek of the race. */
export interface RaceLine {
  entryId: number;
  /** The place after each gameweek of `LeagueRace.gameweeks`; null where the week has no row. */
  ranks: (number | null)[];
}

/** The race shows this many of the latest settled gameweeks, and none before them. */
export const RACE_WEEKS = 8;

/**
 * Every gameweek has a column at least this wide; weeks that do not fit scroll in the chart.
 * At this width the eight weeks fit a 360 px phone and wider ones; a 320 px phone scrolls.
 */
export const RACE_COLUMN = 36;
/** A wide page stretches the columns to its width, up to this much per gameweek. */
export const RACE_COLUMN_MAX = 96;
/** The chart's margins beside the first and the last gameweek: the place labels, the end mark. */
export const RACE_LEFT = 32;
export const RACE_RIGHT = 18;

/**
 * The width of one gameweek's column in a chart `available` pixels wide: wide enough to fill
 * it, never narrower than {@link RACE_COLUMN} (the chart scrolls instead) nor wider than
 * {@link RACE_COLUMN_MAX}. The geometry stretches, not the drawing, so the labels keep their
 * size on every screen.
 */
export function raceColumn(gameweeks: number, available: number | null): number {
  if (available === null || gameweeks < 2) return RACE_COLUMN;
  const fill = Math.floor((available - RACE_LEFT - RACE_RIGHT) / (gameweeks - 1));
  return Math.min(RACE_COLUMN_MAX, Math.max(RACE_COLUMN, fill));
}

export interface LeagueRace {
  /** The latest settled gameweeks, at most {@link RACE_WEEKS} of them, in order. */
  gameweeks: number[];
  /** Every human member's line, in the order of the last week's table. */
  lines: RaceLine[];
  /** The lowest place any week has, so every line fits. */
  places: number;
}

/**
 * The league race (#1135) from the published scoreboard: after each of the latest
 * {@link RACE_WEEKS} settled gameweeks (its row says finished), each human member's place.
 * Where the league table publishes a place, the race takes it: the table's `rank` for its
 * scored gameweek, and the week before from that rank and the table's `movement_places`, so
 * the race and the table never show a member two places for one week. The standings behind
 * the table break equal totals; for the weeks before those two the scoreboard publishes only
 * totals, so a member's place is one plus the members with a higher total, and equal totals
 * share it. Nothing is taken from a week that has not settled. Null without two settled
 * weeks, when there is no race to draw.
 */
export function leagueRace(
  scoreboard: Scoreboard,
  members: readonly EntryView[],
  scoredGameweek: number | null = null,
  played: PlayedBoard | null = null,
): LeagueRace | null {
  const humans = members.filter(
    (member): member is HumanEntryView =>
      member.member_kind === "human" && member.entry_id !== null,
  );
  const known = new Set(humans.map((member) => member.entry_id));
  const state = weekState({
    treeGameweek: null,
    events: scoreboard.gameweeks,
    fixtures: null,
    now: calendarClock(scoreboard, Date.now()),
  });
  const finished = scoreboard.gameweeks.filter((week) =>
    state.finishedWeeks.includes(week.gameweek),
  );
  const available = finished
    .filter((week) =>
      week.members.some(
        (member) => known.has(member.entry_id) && Number.isFinite(member.total_points),
      ),
    )
    .map((week) => week.gameweek);
  const current =
    state.finishedWeeks.filter((gameweek) => available.includes(gameweek)).at(-1) ?? null;
  const through = availableWeek(state.weeks.race, current, available);
  const weeks: { gameweek: number; members: { entry_id: number; total_points: number }[] }[] =
    finished
      .filter((week) => through !== null && week.gameweek <= through)
      .sort((a, b) => a.gameweek - b.gameweek);
  if (played) {
    const current = {
      gameweek: played.week.gameweek,
      members: played.members.flatMap((member) =>
        member.member_kind === "human" && member.total_points !== null
          ? [{ entry_id: member.entry_id, total_points: member.total_points }]
          : [],
      ),
    };
    if (weeks.at(-1)?.gameweek === current.gameweek) weeks.pop();
    weeks.push(current);
  }
  // Only the latest weeks are drawn, and the lowest place is the lowest of theirs.
  if (weeks.length > RACE_WEEKS) weeks.splice(0, weeks.length - RACE_WEEKS);
  if (weeks.length < 2 || humans.length === 0) return null;

  const placed = weeks.map((week) => {
    const totals = new Map<number, number>();
    for (const row of week.members) {
      if (known.has(row.entry_id) && Number.isFinite(row.total_points))
        totals.set(row.entry_id, row.total_points);
    }
    const ranks = new Map<number, number>();
    for (const [entryId, total] of totals) {
      let ahead = 0;
      for (const other of totals.values()) if (other > total) ahead += 1;
      ranks.set(entryId, ahead + 1);
    }
    return { totals, ranks };
  });

  // The table's own places for its scored gameweek and the one before it.
  function applyTable(table: readonly EntryView[], scored: number | null) {
    const last = weeks.findIndex((row) => row.gameweek === scored);
    if (scored === null || last < 0) return;
    const previous = weeks[last - 1]?.gameweek === scored - 1 ? placed[last - 1]! : null;
    for (const member of table) {
      if (member.member_kind !== "human") continue;
      if (!Number.isSafeInteger(member.rank) || member.rank < 1) continue;
      if (!placed[last]!.totals.has(member.entry_id)) continue;
      placed[last]!.ranks.set(member.entry_id, member.rank);
      const before = placeBefore(member);
      if (previous && before !== null && previous.totals.has(member.entry_id))
        previous.ranks.set(member.entry_id, before);
    }
  }
  applyTable(humans, scoredGameweek);
  if (played) applyTable(played.members, played.week.gameweek);

  const lines = humans.map(({ entry_id: entryId }) => ({
    entryId,
    ranks: placed.map(({ ranks }) => ranks.get(entryId) ?? null),
  }));
  const lastPlace = (line: RaceLine) =>
    line.ranks[line.ranks.length - 1] ?? Number.POSITIVE_INFINITY;
  lines.sort((a, b) => lastPlace(a) - lastPlace(b) || a.entryId - b.entryId);
  const places = Math.max(
    1,
    ...lines.flatMap((line) => line.ranks.filter((rank): rank is number => rank !== null)),
  );
  return { gameweeks: weeks.map((week) => week.gameweek), lines, places };
}

/** The table's place for the week before its scored one, from its rank and movement. */
function placeBefore(member: HumanEntryView): number | null {
  const places = member.movement_places;
  if (member.movement === "same") return member.rank;
  if (places === null || !Number.isSafeInteger(places) || places < 0) return null;
  if (member.movement === "up") return member.rank + places;
  if (member.movement === "down" && member.rank - places >= 1) return member.rank - places;
  return null;
}

/** Places gained in the week at `index` against the week before; negative when lost. */
export function placesMoved(line: RaceLine, index: number): number | null {
  if (index < 1) return null;
  const before = line.ranks[index - 1];
  const after = line.ranks[index];
  return before == null || after == null ? null : before - after;
}
