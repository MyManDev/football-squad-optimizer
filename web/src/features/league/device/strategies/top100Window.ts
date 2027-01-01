/**
 * A longer window under the Top 100 influence on the device: `advise_window_with_top100`
 * restated.
 *
 * The setting moves the points the window is chosen on and nothing else: every week's points
 * carry the same factor, as the service repeats the counts over the window. Everything stated
 * is the base model's. The price is what choosing on the weight gives up in the base model
 * against the member's own pure-points plan for the same window, both net of hits over all
 * its weeks, floored at zero; that plan is solved first, and proved, so the price is also its
 * own ceiling.
 */

import type { LpSolver } from "../lp/problem";
import { solveHorizon, type DeviceHorizonAnswer } from "../solve/horizon";
import { DevicePlanRefused } from "../solve/week";
import type { DevicePlanDocument, DevicePlanEntry, DeviceTop100Fields } from "../types";
import { offersWeight } from "./top100";

/** A window's total as the service prices it: each week's points less its hit charge. */
function windowTotal(answer: DeviceHorizonAnswer): number {
  return answer.plan_weeks.reduce(
    (total, week) => total + week.expected_points - week.transfer_hit_points,
    0,
  );
}

const sameIds = (a: readonly number[], b: readonly number[]) => {
  const left = [...a].sort((x, y) => x - y);
  const right = [...b].sort((x, y) => x - y);
  return left.length === right.length && left.every((id, index) => id === right[index]);
};

const pairs = (answer: DeviceHorizonAnswer) =>
  new Set(
    answer.moves
      .filter((move) => move.out !== null && move.in !== null)
      .map((move) => `${move.out}>${move.in}`),
  );

/** What makes two windows the same plan: every week's moves and total, the eleven, the armband. */
function samePlan(a: DeviceHorizonAnswer, b: DeviceHorizonAnswer): boolean {
  const first = pairs(a);
  const other = pairs(b);
  return (
    a.plan_weeks.length === b.plan_weeks.length &&
    a.plan_weeks.every((week, index) => {
      const against = b.plan_weeks[index]!;
      return (
        sameIds(week.transfers_out, against.transfers_out) &&
        sameIds(week.transfers_in, against.transfers_in) &&
        Math.round(week.expected_points * 1e6) === Math.round(against.expected_points * 1e6)
      );
    }) &&
    first.size === other.size &&
    [...first].every((pair) => other.has(pair)) &&
    sameIds(a.starting_xi, b.starting_xi) &&
    a.captain === b.captain
  );
}

export function solveHorizonTop100(
  solver: LpSolver,
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  window: 3 | 5,
  weight: number,
  now: () => number = () => performance.now(),
): DeviceHorizonAnswer {
  const started = now();
  if (!offersWeight(document, weight)) throw new DevicePlanRefused("weight not offered", "plan");
  // The member's own pure-points window, the price's anchor, on base points.
  const control = solveHorizon(solver, document, entry, window, now);
  // The window chosen on the weighted points, stated on the base ones.
  const answer = solveHorizon(solver, document, entry, window, now, "reduced", "plain", weight);
  const controlTotal = windowTotal(control);
  const selectedTotal = windowTotal(answer);
  const cost = Math.max(controlTotal, selectedTotal) - selectedTotal;
  // A first-week move the pure-points window also makes keeps the window's reason; one only
  // the weighted window makes is the setting's, and so is a row the base model scores below
  // zero, whatever else it is.
  const shared = pairs(control);
  const reasons = answer.moves.map((move) =>
    shared.has(`${move.out}>${move.in}`) && !(move.gain !== null && move.gain < -1e-9)
      ? "window_value"
      : "top100_preference",
  );
  const top100: DeviceTop100Fields = {
    weight,
    changed: !samePlan(answer, control),
    expected_points_cost: cost,
    expected_points_cost_ceiling: cost,
    reasons,
  };
  return { ...answer, top100, seconds: (now() - started) / 1000 };
}
