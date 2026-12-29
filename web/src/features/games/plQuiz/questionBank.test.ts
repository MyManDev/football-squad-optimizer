import { describe, expect, it } from "vitest";

import { sampleBank, sampleBankDocument } from "../../../testSupport/quizBank";
import { QuestionBankError, readQuestionBank } from "./questionBank";

/** The test document with one change made to it. */
function changed(change: (document: ReturnType<typeof sampleBankDocument>) => void) {
  const document = sampleBankDocument();
  change(document);
  return document;
}

const first = (document: ReturnType<typeof sampleBankDocument>, format: string) =>
  document.questions.find((question) => question.format === format) as {
    answer: number;
    tr: { question: string; clues?: string[]; options: string[] };
    en: { question: string; clues?: string[]; options: string[] };
  } & Record<string, unknown>;

describe("the question bank's reader", () => {
  it("reads a whole bank, every format, with clues only where a question lists them", () => {
    const bank = readQuestionBank(sampleBankDocument());
    expect(bank).toEqual(sampleBank());
    expect(bank.questions.map((question) => question.format).sort()).toEqual(
      ["choice", "odd_one_out", "true_false", "versus", "who"].flatMap((format) => [
        format,
        format,
      ]),
    );
    expect(bank.questions.find((question) => question.format === "who")!.tr.clues).toHaveLength(3);
    expect(bank.questions.find((question) => question.format === "choice")!.tr.clues).toEqual([]);
  });

  it("takes an empty clue list on a question that is not a who question", () => {
    const document = changed((bank) => {
      first(bank, "choice").tr.clues = [];
      first(bank, "choice").en.clues = [];
    });
    expect(readQuestionBank(document).questions).toHaveLength(10);
  });

  it.each([
    ["nothing", null, "not an object"],
    ["a list", [], "not an object"],
    ["no season", changed((bank) => delete bank.season), "season"],
    ["a gameweek that is none", changed((bank) => (bank.through_gameweek = 0)), "through_gameweek"],
    [
      "questions that are no list",
      changed((bank) => Object.assign(bank, { questions: {} })),
      "questions",
    ],
    ["fewer questions than a round", changed((bank) => bank.questions.pop()), "fewer than 10"],
    [
      "a question that is no object",
      changed((bank) => Object.assign(bank.questions, { 0: 7 })),
      "questions[0]",
    ],
    ["an empty id", changed((bank) => (bank.questions[0]!.id = " ")), "id"],
    [
      "an id used twice",
      changed((bank) => (bank.questions[1]!.id = bank.questions[0]!.id)),
      "used twice",
    ],
    ["an unknown format", changed((bank) => (bank.questions[0]!.format = "essay")), "format"],
    [
      "an unknown category",
      changed((bank) => (bank.questions[0]!.category = "weather")),
      "category",
    ],
    ["no keep_order", changed((bank) => delete bank.questions[0]!.keep_order), "keep_order"],
    ["an answer that is no number", changed((bank) => (bank.questions[0]!.answer = "2")), "answer"],
    ["an answer that is not whole", changed((bank) => (bank.questions[0]!.answer = 1.5)), "answer"],
    ["an answer below the options", changed((bank) => (bank.questions[0]!.answer = -1)), "answer"],
    [
      "an answer past four options",
      changed((bank) => (first(bank, "choice").answer = 4)),
      "answer",
    ],
    [
      "an answer past two options",
      changed((bank) => (first(bank, "true_false").answer = 2)),
      "answer",
    ],
    ["a language left out", changed((bank) => delete bank.questions[0]!.en), "en is missing"],
    [
      "an empty question",
      changed((bank) => (first(bank, "choice").tr.question = "")),
      "tr.question",
    ],
    [
      "an empty option",
      changed((bank) => (first(bank, "choice").en.options[2] = "  ")),
      "en.options",
    ],
    [
      "an option said twice",
      changed((bank) => (first(bank, "choice").tr.options[1] = "11")),
      "repeats",
    ],
    [
      "three options for a choice",
      changed((bank) => first(bank, "choice").tr.options.pop()),
      "choice takes 4",
    ],
    [
      "four options in one language only",
      changed((bank) => first(bank, "who").en.options.pop()),
      "who takes 4",
    ],
    [
      "three options for a true or false",
      changed((bank) => first(bank, "true_false").tr.options.push("Belki")),
      "true_false takes 2",
    ],
    [
      "three options for a versus",
      changed((bank) => first(bank, "versus").en.options.push("Both")),
      "versus takes 2",
    ],
    [
      "five options for an odd one out",
      changed((bank) => first(bank, "odd_one_out").tr.options.push("Beş")),
      "odd_one_out takes 4",
    ],
    [
      "a who question without clues",
      changed((bank) => delete first(bank, "who").tr.clues),
      "clues",
    ],
    [
      "clues on another format",
      changed((bank) => (first(bank, "choice").tr.clues = ["Bir ipucu"])),
      "only for a who",
    ],
    [
      "clues that differ in number",
      changed((bank) => first(bank, "who").en.clues!.pop()),
      "different numbers of clues",
    ],
    ["an empty clue", changed((bank) => (first(bank, "who").tr.clues![0] = "")), "clues"],
  ])("refuses %s", (_what, document, fault) => {
    expect(() => readQuestionBank(document)).toThrow(QuestionBankError);
    expect(() => readQuestionBank(document)).toThrow(fault);
  });
});
