import { describe, expect, it } from "vitest";

import { sampleSquad, sampleSquadBank, SAMPLE_TOTALS } from "../../../testSupport/squadBank";
import {
  clampGuess,
  earnedFor,
  isTopScorer,
  meterPlace,
  missOf,
  roundTotals,
  rungOf,
  shownPoints,
  squadTotal,
  verdictFor,
} from "./scoring";
import { BEST_SCORE, ROUND_BEST, ROUND_SIZE } from "./squadRules";

describe("what a squad scored", () => {
  it("is the eleven's points with the captain's doubled", () => {
    for (const squad of sampleSquadBank().squads) {
      expect(squadTotal(squad), squad.id).toBe(SAMPLE_TOTALS[squad.id]);
    }
  });

  it("shows the captain's points doubled and every other player's as they are", () => {
    const squad = sampleSquad("t1");
    expect(squad.players[squad.captain]!.points).toBe(5);
    expect(shownPoints(squad, squad.captain)).toBe(10);
    expect(shownPoints(squad, 0)).toBe(2);
    expect(shownPoints(squad, 4)).toBe(7);
  });

  it("counts a player below nothing as he scored", () => {
    const squad = sampleSquad("t3");
    expect(shownPoints(squad, 6)).toBe(-1);
    expect(squadTotal(squad)).toBe(21);
  });

  it("marks the squad's most, and both where two are level", () => {
    const one = sampleSquad("t1");
    expect(one.players.map((_, place) => isTopScorer(one, place)).filter(Boolean)).toHaveLength(1);
    expect(isTopScorer(one, one.captain)).toBe(true);
    const level = sampleSquad("t5");
    const top = level.players.flatMap((_, place) => (isTopScorer(level, place) ? [place] : []));
    expect(top).toEqual([1, 3]);
  });
});

describe("what a guess is worth", () => {
  it("earns 10 exact, 8 within 3, 5 within 6, 2 within 10, and nothing beyond", () => {
    const earned = Array.from({ length: 13 }, (_, miss) => earnedFor(miss));
    expect(earned).toEqual([10, 8, 8, 8, 5, 5, 5, 2, 2, 2, 2, 0, 0]);
    expect(earnedFor(60)).toBe(0);
    expect(BEST_SCORE).toBe(10);
    expect(ROUND_BEST).toBe(50);
    expect(ROUND_SIZE).toBe(5);
  });

  it("names the rung a miss reaches, and none beyond the last", () => {
    expect([0, 1, 3, 4, 6, 7, 10, 11].map(rungOf)).toEqual([0, 1, 1, 2, 2, 3, 3, null]);
  });

  it("misses by the distance to the total, over or under", () => {
    const squad = sampleSquad("t2");
    expect(missOf(squad, 64)).toBe(0);
    expect(missOf(squad, 56)).toBe(8);
    expect(missOf(squad, 72)).toBe(8);
  });

  it("is close within 3 points, near within 10, far beyond", () => {
    const verdicts = [0, 3, 4, 10, 11, 40].map(verdictFor);
    expect(verdicts).toEqual(["close", "close", "near", "near", "far", "far"]);
  });

  it("keeps a guess a whole number inside the slider", () => {
    expect([19, 20, 64.4, 120, 121, Number.NaN].map(clampGuess)).toEqual([
      20, 20, 64, 120, 120, 20,
    ]);
  });
});

describe("the closeness meter", () => {
  it("puts an exact guess at the right end and a far one at the left", () => {
    expect(meterPlace(0)).toBeCloseTo(0.97);
    expect(meterPlace(30)).toBeCloseTo(0.03);
    expect(meterPlace(95)).toBeCloseTo(0.03);
  });

  it("changes colour where the score changes: at 3, 6 and 10 points", () => {
    expect(meterPlace(3)).toBeCloseTo(0.88);
    expect(meterPlace(6)).toBeCloseTo(0.62);
    expect(meterPlace(10)).toBeCloseTo(0.25);
  });

  it("moves left as the miss grows", () => {
    const places = Array.from({ length: 31 }, (_, miss) => meterPlace(miss));
    for (let miss = 1; miss < places.length; miss += 1) {
      expect(places[miss]).toBeLessThan(places[miss - 1]!);
    }
  });
});

describe("a round's sums", () => {
  const squads = ["t1", "t2", "t3", "t4", "t5"].map(sampleSquad);

  it("are nothing before the first guess", () => {
    expect(roundTotals(squads, [])).toEqual({ total: 0, best: 50, averageMiss: 0 });
  });

  it("add the points earned and average the misses of the guesses made", () => {
    // Misses 0, 3, 6, 10 and 20 earn 10, 8, 5, 2 and nothing.
    const guesses = [44, 67, 27, 97, 73];
    expect(roundTotals(squads, guesses)).toEqual({ total: 25, best: 50, averageMiss: 7.8 });
    expect(roundTotals(squads, guesses.slice(0, 2))).toEqual({
      total: 18,
      best: 50,
      averageMiss: 1.5,
    });
  });

  it("reach the most a round can bring with five exact guesses", () => {
    const exact = squads.map(squadTotal);
    expect(roundTotals(squads, exact)).toEqual({ total: 50, best: 50, averageMiss: 0 });
  });
});
