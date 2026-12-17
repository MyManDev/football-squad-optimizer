import { describe, expect, it } from "vitest";

import type { ChipName } from "../../chipShape";
import {
  bestPlan,
  chipGain,
  fifteenWorth,
  moveChip,
  planWorth,
  plansOf,
  type CalendarInputs,
  type Held,
  type Position,
} from "./calendar";

/**
 * Three fifteens of players numbered by their squad: 1xx the member's own, 2xx the best money
 * buys, 3xx the best when the bench counts too. Every one is 2 keepers, 5 defenders, 5
 * midfielders and 3 forwards.
 */
const SHAPE: Position[] = [
  "GK",
  "DEF",
  "DEF",
  "DEF",
  "MID",
  "MID",
  "MID",
  "MID",
  "FWD",
  "FWD",
  "FWD",
  "GK",
  "DEF",
  "DEF",
  "MID",
];
const fifteen = (squad: number) => SHAPE.map((_, index) => squad * 100 + index);
const OWN = fifteen(1);
const REBUILT = fifteen(2);
const REBUILT_BOOST = fifteen(3);
const positions = new Map(
  [OWN, REBUILT, REBUILT_BOOST].flatMap((ids) => ids.map((id, i) => [id, SHAPE[i]!] as const)),
);
/** Starters and bench at flat points a squad, the captain two above: [starter, bench]. */
const FLAT: Record<number, [number, number]> = { 1: [4, 1], 2: [5, 0.5], 3: [4.9, 3] };
const flat = (id: number) => {
  const [starter, bench] = FLAT[Math.floor(id / 100)]!;
  return id % 100 === 8 ? starter + 2 : id % 100 < 11 ? starter : bench;
};
const WEEKS = [16, 17, 18, 19];
const ALL: ChipName[] = ["wildcard", "freehit", "bboost", "3xc"];

const held = (fifteen: readonly number[], paid = 0, left = 1): Held => ({ fifteen, paid, left });

function inputs(
  chips: ChipName[],
  points: CalendarInputs["points"] = flat,
  weeks = WEEKS,
  forecast = points,
): CalendarInputs {
  return {
    weeks,
    chips,
    positions,
    forecast,
    points,
    fifteens: {
      held: () => held(OWN),
      freehit: () => REBUILT,
      rebuilt: (_, bboost) => (bboost === null ? [REBUILT] : [REBUILT, REBUILT_BOOST]),
    },
    transfers: { now: 1, most: 5, worth: () => 0 },
  };
}

// The own fifteen: ten starters at 4, the captain at 6, and the captain once more.
const OWN_WEEK = 10 * 4 + 6 + 6;
const REBUILT_WEEK = 10 * 5 + 7 + 7;

describe("a fifteen's worth in a week", () => {
  it("is its best legal eleven, the captain in it and the four left", () => {
    expect(fifteenWorth(OWN, positions, flat)).toEqual({ eleven: 46, captain: 6, bench: 4 });
  });

  it("changes the formation where the points are, within the game's bounds", () => {
    // The two benched defenders become the best of the squad: five at the back.
    const worth = fifteenWorth(OWN, positions, (id) => (id === 112 || id === 113 ? 5 : flat(id)));
    expect(worth.eleven).toBe(46 + 2);
    // Whatever the midfield is worth, a side has at least three defenders and one forward.
    const midfield = fifteenWorth(OWN, positions, (id) => (positions.get(id) === "MID" ? 9 : 0));
    expect(midfield).toEqual({ eleven: 45, captain: 9, bench: 0 });
  });

  it("starts and captains on the forecast, and counts them against the week's opponents", () => {
    // The captain meets a side he is worth little against, the bench one it is worth a lot.
    const points = (id: number) => (id === 108 ? 3 : id % 100 > 10 ? 5 : flat(id));
    expect(fifteenWorth(OWN, positions, flat, points)).toEqual({
      eleven: 10 * 4 + 3,
      captain: 3,
      bench: 4 * 5,
    });
  });

  it("refuses players that cannot field an eleven", () => {
    expect(() => fifteenWorth(OWN.slice(0, 9), positions, flat)).toThrow(RangeError);
  });
});

