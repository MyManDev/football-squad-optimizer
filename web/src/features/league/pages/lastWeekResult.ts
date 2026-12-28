import { availableWeek, calendarClock, weekState } from "../../../lib/weekState";
import type { SuggestionHistory } from "../history/historyData";
import { planMemberWeek, recordedReviewPlan } from "../history/playedReview";
import { memberLiveScore, type MemberLiveScore } from "../live/memberLiveScore";
import { netWeekPoints } from "../standing";
import type { EntryAdvice, EntrySquad, EntryView, Scoreboard } from "../types";
import type { TableNow } from "./tableNow";

/** The rank movement the member's standing states: a count of places, or unchanged. */
export type LastWeekMovement =
  { movement: "up" | "down"; places: number } | { movement: "same"; places: 0 };

/**
 * What the latest-week card on the member page says. Every figure is one a published file
 * states for that gameweek; a figure no file states is null, and the card leaves its line out.
 */
export interface LastWeekResult {
  live?: boolean;
  gameweek: number;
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

function movementOf({ movement, movement_places: places }: EntryView): LastWeekMovement | null {
  if (
    (movement === "up" || movement === "down") &&
    places !== null &&
    Number.isSafeInteger(places) &&
    places > 0
  )
    return { movement, places };
  return movement === "same" && places === 0 ? { movement, places } : null;
}

/** The member's held LIVE read, used for both sides. A different week or publication
 * cannot supply a plan, rank movement or league mean for this row. */
export function playedWeekResult(
  squad: EntrySquad,
  live: MemberLiveScore | null,
  table: TableNow | null,
  plan: EntryAdvice | null,
  history: SuggestionHistory | null = null,
): LastWeekResult | null {
  if (!live || live.gameweek !== squad.gameweek || live.inputs.live.season !== squad.season)
    return null;
  const sameWeek = table?.scored_gameweek === live.gameweek ? table.members : [];
  const rows = sameWeek.filter((member) => member.member_kind === "human");
  const own = rows.find((member) => member.entry_id === squad.entry.entry_id);
  const nets = rows.map(netWeekPoints).filter((points) => points !== null);
  const published =
    plan &&
    plan.entry_id === squad.entry.entry_id &&
    plan.league_id === squad.league_id &&
    plan.source_snapshot_id === squad.source_snapshot_id &&
    plan.mode === "saf-puan"
      ? plan
      : null;
  const record =
    history?.payload.season === squad.season &&
    history.payload.entry_id === squad.entry.entry_id &&
    history.payload.league_id === squad.league_id
      ? history.payload.weeks.find((row) => row.gameweek === squad.gameweek)
      : undefined;
  let suggested = null;
  try {
    const saved =
      record && history && record.advice_snapshot_id === squad.source_snapshot_id
        ? recordedReviewPlan(history, record, live.inputs.table)
        : null;
    const advice = saved ?? published;
    const picks = advice && planMemberWeek(advice, live.inputs.table);
    const result = picks && memberLiveScore({ ...live.inputs, member: picks });
    if (result?.ok) suggested = result.live.score.net;
  } catch {
    // A partial recorded lineup cannot supply a score.
  }
  return {
    live: true,
    gameweek: live.gameweek,
    net: live.score.net,
    leagueMean: nets.length
      ? nets.reduce((total, points) => total + points, 0) / nets.length
      : null,
    movement: own ? movementOf(own) : null,
    gameAverage: null,
    suggested,
  };
}

/**
 * The member's latest finished gameweek, from the documents the page holds: the scoreboard
 * (the week, the member's net, the league's mean net and the game's average), the member's
 * own squad document (the rank movement, only when its scored week is that week; else the
 * member's row of the league's table, only when the table's week is that week) and the
 * member's suggestion history (what the published suggestion scored, only for a week the
 * history settled). Null when there is no finished week, when the scoreboard is another
 * league's or season's, or when it states no net for this member: a card about the member's
 * week with no figure of the member's says nothing about them.
 */
export function lastWeekResult(
  squad: EntrySquad,
  scoreboard: Scoreboard | null,
  history: SuggestionHistory | null,
  table: TableNow | null = null,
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
  // is not the one it scored. A forwarded league's squad document scores no week: the
  // league's table states the movement in the member's row while its week is this one.
  const tabled =
    table?.scored_gameweek === week.gameweek
      ? table.members.find(
          (member) => member.member_kind === "human" && member.entry_id === entryId,
        )
      : undefined;
  const moved =
    squad.scored_gameweek === week.gameweek
      ? movementOf(squad.entry)
      : tabled
        ? movementOf(tabled)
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
