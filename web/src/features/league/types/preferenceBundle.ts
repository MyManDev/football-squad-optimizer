/** A preference job's request and what it computed, as the contract states them. */
import type { MemberChip } from "./chipChoice";
import type { DecisionPreferences } from "./decisionPreferences";
import type { EntryAdvice } from "./index";
import type { PlanInfeasibility } from "./planInfeasibility";

export const PREFERENCE_BUNDLE_VERSION = "llmopt_preference_bundle_v1";

export interface PreferenceSelection {
  preferences: Record<string, unknown>;
  chip: MemberChip | null;
}

export interface PriorityProgram {
  preferences: { rules: DecisionPreferences; priority: 1 | 2 | 3 }[];
  max_total_cost_tenths: number;
}

export interface PreferenceBundle {
  contract_version: typeof PREFERENCE_BUNDLE_VERSION;
  slots: (PreferenceSelection | null)[];
  prices: {
    outcome: number | "same" | "conflict" | "unavailable" | "skipped";
    ceiling: number | null;
  }[];
  choices: { accepted: number; applied: number[]; selection: PreferenceSelection | null }[];
  program: PriorityProgram | null;
}

export interface PreferenceComponent {
  infeasibility?: PlanInfeasibility;
  status: "done" | "failed" | "exhausted" | "unavailable";
  payload: EntryAdvice | null;
  error_code: string | null;
}

export interface PriorityResult {
  contract_version: "llmopt_priority_result_v1";
  satisfied: string[];
  left_out: string[];
  unsearched?: string[];
  total_cost: number;
  completed_priorities: (1 | 2 | 3)[];
  reference_proved: boolean;
  budget_exhausted: boolean;
}

export interface PreferenceBundleResult {
  contract_version: "llmopt_preference_result_v1";
  request: PreferenceBundle;
  components: PreferenceComponent[];
  selected: PreferenceComponent | null;
  applied: number[];
  accepted: number;
  budget_exhausted: boolean;
}

export interface DevicePriorityReference {
  squad: number[];
  startingXi: number[];
  captain: number;
  proved: boolean;
}
