/**
 * The title a round's score earns, from the bench to the armband. The ladder is listed from
 * the top, as the result page draws it.
 */
export const RANKS = [
  { key: "triple", from: 9, to: 10 },
  { key: "captain", from: 7, to: 8 },
  { key: "eleven", from: 4, to: 6 },
  { key: "bench", from: 0, to: 3 },
] as const;

export type RankKey = (typeof RANKS)[number]["key"];

/** The title for a score out of ten. A score below the ladder is the bench, one above its top. */
export function rankOf(score: number): RankKey {
  return RANKS.find((rank) => score >= rank.from)?.key ?? "bench";
}
