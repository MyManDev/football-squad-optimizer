/**
 * PL TARİHİ's own rules. A round is played as PL QUIZ's is (the same ten questions, the same
 * clock, the same formats); what is the game's own is what a question is about, and that a
 * round is played in one category or across all of them.
 */

/** What a question is about, in the order the categories stand on the page. */
export const HISTORY_CATEGORIES = [
  "players",
  "matches",
  "champions",
  "managers",
  "transfers",
  "clubs",
] as const;

export type HistoryCategory = (typeof HISTORY_CATEGORIES)[number];

/** A round drawn across every category. */
export const MIXED = "mixed";

/** What a round is played in: one category, or all of them. */
export type HistoryPick = HistoryCategory | typeof MIXED;
