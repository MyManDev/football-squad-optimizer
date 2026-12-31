/**
 * The question bank's document and the reader that checks it.
 *
 * The bank is one JSON file (`questions.json`) written outside this code, so nothing in it is
 * trusted: `readQuestionBank` checks the whole document once, when the quiz opens, and the
 * game then plays from questions it knows are complete in both languages. A document that
 * fails is refused whole, with the first fault named, and the page shows that it could not
 * load.
 *
 * A question is the same thing in every quiz game; what differs is the vocabulary of its
 * categories and the bank's own header. `readQuestions` is the part every game shares: it
 * takes the categories a game knows. `readQuestionBank` is PL QUIZ's own, with its season
 * and its gameweek.
 */
import {
  OPTION_COUNT,
  QUESTION_CATEGORIES,
  QUESTION_FORMATS,
  ROUND_SIZE,
  type QuestionCategory,
  type QuestionFormat,
} from "./quizRules";

/** A question's words in one language. */
export interface QuestionText {
  question: string;
  /** The clues of a `who` question, in the order they are listed. Empty for other formats. */
  clues: readonly string[];
  options: readonly string[];
}

/** A question of a game whose categories are `Category`; PL QUIZ's own where none is named. */
export interface Question<Category extends string = QuestionCategory> {
  id: string;
  format: QuestionFormat;
  category: Category;
  /** The right option's place in `options`, counted from zero, the same in both languages. */
  answer: number;
  /** The options are shown in the order written, such as numbers that rise. */
  keep_order: boolean;
  tr: QuestionText;
  en: QuestionText;
}

export interface QuestionBank {
  season: string;
  through_gameweek: number;
  questions: readonly Question[];
}

/** Why a document is not a question bank: the first fault found, with where it is. */
export class QuestionBankError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "QuestionBankError";
  }
}

const LANGUAGES = ["tr", "en"] as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isWords(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

/** A list of non-empty strings, none said twice. */
function wordList(value: unknown, at: string): readonly string[] {
  if (!Array.isArray(value)) throw new QuestionBankError(`${at} is not a list`);
  const list: unknown[] = value;
  if (!list.every(isWords)) throw new QuestionBankError(`${at} holds an empty entry`);
  if (new Set(list).size !== list.length) throw new QuestionBankError(`${at} repeats an entry`);
  return list;
}

function readText(value: unknown, format: QuestionFormat, at: string): QuestionText {
  if (!isRecord(value)) throw new QuestionBankError(`${at} is missing`);
  if (!isWords(value.question)) throw new QuestionBankError(`${at}.question is empty`);
  const options = wordList(value.options, `${at}.options`);
  if (options.length !== OPTION_COUNT[format]) {
    throw new QuestionBankError(
      `${at}.options has ${options.length} options, ${format} takes ${OPTION_COUNT[format]}`,
    );
  }
  const clues = value.clues === undefined ? [] : wordList(value.clues, `${at}.clues`);
  if (format === "who" && clues.length === 0) {
    throw new QuestionBankError(`${at}.clues is empty, a who question lists its clues`);
  }
  if (format !== "who" && clues.length > 0) {
    throw new QuestionBankError(`${at}.clues is only for a who question`);
  }
  return { question: value.question, clues, options };
}

function readQuestion<Category extends string>(
  value: unknown,
  index: number,
  categories: readonly Category[],
): Question<Category> {
  const place = `questions[${index}]`;
  if (!isRecord(value)) throw new QuestionBankError(`${place} is not a question`);
  if (!isWords(value.id)) throw new QuestionBankError(`${place}.id is empty`);
  const at = `question ${value.id}`;
  const format = QUESTION_FORMATS.find((known) => known === value.format);
  if (format === undefined) throw new QuestionBankError(`${at}: unknown format`);
  const category = categories.find((known) => known === value.category);
  if (category === undefined) throw new QuestionBankError(`${at}: unknown category`);
  if (typeof value.keep_order !== "boolean") {
    throw new QuestionBankError(`${at}: keep_order is not true or false`);
  }
  const [tr, en] = LANGUAGES.map((language) =>
    readText(value[language], format, `${at}.${language}`),
  );
  if (tr!.clues.length !== en!.clues.length) {
    throw new QuestionBankError(`${at}: the two languages list different numbers of clues`);
  }
  const answer = value.answer;
  if (typeof answer !== "number" || !Number.isInteger(answer)) {
    throw new QuestionBankError(`${at}: answer is not a whole number`);
  }
  if (answer < 0 || answer >= OPTION_COUNT[format]) {
    throw new QuestionBankError(`${at}: answer names no option`);
  }
  return { id: value.id, format, category, answer, keep_order: value.keep_order, tr: tr!, en: en! };
}

/**
 * A document's list as the questions of a game that knows `categories`, or a
 * `QuestionBankError` naming its first fault: a missing field, a format or category the game
 * does not know, the wrong number of options for a format, an answer outside the options, an
 * id used twice, or fewer questions than one round takes.
 */
export function readQuestions<Category extends string>(
  list: unknown,
  categories: readonly Category[],
): Question<Category>[] {
  if (!Array.isArray(list)) throw new QuestionBankError("questions is not a list");
  const questions = (list as unknown[]).map((value, index) =>
    readQuestion(value, index, categories),
  );
  if (questions.length < ROUND_SIZE) {
    throw new QuestionBankError(`the bank holds fewer than ${ROUND_SIZE} questions`);
  }
  const ids = new Set<string>();
  for (const { id } of questions) {
    if (ids.has(id)) throw new QuestionBankError(`question ${id}: the id is used twice`);
    ids.add(id);
  }
  return questions;
}

/** Whether a document is an object a bank's header can be read from. */
export function isBankDocument(document: unknown): document is Record<string, unknown> {
  return isRecord(document);
}

/**
 * The document as PL QUIZ's question bank, or a `QuestionBankError` naming its first fault:
 * a header without its season or its gameweek, or any fault `readQuestions` names.
 */
export function readQuestionBank(document: unknown): QuestionBank {
  if (!isRecord(document)) throw new QuestionBankError("the bank is not an object");
  if (!isWords(document.season)) throw new QuestionBankError("season is empty");
  const through = document.through_gameweek;
  if (typeof through !== "number" || !Number.isInteger(through) || through < 1) {
    throw new QuestionBankError("through_gameweek is not a gameweek");
  }
  const questions = readQuestions(document.questions, QUESTION_CATEGORIES);
  return { season: document.season, through_gameweek: through, questions };
}
