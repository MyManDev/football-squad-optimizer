import { netWeekPoints } from "../standing";
import type { EntryView, LeagueMembers, Scoreboard, ScoreboardGameweek } from "../types";
import type { TableNow } from "./tableNow";

export type BoardFigures = Pick<
  ScoreboardGameweek,
  "gameweek" | "members_mean_net" | "average_entry_score" | "highest_score" | "top100"
>;

export interface PlayedBoard {
  week: BoardFigures;
  total: Scoreboard["cumulative"];
  members: readonly EntryView[];
}

function mean(values: readonly number[]): number | null {
  return values.length ? values.reduce((sum, n) => sum + n, 0) / values.length : null;
}

/** The league's table gives each member's running total and, against the publication,
 * their net for the week. A board counted as FPL counts it now (`LeagueHoldings.liveBoard`)
 * already holds those figures in its season rows. */
export function playedBoard(
  board: Scoreboard | null,
  view: LeagueMembers,
  table: TableNow | null,
  active: boolean,
  liveBoard = false,
): PlayedBoard | null {
  const n = view.gameweek;
  if (
    !active ||
    board?.season !== view.season ||
    board.league_id !== view.league_id ||
    (board.cumulative.through_gameweek ?? 0) !== n - 1
  )
    return null;
  const published = board.gameweeks.find((row) => row.gameweek === n);
  if (published?.data_checked) return null;
  let members: readonly EntryView[];
  if (liveBoard && published) {
    const rows = new Map(published.members.map((row) => [row.entry_id, row]));
    members = view.members.flatMap((member) => {
      const row = member.member_kind === "human" && rows.get(member.entry_id);
      return row
        ? [
            {
              ...member,
              gameweek_points: row.points,
              transfer_cost: row.hit_cost,
              total_points: row.total_points,
            },
          ]
        : [];
    });
  } else {
    if (table?.scored_gameweek !== n) return null;
    members = table.members.filter((member) => member.member_kind === "human");
  }
  const nets = members.map(netWeekPoints).filter((net) => net !== null);
  if (!nets.length) return null;
  const totals = members.map((member) => member.total_points).filter((total) => total !== null);
  const average = published?.average_entry_score ?? null;
  const before = board.cumulative.average_entry_score;
  return {
    week: {
      gameweek: n,
      members_mean_net: mean(nets),
      average_entry_score: average,
      highest_score: published?.highest_score ?? null,
      top100: published?.top100 ?? null,
    },
    total: {
      through_gameweek: n,
      gameweeks: [...board.cumulative.gameweeks, n],
      members_counted: totals.length,
      members_mean_total_points: mean(totals),
      average_entry_score: average !== null && before !== null ? before + average : null,
    },
    members,
  };
}
