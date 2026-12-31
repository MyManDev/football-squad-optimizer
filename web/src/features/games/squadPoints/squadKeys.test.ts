import { describe, expect, it } from "vitest";

import { keyAction } from "./squadKeys";

describe("the keyboard's part in a round", () => {
  it("takes Enter as the way on", () => {
    expect(keyAction("Enter")).toEqual({ type: "onward" });
  });

  it("moves the guess a point with the arrows and with minus and plus", () => {
    expect(keyAction("ArrowLeft")).toEqual({ type: "nudge", by: -1 });
    expect(keyAction("-")).toEqual({ type: "nudge", by: -1 });
    expect(keyAction("ArrowRight")).toEqual({ type: "nudge", by: 1 });
    expect(keyAction("+")).toEqual({ type: "nudge", by: 1 });
  });

  it("leaves every other key alone, the ones that scroll the page among them", () => {
    for (const key of ["ArrowUp", "ArrowDown", " ", "a", "1", "Escape", "Tab", "PageDown"]) {
      expect(keyAction(key)).toBeNull();
    }
  });
});
