/**
 * The device's own clock rule: a ceiling is a safety stop, never a search budget. The
 * server's window phase ceiling is separately configured in `application/advice.py`.
 * A solve stopped by the clock is unproved and refused (`DevicePlanRefused`).
 * Only proved device answers are shown.
 */

import type { LpSolver } from "../lp/problem";

/**
 * The longest one request may spend solving, all its solves together: the primary, the
 * tie-break tiers, the hold and, with a chip, its own. Far above the work measured on the
 * shipped tree: the slowest kind measured, a rival strategy the device no longer solves,
 * took 8.18 s at worst on the owner's PC (#1085; the plain plan 2.04 s, a chip 4.54 s, a
 * Top 100 weight 5.78 s). The machine of the first measurements is about 2.2 times slower
 * (its slowest chip request took 9.9 s), so about 18 s there. About 6.7 times that binds only on a device
 * far slower than any measured one, or on a solve that has stopped making progress.
 */
export const DEVICE_SOLVE_CEILING_SECONDS = 120;
export const DEVICE_ALTERNATIVE_SECONDS = 15;

/**
 * The ceiling of a three- or five-week plan: past it the device stops and the service's plan
 * is asked for instead, where a service can give it. The owner's of 31 December 2026, twice
 * and more the ceilings of 18 December (60 and 90 seconds), so that fewer plans reach the
 * service and it stays the last resort.
 */
export const DEVICE_WINDOW_CEILING_SECONDS: Readonly<Record<3 | 5, number>> = { 3: 120, 5: 240 };

/** The ceiling of one request: its window's for a longer window, the week's otherwise. */
export function deviceCeilingSeconds(window?: number | null): number {
  return window === 3 || window === 5
    ? DEVICE_WINDOW_CEILING_SECONDS[window]
    : DEVICE_SOLVE_CEILING_SECONDS;
}

/** How long the page waits for the solver to load before the ceiling starts. */
export const DEVICE_LOAD_ALLOWANCE_SECONDS = 60;

/** How much longer than the ceiling the page waits for an answer before it stops the worker. */
export const DEVICE_REPLY_GRACE_SECONDS = 15;

/** The least time a solve is given, so a spent ceiling still asks once and is refused by status. */
const LEAST_SECONDS = 0.001;

/**
 * The solver, with every solve given what is left of the ceiling as HiGHS's `time_limit`.
 * The clock starts when this is made, after the solver has loaded.
 */
export function withinCeiling(
  solver: LpSolver,
  ceilingSeconds: number = DEVICE_SOLVE_CEILING_SECONDS,
  now: () => number = () => performance.now(),
): LpSolver {
  const started = now();
  const remaining = () => Math.max(0, ceilingSeconds - (now() - started) / 1000);
  return {
    remainingSeconds: remaining,
    solve(problem, options) {
      const left = remaining();
      const requested = typeof options?.time_limit === "number" ? options.time_limit : Infinity;
      return solver.solve(problem, {
        ...options,
        time_limit: Math.min(requested, Math.max(left, LEAST_SECONDS)),
      });
    },
  };
}
