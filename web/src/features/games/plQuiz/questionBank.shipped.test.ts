/**
 * The shipped bank, `questions.json`, held to what the game needs of it: every question passes
 * the reader, no id and no question is there twice, and the games page's two facts about it
 * are true. A new bank is checked by running this file.
 */
import { describe, expect, it } from "vitest";

import { BANK_QUESTION_COUNT, BANK_SEASON } from "./bankInfo";
import { loadQuestionBank } from "./loadQuestionBank";
import { OPTION_COUNT, QUESTION_CATEGORIES, QUESTION_FORMATS, ROUND_SIZE } from "./quizRules";

const bank = await loadQuestionBank();
const LANGUAGES = ["tr", "en"] as const;

const twice = (values: readonly string[]) => [
  ...new Set(values.filter((value, index) => values.indexOf(value) !== index)),
];

describe("the shipped question bank", () => {
  it("passes the reader and holds more than one round", () => {
    expect(bank.questions.length).toBeGreaterThanOrEqual(ROUND_SIZE * 2);
    expect(bank.through_gameweek).toBeGreaterThan(0);
  });

  it("is what the games page says it is: bankInfo.ts names its season and its size", () => {
    expect({ season: BANK_SEASON, questions: BANK_QUESTION_COUNT }).toEqual({
      season: bank.season,
      questions: bank.questions.length,
    });
  });

  it("uses every id once", () => {
    expect(twice(bank.questions.map((question) => question.id))).toEqual([]);
  });

  // A riddle's question is the same words every time ("Kim bu oyuncu?"): its clues tell it apart.
  it.each(LANGUAGES)("asks every question once in %s", (language) => {
    const asked = bank.questions.map((question) =>
      [question[language].question.trim(), ...question[language].clues].join(" | "),
    );
    expect(twice(asked)).toEqual([]);
  });

  it("has no empty text, and the options each format takes, in both languages", () => {
    const faults: string[] = [];
    for (const question of bank.questions) {
      expect(QUESTION_FORMATS).toContain(question.format);
      expect(QUESTION_CATEGORIES).toContain(question.category);
      for (const language of LANGUAGES) {
        const { question: asked, clues, options } = question[language];
        if ([asked, ...clues, ...options].some((text) => text.trim() === "")) {
          faults.push(`${question.id}.${language}: an empty text`);
        }
        if (options.length !== OPTION_COUNT[question.format]) {
          faults.push(`${question.id}.${language}: ${options.length} options`);
        }
        if (new Set(options).size !== options.length) {
          faults.push(`${question.id}.${language}: an option said twice`);
        }
        if ((question.format === "who") !== clues.length > 0) {
          faults.push(`${question.id}.${language}: clues`);
        }
      }
      if (question.tr.clues.length !== question.en.clues.length)
        faults.push(`${question.id}: clues`);
      if (!(question.answer >= 0 && question.answer < OPTION_COUNT[question.format])) {
        faults.push(`${question.id}: answer`);
      }
    }
    expect(faults).toEqual([]);
  });
});
