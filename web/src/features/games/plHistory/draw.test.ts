import { describe, expect, it } from "vitest";

import { sampleHistoryBank } from "../../../testSupport/historyBank";
import { QUESTION_FORMATS, ROUND_SIZE } from "../plQuiz/quizRules";
import { drawCategory, drawHistoryRound, drawMixed, mixedShares } from "./draw";
import { HISTORY_CATEGORIES, MIXED, type HistoryCategory } from "./historyRules";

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

const ids = (questions: readonly { id: string }[]) => questions.map((question) => question.id);
const idsOf = (bank: ReturnType<typeof sampleHistoryBank>, category: HistoryCategory) =>
  ids(bank.questions.filter((question) => question.category === category));
/** How many of a round's questions each category gave. */
const shares = (questions: readonly { category: HistoryCategory }[]) =>
  HISTORY_CATEGORIES.map(
    (category) => questions.filter((question) => question.category === category).length,
  );

describe("a round of one category", () => {
  it.each(HISTORY_CATEGORIES)("asks ten questions of %s, none of them twice", (category) => {
    const { questions } = sampleHistoryBank(30);
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawCategory(questions, category, [], seeded(seed));
      expect(deal.questions).toHaveLength(ROUND_SIZE);
      expect(new Set(ids(deal.questions)).size).toBe(ROUND_SIZE);
      expect(new Set(deal.questions.map((question) => question.category))).toEqual(
        new Set([category]),
      );
      expect(deal.seenBefore).toEqual([]);
    }
  });

  it("never asks a question already seen while a round's worth is unseen", () => {
    const bank = sampleHistoryBank(25);
    const managers = idsOf(bank, "managers");
    const seen = managers.slice(0, 15);
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawCategory(bank.questions, "managers", seen, seeded(seed));
      expect(ids(deal.questions).sort()).toEqual(managers.slice(15));
      expect(deal.seenBefore).toEqual(seen);
    }
  });

  it("goes through the whole category before any of its questions comes again", () => {
    const bank = sampleHistoryBank(30);
    const random = seeded(7);
    let seen: string[] = [];
    for (let round = 0; round < 3; round += 1) {
      const deal = drawCategory(bank.questions, "clubs", seen, random);
      expect(deal.seenBefore).toEqual(seen);
      seen = [...deal.seenBefore, ...ids(deal.questions)];
    }
    expect([...seen].sort()).toEqual(idsOf(bank, "clubs"));
  });

  it("starts that category over when it runs short, and keeps what the others have seen", () => {
    const bank = sampleHistoryBank(25);
    const players = idsOf(bank, "players").slice(0, 7);
    const matches = idsOf(bank, "matches").slice(0, 16);
    const clubs = idsOf(bank, "clubs").slice(0, 3);
    const deal = drawCategory(
      bank.questions,
      "matches",
      [...players, ...matches, ...clubs],
      seeded(3),
    );
    expect(deal.seenBefore).toEqual([...players, ...clubs]);
    expect(deal.questions).toHaveLength(ROUND_SIZE);
    expect(new Set(deal.questions.map((question) => question.category))).toEqual(
      new Set(["matches"]),
    );
  });

  it("keeps the seen ids in the order they were kept, across categories", () => {
    const bank = sampleHistoryBank(30);
    const seen = [
      idsOf(bank, "clubs")[0]!,
      idsOf(bank, "players")[0]!,
      idsOf(bank, "clubs")[1]!,
      idsOf(bank, "players")[1]!,
    ];
    const deal = drawCategory(bank.questions, "players", seen, seeded(9));
    expect(deal.seenBefore).toEqual(seen);
    expect(ids(deal.questions)).not.toContain(seen[1]);
    expect(ids(deal.questions)).not.toContain(seen[3]);
  });

  it("drops a seen id the bank no longer holds, and one kept twice", () => {
    const bank = sampleHistoryBank(30);
    const [first] = idsOf(bank, "transfers");
    const deal = drawCategory(
      bank.questions,
      "transfers",
      ["gone", first!, first!, "also-gone"],
      seeded(5),
    );
    expect(deal.seenBefore).toEqual([first]);
    expect(ids(deal.questions)).not.toContain(first);
  });

  it("mixes the formats as a round of the quiz does", () => {
    const { questions } = sampleHistoryBank(30);
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawCategory(questions, "champions", [], seeded(seed));
      expect(new Set(deal.questions.map((question) => question.format))).toEqual(
        new Set(QUESTION_FORMATS),
      );
    }
  });
});

