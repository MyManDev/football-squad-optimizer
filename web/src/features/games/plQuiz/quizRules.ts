/**
 * PL QUIZ's fixed numbers: how long a round is, how long a question waits, and how many
 * options each format of question offers.
 */

/** Questions in one round. */
export const ROUND_SIZE = 10;

/** Seconds a question waits for an answer before it counts as wrong. */
export const QUESTION_SECONDS = 15;

/** The formats a question comes in. */
export const QUESTION_FORMATS = ["choice", "true_false", "versus", "who", "odd_one_out"] as const;

export type QuestionFormat = (typeof QUESTION_FORMATS)[number];

/** What a question is about, shown as the tag on its board. */
export const QUESTION_CATEGORIES = [
  "matches",
  "goals",
  "table",
  "players",
  "cards",
  "clubs",
  "fpl",
] as const;

export type QuestionCategory = (typeof QUESTION_CATEGORIES)[number];

/** How many options a question of each format offers. */
export const OPTION_COUNT: Record<QuestionFormat, number> = {
  choice: 4,
  true_false: 2,
  versus: 2,
  who: 4,
  odd_one_out: 4,
};

/**
 * Formats whose two options always stand in the order the bank wrote them: "true" before
 * "false", and the two sides of a comparison as the question names them.
 */
export function keepsWrittenOrder(format: QuestionFormat): boolean {
  return OPTION_COUNT[format] === 2;
}
