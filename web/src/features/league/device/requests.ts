/**
 * What the device is asked for, and which solve answers it. The worker and the tests
 * come through here; nothing else knows which module solves which selection.
 */

import type { DecisionPreferences } from "../types/decisionPreferences";
import type { PreferenceBundle } from "../advice/preferenceBundle";
import { solvePreferenceBundle } from "./preferenceBundle";
import type { DevicePriorityReference } from "./priorityWitness";
import { solveAlternatives, transferDecisionId, type DeviceAlternative } from "./alternatives";
import { orderedBench, viceCaptain } from "./publication/rows";
import { solveFifteens, type CalendarQuery } from "./chipCalendar/fifteens";
import type { LpSolver } from "./lp/problem";
import { solveHorizon } from "./solve/horizon";
import { DevicePlanRefused, solvePlan } from "./solve/week";
import { gainVsNoChip, weekPoints } from "./strategies/chips";
import { solveTop100 } from "./strategies/top100";
import { solveHorizonTop100 } from "./strategies/top100Window";
import type { DeviceChip, DevicePlanAnswer, DevicePlanDocument, DevicePlanEntry } from "./types";

export interface DevicePlanRequest {
  priorityMain?: true;
  priorityReference?: DevicePriorityReference;
  preferenceBundle?: PreferenceBundle;
  alternatives?: boolean;
  preferences?: DecisionPreferences;
  id: number;
  document: DevicePlanDocument;
  entry: DevicePlanEntry;
  /** A chip to play this week, or null for the plain plan. */
  chip?: DeviceChip | null;
  /** A Top 100 weight the plan is chosen on; 0 or absent for the base points. */
  top100Weight?: number;
  /**
   * The chips and weeks of the member's chip calendar: the plain plan, then the fifteens the
   * calendar weighs. Absent asks for none.
   */
  calendar?: CalendarQuery;
  /**
   * A longer window: the plan over three or five weeks, on the weeks the document carries
   * under `horizon` (`horizonFile.ts`). It combines with a Top 100 weight, or with a chip
   * played in its first week, and with nothing else.
   */
  window?: 3 | 5;
}

/**
 * The plan asked for. With a chip: the chip week and, beside it, the member's own no-chip
 * plan the chip is measured against, exactly as the server measures `gain_vs_no_chip`.
 * With a Top 100 weight: the plan chosen on the weighted points, with its price; a chip does
 * not combine with it. With a chip calendar: the plain plan, and the fifteens the calendar
 * weighs; it combines with nothing. The plain plan is handed to `onPlan` as soon as it is
 * solved, before any of them, and the count of those solved after it to `onFifteen`.
 */
