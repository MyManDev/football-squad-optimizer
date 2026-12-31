import { describe, expect, it } from "vitest";

import {
  SAMPLE_PER_CATEGORY,
  sampleHistoryBank,
  sampleHistoryDocument,
} from "../../../testSupport/historyBank";
import { sampleBankDocument } from "../../../testSupport/quizBank";
import { QuestionBankError } from "../plQuiz/questionBank";
import { categoryCounts, readHistoryBank } from "./historyBank";
import { HISTORY_CATEGORIES } from "./historyRules";

/** The test document with one change made to it. */
function changed(change: (document: ReturnType<typeof sampleHistoryDocument>) => void) {
  const document = sampleHistoryDocument();
  change(document);
  return document;
}

describe("the history bank's reader", () => {
  it("reads a whole bank, every category and format, with clues only on a who question", () => {
    const bank = readHistoryBank(sampleHistoryDocument());
    expect(bank).toEqual(sampleHistoryBank());
    expect(new Set(bank.questions.map((question) => question.category))).toEqual(
      new Set(HISTORY_CATEGORIES),
    );
    for (const question of bank.questions) {
      expect(question.tr.clues.length > 0).toBe(question.format === "who");
    }
  });

  it("leaves whatever else the document's header carries unread", () => {
    const document = changed((bank) =>
      Object.assign(bank, { season: "1992-93 to 2025-26", through_gameweek: 38 }),
    );
    expect(readHistoryBank(document)).toEqual(sampleHistoryBank());
  });

  it("counts the questions of each category", () => {
    expect(categoryCounts(sampleHistoryBank().questions)).toEqual({
      players: SAMPLE_PER_CATEGORY,
      matches: SAMPLE_PER_CATEGORY,
      champions: SAMPLE_PER_CATEGORY,
      managers: SAMPLE_PER_CATEGORY,
      transfers: SAMPLE_PER_CATEGORY,
      clubs: SAMPLE_PER_CATEGORY,
    });
    expect(categoryCounts([])).toEqual({
      players: 0,
      matches: 0,
      champions: 0,
      managers: 0,
      transfers: 0,
      clubs: 0,
    });
  });

  it.each([
    ["nothing", null, "not an object"],
    ["a list", [], "not an object"],
    [
      "questions that are no list",
      changed((bank) => Object.assign(bank, { questions: {} })),
      "questions",
    ],
    [
      "a category that is the quiz's and not this game's",
      changed((bank) => (bank.questions[0]!.category = "goals")),
      "category",
    ],
    [
      "a category nobody knows",
      changed((bank) => (bank.questions[3]!.category = "weather")),
      "category",
    ],
    [
      "an id used twice",
      changed((bank) => (bank.questions[1]!.id = bank.questions[0]!.id)),
      "used twice",
    ],
    ["an unknown format", changed((bank) => (bank.questions[0]!.format = "essay")), "format"],
    ["an answer past its options", changed((bank) => (bank.questions[0]!.answer = 4)), "answer"],
    ["a language left out", changed((bank) => delete bank.questions[0]!.en), "en is missing"],
    [
      "a category with fewer questions than a round",
      changed((bank) => {
        bank.questions = bank.questions.filter(
          (question, place) => question.category !== "transfers" || place % 2 === 0,
        );
      }),
      "transfers holds fewer than 10",
    ],
    [
      "a category with no question at all",
      changed((bank) => {
        bank.questions = bank.questions.filter((question) => question.category !== "clubs");
      }),
      "clubs holds fewer than 10",
    ],
  ])("refuses %s", (_what, document, fault) => {
    expect(() => readHistoryBank(document)).toThrow(QuestionBankError);
    expect(() => readHistoryBank(document)).toThrow(fault);
  });

  it("refuses the quiz's own bank, whose categories are not this game's", () => {
    expect(() => readHistoryBank(sampleBankDocument())).toThrow("unknown category");
  });
});
