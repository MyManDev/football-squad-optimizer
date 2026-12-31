/**
 * A round as a line to share: the game's name, the score over the most it could have been,
 * and one square a card: green for the best pick, yellow for a near miss, white for a miss.
 */
import type { Verdict } from "./scoring";

const SQUARES: Record<Verdict, string> = { best: "🟩", near: "🟨", miss: "⬜" };

/** The game's address as it is written in a shared result. */
export const SHARED_ADDRESS = "squadopt.mymandev.com/games/blind-captain";

export function shareLine(
  name: string,
  total: number,
  perfect: number,
  verdicts: readonly Verdict[],
): string {
  const squares = verdicts.map((verdict) => SQUARES[verdict]).join("");
  return `${name} · ${total}/${perfect} · ${squares}\n${SHARED_ADDRESS}`;
}