export function solveRequest(
  solver: LpSolver,
  {
    document,
    entry,
    chip = null,
    top100Weight = 0,
    calendar,
    preferences,
    alternatives = false,
    preferenceBundle,
    priorityReference,
    priorityMain,
    window,
  }: Omit<DevicePlanRequest, "id">,
  now: () => number = () => performance.now(),
  onPlan?: (plan: DevicePlanAnswer) => void,
  onFifteen?: (done: number) => void,
): DevicePlanAnswer {
  if (window !== undefined) {
    if (
      (window !== 3 && window !== 5) ||
      (chip !== null && top100Weight !== 0) ||
      calendar ||
      preferences ||
      preferenceBundle ||
      alternatives ||
      priorityReference ||
      priorityMain
    )
      throw new DevicePlanRefused("unsupported horizon selection", "plan");
    if (chip !== null)
      return solveHorizon(solver, document, entry, window, now, "reduced", "plain", 0, chip);
    return top100Weight
      ? solveHorizonTop100(solver, document, entry, window, top100Weight, now)
      : solveHorizon(solver, document, entry, window, now);
  }
  if (preferenceBundle) {
    if (
      alternatives ||
      top100Weight ||
      calendar ||
      (priorityMain && (!preferenceBundle.program || priorityReference || chip !== null))
    )
      throw new DevicePlanRefused("unsupported preference execution combination", "plan");
    return solvePreferenceBundle(
      solver,
      {
        document,
        entry,
        preferences,
        chip,
        bundle: preferenceBundle,
        priorityMain: priorityMain ? "main" : priorityReference,
      },
      (rules, choice) =>
        solveRequest(solver, { document, entry, preferences: rules, chip: choice }, now),
      now,
    );
  }
  if (
    priorityMain &&
    !alternatives &&
    !top100Weight &&
    !calendar &&
    chip === null &&
    preferences?.net_points_priority
  )
    return solvePlan(solver, document, entry, now, null, { preferences }, "main");
  if (alternatives) {
    if (chip !== null || top100Weight || calendar || !preferences?.net_points_priority)
      throw new DevicePlanRefused("unsupported alternative combination", "plan");
    const baseline = solvePlan(solver, document, entry, now, null, { preferences });
    let published: DevicePlanAnswer = { ...baseline, alternatives: [] };
    onPlan?.(published);
    try {
      const held = new Set(entry.held);
      const quantized = {
        ...document,
        players: document.players.map((player) => ({
          ...player,
          expected_points: player.coefficients[2] / document.rules.expected_points_scale,
        })),
      };
      const onAlternative = (choice: DeviceAlternative) => {
        const selected = new Set(choice.squad);
        const incoming = choice.squad.filter((id) => !held.has(id));
        const outgoing = entry.held.filter((id) => !selected.has(id));
        const moves: DevicePlanAnswer["moves"] = [];
        for (const position of Object.keys(document.rules.squad_position_limits)) {
          const matches = (ids: number[]) =>
            ids
              .filter((id) =>
                document.players.some((player) => player.id === id && player.position === position),
              )
              .sort((a, b) => a - b);
          const ins = matches(incoming),
            outs = matches(outgoing);
          if (ins.length !== outs.length) throw new Error("Transfer positions do not balance.");
          ins.forEach((id, i) => moves.push({ in: id, out: outs[i]!, gain: null }));
        }
        const own = weekPoints(quantized, choice.squad, choice.startingXi, choice.captain, null);
        const answer: DevicePlanAnswer = {
          ...baseline,
          restricted: true,
          objective_scaled: choice.objectiveScaled,
          objective: choice.netPoints,
          squad: choice.squad,
          starting_xi: choice.startingXi,
          captain: choice.captain,
          vice_captain: viceCaptain(quantized, choice.startingXi, choice.captain),
          bench: orderedBench(quantized, choice.squad, choice.startingXi),
          transfers_in: incoming,
          transfers_out: outgoing,
          transfer_hit_points: choice.hitPoints,
          expected_own_points: own,
          moves,
          expected_gain_vs_hold: own - baseline.hold_points,
          bank_after_tenths: choice.bankTenths,
          free_transfers_after: choice.freeTransfersAfter,
        };
        published = { ...baseline, alternatives: [...published.alternatives!, answer] };
        onPlan?.(published);
      };
      solveAlternatives(solver, document, entry, preferences, {
        main: {
          squad: baseline.squad,
          startingXi: baseline.starting_xi,
          captain: baseline.captain,
          decisionId: transferDecisionId(baseline.squad, null),
          objectiveScaled: baseline.objective_scaled,
          netPoints: baseline.objective,
          bankTenths: baseline.bank_after_tenths!,
          hitPoints: baseline.transfer_hit_points,
          freeTransfersAfter: baseline.free_transfers_after!,
        },
        onAlternative,
        now,
      });
    } catch {
      // An invalid optional decision cannot revoke any completed plan.
    }
    return published;
  }
  if (preferences && (calendar || top100Weight))
    throw new DevicePlanRefused("unsupported preference combination", "plan");
  if (calendar) {
    if (chip !== null || top100Weight !== 0) {
      throw new DevicePlanRefused("a chip calendar with a chip or a weight", "plan");
    }
    const started = now();
    const plan = solvePlan(solver, document, entry, now);
    onPlan?.(plan);
    const fifteens = solveFifteens(solver, document, entry, calendar, plan, onFifteen);
    return { ...plan, fifteens, seconds: (now() - started) / 1000 };
  }
  if (top100Weight !== 0) {
    if (chip !== null) throw new DevicePlanRefused("a weight with a chip", "plan");
    return solveTop100(solver, document, entry, top100Weight, now);
  }
  if (chip === null) return solvePlan(solver, document, entry, now, null, { preferences });
  const started = now();
  const without = solvePlan(solver, document, entry, now, null, { preferences });
  const answer = solvePlan(solver, document, entry, now, chip, { preferences });
  return {
    ...answer,
    gain_vs_no_chip: gainVsNoChip(answer, without),
    seconds: (now() - started) / 1000,
  };
}
