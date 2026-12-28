/**
 * The keyboard's part in a round: 1 to 4 or A to D pick an option, Enter goes on to the next
 * question. The round's reducer drops whatever does not apply (a pick on a locked question,
 * an option the question does not have, Enter before an answer), so a key only has to be
 * named here.
 */
import type { RoundAction } from "./roundState";

const LETTERS = "abcd";

/** The letter printed in an option's box, by its place. */
export function optionLetter(index: number): string {
  return LETTERS.charAt(index).toUpperCase();
}

/** What a key asks of the round, or null for a key the quiz does not use. */
export function keyAction(key: string): RoundAction | null {
  if (key === "Enter") return { type: "next" };
  if (key.length !== 1) return null;
  if (key >= "1" && key <= "4") return { type: "pick", option: Number(key) - 1 };
  const letter = LETTERS.indexOf(key.toLowerCase());
  return letter < 0 ? null : { type: "pick", option: letter };
}
