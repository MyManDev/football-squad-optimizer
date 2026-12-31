import { describe, expect, it } from "vitest";

import { sampleCardBank } from "../../../testSupport/captainCards";
import { ROUND_SIZE } from "./captainRules";
import { drawRound } from "./round";

/** A repeatable random source: the same seed draws the same round. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

const bank = sampleCardBank().cards;
const ids = (cards: readonly { id: string }[]) => cards.map((card) => card.id);

describe("drawing a round", () => {
  it("draws five cards, each once, from the bank", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawRound(bank, [], seeded(seed));
      expect(deal.cards).toHaveLength(ROUND_SIZE);
      expect(new Set(ids(deal.cards)).size).toBe(ROUND_SIZE);
      expect(deal.cards.every((card) => bank.includes(card))).toBe(true);
      expect(deal.seenBefore).toEqual([]);
    }
  });

  it("takes one card a gameweek while the gameweeks last", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const weeks = drawRound(bank, [], seeded(seed)).cards.map((card) => card.gw);
      expect(new Set(weeks).size).toBe(ROUND_SIZE);
    }
  });

  it("fills from a gameweek already drawn when the unseen ones run short", () => {
    // Left unseen: both cards of gameweek 5 and one each of 6, 7 and 8.
    const deal = drawRound(bank, ["t5", "t6"], seeded(3));
    expect(ids(deal.cards).sort()).toEqual(["t1", "t2", "t3", "t4", "t7"]);
    expect(deal.seenBefore).toEqual(["t5", "t6"]);
  });

  it("leaves out the cards already seen", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawRound(bank, ["t3"], seeded(seed));
      expect(ids(deal.cards)).not.toContain("t3");
      expect(deal.seenBefore).toEqual(["t3"]);
    }
  });

  it("starts the bank over when fewer than a round's worth are unseen", () => {
    const deal = drawRound(bank, ["t1", "t2", "t3"], seeded(5));
    expect(deal.cards).toHaveLength(ROUND_SIZE);
    expect(deal.seenBefore).toEqual([]);
  });

  it("drops a seen id the bank no longer holds, and one kept twice", () => {
    const deal = drawRound(bank, ["gone", "t2", "t2"], seeded(7));
    expect(deal.seenBefore).toEqual(["t2"]);
    expect(ids(deal.cards)).not.toContain("t2");
  });

  it("draws the same round from the same random source, and another from another", () => {
    expect(ids(drawRound(bank, [], seeded(11)).cards)).toEqual(
      ids(drawRound(bank, [], seeded(11)).cards),
    );
    const rounds = new Set(
      Array.from({ length: 20 }, (_, seed) =>
        ids(drawRound(bank, [], seeded(seed + 1)).cards).join(),
      ),
    );
    expect(rounds.size).toBeGreaterThan(1);
  });

  it("shows a card's candidates in the order the bank lists them", () => {
    const deal = drawRound(bank, [], seeded(2));
    for (const card of deal.cards) {
      expect(card.candidates).toEqual(bank.find((held) => held.id === card.id)!.candidates);
    }
  });
});
