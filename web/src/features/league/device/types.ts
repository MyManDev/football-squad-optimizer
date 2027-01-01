/**
 * The answer a member's device returns from its own solve. The two published documents it
 * solves from are `../types/devicePlan`, handed on here under the names the device folder
 * has always used. Shapes mirror `squadopt.application.device_plan`.
 */

import type { DecisionPreferences } from "../types/decisionPreferences";
import type { DeviceChip } from "../types/devicePlan";

export * from "../types/devicePlan";

/** What a Top 100 weight publishes beyond the plan: the price on base points and each row's reason. */
export interface DeviceTop100Fields {
  weight: number;
  /** Whether the weighted choice differs from the plan at zero in a move, the eleven or the captain. */
  changed: boolean;
  expected_points_cost: number;
  expected_points_cost_ceiling: number;
  /** One per move row, preserving the unweighted plan's reason for a shared move. */
  reasons: Array<"points_gain" | "window_value" | "top100_preference">;
}

export interface DevicePreferenceComponent {
  status: "done" | "failed" | "exhausted" | "unavailable";
  answer: DevicePlanAnswer | null;
  error_code: string | null;
}

export interface DevicePreferenceResult {
  contract_version: "llmopt_device_preference_v1";
  request: import("../advice/preferenceBundle").PreferenceBundle;
  components: DevicePreferenceComponent[];
  selected: DevicePreferenceComponent | null;
  applied: number[];
  accepted: number;
  budget_exhausted: boolean;
}

/** What the device's solve proved, in player ids. */
export interface DevicePlanAnswer {
  expected_points_cost?: number;
  preference_bundle?: DevicePreferenceResult;
  priority_preferences?: import("../advice/preferenceBundle").PriorityResult;
  restricted?: boolean;
  alternatives?: DevicePlanAnswer[];
  preferences?: DecisionPreferences;
  free_transfers_before?: number;
  bank_after_tenths?: number;
  free_transfers_after?: number;
  /** The objective on the integer scale, and the same divided by the scale. */
  objective_scaled: number;
  objective: number;
  squad: number[];
  starting_xi: number[];
  captain: number;
  vice_captain: number;
  /** Bench in the order the game walks it: the goalkeeper, then outfield by points. */
  bench: number[];
  transfers_in: number[];
  transfers_out: number[];
  /** Paid transfers times what the game charges for one. */
  transfer_hit_points: number;
  /** The eleven with the captain doubled, for the plan and for holding the fifteen. */
  expected_own_points: number;
  hold_points: number;
  /**
   * The swaps as the advice prints them, paired by position in id order. Each row's gain
   * is what the basis moved by when that swap was applied after the rows above it, so
   * the rows add up to `expected_gain_vs_hold` exactly; null on every row when the chain
   * does not end at the eleven the plan fields.
   */
  moves: DevicePlanMove[];
  expected_gain_vs_hold: number | null;
  /** The chip the week was solved with, or null; every total above is on its basis. */
  chip: DeviceChip | null;
  /**
   * With a chip: the chip week's points net of hits above the member's own no-chip plan,
   * net of its hits. Absent without a chip.
   */
  gain_vs_no_chip?: number;
  /** With a chip calendar asked for: the fifteens it weighs. Absent otherwise. */
  fifteens?: import("./chipCalendar/fifteens").CalendarFifteens;
  /** With a Top 100 weight: its account. */
  top100?: DeviceTop100Fields;
  seconds: number;
}

export interface DevicePlanMove {
  out: number | null;
  in: number | null;
  gain: number | null;
}
