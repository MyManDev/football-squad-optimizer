/**
 * One plan that spreads every chip a member still holds over the weeks left to play it.
 *
 * The chips are valued together, because they change each other: a Wildcard gives every
 * later week a better fifteen, so a Free Hit after it brings little and a Bench Boost after
 * it brings more. A plan's worth is the sum of its weeks, each read on the fifteen held in
 * that week: its best eleven with the captain doubled, the captain once more under a Triple
 * Captain, the bench under a Bench Boost. Plans end with unlike numbers of free transfers, so
 * the ones each has left count for what the week's plan prices them at. The game allows one
 * chip a gameweek, and a chip not played by the last week is lost, so a plan names a week for
 * every chip while there are weeks enough.
 *
 * The eleven and the captain are chosen on the forecast the rest of the site shows, and the
 * week is counted in what those players are worth against its opponents. Choosing them on the
 * second number as well would pick, week after week, whoever it flatters most.
 *
 * Nothing here solves or fetches. The fifteens come from the device's one-week solves
 * (`fifteens.ts`), and both numbers of a player in a week from the caller.
 */

import type { ChipName } from "../../chipShape";

export type Position = "GK" | "DEF" | "MID" | "FWD";

/** A player's points in one gameweek. */
export type PointsIn = (player: number, gameweek: number) => number;

/** A fifteen held in a week without a Free Hit or a Wildcard, and what the way to it took. */
export interface Held {
  fifteen: readonly number[];
  /** What was paid for transfers by then. */
  paid: number;
  /** The free transfers left for the week after. */
  left: number;
}

/** The fifteens a plan can hold in each of its weeks. */
export interface Fifteens {
  /** By the weeks a Free Hit and a Bench Boost are played in, or null. */
  held(week: number, freehit: number | null, bboost: number | null): Held | undefined;
  freehit(week: number): readonly number[] | undefined;
  /** What a Wildcard can build: for its weeks, and for a Bench Boost played in one of them. */
  rebuilt(wildcard: number, bboost: number | null): readonly (readonly number[])[];
}

export interface FreeTransfers {
  now: number;
  /** As many as the game lets a member save. */
  most: number;
  /** What this many are worth to the weeks after the plan, as the week's plan prices them. */
  worth(left: number): number;
}

export interface CalendarInputs {
  /** The gameweeks left to play a chip in, in order, from the one being decided. */
  weeks: readonly number[];
  chips: readonly ChipName[];
  positions: ReadonlyMap<number, Position>;
  /** The forecast of a week: it says who starts and who is captain. */
  forecast: PointsIn;
  /** What a player is worth in a week against its opponents: the plan is counted in it. */
  points: PointsIn;
  fifteens: Fifteens;
  transfers: FreeTransfers;
}

/** A gameweek for each planned chip; a chip with no week left is absent. */
export type ChipPlan = Partial<Record<ChipName, number>>;

const FORMATIONS: readonly (readonly [number, number, number])[] = [3, 4, 5].flatMap((defenders) =>
  [2, 3, 4, 5].flatMap((midfielders) => {
    const forwards = 10 - defenders - midfielders;
    return forwards >= 1 && forwards <= 3 ? [[defenders, midfielders, forwards] as const] : [];
  }),
);

/** What a fifteen scores in a week: its best eleven, the captain in it, and who is left. */
export interface FifteenWorth {
  eleven: number;
  captain: number;
  bench: number;
}

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0);

export function fifteenWorth(
  fifteen: readonly number[],
  positions: ReadonlyMap<number, Position>,
  forecast: (player: number) => number,
  points: (player: number) => number = forecast,
): FifteenWorth {
  const total = (players: readonly number[], of = forecast) => sum(players.map(of));
  const best = (players: readonly number[]) =>
    [...players].sort((a, b) => forecast(b) - forecast(a) || a - b);
  const at = (position: Position) =>
    best(fifteen.filter((player) => positions.get(player) === position));
  const [keepers, defenders, midfielders, forwards] = [at("GK"), at("DEF"), at("MID"), at("FWD")];
  const elevens = FORMATIONS.filter(
    ([d, m, f]) =>
      keepers.length > 0 &&
      defenders.length >= d &&
      midfielders.length >= m &&
      forwards.length >= f,
  ).map(([d, m, f]) => [
    keepers[0]!,
    ...defenders.slice(0, d),
    ...midfielders.slice(0, m),
    ...forwards.slice(0, f),
  ]);
  if (elevens.length === 0) throw new RangeError("A fifteen must field a legal eleven.");
  const eleven = elevens.reduce((chosen, other) => (total(other) > total(chosen) ? other : chosen));
  return {
    eleven: total(eleven, points),
    captain: points(best(eleven)[0]!),
    bench: total(
      fifteen.filter((player) => !eleven.includes(player)),
      points,
    ),
  };
}

