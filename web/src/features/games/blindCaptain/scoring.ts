/**
 * What a pick is worth: the captain's points of a candidate, the best pick of a card, the
 * pick recent form alone would make, and a round's three totals. Plain functions of the
 * cards, so the sums the result page shows are tested without a page.
 */
import type { Candidate, Card } from "./cardBank";
import { CAPTAIN_MULTIPLIER, NEAR_MARGIN } from "./captainRules";

/** How a pick stands against the card's best one. */
export type Verdict = "best" | "near" | "miss";

/** A candidate's points that gameweek with the armband on. */
export function captainPoints(candidate: Candidate): number {
  return candidate.points * CAPTAIN_MULTIPLIER;
}

/** The most captain's points the card offered. */
export function bestPoints(card: Card): number {
  return Math.max(...card.candidates.map(captainPoints));
}

/** Whether this candidate was the card's best pick; two level at the top both are. */
export function isBest(card: Card, place: number): boolean {
  const candidate = card.candidates[place];
  return candidate !== undefined && captainPoints(candidate) === bestPoints(card);
}

/**
 * The candidate recent form alone picks: the highest sum over the gameweeks before, the
 * first listed where two are level.
 */
export function formPick(card: Card): number {
  const sums = card.candidates.map((candidate) =>
    candidate.form.reduce((sum, points) => sum + points, 0),
  );
  return sums.indexOf(Math.max(...sums));
}

/** Best when the pick matched the card's most, near within NEAR_MARGIN of it, else a miss. */
export function verdictOf(card: Card, place: number): Verdict {
  const behind = bestPoints(card) - captainPoints(card.candidates[place]!);
  if (behind === 0) return "best";
  return behind <= NEAR_MARGIN ? "near" : "miss";
}

export interface RoundTotals {
  /** The captain's points of the picks made. */
  total: number;
  /** What the best pick of every card would have brought. */
  perfect: number;
  /** What picking on recent form alone would have brought. */
  form: number;
}

/** The three totals over the cards picked so far: `picks[n]` is the pick on `cards[n]`. */
export function roundTotals(cards: readonly Card[], picks: readonly number[]): RoundTotals {
  const totals = { total: 0, perfect: 0, form: 0 };
  picks.forEach((place, index) => {
    const card = cards[index]!;
    totals.total += captainPoints(card.candidates[place]!);
    totals.perfect += bestPoints(card);
    totals.form += captainPoints(card.candidates[formPick(card)]!);
  });
  return totals;
}