describe("a plan's worth", () => {
  it("adds each chip to its own week", () => {
    const base = planWorth(inputs([]), {});
    expect(base).toBe(4 * OWN_WEEK);
    expect(planWorth(inputs(["3xc"]), { "3xc": 18 }) - base).toBe(6);
    expect(planWorth(inputs(["bboost"]), { bboost: 17 }) - base).toBe(4);
    expect(planWorth(inputs(["freehit"]), { freehit: 19 }) - base).toBe(REBUILT_WEEK - OWN_WEEK);
  });

  it("keeps a Wildcard's fifteen from its week on", () => {
    const base = planWorth(inputs([]), {});
    expect(planWorth(inputs(["wildcard"]), { wildcard: 18 }) - base).toBe(
      2 * (REBUILT_WEEK - OWN_WEEK),
    );
  });

  it("builds a Wildcard for the Bench Boost after it, and only for one after it", () => {
    const after = planWorth(inputs(ALL), { wildcard: 17, bboost: 18 });
    const boosted = 10 * 4.9 + 6.9 + 6.9;
    expect(after).toBeCloseTo(OWN_WEEK + 3 * boosted + 4 * 3);
    const before = planWorth(inputs(ALL), { bboost: 16, wildcard: 17 });
    expect(before).toBeCloseTo(OWN_WEEK + 4 + 3 * REBUILT_WEEK);
  });

  it("keeps the ordinary Wildcard for a Bench Boost after it where that is worth more", () => {
    const { fifteens, ...rest } = inputs(ALL);
    const poor = fifteen(4);
    poor.forEach((id, index) => (rest.positions as Map<number, Position>).set(id, SHAPE[index]!));
    const points = (id: number) => (id >= 400 ? 3 : flat(id));
    const weighed: CalendarInputs = {
      ...rest,
      forecast: points,
      points,
      fifteens: {
        ...fifteens,
        rebuilt: (_, bboost) => (bboost === null ? [REBUILT] : [REBUILT, poor]),
      },
    };
    // Three weeks of a worse eleven for one better bench is no bargain.
    expect(planWorth(weighed, { wildcard: 17, bboost: 18 })).toBeCloseTo(
      OWN_WEEK + 3 * REBUILT_WEEK + 4 * 0.5,
    );
  });

  it("gives a Free Hit after a Wildcard nothing where the fifteens are the same", () => {
    const plan = { wildcard: 16, freehit: 18 };
    expect(chipGain(inputs(ALL), plan, "freehit")).toBe(0);
    expect(chipGain(inputs(ALL), plan, "wildcard")).toBe(3 * (REBUILT_WEEK - OWN_WEEK));
  });

  it("charges a paid transfer once, wherever the weeks that follow from it are used", () => {
    const paying = inputs(ALL);
    // This week's plan pays for a transfer. Its boosted fifteen does without, and the weeks
    // after that follow from it; a Free Hit this week leaves the plan and its cost for the next.
    paying.fifteens.held = (_week, _freehit, bboost) => held(OWN, bboost === 16 ? 0 : 4);
    const free = inputs(ALL);
    for (const plan of [{}, { "3xc": 16 }, { freehit: 16 }, { wildcard: 18 }, { bboost: 17 }]) {
      expect(planWorth(free, plan) - planWorth(paying, plan)).toBe(4);
    }
    for (const plan of [{ wildcard: 16 }, { freehit: 16, wildcard: 17 }, { bboost: 16 }]) {
      expect(planWorth(paying, plan)).toBe(planWorth(free, plan));
    }
  });

  it("counts the free transfers a plan ends with, at what the week's plan prices them", () => {
    const saving = inputs(ALL);
    const base = planWorth(saving, {});
    // Two now, and a week without a chip uses them all: one is left for the next.
    saving.transfers = { now: 2, most: 4, worth: (left) => 10 * left };
    const left = (plan: Parameters<typeof planWorth>[1]) =>
      (planWorth(saving, plan) - planWorth(inputs(ALL), plan)) / 10;
    expect(planWorth(saving, {}) - base).toBe(10);
    // A Free Hit leaves what the week before it left, or what there is now.
    expect(left({ freehit: 19 })).toBe(1);
    expect(left({ freehit: 16, wildcard: 17 })).toBe(2 + 2);
    // A Wildcard keeps them too, and every week after it saves one more, up to the most.
    expect(left({ wildcard: 19 })).toBe(1);
    expect(left({ wildcard: 18 })).toBe(1 + 1);
    expect(left({ wildcard: 16 })).toBe(4);
    expect(left({ wildcard: 16, freehit: 19 })).toBe(2 + 2);
    expect(left({ wildcard: 18, freehit: 19 })).toBe(1);
  });

  it("reads the weeks after a Free Hit or a Bench Boost on the fifteens that follow it", () => {
    const later = fifteen(4);
    const { fifteens, ...rest } = inputs(["freehit", "bboost"]);
    later.forEach((id, index) => (rest.positions as Map<number, Position>).set(id, SHAPE[index]!));
    const points = (id: number) => (id >= 400 ? 1 : flat(id));
    const weighed: CalendarInputs = {
      ...rest,
      forecast: points,
      points,
      fifteens: {
        ...fifteens,
        held: (week, freehit, bboost) =>
          held([freehit, bboost].some((chip) => chip !== null && chip < week) ? later : OWN),
      },
    };
    expect(planWorth(weighed, { freehit: 17 })).toBe(OWN_WEEK + REBUILT_WEEK + 2 * 12);
    expect(planWorth(weighed, { freehit: 17, bboost: 19 })).toBe(
      OWN_WEEK + REBUILT_WEEK + 12 + (12 + 4),
    );
    expect(planWorth(weighed, { freehit: 19 })).toBe(3 * OWN_WEEK + REBUILT_WEEK);
    expect(planWorth(weighed, { bboost: 17 })).toBe(OWN_WEEK + (OWN_WEEK + 4) + 2 * 12);
  });

  it("refuses a week it has no fifteen for", () => {
    const missing = inputs(["freehit", "wildcard"]);
    missing.fifteens.freehit = () => undefined;
    missing.fifteens.rebuilt = () => [];
    expect(() => planWorth(missing, { freehit: 16 })).toThrow("Gameweek 16");
    expect(() => planWorth(missing, { wildcard: 17 })).toThrow("Gameweek 17");
  });
});