/** The sum of a plan's weeks, with the better of the fifteens its Wildcard can build. */
export function planWorth(inputs: CalendarInputs, plan: ChipPlan): number {
  const { weeks, positions, forecast, points, fifteens, transfers } = inputs;
  const { wildcard, freehit = null, bboost = null } = plan;
  const worth = (kept: readonly number[] | null) => {
    let [paid, left] = [0, transfers.now];
    const held = (week: number): readonly number[] | undefined => {
      // The game saves no transfer in the week of either chip that rebuilds the squad.
      if (week === freehit) return fifteens.freehit(week);
      if (kept !== null && week >= wildcard!) {
        if (week > wildcard!) left = Math.min(transfers.most, left + 1);
        return kept;
      }
      const own = fifteens.held(week, freehit, bboost);
      if (own) ({ paid, left } = own);
      return own?.fifteen;
    };
    const each = weeks.map((week) => {
      const fifteen = held(week);
      if (!fifteen) throw new RangeError(`Gameweek ${week} has no fifteen to read.`);
      const { eleven, captain, bench } = fifteenWorth(
        fifteen,
        positions,
        (player) => forecast(player, week),
        (player) => points(player, week),
      );
      return eleven + captain * (week === plan["3xc"] ? 2 : 1) + (week === bboost ? bench : 0);
    });
    return sum(each) - paid + transfers.worth(left);
  };
  if (wildcard === undefined) return worth(null);
  const built = fifteens.rebuilt(wildcard, bboost !== null && bboost >= wildcard ? bboost : null);
  if (built.length === 0) throw new RangeError(`Gameweek ${wildcard} has no Wildcard to read.`);
  return Math.max(...built.map(worth));
}

/**
 * The order the chips take their weeks in, so it settles a tie. A Free Hit the week before a
 * Wildcard and the week after one add up to the same on this week's points, and only the first
 * of them leaves the Wildcard a week of news to be built on.
 */
const PLACING: readonly ChipName[] = ["freehit", "wildcard", "bboost", "3xc"];

/** Every way to give the chips weeks of their own, as many chips as the weeks allow. */
export function* plansOf(
  chips: readonly ChipName[],
  weeks: readonly number[],
): Generator<ChipPlan> {
  function* place(
    index: number,
    plan: ChipPlan,
    left: readonly number[],
    skips: number,
  ): Generator<ChipPlan> {
    const chip = chips[index];
    if (chip === undefined) {
      yield plan;
      return;
    }
    for (const week of left) {
      yield* place(
        index + 1,
        { ...plan, [chip]: week },
        left.filter((other) => other !== week),
        skips,
      );
    }
    if (skips > 0) yield* place(index + 1, plan, left, skips - 1);
  }
  yield* place(0, {}, weeks, Math.max(0, chips.length - weeks.length));
}

/** Two plans whose worth differs by less than this are the same; sums differ in the last digits. */
const SAME = 1e-6;

/** The plan worth most; of equals the first, so the order of chips and weeks decides a tie. */
export function bestPlan(inputs: CalendarInputs): { plan: ChipPlan; worth: number } {
  let best: { plan: ChipPlan; worth: number } | null = null;
  const chips = PLACING.filter((chip) => inputs.chips.includes(chip));
  for (const plan of plansOf(chips, inputs.weeks)) {
    const worth = planWorth(inputs, plan);
    if (best === null || worth > best.worth + SAME) best = { plan, worth };
  }
  return best ?? { plan: {}, worth: planWorth(inputs, {}) };
}

/** What a chip adds to a plan: the plan's worth less the same plan without it. */
export function chipGain(inputs: CalendarInputs, plan: ChipPlan, chip: ChipName): number {
  const { [chip]: _, ...without } = plan;
  return planWorth(inputs, plan) - planWorth(inputs, without);
}

/** The plan with one chip moved to a week; a chip already there takes the week it left. */
export function moveChip(plan: ChipPlan, chip: ChipName, week: number): ChipPlan {
  const there = (Object.keys(plan) as ChipName[]).find((name) => plan[name] === week);
  if (there === chip) return plan;
  const moved: ChipPlan = { ...plan, [chip]: week };
  if (there !== undefined) {
    if (plan[chip] === undefined) delete moved[there];
    else moved[there] = plan[chip];
  }
  return moved;
}
