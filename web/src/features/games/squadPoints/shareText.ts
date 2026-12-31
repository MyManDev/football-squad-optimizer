/**
 * A round as a line to share: the game's name, the score over the most it could have been,
 * and one square a squad: green for a close guess, yellow for a near one, red for a far one.
 */
import type { Verdict } from "./scoring";

const SQUARES: Record<Verdict, string> = { close: "🟩", near: "🟨", far: "🟥" };

/** The game's address as it is written in a shared result. */
export const SHARED_ADDRESS = "squadopt.mymandev.com/games/how-many-points";

export function shareLine(
  name: string,
  total: number,
  best: number,
  verdicts: readonly Verdict[],
): string {
  const squares = verdicts.map((verdict) => SQUARES[verdict]).join("");
  return `${name} · ${total}/${best} · ${squares}\n${SHARED_ADDRESS}`;
}
