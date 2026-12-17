/**
 * One plan that spreads every chip a member still holds over the weeks left to play it.
 *
 * The chips are valued together, because they change each other: a Wildcard gives every
 * later week a better fifteen, so a Free Hit after it brings little and a Bench Boost after
 * it brings more. A plan's worth is the sum of its weeks, each read on the fifteen held in
 * that week: its best eleven with the captain doubled, the captain once more under a Triple
 * Captain, the bench under a Bench Boost. Plans end with unlike numbers of free transfers, so
 * the ones each has left count for what the week's plan prices them at. The game allows one
 * chip a gameweek. A chip that cannot be played after these weeks is lost with the last of
 * them, so a plan names one of them for it while there are weeks enough; one the season still
 * has time for may be kept instead, for one of the weeks after them and what it is worth there.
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

/** A gameweek past the calendar's that a chip can be kept for, and what it is worth there. */
export interface Kept {
  gameweek: number;
  worth: number;
}

export interface CalendarInputs {
  /** The gameweeks the plan is made for, in order, from the one being decided. */
  weeks: readonly number[];
  chips: readonly ChipName[];
  /** For each chip that can also be played after them, the weeks worth waiting for, in order. */
  kept?: Partial<Record<ChipName, readonly Kept[]>>;
  /** The first gameweek a chip can be played in, where that is not the first of them. */
  opens?: Partial<Record<ChipName, number>>;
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

/** Each fifteen's worth by week, once for one calendar: its plans share most of theirs. */
const weighed = new WeakMap<CalendarInputs, Map<readonly number[], Map<number, FifteenWorth>>>();

function worthIn(inputs: CalendarInputs, fifteen: readonly number[], week: number): FifteenWorth {
  const { positions, forecast, points } = inputs;
  let fifteens = weighed.get(inputs);
  if (fifteens === undefined) weighed.set(inputs, (fifteens = new Map()));
  let weeks = fifteens.get(fifteen);
  if (weeks === undefined) fifteens.set(fifteen, (weeks = new Map()));
  let worth = weeks.get(week);
  if (worth === undefined) {
    worth = fifteenWorth(
      fifteen,
      positions,
      (player) => forecast(player, week),
      (player) => points(player, week),
    );
    weeks.set(week, worth);
  }
  return worth;
}

/** The sum of a plan's weeks, with the better of the fifteens its Wildcard can build. */
export function planWorth(inputs: CalendarInputs, plan: ChipPlan): number {
  const { weeks, fifteens, transfers, kept = {} } = inputs;
  const last = weeks.at(-1)!;
  /** The week of a chip played in these weeks; one kept for a later week changes none of them. */
  const played = (chip: ChipName) => {
    const week = plan[chip];
    return week === undefined || week > last ? null : week;
  };
  const [wildcard, freehit, bboost, captain] = [
    played("wildcard"),
    played("freehit"),
    played("bboost"),
    played("3xc"),
  ];
  const later = sum(
    (Object.keys(plan) as ChipName[]).map(
      (chip) => kept[chip]?.find(({ gameweek }) => gameweek === plan[chip])?.worth ?? 0,
    ),
  );
  const worth = (rebuilt: readonly number[] | null) => {
    let [paid, left] = [0, transfers.now];
    const held = (week: number): readonly number[] | undefined => {
      // The game saves no transfer in the week of either chip that rebuilds the squad.
      if (week === freehit) return fifteens.freehit(week);
      if (rebuilt !== null && week >= wildcard!) {
        if (week > wildcard!) left = Math.min(transfers.most, left + 1);
        return rebuilt;
      }
      const own = fifteens.held(week, freehit, bboost);
      if (own) ({ paid, left } = own);
      return own?.fifteen;
    };
    const each = weeks.map((week) => {
      const fifteen = held(week);
      if (!fifteen) throw new RangeError(`Gameweek ${week} has no fifteen to read.`);
      const own = worthIn(inputs, fifteen, week);
      return (
        own.eleven + own.captain * (week === captain ? 2 : 1) + (week === bboost ? own.bench : 0)
      );
    });
    return sum(each) - paid + transfers.worth(left) + later;
  };
  if (wildcard === null) return worth(null);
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

/** What says which gameweeks a chip can be given. */
type Choices = Pick<CalendarInputs, "weeks" | "kept" | "opens">;

/** The gameweeks a chip can be given: the calendar's it is open in, and its later ones. */
export function weeksFor({ weeks, kept = {}, opens = {} }: Choices, chip: ChipName): number[] {
  return [
    ...weeks.filter((week) => week >= (opens[chip] ?? week)),
    ...(kept[chip] ?? []).map(({ gameweek }) => gameweek),
  ];
}

/**
 * Every way to give the chips weeks of their own. One that can be kept is never left out; of
 * the others as many are played as the weeks allow.
 */
export function* plansOf(inputs: Choices & Pick<CalendarInputs, "chips">): Generator<ChipPlan> {
  const { chips, weeks, kept = {} } = inputs;
  function* place(index: number, plan: ChipPlan, skips: number): Generator<ChipPlan> {
    const chip = chips[index];
    if (chip === undefined) {
      yield plan;
      return;
    }
    const taken = Object.values(plan);
    for (const week of weeksFor(inputs, chip)) {
      if (!taken.includes(week)) yield* place(index + 1, { ...plan, [chip]: week }, skips);
    }
    if (!kept[chip] && skips > 0) yield* place(index + 1, plan, skips - 1);
  }
  yield* place(0, {}, Math.max(0, chips.filter((chip) => !kept[chip]).length - weeks.length));
}

/** Two plans whose worth differs by less than this are the same; sums differ in the last digits. */
const SAME = 1e-6;

export interface RatedPlan {
  plan: ChipPlan;
  worth: number;
}

/** Every plan, the one worth most first; of equals the order of chips and weeks decides. */
export function ratedPlans(inputs: CalendarInputs): RatedPlan[] {
  const chips = PLACING.filter((chip) => inputs.chips.includes(chip));
  const rank = ({ worth }: RatedPlan) => Math.round(worth / SAME);
  return [...plansOf({ ...inputs, chips })]
    .map((plan) => ({ plan, worth: planWorth(inputs, plan) }))
    .sort((a, b) => rank(b) - rank(a));
}

/** The best of the rated plans with some chips in the weeks chosen for them. */
export function bestWith(plans: readonly RatedPlan[], chosen: ChipPlan): RatedPlan | undefined {
  const chips = Object.keys(chosen) as ChipName[];
  return plans.find(({ plan }) => chips.every((chip) => plan[chip] === chosen[chip]));
}

/** The choices with one more chip's week; a chip chosen for that week before is let go. */
export function choose(chosen: ChipPlan, chip: ChipName, week: number): ChipPlan {
  const others = Object.entries(chosen).filter(([other, at]) => other !== chip && at !== week);
  return { ...Object.fromEntries(others), [chip]: week };
}

/** What a chip adds to a plan: the plan's worth less the same plan without it. */
export function chipGain(inputs: CalendarInputs, plan: ChipPlan, chip: ChipName): number {
  const { [chip]: _, ...without } = plan;
  return planWorth(inputs, plan) - planWorth(inputs, without);
}
