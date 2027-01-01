/**
 * Dealing a round: which cards it shows.
 *
 * A round is ROUND_SIZE cards the visitor has not seen on this device, drawn at random. When
 * fewer than a round's worth are left unseen, the bank starts over. A round spreads over the
 * season: it takes one card from each of as many gameweeks as it can, so the same player in
 * the same form does not come up twice in it. Nothing here reads storage; the random source
 * is handed in, so a test can fix the draw.
 */
import { shuffled } from "../plQuiz/round";
import type { Card } from "./cardBank";
import { ROUND_SIZE } from "./captainRules";

/** One round's cards, and the ids seen before it that the bank still holds. */
export interface Deal {
  cards: readonly Card[];
  /** Empty when the bank started over for this round. */
  seenBefore: readonly string[];
}

/**
 * One round from the bank for a visitor who has seen `seen`. An id the bank no longer holds
 * is dropped. The bank must hold at least a round's worth, which its reader checks.
 */
export function drawRound(
  bank: readonly Card[],
  seen: readonly string[],
  random: () => number,
): Deal {
  const held = new Set(bank.map((card) => card.id));
  let seenBefore = [...new Set(seen)].filter((id) => held.has(id));
  const known = new Set(seenBefore);
  let unseen = bank.filter((card) => !known.has(card.id));
  if (unseen.length < ROUND_SIZE) {
    seenBefore = [];
    unseen = [...bank];
  }
  const pool = shuffled(unseen, random);
  const weeks = new Set<number>();
  const drawn: Card[] = [];
  const rest: Card[] = [];
  // A gameweek's first card in the shuffled pool goes in; its others wait as fill.
  for (const card of pool) {
    if (drawn.length < ROUND_SIZE && !weeks.has(card.gw)) {
      weeks.add(card.gw);
      drawn.push(card);
    } else {
      rest.push(card);
    }
  }
  drawn.push(...rest.slice(0, ROUND_SIZE - drawn.length));
  return { cards: drawn, seenBefore };
}
