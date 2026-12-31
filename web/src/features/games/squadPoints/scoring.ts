/**
 * What a squad scored and what a guess is worth: a player's points as the pitch shows them,
 * the squad's total, how far a guess missed, the points and the colour that earns, and a
 * round's sums. Plain functions of the squads, so what the page shows is tested without one.
 */
import type { Squad } from "./squadBank";
import {
  CAPTAIN_MULTIPLIER,
  CLOSE_WITHIN,
  GUESS_MAX,
  GUESS_MIN,
  NEAR_WITHIN,
  ROUND_BEST,
  SCORE_RUNGS,
} from "./squadRules";

/** How a guess stands against the squad's total: close (green), near (amber) or far (red). */
export type Verdict = "close" | "near" | "far";

/** The player's points that gameweek as they counted: the captain's doubled. */
export function shownPoints(squad: Squad, place: number): number {
  const points = squad.players[place]!.points;
  return place === squad.captain ? points * CAPTAIN_MULTIPLIER : points;
}

/** What the eleven scored that gameweek, the captain's points doubled. */
export function squadTotal(squad: Squad): number {
  return squad.players.reduce((sum, _, place) => sum + shownPoints(squad, place), 0);
}

/** Whether this player's points, as they counted, were the squad's most; level ones all are. */
export function isTopScorer(squad: Squad, place: number): boolean {
  const most = Math.max(...squad.players.map((_, at) => shownPoints(squad, at)));
  return shownPoints(squad, place) === most;
}

/** A guess as the slider takes it: a whole number inside its range. */
export function clampGuess(value: number): number {
  if (!Number.isFinite(value)) return GUESS_MIN;
  return Math.min(GUESS_MAX, Math.max(GUESS_MIN, Math.round(value)));
}

/** How many points a guess missed the squad's total by. */
export function missOf(squad: Squad, guess: number): number {
  return Math.abs(guess - squadTotal(squad));
}

/** The rung of the score a miss reaches: 0 for an exact guess, null beyond the last one. */
export function rungOf(miss: number): number | null {
  const rung = SCORE_RUNGS.findIndex(({ within }) => miss <= within);
  return rung < 0 ? null : rung;
}

/** The points a miss earns: its rung's, or nothing beyond the last one. */
export function earnedFor(miss: number): number {
  const rung = rungOf(miss);
  return rung === null ? 0 : SCORE_RUNGS[rung]!.earns;
}

/** Close within CLOSE_WITHIN points, near within NEAR_WITHIN, else far. */
export function verdictFor(miss: number): Verdict {
  if (miss <= CLOSE_WITHIN) return "close";
  return miss <= NEAR_WITHIN ? "near" : "far";
}

/**
 * Where a miss stands on the closeness meter, as a share of its width from the left: an
 * exact guess at the right end, each rung's edge where the meter changes colour, and a miss
 * of METER_FAR or more at the left end.
 */
export const METER_STOPS = [
  { miss: 0, at: 0.97 },
  { miss: SCORE_RUNGS[1].within, at: 0.88 },
  { miss: SCORE_RUNGS[2].within, at: 0.62 },
  { miss: SCORE_RUNGS[3].within, at: 0.25 },
  { miss: 30, at: 0.03 },
] as const;

export function meterPlace(miss: number): number {
  const last = METER_STOPS[METER_STOPS.length - 1]!;
  if (miss >= last.miss) return last.at;
  const next = METER_STOPS.findIndex((stop) => stop.miss > miss);
  const from = METER_STOPS[next - 1]!;
  const to = METER_STOPS[next]!;
  return from.at + ((miss - from.miss) / (to.miss - from.miss)) * (to.at - from.at);
}

export interface RoundTotals {
  /** The points earned by the guesses made. */
  total: number;
  /** The most a whole round can earn. */
  best: number;
  /** The mean miss of the guesses made, in points; zero before the first. */
  averageMiss: number;
}

/** The sums over the squads guessed so far: `guesses[n]` is the guess on `squads[n]`. */
export function roundTotals(squads: readonly Squad[], guesses: readonly number[]): RoundTotals {
  const misses = guesses.map((guess, index) => missOf(squads[index]!, guess));
  const missed = misses.reduce((sum, miss) => sum + miss, 0);
  return {
    total: misses.reduce((sum, miss) => sum + earnedFor(miss), 0),
    best: ROUND_BEST,
    averageMiss: misses.length === 0 ? 0 : missed / misses.length,
  };
}
