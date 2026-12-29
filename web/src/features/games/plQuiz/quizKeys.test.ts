import { describe, expect, it } from "vitest";

import { keyAction, optionLetter } from "./quizKeys";

describe("the quiz's keys", () => {
  it.each([
    ["1", 0],
    ["2", 1],
    ["3", 2],
    ["4", 3],
    ["a", 0],
    ["B", 1],
    ["c", 2],
    ["D", 3],
  ])("%s picks option %i", (key, option) => {
    expect(keyAction(key)).toEqual({ type: "pick", option });
  });

  it("goes on with Enter", () => {
    expect(keyAction("Enter")).toEqual({ type: "next" });
  });

  it.each(["0", "5", "e", "ı", " ", "Tab", "Escape", "ArrowDown", "F1", ""])(
    "leaves %j alone",
    (key) => {
      expect(keyAction(key)).toBeNull();
    },
  );

  it("prints the letters the keys answer to", () => {
    expect([0, 1, 2, 3].map(optionLetter)).toEqual(["A", "B", "C", "D"]);
  });
});
