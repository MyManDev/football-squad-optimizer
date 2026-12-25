import { describe, expect, it } from "vitest";

import { pressedOrder } from "./columnOrder";

describe("a pressed heading", () => {
  it("puts the highest of another figure first", () => {
    expect(pressedOrder({ column: "price", descending: false }, "expected")).toEqual({
      column: "expected",
      descending: true,
    });
  });

  it("turns the order of its own figure round, and back", () => {
    const turned = pressedOrder({ column: "price", descending: true }, "price");
    expect(turned).toEqual({ column: "price", descending: false });
    expect(pressedOrder(turned, "price")).toEqual({ column: "price", descending: true });
  });
});
