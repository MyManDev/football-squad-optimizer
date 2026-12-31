import { describe, expect, it } from "vitest";

import { candidateLetter, keyAction } from "./captainKeys";

describe("the keyboard's part in a round", () => {
  it("gives the armband on 1 to 3 and on A to C, in either case", () => {
    expect(keyAction("1")).toEqual({ type: "pick", candidate: 0 });
    expect(keyAction("3")).toEqual({ type: "pick", candidate: 2 });
    expect(keyAction("b")).toEqual({ type: "pick", candidate: 1 });
    expect(keyAction("C")).toEqual({ type: "pick", candidate: 2 });
  });

  it("goes on with Enter", () => {
    expect(keyAction("Enter")).toEqual({ type: "next" });
  });

  it("uses no other key", () => {
    for (const key of ["0", "4", "d", "x", " ", "Tab", "Escape", "ArrowDown", ""]) {
      expect(keyAction(key)).toBeNull();
    }
  });

  it("letters the candidates A, B and C", () => {
    expect([0, 1, 2].map(candidateLetter)).toEqual(["A", "B", "C"]);
  });
});
