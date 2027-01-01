import { describe, expect, it } from "vitest";

import { KEEPER_KIT, kitOf, KITS, PLAIN_KIT } from "./kits";

/** The 2026-27 season's twenty clubs, by the three letters FPL prints. */
const CLUBS = [
  "ARS",
  "AVL",
  "BOU",
  "BRE",
  "BHA",
  "CHE",
  "COV",
  "CRY",
  "EVE",
  "FUL",
  "HUL",
  "IPS",
  "LEE",
  "LIV",
  "MCI",
  "MUN",
  "NEW",
  "NFO",
  "TOT",
  "SUN",
];

describe("the shirts", () => {
  it("are the season's twenty clubs', each with a body and a sleeve colour", () => {
    expect(Object.keys(KITS).sort()).toEqual([...CLUBS].sort());
    for (const [club, kit] of Object.entries(KITS)) {
      for (const colour of [kit.body, kit.sleeve, kit.stripe ?? kit.body]) {
        expect(colour, club).toMatch(/^#[0-9a-f]{6}$/);
      }
    }
  });

  it("give a striped club a stripe that shows on its body", () => {
    const striped = Object.values(KITS).filter((kit) => kit.stripe !== undefined);
    expect(striped.length).toBeGreaterThan(0);
    for (const kit of striped) expect(kit.stripe).not.toBe(kit.body);
  });

  it("put every goalkeeper in yellow, whatever his club", () => {
    expect(kitOf("ARS", true)).toBe(KEEPER_KIT);
    expect(kitOf("???", true)).toBe(KEEPER_KIT);
    expect(KEEPER_KIT.body).toBe("#f2c400");
    // No club's outfield shirt is the keeper's yellow.
    for (const kit of Object.values(KITS)) expect(kit.body).not.toBe(KEEPER_KIT.body);
  });

  it("give an outfield player his club's shirt, and a plain one for a club it does not know", () => {
    expect(kitOf("LIV", false)).toBe(KITS.LIV);
    expect(kitOf("???", false)).toBe(PLAIN_KIT);
  });
});
