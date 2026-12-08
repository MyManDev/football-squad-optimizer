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
 * published rows stand as they are. A forwarded league's rows are the table's already.
 */

import { useMemo } from "react";

import type { FixturesPayload } from "../../fixtures/types";
import { gameweekDeadline } from "../advice/deadline";
import { movementOf } from "../forwarded/forwardedTree";
import { useForwardedStandings } from "../forwarded/reads";
import { tableRows, type ForwardedTable } from "../forwarder/documents";
import type { EntryView, HumanEntryView, LeagueMembers } from "../types";
import { useLeague } from "../useLeague";

export interface TableNow {
  /** The published rows with the table laid over them, in the table's order. */
  members: EntryView[];
  /** The week the rows' week figures are now of: the one being played. */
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
 * The table for a league page: read once the page's week is `closed`, and never for a
 * forwarded league or past the next deadline. Null until it has been read and whenever it
 * is not laid over the published rows.
 */
export function useTableNow(
  members: readonly EntryView[],
  week: Week | null,
  closed: boolean,
  fixtures: FixturesPayload | null | undefined,
  now: number | undefined,
): TableNow | null {
  const { league, forwarded = false } = useLeague();
  const next = week === null ? null : gameweekDeadline(fixtures, week.season, week.gameweek + 1);
  const gameweek = week?.gameweek ?? null;
  const scored = week?.scored_gameweek ?? null;
  const wanted =
    closed &&
    !forwarded &&
    gameweek !== null &&
    scored === gameweek - 1 &&
    (next === null || now === undefined || Date.parse(next) > now);
  const table = useForwardedStandings(wanted ? league.leagueId : null, 1, "classic");
  const start = week === null ? null : gameweekDeadline(fixtures, week.season, week.gameweek);
  const held = wanted && !table.isError ? table.data : undefined;
  const read =
    held && start !== null && Date.parse(held.source_time) >= Date.parse(start) ? held : undefined;
  return useMemo(
    () =>
      read === undefined || gameweek === null
        ? null
        : membersWithTable(members, { gameweek, scored_gameweek: scored }, read),
    [read, members, gameweek, scored],
  );
}
