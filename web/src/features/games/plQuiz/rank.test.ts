import { describe, expect, it } from "vitest";

import { RANKS, rankOf } from "./rank";

describe("the title a score earns", () => {
  it.each([
    [0, "bench"],
    [3, "bench"],
    [4, "eleven"],
    [6, "eleven"],
    [7, "captain"],
    [8, "captain"],
    [9, "triple"],
    [10, "triple"],
  ] as const)("%i right is %s", (score, rank) => {
    expect(rankOf(score)).toBe(rank);
  });

  it("covers every score from 0 to 10 once, listed from the top", () => {
    const covered = RANKS.flatMap(({ from, to }) =>
      Array.from({ length: to - from + 1 }, (_, step) => from + step),
    );
    expect(covered.sort((a, b) => a - b)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(RANKS.map((rank) => rank.key)).toEqual(["triple", "captain", "eleven", "bench"]);
    for (const { key, from, to } of RANKS) {
      expect(rankOf(from)).toBe(key);
      expect(rankOf(to)).toBe(key);
    }
  });

  it("keeps a score outside the ladder on its nearest end", () => {
    expect(rankOf(-1)).toBe("bench");
    expect(rankOf(11)).toBe("triple");
  });
});
