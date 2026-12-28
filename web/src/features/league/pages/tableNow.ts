/**
 * A published league's table while its week is being played.
 *
 * The published member list is read before the deadline: its ranks and totals stop at the
 * week before, and stay there until the next publication. The game's own table moves with
 * the matches. Once the deadline has passed, the league's pages read that table once and
 * lay it over the published rows: the rank, the total, the movement since the week before,
 * and the week so far as the total's own advance, which is the week net of its hits.
 *
 * It is laid over only where the arithmetic holds: a published list scored through the week
 * before this one, every member of it on the table's first page, and the next deadline not
 * yet passed (after it the table's totals hold a later week as well). Anywhere else the
 * published rows stand as they are.
 *
 * A forwarded league's rows are the game's table already: its rank, total and movement. The
 * one figure they cannot state is the week net of the hit taken, so the week is the league's
 * board's, built from each member's own season (`forwardedTableNow`): the week being played
 * once its deadline has passed, and before it the last week, as a published list states it,
 * once the game has checked that week.
 */

import { useMemo } from "react";

import type { FixturesPayload } from "../../fixtures/types";
import { gameweekDeadline } from "../advice/deadline";
import { movementOf } from "../forwarded/forwardedTree";
import { useForwardedStandings } from "../forwarded/useForwardedReads";
import { tableRows, type ForwardedTable } from "../forwarder/documents";
import { useLeagueScoreboard } from "../useLeagueReads";
import type { EntryView, HumanEntryView, LeagueMembers, Scoreboard } from "../types";
import { useLeague } from "../useLeague";

export interface TableNow {
  /** The published rows with the table laid over them, in the table's order. */
  members: EntryView[];
  /**
   * The week the rows' week figures are now of: the one being played, or, for a forwarded
   * league while the page's week is open, the last one.
   */
  scored_gameweek: number;
}

type Week = Pick<LeagueMembers, "season" | "gameweek" | "scored_gameweek">;

const human = (member: EntryView): member is HumanEntryView => member.member_kind === "human";

/**
 * The published rows under the game's table, or null where it cannot be laid over them: a
 * list not scored through the week before, or a member the table's page does not hold. The
 * week is carried as a gross with no hit, because the table states it only as the total's
 * advance and every reader nets the two; a member with no published total has no week.
 */
export function membersWithTable(
  members: readonly EntryView[],
  week: Pick<Week, "gameweek" | "scored_gameweek">,
  table: ForwardedTable,
): TableNow | null {
  if (week.scored_gameweek !== week.gameweek - 1) return null;
  const rows = new Map(tableRows(table).map((row) => [row.entry, row]));
  const humans = members.filter(human);
  if (humans.length === 0) return null;
  const now: { member: HumanEntryView; order: number }[] = [];
  for (const member of humans) {
    const row = rows.get(member.entry_id);
    if (
      row === undefined ||
      !Number.isSafeInteger(row.rank) ||
      row.rank <= 0 ||
      !Number.isFinite(row.total)
    ) {
      return null;
    }
    // Without a published total there is nothing to measure the week's advance from.
    const before =
      typeof member.total_points === "number" && Number.isFinite(member.total_points)
        ? member.total_points
        : null;
    now.push({
      member: {
        ...member,
        rank: row.rank,
        total_points: row.total,
        gameweek_points: before === null ? null : row.total - before,
        transfer_cost: before === null ? null : 0,
        ...movementOf(row),
      },
      order: row.rank_sort,
    });
  }
  now.sort((a, b) => a.order - b.order);
  return {
    members: [...now.map((row) => row.member), ...members.filter((member) => !human(member))],
    scored_gameweek: week.gameweek,
  };
}

/**
 * A forwarded league's rows with one week's figures from its board: the rank, total and
 * movement stay the table's, and each member's week is the board's row for it, that week's
 * points and the hit taken. The week is the one being played, or the last one while the
 * page's week is open. A member the board holds no row for keeps no week figure. Null when
 * the board holds no row for the week at all.
 */
export function forwardedTableNow(
  members: readonly EntryView[],
  gameweek: number,
  board: Scoreboard | null,
): TableNow | null {
  const week = board?.gameweeks.find((row) => row.gameweek === gameweek);
  if (week === undefined) return null;
  const rows = new Map(week.members.map((row) => [row.entry_id, row]));
  return {
    members: members.map((member) => {
      const row = human(member) ? rows.get(member.entry_id) : undefined;
      return row === undefined
        ? member
        : { ...member, gameweek_points: row.points, transfer_cost: row.hit_cost };
    }),
    scored_gameweek: gameweek,
  };
}

/**
 * The table for a league page: read once the page's week is `closed`, and never past the
 * next deadline. A published league's is the game's table laid over its rows; a forwarded
 * league's is its own rows with each member's week from its board, and before the page's
 * deadline (as the calendar states it), the last week from the same board once the game has
 * checked it, so its rows state that week net of its hit as a published league's do. Null
 * until it has been read and whenever it is not laid over the rows.
 */
export function useTableNow(
  members: readonly EntryView[],
  week: Week | null,
  closed: boolean,
  fixtures: FixturesPayload | null | undefined,
  now: number | undefined,
): TableNow | null {
  const { league, tree } = useLeague();
  const { liveBoard } = tree.holds;
  const start = week === null ? null : gameweekDeadline(fixtures, week.season, week.gameweek);
  const next = week === null ? null : gameweekDeadline(fixtures, week.season, week.gameweek + 1);
  const gameweek = week?.gameweek ?? null;
  const scored = week?.scored_gameweek ?? null;
  const beforeNext = next === null || now === undefined || Date.parse(next) > now;
  const wanted = closed && !liveBoard && gameweek !== null && scored === gameweek - 1 && beforeNext;
  const table = useForwardedStandings(wanted ? league.leagueId : null, 1, "classic");
  // Where the board is counted as FPL counts it now, the week is its board's, which the
  // pages read for the race and the weekly scoreboard as well: the week being played, and
  // before the page's deadline the last one, which the rows state gross with no hit. Only a
  // deadline the calendar states counts as open: an unread calendar is not before it.
  const played = closed && liveBoard && gameweek !== null && beforeNext;
  const open = start !== null && now !== undefined && now < Date.parse(start);
  const lastWeek = !closed && open && liveBoard && gameweek !== null && gameweek > 1;
  const board = useLeagueScoreboard(played || lastWeek);
  const boardRows = (played || lastWeek) && !board.isError ? (board.data?.payload ?? null) : null;
  const held = wanted && !table.isError ? table.data : undefined;
  const read =
    held && start !== null && Date.parse(held.source_time) >= Date.parse(start) ? held : undefined;
  return useMemo(() => {
    if (liveBoard) {
      if (gameweek === null) return null;
      if (played) return forwardedTableNow(members, gameweek, boardRows);
      // The game's own history holds a week's automatic substitutions only after its check,
      // so the last week is laid over only once the board has settled through it.
      const checked = (boardRows?.cumulative.through_gameweek ?? 0) >= gameweek - 1;
      return lastWeek && checked ? forwardedTableNow(members, gameweek - 1, boardRows) : null;
    }
    return read === undefined || gameweek === null
      ? null
      : membersWithTable(members, { gameweek, scored_gameweek: scored }, read);
  }, [liveBoard, played, lastWeek, boardRows, read, members, gameweek, scored]);
}
