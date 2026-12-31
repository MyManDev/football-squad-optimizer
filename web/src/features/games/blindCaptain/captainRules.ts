/**
 * Kör Kaptan's fixed numbers and the words a card is written in: how many cards make a
 * round, how many candidates a card offers, what the armband does to a score, and how close
 * a pick must come to the best one to count as near.
 */

/** Cards in one round. */
export const ROUND_SIZE = 5;

/** Candidates on one card. */
export const CANDIDATE_COUNT = 3;

/** The captain's points count this many times. */
export const CAPTAIN_MULTIPLIER = 2;

/** A pick this many captain's points or fewer behind the best one is a near miss. */
export const NEAR_MARGIN = 2;

/** How many gameweeks of points a candidate shows before the card's own. */
export const FORM_WEEKS = 4;

/** Where a candidate plays. A goalkeeper is never offered the armband. */
export const POSITIONS = ["DEF", "MID", "FWD"] as const;

export type Position = (typeof POSITIONS)[number];

/** The opponent's third of the table going into the gameweek. */
export const OPPONENT_TIERS = ["top", "middle", "bottom"] as const;

export type OpponentTier = (typeof OPPONENT_TIERS)[number];
