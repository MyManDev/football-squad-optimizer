/**
 * KAÇ PUAN?'s fixed numbers and the words a squad is written in: how many squads make a
 * round, the range a guess is taken from, the formations a squad may stand in, and what a
 * guess is worth by how close it came.
 */

/** Squads in one round. */
export const ROUND_SIZE = 5;

/** Players in one squad: a starting eleven. */
export const SQUAD_SIZE = 11;

/** The captain's points count this many times. */
export const CAPTAIN_MULTIPLIER = 2;

/** At most this many players of one club stand in a squad. */
export const MAX_PER_CLUB = 3;

/** The lowest and highest guess the slider takes, and where it stands on a new squad. */
export const GUESS_MIN = 20;
export const GUESS_MAX = 120;
export const GUESS_START = 60;

/**
 * What a guess earns by how many points it missed by: the first rung it is within. A guess
 * further out than the last rung earns nothing.
 */
export const SCORE_RUNGS = [
  { within: 0, earns: 10 },
  { within: 3, earns: 8 },
  { within: 6, earns: 5 },
  { within: 10, earns: 2 },
] as const;

/** The most one squad earns, and so the most a round does. */
export const BEST_SCORE = SCORE_RUNGS[0].earns;
export const ROUND_BEST = ROUND_SIZE * BEST_SCORE;

/** A guess within this many points is close (green); within NEAR_WITHIN it is near (amber). */
export const CLOSE_WITHIN = 3;
export const NEAR_WITHIN = 10;

/** Where a player plays, in the order a squad lists its players: forwards first. */
export const POSITIONS = ["FWD", "MID", "DEF", "GK"] as const;

export type Position = (typeof POSITIONS)[number];

/** The formations a squad may stand in: defenders, midfielders, forwards. */
export const FORMATIONS = ["3-4-3", "3-5-2", "4-4-2", "4-3-3", "4-5-1", "5-3-2", "5-4-1"] as const;

export type Formation = (typeof FORMATIONS)[number];
