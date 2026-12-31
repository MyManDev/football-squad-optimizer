/**
 * Dealing a round of PL TARİHİ: ten questions from one category, or ten across all of them.
 *
 * The device keeps one list of seen questions for the whole game. A category's round is the
 * quiz's own draw over that category's questions; when fewer than a round's worth of them
 * are unseen, that category alone starts over. A mixed round takes from every category as
 * evenly as ten divides, and a category with too few unseen for its share starts over the
 * same way. Nothing here reads storage or the clock; the random source is handed in.
 */
import type { QuestionFormat } from "../plQuiz/quizRules";
import { ROUND_SIZE } from "../plQuiz/quizRules";
import { drawRound, showQuestion, shuffled, type Deal } from "../plQuiz/round";
import type { HistoryQuestion } from "./historyBank";
import { HISTORY_CATEGORIES, MIXED, type HistoryCategory, type HistoryPick } from "./historyRules";

export type HistoryDeal = Deal<HistoryCategory>;

/** The seen ids the bank still holds, each once, in the order they were kept. */
function heldSeen(bank: readonly HistoryQuestion[], seen: readonly string[]): string[] {
  const held = new Set(bank.map((question) => question.id));
  return [...new Set(seen)].filter((id) => held.has(id));
}

/**
 * One round from a single category. What was seen in the other categories stays seen; this
 * category's own is forgotten only when it starts over.
 */
export function drawCategory(
  bank: readonly HistoryQuestion[],
  category: HistoryCategory,
  seen: readonly string[],
  random: () => number,
): HistoryDeal {
  const kept = heldSeen(bank, seen);
  const own = bank.filter((question) => question.category === category);
  const ownIds = new Set(own.map((question) => question.id));
  const deal = drawRound(own, kept, random);
  const stillSeen = new Set(deal.seenBefore);
  return {
    questions: deal.questions,
    seenBefore: kept.filter((id) => !ownIds.has(id) || stillSeen.has(id)),
  };
}

/** How many questions each category gives a mixed round, the larger shares drawn at random. */
export function mixedShares(random: () => number): [HistoryCategory, number][] {
  const order = shuffled(HISTORY_CATEGORIES, random);
  const each = Math.floor(ROUND_SIZE / order.length);
  const more = ROUND_SIZE % order.length;
  return order.map((category, place) => [category, each + (place < more ? 1 : 0)]);
}

/**
 * One round across every category. Each category gives its share from its unseen questions,
 * and a format the round does not have yet is taken first, so a round never comes out as
 * ten of the commonest kind.
 */
export function drawMixed(
  bank: readonly HistoryQuestion[],
  seen: readonly string[],
  random: () => number,
): HistoryDeal {
  const kept = heldSeen(bank, seen);
  const known = new Set(kept);
  const startedOver = new Set<string>();
  const formats = new Set<QuestionFormat>();
  const drawn: HistoryQuestion[] = [];
  for (const [category, share] of mixedShares(random)) {
    const own = bank.filter((question) => question.category === category);
    let unseen = own.filter((question) => !known.has(question.id));
    if (unseen.length < share) {
      for (const { id } of own) startedOver.add(id);
      unseen = own;
    }
    const pool = shuffled(unseen, random);
    for (let taken = 0; taken < share && pool.length > 0; taken += 1) {
      const fresh = pool.findIndex((question) => !formats.has(question.format));
      const [question] = pool.splice(Math.max(fresh, 0), 1);
      formats.add(question!.format);
      drawn.push(question!);
    }
  }
  return {
    questions: shuffled(drawn, random).map((question) => showQuestion(question, random)),
    seenBefore: kept.filter((id) => !startedOver.has(id)),
  };
}

/** One round of what was picked: a category's, or a mixed one. */
export function drawHistoryRound(
  bank: readonly HistoryQuestion[],
  pick: HistoryPick,
  seen: readonly string[],
  random: () => number,
): HistoryDeal {
  return pick === MIXED ? drawMixed(bank, seen, random) : drawCategory(bank, pick, seen, random);
}
