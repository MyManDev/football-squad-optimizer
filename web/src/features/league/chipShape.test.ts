import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { CHIP_NAMES, chipsLeft, heldChips, knownChips, SECOND_CHIPS_FROM } from "./chipShape";
import { shippedDevicePlanLines } from "../../testSupport/shippedDevicePlanTables";
import { PUBLIC_ROOT } from "../../testSupport/shippedTrees";
import type { ChipWindowState, EntryChipAvailability, EntrySquad } from "./types";

const FIRST: ChipWindowState = {
  state: "available",
  gameweek: null,
  start_event: 1,
  stop_event: 19,
};
const SECOND: ChipWindowState = {
  state: "not_yet",
  gameweek: null,
  start_event: 20,
  stop_event: 38,
};

/** A document's chips: every chip in both halves, but for the ones a case changes. */
function squad(
  changed: EntryChipAvailability["states"] = {},
  gameweek = 6,
): Pick<EntrySquad, "chips" | "gameweek"> {
  const states = Object.fromEntries(
    CHIP_NAMES.map((chip) => [chip, { first_half: FIRST, second_half: SECOND }]),
  );
  return { gameweek, chips: { known: true, gameweek, states: { ...states, ...changed } } };
}

describe("the chips a page can state", () => {
  it("has none for a document that does not know them, or from before the block", () => {
    const unknowing = squad();
    unknowing.chips!.known = false;
    expect(knownChips(unknowing)).toBeNull();
    expect(heldChips(unknowing.chips, 6)).toBeNull();
    expect(knownChips({ gameweek: 6 })).toBeNull();
    expect(heldChips(undefined, 6)).toBeNull();
  });
});

describe("the chips a member holds", () => {
  const names = (chips: EntrySquad["chips"], gameweek = 6) =>
    heldChips(chips, gameweek)?.map((chip) => chip.name);

  it("are the ones ready in this gameweek, each with the last week it can be played in", () => {
    const { chips } = squad({
      wildcard: { first_half: { ...FIRST, state: "used", gameweek: 3 }, second_half: SECOND },
    });
    expect(heldChips(chips, 6)).toEqual([
      { name: "freehit", lastGameweek: 19 },
      { name: "bboost", lastGameweek: 19 },
      { name: "3xc", lastGameweek: 19 },
    ]);
  });

  it("change with the half, at the week its windows open", () => {
    const { chips } = squad({
      bboost: { first_half: { ...FIRST, state: "used", gameweek: 3 }, second_half: SECOND },
    });
    expect(names(chips, 19)).toEqual(["wildcard", "freehit", "3xc"]);
    expect(heldChips(chips, 20)).toEqual(CHIP_NAMES.map((name) => ({ name, lastGameweek: 38 })));
  });

  it("have a Free Hit wait a week where the one before was played the week before", () => {
    const ready: ChipWindowState = { ...SECOND, state: "available" };
    const gone: ChipWindowState = { ...FIRST, state: "expired" };
    const { chips } = squad(
      {
        wildcard: { first_half: gone, second_half: { ...SECOND, state: "used", gameweek: 20 } },
        freehit: { first_half: { ...FIRST, state: "used", gameweek: 19 }, second_half: SECOND },
        bboost: { first_half: gone, second_half: ready },
        "3xc": { first_half: gone, second_half: ready },
      },
      20,
    );
    expect(heldChips(chips, 20)).toEqual([
      { name: "freehit", lastGameweek: 38, opens: 21 },
      { name: "bboost", lastGameweek: 38 },
      { name: "3xc", lastGameweek: 38 },
    ]);
    // A week later it waits for nothing.
    expect(heldChips(chips, 21)?.[0]).toEqual({ name: "freehit", lastGameweek: 38 });
  });

  it("are not known while one window is not", () => {
    const { chips } = squad({
      "3xc": { first_half: { ...FIRST, state: "unknown" }, second_half: SECOND },
    });
    expect(heldChips(chips, 6)).toBeNull();
  });
});

describe("the chips a team has left", () => {
  const played = [
    { name: "bboost", event: 4 },
    { name: "wildcard", event: 11 },
  ];

  it("are the half's own set, less the ones played in it", () => {
    expect(chipsLeft("2026-27", 16, [])).toEqual([...CHIP_NAMES]);
    expect(chipsLeft("2026-27", 16, played)).toEqual(["freehit", "3xc"]);
    expect(chipsLeft("2026-27", 19, played)).toEqual(["freehit", "3xc"]);
    // The second set opens whole, and a chip of it is spent on its own.
    expect(chipsLeft("2026-27", 20, played)).toEqual([...CHIP_NAMES]);
    expect(chipsLeft("2026-27", 26, [...played, { name: "bboost", event: 25 }])).toEqual([
      "wildcard",
      "freehit",
      "3xc",
    ]);
  });

  it("are none once the last deadline has passed, and not known for another season", () => {
    expect(chipsLeft("2026-27", 39, [])).toEqual([]);
    expect(chipsLeft("2031-32", 16, [])).toBeNull();
  });

  it("change sets at the gameweek the shipped table's own rules name", () => {
    for (const { devicePlan } of shippedDevicePlanLines()) {
      const table = JSON.parse(readFileSync(join(PUBLIC_ROOT, "data", String(devicePlan)), "utf-8"))
        .payload as { season: string; rules: { chips: { name: string; start_event: number }[] } };
      const starts = table.rules.chips
        .filter((chip) => CHIP_NAMES.some((name) => name === chip.name))
        .map((chip) => chip.start_event)
        .filter((start) => start > 2);
      expect(new Set(starts)).toEqual(new Set([SECOND_CHIPS_FROM[table.season]]));
    }
  });
});
