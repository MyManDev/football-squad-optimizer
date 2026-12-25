import { describe, expect, it } from "vitest";

import { foldedName } from "./memberSearch";

describe("a name as it is compared", () => {
  it.each([
    ["Işık İNAN", "isik inan"],
    ["  Özgür   Çağ ", "ozgur cag"],
    ["Martin Ødegaard", "martin odegaard"],
    ["Đorđe Petrović", "dorde petrovic"],
    ["Groß", "gross"],
    ["GROẞ", "gross"],
    ["𝓣𝓮𝓪𝓶", "team"],
    ["Nico O'Reilly", "nico oreilly"],
    ["O’Reilly", "oreilly"],
  ])("writes %s as %s", (name, folded) => {
    expect(foldedName(name)).toBe(folded);
  });
});
