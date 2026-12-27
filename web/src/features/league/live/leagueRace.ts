/**
 * The league's live week (the owner's ask of 2026-12-27): every member's week so far, scored
 * from the one live read the LIVE page already shows, as a race. A member's week is their
 * picks of the week (`fpl_week_squads_v1`) with the hit their season states, scored by the
 * same board the member's own page draws (`liveBoard`), so a member's bar and their own LIVE
 * page never state two numbers for one read.
 *
 * The table beside the race is the league's totals before the week, from each member's
 * season, plus the week so far: who has moved, and where to.
 */

import type { FplEntrySeason, FplWeekPicks } from "../forwarder/documents";
import type { MemberWeek } from "../../liveScore/weekLive";
import type { LiveBoard } from "./liveBoard";

const CHIPS: readonly string[] = ["3xc", "bboost", "freehit", "wildcard"];

/**
 * The fifteen in the order the member named them. FPL moves a week's automatic substitutions
 * into the picks once it has made them, and the scorer makes its own from the named order, so
 * each one is undone here. Null where they cannot be undone.
 */
function namedOrder(picks: FplWeekPicks, entry: number, gameweek: number): number[] | null {
  const position = new Map(picks.picks.map((row) => [row.element, row.position]));
  const changed = new Set<number>();
  for (const substitution of picks.automatic_subs) {
    const { element_out: outgoing, element_in: incoming } = substitution;
    if (substitution.entry !== entry || substitution.event !== gameweek) return null;
    const out = position.get(outgoing);
    const into = position.get(incoming);
    if (out === undefined || into === undefined) return null;
    if (outgoing === incoming || changed.has(outgoing) || changed.has(incoming)) return null;
    changed.add(outgoing);
    changed.add(incoming);
    if (out > 11 && into <= 11) {
      position.set(outgoing, into);
      position.set(incoming, out);
    } else if (!(out <= 11 && into > 11)) {
      return null;
    }
  }
  return [...position].sort((left, right) => left[1] - right[1]).map(([element]) => element);
}

/**
 * A member's week as the scorer reads it, from their picks of the week and the hit taken.
 * Null where the picks cannot be stated so: a chip the scorer does not know, fifteen that are
 * not fifteen players in places 1 to 15, no single captain and vice among the named eleven,
 * or a hit that is not a count.
 */
export function memberWeekOf(
  entry: number,
  gameweek: number,
  picks: FplWeekPicks,
  transferCost: number,
): MemberWeek | null {
  const chip = picks.active_chip;
  if (chip !== null && !CHIPS.includes(chip)) return null;
  const places = picks.picks.map((row) => row.position);
  if (places.length !== 15 || places.some((place, index) => place !== index + 1)) return null;
  const order = namedOrder(picks, entry, gameweek);
  if (order === null || new Set(order).size !== 15) return null;
  const captains = picks.picks.filter((row) => row.is_captain).map((row) => row.element);
  const vices = picks.picks.filter((row) => row.is_vice_captain).map((row) => row.element);
  if (captains.length !== 1 || vices.length !== 1 || captains[0] === vices[0]) return null;
  const eleven = order.slice(0, 11);
  if (!eleven.includes(captains[0]!) || !eleven.includes(vices[0]!)) return null;
  if (!Number.isSafeInteger(transferCost) || transferCost < 0) return null;
  return {
    entry_id: entry,
    gameweek,
    pick_order: order,
    captain: captains[0]!,
    vice: vices[0]!,
    active_chip: chip as MemberWeek["active_chip"],
    transfer_cost: transferCost,
  };
}

/** What a member's season says of a week: the hit taken in it and the total before it. */
export interface SeasonWeek {
  transferCost: number;
  totalBefore: number;
}

/**
 * The hit of `gameweek` and the member's total before it, from their season. Null until the
 * season holds the week itself: before that the hit is not known, and no week is scored on a
 * guess.
 */
export function seasonWeek(season: FplEntrySeason, gameweek: number): SeasonWeek | null {
  const week = season.weeks.find((row) => row.event === gameweek);
  if (week === undefined) return null;
  const before = season.weeks.filter((row) => row.event < gameweek).at(-1);
  return { transferCost: week.event_transfers_cost, totalBefore: before?.total_points ?? 0 };
}

/** A member as the race is given them. */
export interface RaceMember {
  entryId: number;
  name: string;
  board: LiveBoard;
  totalBefore: number;
}

/** One lane of the race. */
export interface RaceLane {
  entryId: number;
  name: string;
  /** 1 from the top; members level on the week share the better place. */
  place: number;
  board: LiveBoard;
  /** The week so far, net of the hit. */
  net: number;
  /** The league total with the week so far. */
  total: number;
  placeBefore: number;
  placeNow: number;
}

export interface LeagueRace {
  gameweek: number;
  lanes: RaceLane[];
  /** The members' mean week so far, to a whole point. */
  mean: number;
  /** The bars' full length: the best week so far, to the ten above it. */
  scale: number;
  /** The members whose place in the league's totals differs from before the week, top first. */
  moved: RaceLane[];
}

/** Places by a figure, largest first: members level on it share the better place. */
function places<T>(rows: readonly T[], figure: (row: T) => number): Map<T, number> {
  const sorted = [...rows].sort((a, b) => figure(b) - figure(a));
  const placed = new Map<T, number>();
  sorted.forEach((row, index) => {
    const above = index > 0 ? sorted[index - 1]! : null;
    placed.set(
      row,
      above !== null && figure(above) === figure(row) ? placed.get(above)! : index + 1,
    );
  });
  return placed;
}

/** The race of the members scored, or null where none is. */
export function leagueRace(members: readonly RaceMember[]): LeagueRace | null {
  if (members.length === 0) return null;
  const week = places(members, (member) => member.board.net);
  const before = places(members, (member) => member.totalBefore);
  const now = places(members, (member) => member.totalBefore + member.board.net);
  const lanes = members
    .map((member): RaceLane => ({
      entryId: member.entryId,
      name: member.name,
      place: week.get(member)!,
      board: member.board,
      net: member.board.net,
      total: member.totalBefore + member.board.net,
      placeBefore: before.get(member)!,
      placeNow: now.get(member)!,
    }))
    // Level on the week, the one higher in the league's totals stands first.
    .sort((a, b) => b.net - a.net || b.total - a.total || a.entryId - b.entryId);
  const best = Math.max(0, ...lanes.map((lane) => lane.net));
  // Where every member stood level before the week (its first week), nobody has moved.
  const stoodApart = new Set(members.map((member) => member.totalBefore)).size > 1;
  return {
    gameweek: lanes[0]!.board.gameweek,
    lanes,
    mean: Math.round(lanes.reduce((sum, lane) => sum + lane.net, 0) / lanes.length),
    scale: Math.max(10, Math.ceil(best / 10) * 10),
    moved: lanes
      .filter((lane) => stoodApart && lane.placeBefore !== lane.placeNow)
      .sort((a, b) => a.placeNow - b.placeNow || b.total - a.total),
  };
}

/** A bar's share of the track, 0 to 1; a week below zero draws no bar. */
export function barShare(value: number, scale: number): number {
  return scale <= 0 ? 0 : Math.min(1, Math.max(0, value / scale));
}
