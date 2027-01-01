/**
 * Dealing a round: which squads it shows.
 *
 * A round is ROUND_SIZE squads the visitor has not seen on this device, drawn at random.
 * When fewer than a round's worth are left unseen, the bank starts over. A round spreads over
 * the season: it takes one squad from each of as many gameweeks as it can, so one gameweek's
 * scores are not guessed twice in it. Nothing here reads storage; the random source is handed
 * in, so a test can fix the draw.
 */
import { shuffled } from "../plQuiz/round";
import type { Squad } from "./squadBank";
import { ROUND_SIZE } from "./squadRules";

/** One round's squads, and the ids seen before it that the bank still holds. */
export interface Deal {
  squads: readonly Squad[];
  /** Empty when the bank started over for this round. */
  seenBefore: readonly string[];
}

/**
 * One round from the bank for a visitor who has seen `seen`. An id the bank no longer holds
 * is dropped. The bank must hold at least a round's worth, which its reader checks.
 */
export function drawRound(
  bank: readonly Squad[],
  seen: readonly string[],
  random: () => number,
): Deal {
  const held = new Set(bank.map((squad) => squad.id));
  let seenBefore = [...new Set(seen)].filter((id) => held.has(id));
  const known = new Set(seenBefore);
  let unseen = bank.filter((squad) => !known.has(squad.id));
  if (unseen.length < ROUND_SIZE) {
    seenBefore = [];
    unseen = [...bank];
  }
  const pool = shuffled(unseen, random);
  const weeks = new Set<number>();
  const drawn: Squad[] = [];
  const rest: Squad[] = [];
  // A gameweek's first squad in the shuffled pool goes in; its others wait as fill.
  for (const squad of pool) {
    if (drawn.length < ROUND_SIZE && !weeks.has(squad.gw)) {
      weeks.add(squad.gw);
      drawn.push(squad);
    } else {
      rest.push(squad);
    }
  }
  drawn.push(...rest.slice(0, ROUND_SIZE - drawn.length));
  return { squads: drawn, seenBefore };
}