describe("the plans of a set of chips", () => {
  it("give every chip a week of its own while there are weeks enough", () => {
    const plans = [...plansOf(ALL, WEEKS)];
    expect(plans).toHaveLength(24);
    for (const plan of plans) expect(new Set(Object.values(plan)).size).toBe(4);
    expect([...plansOf(["3xc"], WEEKS)]).toHaveLength(4);
  });

  it("leave a chip out only where the weeks run short", () => {
    const plans = [...plansOf(ALL, [18, 19])];
    // Two of the four chips, in either order.
    expect(plans).toHaveLength(12);
    for (const plan of plans) expect(Object.keys(plan)).toHaveLength(2);
  });
});

describe("the best plan", () => {
  it("puts each chip where its week is worth most", () => {
    // The captain has a double gameweek in 18, the bench one in 19.
    const points: CalendarInputs["points"] = (id, week) =>
      flat(id) * ((id === 108 && week === 18) || (id % 100 > 10 && week === 19) ? 2 : 1);
    const { plan } = bestPlan(inputs(["bboost", "3xc"], points));
    expect(plan).toEqual({ "3xc": 18, bboost: 19 });
  });

  it("settles two chips on one week by the sum, not by either alone", () => {
    // Both are best in 17; the captain has a near second week, the bench none.
    const points: CalendarInputs["points"] = (id, week) =>
      id === 108
        ? { 16: 4, 17: 12, 18: 11, 19: 4 }[week]!
        : id % 100 > 10
          ? week === 17
            ? 3
            : 0.5
          : flat(id);
    const { plan } = bestPlan(inputs(["bboost", "3xc"], points));
    expect(plan).toEqual({ "3xc": 18, bboost: 17 });
  });

  it("captains the forecast's captain in the week he is worth most", () => {
    // Another forward is worth more than him in 17, and nobody would captain that forward.
    const points: CalendarInputs["points"] = (id, week) =>
      id === 108 && week === 18 ? 7 : id === 109 && week === 17 ? 9 : flat(id);
    const weighed = inputs(["3xc"], points, WEEKS, flat);
    expect(bestPlan(weighed).plan).toEqual({ "3xc": 18 });
    expect(chipGain(weighed, { "3xc": 18 }, "3xc")).toBe(7);
  });

  it("plays a Free Hit before a Wildcard where the order adds up to the same", () => {
    expect(bestPlan(inputs(["wildcard", "freehit"])).plan).toEqual({ freehit: 16, wildcard: 17 });
  });

  it("takes the earliest week of equals", () => {
    expect(bestPlan(inputs(["3xc"])).plan).toEqual({ "3xc": 16 });
  });

  it("drops the chip worth least when the weeks run short", () => {
    const { plan } = bestPlan(inputs(["bboost", "3xc"], flat, [19]));
    expect(plan).toEqual({ "3xc": 19 });
  });
});

describe("a moved chip", () => {
  const plan = { wildcard: 16, bboost: 18, "3xc": 19 };

  it("takes a free week and leaves its own", () => {
    expect(moveChip(plan, "bboost", 17)).toEqual({ wildcard: 16, bboost: 17, "3xc": 19 });
  });

  it("changes places with the chip already there", () => {
    expect(moveChip(plan, "bboost", 19)).toEqual({ wildcard: 16, bboost: 19, "3xc": 18 });
  });

  it("takes the week of another when it had none", () => {
    expect(moveChip(plan, "freehit", 16)).toEqual({ freehit: 16, bboost: 18, "3xc": 19 });
  });

  it("stays where it is when it is moved to its own week", () => {
    expect(moveChip(plan, "wildcard", 16)).toBe(plan);
  });
});