describe("a mixed round", () => {
  it("gives every category a share, ten in all, the shares as even as ten divides", () => {
    for (let seed = 1; seed <= 30; seed += 1) {
      const given = mixedShares(seeded(seed));
      expect(given.map(([category]) => category).sort()).toEqual([...HISTORY_CATEGORIES].sort());
      expect(given.map(([, share]) => share).sort()).toEqual([1, 1, 2, 2, 2, 2]);
    }
  });

  it("asks ten questions, none twice, one or two from each of the six categories", () => {
    const { questions } = sampleHistoryBank();
    for (let seed = 1; seed <= 50; seed += 1) {
      const deal = drawMixed(questions, [], seeded(seed));
      expect(deal.questions).toHaveLength(ROUND_SIZE);
      expect(new Set(ids(deal.questions)).size).toBe(ROUND_SIZE);
      expect(shares(deal.questions).sort()).toEqual([1, 1, 2, 2, 2, 2]);
      expect(deal.seenBefore).toEqual([]);
    }
  });

  it("does not give the same categories the larger share every round", () => {
    const { questions } = sampleHistoryBank();
    const given = new Set(
      Array.from({ length: 30 }, (_, seed) =>
        shares(drawMixed(questions, [], seeded(seed + 1)).questions).join(""),
      ),
    );
    expect(given.size).toBeGreaterThan(5);
  });

  it("does not put the categories in the same places every round", () => {
    const { questions } = sampleHistoryBank();
    const orders = new Set(
      Array.from({ length: 20 }, (_, seed) =>
        drawMixed(questions, [], seeded(seed + 1))
          .questions.map((question) => question.category)
          .join(","),
      ),
    );
    expect(orders.size).toBeGreaterThan(10);
  });

  it("never asks a question already seen while each category has its share unseen", () => {
    const bank = sampleHistoryBank();
    // All but two of every category are seen: a share is never more than two.
    const seen = HISTORY_CATEGORIES.flatMap((category) => idsOf(bank, category).slice(2));
    for (let seed = 1; seed <= 30; seed += 1) {
      const deal = drawMixed(bank.questions, seen, seeded(seed));
      expect(ids(deal.questions).filter((id) => seen.includes(id))).toEqual([]);
      expect(deal.seenBefore).toEqual(seen);
      expect(deal.questions).toHaveLength(ROUND_SIZE);
    }
  });

  it("starts over only the category that has too few unseen for its share", () => {
    const bank = sampleHistoryBank();
    const clubs = idsOf(bank, "clubs");
    const players = idsOf(bank, "players").slice(0, 5);
    for (let seed = 1; seed <= 30; seed += 1) {
      const deal = drawMixed(bank.questions, [...players, ...clubs], seeded(seed));
      expect(deal.seenBefore).toEqual(players);
      expect(ids(deal.questions).filter((id) => players.includes(id))).toEqual([]);
      expect(shares(deal.questions).sort()).toEqual([1, 1, 2, 2, 2, 2]);
    }
  });

  it("shows every format the bank has, in every round", () => {
    const { questions } = sampleHistoryBank();
    for (let seed = 1; seed <= 50; seed += 1) {
      const deal = drawMixed(questions, [], seeded(seed));
      expect(new Set(deal.questions.map((question) => question.format))).toEqual(
        new Set(QUESTION_FORMATS),
      );
    }
  });

  it("goes round after round without a repeat until a category has been through", () => {
    const bank = sampleHistoryBank(30);
    const random = seeded(11);
    let seen: string[] = [];
    // Fifteen rounds take at most two of a category each: thirty are never run out.
    for (let round = 0; round < 15; round += 1) {
      const deal = drawMixed(bank.questions, seen, random);
      expect(deal.seenBefore).toEqual(seen);
      expect(ids(deal.questions).filter((id) => seen.includes(id))).toEqual([]);
      seen = [...seen, ...ids(deal.questions)];
    }
    expect(new Set(seen).size).toBe(150);
  });
});

describe("a round of what was picked", () => {
  it("is the category's own for a category, and a mixed one for the mixed pick", () => {
    const { questions } = sampleHistoryBank();
    const one = drawHistoryRound(questions, "transfers", [], seeded(1));
    expect(shares(one.questions)).toEqual([0, 0, 0, 0, 10, 0]);
    const all = drawHistoryRound(questions, MIXED, [], seeded(1));
    expect(shares(all.questions).sort()).toEqual([1, 1, 2, 2, 2, 2]);
  });

  it("shows each question as the quiz does: its options placed, the answer following", () => {
    const bank = sampleHistoryBank();
    for (const pick of ["players", MIXED] as const) {
      for (const shown of drawHistoryRound(bank.questions, pick, [], seeded(4)).questions) {
        const written = bank.questions.find((question) => question.id === shown.id)!;
        expect([...shown.tr.options].sort()).toEqual([...written.tr.options].sort());
        expect(shown.tr.options[shown.answer]).toBe(written.tr.options[written.answer]);
        expect(shown.en.options[shown.answer]).toBe(written.en.options[written.answer]);
      }
    }
  });
});
