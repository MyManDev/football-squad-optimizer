import { describe, expect, it } from "vitest";

import { sampleCard } from "../../../testSupport/captainCards";
import { bestPoints, captainPoints, formPick, isBest, roundTotals, verdictOf } from "./scoring";

const t1 = sampleCard("t1");
const t2 = sampleCard("t2");
const t3 = sampleCard("t3");
const t4 = sampleCard("t4");
const t5 = sampleCard("t5");

describe("the armband's points", () => {
  it("doubles what the candidate scored that gameweek", () => {
    expect(t1.candidates.map(captainPoints)).toEqual([26, 24, 4]);
  });

  it("doubles a score below nothing too", () => {
    expect(captainPoints(t4.candidates[0]!)).toBe(-2);
  });
});

describe("the best pick of a card", () => {
  it("is the candidate with the most points", () => {
    expect(bestPoints(t1)).toBe(26);
    expect([0, 1, 2].map((place) => isBest(t1, place))).toEqual([true, false, false]);
  });

  it("is both of two who are level at the top", () => {
    expect(bestPoints(t2)).toBe(12);
    expect([0, 1, 2].map((place) => isBest(t2, place))).toEqual([true, true, false]);
  });

  it("is nobody for a place the card does not have", () => {
    expect(isBest(t1, 3)).toBe(false);
  });
});

describe("the pick recent form alone makes", () => {
  it("is the highest sum of the four gameweeks before", () => {
    expect(formPick(t1)).toBe(1);
    expect(formPick(t2)).toBe(2);
    expect(formPick(t5)).toBe(1);
  });

  it("is the first listed of two who are level", () => {
    // A and C both sum to 28.
    expect(formPick(t3)).toBe(0);
  });
});

describe("how a pick stands", () => {
  it("is best when it matched the most the card offered", () => {
    expect(verdictOf(t1, 0)).toBe("best");
    expect(verdictOf(t2, 0)).toBe("best");
    expect(verdictOf(t2, 1)).toBe("best");
  });

  it("is near within two captain's points of the best", () => {
    expect(verdictOf(t1, 1)).toBe("near");
    expect(verdictOf(t4, 2)).toBe("near");
    expect(verdictOf(t5, 1)).toBe("near");
  });

  it("is a miss from three captain's points behind", () => {
    expect(verdictOf(t1, 2)).toBe("miss");
    expect(verdictOf(t3, 2)).toBe("miss");
    expect(verdictOf(t4, 0)).toBe("miss");
  });
});

describe("a round's totals", () => {
  it("adds the picks, the best picks and the form picks", () => {
    // Picks: t1 B (24), t2 C (2), t3 B (18), t4 A (-2), t5 A (16).
    const totals = roundTotals([t1, t2, t3, t4, t5], [1, 2, 1, 0, 0]);
    expect(totals).toEqual({
      total: 24 + 2 + 18 - 2 + 16,
      perfect: 26 + 12 + 18 + 6 + 16,
      // Form picks: t1 B (24), t2 C (2), t3 A (4), t4 B (6), t5 B (14).
      form: 24 + 2 + 4 + 6 + 14,
    });
  });

  it("counts only the cards picked so far", () => {
    expect(roundTotals([t1, t2, t3], [0])).toEqual({ total: 26, perfect: 26, form: 24 });
    expect(roundTotals([t1, t2, t3], [])).toEqual({ total: 0, perfect: 0, form: 0 });
  });
});
