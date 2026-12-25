/**
 * The rows `PlayerListControls` leaves in a list of players: those of the chosen position whose
 * player carries every word typed in his name, or in the short one the game prints. The name is
 * his whole one, so "bruno fernandes" finds Bruno Borges Fernandes. Each list orders its own
 * rows and says how many of them it draws.
 */

import type { Position } from "../../liveScore/weekLive";
import type { PositionChoice } from "./positions";

export function matchingRows<
  Row extends { player: { position: Position; name: string; shortName?: string } },
>(
  rows: readonly Row[],
  position: PositionChoice,
  sought: string,
  /** How a name is compared. */
  fold: (text: string) => string,
): Row[] {
  const words = fold(sought)
    .split(" ")
    .filter((word) => word !== "");
  return rows.filter(({ player }) => {
    if (position !== "all" && player.position !== position) return false;
    const names = fold(`${player.name} ${player.shortName ?? ""}`);
    return words.every((word) => names.includes(word));
  });
}
