import { describe, expect, it } from "vitest";

import { sampleSquadBank } from "../../../testSupport/squadBank";
import { drawRound } from "./round";
import { ROUND_SIZE } from "./squadRules";

/** A repeatable random source: the same seed draws the same round. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

const bank = sampleSquadBank().squads;
const ids = (squads: readonly { id: string }[]) => squads.map((squad) => squad.id);

describe("drawing a round", () => {
  it("draws five squads, each once, from the bank", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawRound(bank, [], seeded(seed));
      expect(deal.squads).toHaveLength(ROUND_SIZE);
      expect(new Set(ids(deal.squads)).size).toBe(ROUND_SIZE);
      expect(deal.squads.every((squad) => bank.includes(squad))).toBe(true);
      expect(deal.seenBefore).toEqual([]);
    }
  });

  it("takes one squad a gameweek while the gameweeks last", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const weeks = drawRound(bank, [], seeded(seed)).squads.map((squad) => squad.gw);
      expect(new Set(weeks).size).toBe(ROUND_SIZE);
    }
  });

  it("fills from a gameweek already drawn when the unseen ones run short", () => {
    // Left unseen: both squads of gameweek 2 and one each of 3, 4 and 5.
    const deal = drawRound(bank, ["t5", "t6"], seeded(3));
    expect(ids(deal.squads).sort()).toEqual(["t1", "t2", "t3", "t4", "t7"]);
    expect(deal.seenBefore).toEqual(["t5", "t6"]);
  });

  it("leaves out the squads already seen", () => {
    for (let seed = 1; seed <= 20; seed += 1) {
      const deal = drawRound(bank, ["t3"], seeded(seed));
      expect(ids(deal.squads)).not.toContain("t3");
      expect(deal.seenBefore).toEqual(["t3"]);
    }
  });

  it("starts the bank over when fewer than a round's worth are unseen", () => {
    const deal = drawRound(bank, ["t1", "t2", "t3"], seeded(5));
    expect(deal.squads).toHaveLength(ROUND_SIZE);
    expect(deal.seenBefore).toEqual([]);
  });

  it("drops a seen id the bank no longer holds, and one kept twice", () => {
    const deal = drawRound(bank, ["gone", "t2", "t2"], seeded(7));
    expect(deal.seenBefore).toEqual(["t2"]);
    expect(ids(deal.squads)).not.toContain("t2");
  });

  it("draws differently from one seed to the next, and leaves the bank as it was", () => {
    const before = ids(bank);
    const draws = new Set<string>();
    for (let seed = 1; seed <= 20; seed += 1) {
      draws.add(ids(drawRound(bank, [], seeded(seed)).squads).join(","));
    }
    expect(draws.size).toBeGreaterThan(1);
    expect(ids(bank)).toEqual(before);
  });
});
