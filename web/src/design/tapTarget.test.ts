/**
 * The shared tap target (WCAG 2.2, 2.5.8): a link standing on its own is a target at least
 * 24 px tall without moving its text. The rule lives once in tokens.css and weighs nothing, so
 * a component's own larger area wins over it. The height itself is measured on the pages, in
 * e2e/link-targets.spec.ts.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const TOKENS = readFileSync(join(__dirname, "tokens.css"), "utf-8");
const rule = (selector: string) =>
  TOKENS.match(new RegExp(`(?:^|\\n)${selector.replace(/[.():]/g, "\\$&")}\\s*\\{([^}]*)\\}`))?.[1];

describe("the tap target", () => {
  it("is a zero-weight rule, so any rule of the link's own wins", () => {
    expect(rule(":where(.tap-target)")).toBeDefined();
    expect(TOKENS).not.toMatch(/(^|[\s,}])\.tap-target\s*\{/);
  });

  it("grows the hit area with block padding alone, leaving the link's display and margins", () => {
    const target = rule(":where(.tap-target)")!;
    expect(target).toMatch(/padding-block: 4px;/);
    expect(target).not.toMatch(/display|margin|size|width|height/);
  });

  it("drops the padding under keyboard focus, so the ring sits close around the text", () => {
    const focused = rule(":where(.tap-target):focus-visible")!;
    expect(focused).toMatch(/padding-block: 0;/);
    expect(focused).not.toMatch(/outline|display|margin/);
  });
});
