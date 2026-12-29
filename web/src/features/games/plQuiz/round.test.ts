import { describe, expect, it } from "vitest";

import { sampleBank } from "../../../testSupport/quizBank";
import type { Question } from "./questionBank";
import { QUESTION_FORMATS, ROUND_SIZE, type QuestionFormat } from "./quizRules";
import { drawRound, showQuestion, shuffled } from "./round";

/** A repeatable random source (mulberry32), so a failing draw can be run again. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}

/** A bank of `count` questions whose formats cycle through `formats`. */
function bankOf(count: number, formats: readonly QuestionFormat[] = ["choice"]): Question[] {
  const samples = sampleBank().questions;
  return Array.from({ length: count }, (_, index) => {
    const format = formats[index % formats.length]!;
    const sample = samples.find((question) => question.format === format)!;
    return { ...sample, id: `b${String(index + 1).padStart(3, "0")}` };
  });
}

const ids = (questions: readonly { id: string }[]) => questions.map((question) => question.id);

describe("shuffling", () => {
  it("keeps every item once and leaves the list handed in as it was", () => {
    const items = [1, 2, 3, 4, 5, 6];
    for (let seed = 1; seed <= 20; seed += 1) {
      expect(shuffled(items, seeded(seed)).sort()).toEqual([1, 2, 3, 4, 5, 6]);
    }
    expect(items).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it("stays inside the list when the source answers its two ends", () => {
    expect(shuffled([1, 2, 3], () => 0).sort()).toEqual([1, 2, 3]);
    expect(shuffled([1, 2, 3], () => 1).sort()).toEqual([1, 2, 3]);
  });
});

describe("drawing a round", () => {
  it("asks a round's worth of questions, none of them twice", () => {
    const bank = bankOf(60);
    for (let seed = 1; seed <= 50; seed += 1) {
      const { questions } = drawRound(bank, [], seeded(seed));
      expect(questions).toHaveLength(ROUND_SIZE);
      expect(new Set(ids(questions)).size).toBe(ROUND_SIZE);
    }
  });

  it("never asks a question already seen while a round's worth is unseen", () => {
    const bank = bankOf(35);
    const seen = ids(bank).slice(0, 25);
    for (let seed = 1; seed <= 50; seed += 1) {
      const deal = drawRound(bank, seen, seeded(seed));
      expect(ids(deal.questions).sort()).toEqual(ids(bank).slice(25));
      expect(deal.seenBefore).toEqual(seen);
    }
  });

  it("goes through the whole bank before any question comes again", () => {
    const bank = bankOf(40);
    const random = seeded(7);
    let seen: string[] = [];
    for (let round = 0; round < 4; round += 1) {
      const deal = drawRound(bank, seen, random);
      expect(deal.seenBefore).toEqual(seen);
      seen = [...deal.seenBefore, ...ids(deal.questions)];
    }
    expect([...seen].sort()).toEqual(ids(bank));
  });

  it("starts over when fewer than a round's worth are left unseen", () => {
    const bank = bankOf(25);
    const deal = drawRound(bank, ids(bank).slice(0, 16), seeded(3));
    expect(deal.seenBefore).toEqual([]);
    expect(deal.questions).toHaveLength(ROUND_SIZE);
    expect(new Set(ids(deal.questions)).size).toBe(ROUND_SIZE);
  });

  it("drops a seen id the bank no longer holds, and one kept twice", () => {
    const bank = bankOf(30);
    const deal = drawRound(bank, ["gone", "b001", "b001", "also-gone"], seeded(5));
    expect(deal.seenBefore).toEqual(["b001"]);
    expect(ids(deal.questions)).not.toContain("b001");
  });

  it("mixes the formats: one of each that has unseen questions, in every round", () => {
    // A bank where four formats are rare: one question in ten of each.
    const formats: QuestionFormat[] = [
      ...Array.from({ length: 6 }, () => "choice" as const),
      "true_false",
      "versus",
      "who",
      "odd_one_out",
    ];
    const bank = bankOf(200, formats);
    for (let seed = 1; seed <= 50; seed += 1) {
      const { questions } = drawRound(bank, [], seeded(seed));
      expect(new Set(questions.map((question) => question.format))).toEqual(
        new Set(QUESTION_FORMATS),
      );
    }
  });

  it("fills a round from the formats that are left when some have run out", () => {
    const bank = bankOf(30, ["choice", "who"]);
    const { questions } = drawRound(bank, [], seeded(11));
    expect(questions).toHaveLength(ROUND_SIZE);
    expect(new Set(questions.map((question) => question.format))).toEqual(
      new Set(["choice", "who"]),
    );
  });

  it("does not put the formats in the same places every round", () => {
    const bank = bankOf(200, [...QUESTION_FORMATS]);
    const orders = new Set(
      Array.from({ length: 20 }, (_, seed) =>
        drawRound(bank, [], seeded(seed + 1))
          .questions.map((question) => question.format)
          .join(","),
      ),
    );
    expect(orders.size).toBeGreaterThan(10);
  });
});

describe("showing a question", () => {
  const byId = (id: string) => sampleBank().questions.find((question) => question.id === id)!;

  it("shuffles the options the same way in both languages and follows the answer", () => {
    const question = byId("t02");
    const orders = new Set<string>();
    for (let seed = 1; seed <= 40; seed += 1) {
      const shown = showQuestion(question, seeded(seed));
      expect([...shown.tr.options].sort()).toEqual([...question.tr.options].sort());
      expect(shown.tr.options[shown.answer]).toBe(question.tr.options[question.answer]);
      expect(shown.en.options[shown.answer]).toBe(question.en.options[question.answer]);
      // Each place holds the same option in both languages.
      expect(shown.tr.options.map((option) => question.tr.options.indexOf(option))).toEqual(
        shown.en.options.map((option) => question.en.options.indexOf(option)),
      );
      orders.add(shown.tr.options.join("|"));
    }
    expect(orders.size).toBeGreaterThan(5);
  });

  it("keeps the written order of a question that asks for it", () => {
    const question = byId("t01");
    expect(question.keep_order).toBe(true);
    for (let seed = 1; seed <= 20; seed += 1) {
      const shown = showQuestion(question, seeded(seed));
      expect(shown.tr.options).toEqual(["11", "13", "15", "17"]);
      expect(shown.answer).toBe(question.answer);
    }
  });

  it.each(["t03", "t04", "t05", "t06"])("keeps the two options of %s as written", (id) => {
    const question = byId(id);
    expect(question.keep_order).toBe(false);
    for (let seed = 1; seed <= 20; seed += 1) {
      const shown = showQuestion(question, seeded(seed));
      expect(shown.tr.options).toEqual(question.tr.options);
      expect(shown.en.options).toEqual(question.en.options);
      expect(shown.answer).toBe(question.answer);
    }
  });

  it("carries the clues of a who question as written", () => {
    const question = byId("t07");
    const shown = showQuestion(question, seeded(2));
    expect(shown.tr.clues).toEqual(question.tr.clues);
    expect(shown.en.clues).toEqual(question.en.clues);
    expect(shown).toMatchObject({ id: "t07", format: "who", category: "players" });
  });
});
