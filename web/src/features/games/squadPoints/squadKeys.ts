/**
 * The keyboard's part in a round, away from the slider: the left and right arrows and the
 * minus and plus keys move the guess a point, Enter locks it and then goes on to the next
 * squad. On the slider itself the arrows are the browser's own. The round's reducer drops
 * whatever does not apply, so a key only has to be named here.
 */
import type { RoundAction } from "./roundState";

/** What a key asks of the round, or null for a key the game does not use. */
export function keyAction(key: string): RoundAction | null {
  switch (key) {
    case "Enter":
      return { type: "onward" };
    case "ArrowLeft":
    case "-":
      return { type: "nudge", by: -1 };
    case "ArrowRight":
    case "+":
      return { type: "nudge", by: 1 };
    default:
      return null;
  }
}
