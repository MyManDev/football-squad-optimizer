/**
 * PL TARİHİ's question bank and the reader that checks it.
 *
 * The bank is one JSON file (`questions.json`) written outside this code. Its questions are
 * read by the quiz's own reader, held to this game's categories; on top of that every
 * category must hold a round's worth, since a round can be played in any one of them.
 */
import {
  isBankDocument,
  QuestionBankError,
  readQuestions,
  type Question,
} from "../plQuiz/questionBank";
import { ROUND_SIZE } from "../plQuiz/quizRules";
import { HISTORY_CATEGORIES, type HistoryCategory } from "./historyRules";

export type HistoryQuestion = Question<HistoryCategory>;

export interface HistoryBank {
  questions: readonly HistoryQuestion[];
}

/** How many questions each category holds. */
export function categoryCounts(
  questions: readonly { category: HistoryCategory }[],
): Record<HistoryCategory, number> {
  const counts = Object.fromEntries(HISTORY_CATEGORIES.map((category) => [category, 0])) as Record<
    HistoryCategory,
    number
  >;
  for (const { category } of questions) counts[category] += 1;
  return counts;
}

/**
 * The document as the history bank, or a `QuestionBankError` naming its first fault: any
 * fault the quiz's reader names, or a category with fewer questions than one round takes.
 * Whatever else the document's header carries is left unread.
 */
export function readHistoryBank(document: unknown): HistoryBank {
  if (!isBankDocument(document)) throw new QuestionBankError("the bank is not an object");
  const questions = readQuestions(document.questions, HISTORY_CATEGORIES);
  const counts = categoryCounts(questions);
  for (const category of HISTORY_CATEGORIES) {
    if (counts[category] < ROUND_SIZE) {
      throw new QuestionBankError(`${category} holds fewer than ${ROUND_SIZE} questions`);
    }
  }
  return { questions };
}
