/**
 * The shipped bank, `questions.json`, held to what the game needs of it: every question passes
 * the reader, no id and no question is there twice, every category is one the game knows and
 * holds more than a round, and the figures the pages show about it are true. A new bank is
 * checked by running this file.
 */
import { describe, expect, it } from "vitest";

import { OPTION_COUNT, QUESTION_FORMATS, ROUND_SIZE } from "../plQuiz/quizRules";
import { HISTORY_QUESTION_COUNT } from "./bankInfo";
import { categoryCounts } from "./historyBank";
import { HISTORY_CATEGORIES } from "./historyRules";
import { loadHistoryBank } from "./loadHistoryBank";
import document from "./questions.json" with { type: "json" };

const bank = await loadHistoryBank();
const LANGUAGES = ["tr", "en"] as const;

const twice = (values: readonly string[]) => [
  ...new Set(values.filter((value, index) => values.indexOf(value) !== index)),
];

describe("the shipped history bank", () => {
  it("passes the reader with every question the file holds", () => {
    expect(bank.questions).toHaveLength(document.questions.length);
    expect(bank.questions.map((question) => question.id)).toEqual(
      document.questions.map((question) => question.id),
    );
  });

  it("is what the games page says it is: bankInfo.ts names its size", () => {
    expect(HISTORY_QUESTION_COUNT).toBe(bank.questions.length);
    expect(HISTORY_QUESTION_COUNT).toBe(400);
  });

  it("uses every id once, h0001 to h0400", () => {
    const ids = bank.questions.map((question) => question.id);
    expect(twice(ids)).toEqual([]);
    expect([...ids].sort()).toEqual(
      Array.from({ length: 400 }, (_, place) => `h${String(place + 1).padStart(4, "0")}`),
    );
  });

  it("files every question under a category the game knows", () => {
    expect([...new Set(document.questions.map((question) => question.category))].sort()).toEqual(
      [...HISTORY_CATEGORIES].sort(),
    );
  });

  it("holds in each category the figure its tile shows, and the tiles add up to the board", () => {
    // The category screen draws these counts; here they are held to the file, counted apart.
    const counts = categoryCounts(bank.questions);
    for (const category of HISTORY_CATEGORIES) {
      const inFile = document.questions.filter((question) => question.category === category);
      expect(counts[category], category).toBe(inFile.length);
      expect(counts[category], category).toBeGreaterThanOrEqual(ROUND_SIZE * 2);
    }
    expect(counts).toEqual({
      players: 75,
      matches: 65,
      champions: 71,
      managers: 64,
      transfers: 57,
      clubs: 68,
    });
    expect(Object.values(counts).reduce((sum, count) => sum + count, 0)).toBe(
      HISTORY_QUESTION_COUNT,
    );
  });

  // A riddle's question is the same words every time ("Kim bu oyuncu?"): its clues tell it apart.
  it.each(LANGUAGES)("asks every question once in %s", (language) => {
    const asked = bank.questions.map((question) =>
      [question[language].question.trim(), ...question[language].clues].join(" | "),
    );
    expect(twice(asked)).toEqual([]);
  });

  it("has no empty text, the options each format takes and one answer among them, in both languages", () => {
    const faults: string[] = [];
    for (const question of bank.questions) {
      expect(QUESTION_FORMATS).toContain(question.format);
      expect(HISTORY_CATEGORIES).toContain(question.category);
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
      if (question.tr.clues.length !== question.en.clues.length) {
        faults.push(`${question.id}: clues`);
      }
      if (
        !Number.isInteger(question.answer) ||
        !(question.answer >= 0 && question.answer < OPTION_COUNT[question.format])
      ) {
        faults.push(`${question.id}: answer`);
      }
    }
    expect(faults).toEqual([]);
  });

  it("carries nothing but its questions", () => {
    expect(Object.keys(document)).toEqual(["questions"]);
  });
});
