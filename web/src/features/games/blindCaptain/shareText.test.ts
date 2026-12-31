import { describe, expect, it } from "vitest";

import { shareLine, SHARED_ADDRESS } from "./shareText";

describe("a round as a line to share", () => {
  it("writes the name, the score over the most, and a square a card", () => {
    expect(shareLine("Kör Kaptan", 46, 62, ["best", "near", "best", "miss", "best"])).toBe(
      `Kör Kaptan · 46/62 · 🟩🟨🟩⬜🟩\n${SHARED_ADDRESS}`,
    );
  });

  it("writes a score below nothing as it is", () => {
    expect(shareLine("Blind Captain", -2, 30, ["miss"])).toBe(
      `Blind Captain · -2/30 · ⬜\n${SHARED_ADDRESS}`,
    );
  });

  it("ends with the game's own address", () => {
    expect(SHARED_ADDRESS).toBe("squadopt.mymandev.com/games/blind-captain");
  });
});
