/**
 * The shared tap target (WCAG 2.2, 2.5.8): a link standing on its own is at least 24 px
 * tall without moving its text. The rule lives once in tokens.css and weighs nothing, so a
 * component's own larger area wins over it.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const TOKENS = readFileSync(join(__dirname, "tokens.css"), "utf-8");
const rule = TOKENS.match(/:where\(\.tap-target\)\s*\{([^}]*)\}/)?.[1] ?? "";
const px = (property: string) =>
  Number(rule.match(new RegExp(String.raw`(?:^|\n)\s*${property}:\s*(-?\d+)px;`))?.[1]);

/** The shortest line a standing link is set on: 12 px text at the 16 px line of the page. */
const SHORTEST_LINE = 16;

describe("the tap target", () => {
  it("is a zero-weight rule, so any rule of the link's own wins", () => {
    expect(rule).not.toBe("");
    expect(TOKENS).not.toMatch(/(^|[\s,}])\.tap-target\s*\{/);
  });

  it("grows the shortest line to 24 px and gives the same space back", () => {
    expect(rule).toMatch(/display: inline-block;/);
    expect(px("min-inline-size")).toBeGreaterThanOrEqual(24);
    expect(SHORTEST_LINE + 2 * px("padding-block")).toBeGreaterThanOrEqual(24);
    expect(px("margin-block")).toBe(-px("padding-block"));
  });
});
