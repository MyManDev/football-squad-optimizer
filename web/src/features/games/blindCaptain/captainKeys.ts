/**
 * The keyboard's part in a round: 1 to 3 or A to C give the armband, Enter goes on to the
 * next card. The round's reducer drops whatever does not apply (a pick on an open card,
 * Enter before a pick), so a key only has to be named here.
 */
import type { RoundAction } from "./roundState";

const LETTERS = "abc";

/** The letter a candidate stands under, by his place. */
export function candidateLetter(index: number): string {
  return LETTERS.charAt(index).toUpperCase();
}

/** What a key asks of the round, or null for a key the game does not use. */
export function keyAction(key: string): RoundAction | null {
  if (key === "Enter") return { type: "next" };
  if (key.length !== 1) return null;
  if (key >= "1" && key <= "3") return { type: "pick", candidate: Number(key) - 1 };
  const letter = LETTERS.indexOf(key.toLowerCase());
  return letter < 0 ? null : { type: "pick", candidate: letter };
}
