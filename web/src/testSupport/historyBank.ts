/**
 * A small question bank for PL TARİHİ's tests: twelve questions in each of the six
 * categories, the five formats in turn, so a round of any category has more than it needs and
 * shows every format. The questions are made up and say which category and place they are;
 * the shipped bank is `plHistory/questions.json`.
 */
import type { HistoryBank, HistoryQuestion } from "../features/games/plHistory/historyBank";
import { HISTORY_CATEGORIES, type HistoryCategory } from "../features/games/plHistory/historyRules";
import { QUESTION_FORMATS, type QuestionFormat } from "../features/games/plQuiz/quizRules";

/** Questions the test bank holds in each category. */
export const SAMPLE_PER_CATEGORY = 12;

const TWO: Partial<Record<QuestionFormat, [tr: string[], en: string[]]>> = {
  true_false: [
    ["Doğru", "Yanlış"],
    ["True", "False"],
  ],
  versus: [
    ["Birincisi", "İkincisi"],
    ["The first", "The second"],
  ],
};

function sampleQuestion(category: HistoryCategory, place: number): HistoryQuestion {
  const format = QUESTION_FORMATS[place % QUESTION_FORMATS.length]!;
  const number = place + 1;
  const [trOptions, enOptions] = TWO[format] ?? [
    ["Bir", "İki", "Üç", "Dört"].map((word) => `${word} (${category} ${number})`),
    ["One", "Two", "Three", "Four"].map((word) => `${word} (${category} ${number})`),
  ];
  const who = format === "who";
  return {
    id: `s-${category}-${String(number).padStart(2, "0")}`,
    format,
    category,
    answer: place % trOptions.length,
    keep_order: false,
    tr: {
      question: `${category} sorusu ${number}`,
      clues: who ? [`İlk ipucu ${number}`, `İkinci ipucu ${number}`, `Üçüncü ipucu ${number}`] : [],
      options: trOptions,
    },
    en: {
      question: `${category} question ${number}`,
      clues: who ? [`First clue ${number}`, `Second clue ${number}`, `Third clue ${number}`] : [],
      options: enOptions,
    },
  };
}

/** A fresh copy of the test bank, so a test may change it. */
export function sampleHistoryBank(perCategory = SAMPLE_PER_CATEGORY): HistoryBank {
  return {
    questions: HISTORY_CATEGORIES.flatMap((category) =>
      Array.from({ length: perCategory }, (_, place) => sampleQuestion(category, place)),
    ),
  };
}

/** The bank as the file writes it: a plain document, clues only where a question has them. */
export function sampleHistoryDocument(): Record<string, unknown> & {
  questions: Record<string, unknown>[];
} {
  const text = ({ question, clues, options }: HistoryQuestion["tr"]) =>
    clues.length > 0
      ? { question, clues: [...clues], options: [...options] }
      : { question, options: [...options] };
  return {
    questions: sampleHistoryBank().questions.map((question) => ({
      ...question,
      tr: text(question.tr),
      en: text(question.en),
    })),
  };
}
