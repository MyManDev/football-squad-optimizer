/** The game's lines, goalkeeper first, as a list of players offers them to choose from. */

import type { Position } from "../../liveScore/weekLive";

export const POSITIONS: readonly Position[] = ["GK", "DEF", "MID", "FWD"];

/** The line a list is narrowed to, or every line. */
export type PositionChoice = Position | "all";
