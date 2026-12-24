/**
 * The arithmetic of the Oyuncular page: every player of the game as one row, the figures of
 * the capture's table beside the league's own count of him.
 *
 * His expected points, his price and how many of the game's top hundred teams started him are
 * the table's figures as they stand. The points for each million are the first over the
 * second, rounded as they are printed. The teams holding him are Lig Röntgeni's count over
 * each member's fifteen (`xrayModel.ts`), which lists only held players: here a player nobody
 * holds is a row like any other, held by none.
 *
 * The table names a player twice. `id` is FPL's code for him, by which FPL's newest word
 * knows him; `element_id` is his number this season, by which the squads do.
 */

import type { ColumnOrder } from "../components/columnOrder";
import type { DevicePlanDocument } from "../device/types";
import { playersByElement, type OwnershipRow, type XrayPlayer } from "../xray/xrayModel";

/** How many players the list shows at first, and how many more each press adds. */
export const PLAYER_ROWS = 50;

/** The teams a league's table lists on its first page, the ones read of a longer table. */
export const FIRST_PAGE_TEAMS = 50;

/** A figure the list can be ordered by. */
export type PlayerColumn = "expected" | "price" | "perMillion" | "league" | "top100";

/** The list's order: the figure, and whether the highest comes first. */
export type PlayerOrder = ColumnOrder<PlayerColumn>;

/** The list's first order: the most expected points first, as `playerRows` leaves it. */
export const FIRST_ORDER: PlayerOrder = { column: "expected", descending: true };

/** The figures a phone has no column for: it folds them under the row. */
export const FOLDED_ON_A_PHONE: readonly PlayerColumn[] = ["perMillion", "top100"];

/** The league's teams with a player and without him. */
export type Ownership = Pick<OwnershipRow, "count" | "holders" | "others" | "mine">;

export interface PlayerRow {
  /** FPL's code for the player. */
  code: number;
  player: XrayPlayer;
  /** Expected points for each million of his price, to two decimals as the page prints them. */
  perMillion: number;
  /** How many of the game's top hundred teams started him; null where the table has no count. */
  top100: number | null;
}

/** The most expected points first; among equals the name, then the code. */
function byExpected(a: PlayerRow, b: PlayerRow): number {
  return (
    b.player.expectedPoints - a.player.expectedPoints ||
    a.player.shortName.localeCompare(b.player.shortName, "en") ||
    a.code - b.code
  );
}

/** Every player the table names, the one with the most expected points first. */
export function playerRows(table: DevicePlanDocument): PlayerRow[] {
  const players = playersByElement(table);
  if (players === null) return [];
  const rows: PlayerRow[] = [];
  for (const row of table.players) {
    const player = players.get(row.element_id!);
    if (player === undefined) continue;
    rows.push({
      code: row.id,
      player,
      perMillion: Math.round((player.expectedPoints * 1000) / player.priceTenths) / 100,
      top100: row.top100_count ?? null,
    });
  }
  return rows.sort(byExpected);
}

/**
 * The players in `order`. Among equals they keep the order they came in, the most expected
 * points first, whichever way the figure runs; a player whose figure is not known comes last
 * both ways. `teams` is how many of the league's teams hold a player, by element id: null
 * until the squads are read.
 */
export function orderedPlayers(
  rows: readonly PlayerRow[],
  order: PlayerOrder,
  teams: ReadonlyMap<number, Ownership> | null,
): PlayerRow[] {
  const figure = (row: PlayerRow): number | null => {
    switch (order.column) {
      case "expected":
        return row.player.expectedPoints;
      case "price":
        return row.player.priceTenths;
      case "perMillion":
        return row.perMillion;
      case "league":
        return teams === null ? null : (teams.get(row.player.elementId)?.count ?? 0);
      case "top100":
        return row.top100;
    }
  };
  const sign = order.descending ? -1 : 1;
  return [...rows].sort((a, b) => {
    const left = figure(a);
    const right = figure(b);
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    return sign * (left - right);
  });
}
