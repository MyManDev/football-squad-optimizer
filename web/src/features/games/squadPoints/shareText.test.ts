import { describe, expect, it } from "vitest";

import { shareLine, SHARED_ADDRESS } from "./shareText";

describe("a round as a line to share", () => {
  it("writes the name, the score over the most, and a square a squad", () => {
    expect(shareLine("Kaç Puan?", 31, 50, ["close", "near", "close", "far", "near"])).toBe(
      `Kaç Puan? · 31/50 · 🟩🟨🟩🟥🟨\n${SHARED_ADDRESS}`,
    );
  });

  it("writes a round that earned nothing as it is", () => {
    expect(shareLine("How Many Points?", 0, 50, ["far", "far", "far", "far", "far"])).toBe(
      `How Many Points? · 0/50 · 🟥🟥🟥🟥🟥\n${SHARED_ADDRESS}`,
    );
  });

  it("ends with the game's own address on a line of its own", () => {
    expect(SHARED_ADDRESS).toBe("squadopt.mymandev.com/games/how-many-points");
    expect(shareLine("Kaç Puan?", 50, 50, ["close"]).split("\n")).toEqual([
      "Kaç Puan? · 50/50 · 🟩",
      SHARED_ADDRESS,
    ]);
  });
});
