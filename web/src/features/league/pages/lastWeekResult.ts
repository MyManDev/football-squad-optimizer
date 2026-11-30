import { availableWeek, calendarClock, weekState } from "../../../lib/weekState";
import type { SuggestionHistory } from "../history/historyData";
import type { EntrySquad, Scoreboard } from "../types";

/** The rank movement the member's standing states: a count of places, or unchanged. */
export type LastWeekMovement =
  { movement: "up" | "down"; places: number } | { movement: "same"; places: 0 };

/**
 * What the latest-week card on the member page says. Every figure is one a published file
 * states for that gameweek; a figure no file states is null, and the card leaves its line out.
 */
export interface LastWeekResult {
  gameweek: number;
  /** The week right before the one this page advises, so the card may call it last week. */
  previous: boolean;
  /** The member's week net of the hits taken, from the scoreboard's own row for them. */
  net: number;
  movement: LastWeekMovement | null;
  /** The league members' mean net for that week. */
  leagueMean: number | null;
  /** The game's own published average for that week. */
  gameAverage: number | null;
  /**
   * What the published one-week pure-points suggestion scored that week, net of its recorded
   * hits: the recorded squad scored with the settled results, official substitutions and
   * captain, and any chip it named.
   */
  suggested: number | null;
}

const finite = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

/**
 * The member's latest finished gameweek, from the documents the page holds: the scoreboard
 * (the week, the member's net, the league's mean net and the game's average), the member's
 * own squad document (the rank movement, only when its scored week is that week) and the
 * member's suggestion history (what the published suggestion scored, only for a week the
 * history settled). Null when there is no finished week, when the scoreboard is another
 * league's or season's, or when it states no net for this member: a card about the member's
 * week with no figure of the member's says nothing about them.
 */
export function lastWeekResult(
  squad: EntrySquad,
  scoreboard: Scoreboard | null,
  history: SuggestionHistory | null,
): LastWeekResult | null {
  if (
    scoreboard === null ||
    scoreboard.league_id !== squad.league_id ||
    scoreboard.season !== squad.season
  )
    return null;
  const entryId = squad.entry.entry_id;
  const state = weekState({
    treeGameweek: squad.gameweek,
    events: scoreboard.gameweeks,
    fixtures: null,
    now: calendarClock(scoreboard, Date.now()),
  });
  const rows = scoreboard.gameweeks.filter((row) =>
    finite(row.members.find((member) => member.entry_id === entryId)?.net),
  );
  const available = rows.map((row) => row.gameweek);
  const current =
    state.finishedWeeks.filter((gameweek) => available.includes(gameweek)).at(-1) ?? null;
  const selected = availableWeek(state.weeks.lastResult, current, available);
  const week = rows.find((row) => row.gameweek === selected);
  if (week === undefined) return null;
  const net = week.members.find((row) => row.entry_id === entryId)?.net;
  if (!finite(net)) return null;

  // The standing's movement compares the game's current and previous ranks; it is this
  // week's only when the squad document scored this week, and a week not yet data-checked
  // is not the one it scored.
  const { movement, movement_places: places } = squad.entry;
  const moved: LastWeekMovement | null =
    squad.scored_gameweek !== week.gameweek
      ? null
      : (movement === "up" || movement === "down") &&
          typeof places === "number" &&
          Number.isSafeInteger(places) &&
          places > 0
        ? { movement, places }
        : movement === "same" && places === 0
          ? { movement: "same", places: 0 }
          : null;

  // Only a week the history settled: the publisher scores the suggestion, and calls the week
  // available, only once the gameweek is finished and data-checked in a capture taken after
  // its deadline; before that the week is unsettled and carries no score. Another member's,
  // league's or season's history says nothing here.
  const recorded =
    history !== null &&
    history.payload.entry_id === entryId &&
    history.payload.league_id === squad.league_id &&
    history.payload.season === squad.season
      ? history.payload.weeks.find((row) => row.gameweek === week.gameweek)
      : undefined;
  const suggested =
    recorded?.status === "available" && finite(recorded.suggested?.net_points)
      ? recorded.suggested.net_points
      : null;

  return {
    gameweek: week.gameweek,
    previous: week.gameweek === squad.gameweek - 1,
    net,
    movement: moved,
    leagueMean:
      finite(week.members_mean_net) &&
      Number.isSafeInteger(week.members_counted) &&
      week.members_counted > 0
        ? week.members_mean_net
        : null,
    gameAverage: finite(week.average_entry_score) ? week.average_entry_score : null,
    suggested,
  };
}

/**
 * The member's week as played, once every match of their clubs that week is over (the rule
 * the live card drops its live label by), when it is newer than the published week: the
 * scoreboard only gains that week at the next publish, so until then the card shows what the
 * page already holds for it. The member's net is the live read's, scored as the game scores
 * it; the game's average is FPL's own once it calls the week finished. The league's mean, the
 * rank movement and the suggestion's score come only with the publish, so they stay null and
 * the card leaves their lines out.
 */
export function playedWeekResult(
  published: LastWeekResult | null,
  played: { gameweek: number; net: number; matchesDone: boolean } | null,
  coming: number | null,
  gameAverage: number | null,
): LastWeekResult | null {
  if (played === null || !played.matchesDone || !Number.isSafeInteger(played.net)) {
    return published;
  }
  if (published !== null && published.gameweek >= played.gameweek) return published;
  return {
    gameweek: played.gameweek,
    previous: coming !== null && played.gameweek === coming - 1,
    net: played.net,
    movement: null,
    leagueMean: null,
    gameAverage: gameAverage !== null && Number.isFinite(gameAverage) ? gameAverage : null,
    suggested: null,
  };
}
