/**
 * Dealing a round: which questions it asks and how each is shown.
 *
 * A round is ROUND_SIZE questions the visitor has not seen on this device, drawn at random.
 * When fewer than a round's worth are left unseen, the bank starts over. A round mixes the
 * formats: it takes one question of every format that still has unseen ones, then fills the
 * rest at random. Nothing here reads storage or the clock; the random source is handed in,
 * so a test can fix the draw.
 */
import type { Question, QuestionText } from "./questionBank";
import {
  keepsWrittenOrder,
  QUESTION_FORMATS,
  ROUND_SIZE,
  type QuestionCategory,
  type QuestionFormat,
} from "./quizRules";

/**
 * A question as one round shows it: its options in the order drawn for this showing. Its
 * category is one of the game's own, PL QUIZ's where none is named.
 */
export interface ShownQuestion<Category extends string = QuestionCategory> {
  id: string;
  format: QuestionFormat;
  category: Category;
  /** The right option's place among the options as shown. */
  answer: number;
  tr: QuestionText;
  en: QuestionText;
}

/** One round's questions, and the ids seen before it that the bank still holds. */
export interface Deal<Category extends string = QuestionCategory> {
  questions: readonly ShownQuestion<Category>[];
  /** Empty when the bank started over for this round. */
  seenBefore: readonly string[];
}

/** A whole number from 0 up to but not including `count`. */
function pickIndex(count: number, random: () => number): number {
  return Math.min(count - 1, Math.floor(random() * count));
}

/** The items in a random order; the list handed in is left as it is. */
export function shuffled<T>(items: readonly T[], random: () => number): T[] {
  const result = [...items];
  for (let last = result.length - 1; last > 0; last -= 1) {
    const other = pickIndex(last + 1, random);
    [result[last], result[other]] = [result[other]!, result[last]!];
  }
  return result;
}

/**
 * The question with its options placed for one showing: shuffled, the same way in both
 * languages, unless the question keeps its written order or has two options.
 */
export function showQuestion<Category extends string>(
  question: Question<Category>,
  random: () => number,
): ShownQuestion<Category> {
  const written = question.tr.options.map((_, index) => index);
  const order =
    question.keep_order || keepsWrittenOrder(question.format) ? written : shuffled(written, random);
  const placed = (text: QuestionText): QuestionText => ({
    ...text,
    options: order.map((index) => text.options[index]!),
  });
  return {
    id: question.id,
    format: question.format,
    category: question.category,
    answer: order.indexOf(question.answer),
    tr: placed(question.tr),
    en: placed(question.en),
  };
}

/**
 * One round from the bank for a visitor who has seen `seen`. An id the bank no longer holds
 * is dropped. The bank must hold at least a round's worth, which its reader checks.
 */
export function drawRound<Category extends string>(
  bank: readonly Question<Category>[],
  seen: readonly string[],
  random: () => number,
): Deal<Category> {
  const held = new Set(bank.map((question) => question.id));
  let seenBefore = [...new Set(seen)].filter((id) => held.has(id));
  const known = new Set(seenBefore);
  let unseen = bank.filter((question) => !known.has(question.id));
  if (unseen.length < ROUND_SIZE) {
    seenBefore = [];
    unseen = [...bank];
  }
  const pool = shuffled(unseen, random);
  const drawn: Question<Category>[] = [];
  // One of each format first, so a round never comes out as ten of the commonest kind.
  for (const format of shuffled(QUESTION_FORMATS, random)) {
    const found = pool.findIndex((question) => question.format === format);
    if (found >= 0 && drawn.length < ROUND_SIZE) drawn.push(...pool.splice(found, 1));
  }
  drawn.push(...pool.slice(0, ROUND_SIZE - drawn.length));
  return {
    questions: shuffled(drawn, random).map((question) => showQuestion(question, random)),
    seenBefore,
  };
}
