/** The phone reading's rules in the page: which run comes next, and what voids an attempt. */
import type { HorizonBudget } from "../../lp/horizon";
import type { DevicePlanDocument, DevicePlanEntry } from "../../types";
import type { StageArm } from "../stages";

/** Declared in docs/research/device_window_phone_w3_prereg.md; the driver writes them. */
export interface PhoneSettings {
  window: 3;
  arm: StageArm;
  budget: HorizonBudget;
  seed: number;
  cap_seconds: number;
  rest_seconds: number;
  attempts: number;
  clock_slack_seconds: number;
  probe: { count: number; warmup: number };
}

/** What the driver puts beside the page: the cells in their declared order. */
export interface PhoneCells {
  head: string;
  settings: PhoneSettings;
  documents: Record<string, DevicePlanDocument>;
  cells: Array<{ cell: string; document: string; entry: DevicePlanEntry }>;
}

/** A stored attempt. One with no `reported_at` was started and never reported. */
export interface PhoneAttempt {
  cell: string;
  attempt: number;
  started_at: string;
  reported_at?: string;
  void?: string | null;
  elapsed_seconds?: number;
}

/**
 * Why an attempt decides nothing: the page was hidden while it ran, or the page's clock and
 * the phone's own clock disagree, which is how a suspended page shows.
 */
export function voidReason(
  run: { hidden: boolean; elapsed_seconds: number; clock_seconds: number },
  settings: Pick<PhoneSettings, "clock_slack_seconds">,
): string | null {
  if (run.hidden) return "hidden";
  return Math.abs(run.clock_seconds - run.elapsed_seconds) > settings.clock_slack_seconds
    ? "clock"
    : null;
}

/** An attempt that reported and is not void settles its cell, whatever it found. */
export function settles(attempt: PhoneAttempt): boolean {
  return attempt.reported_at !== undefined && !attempt.void;
}

export function settledCells(attempts: readonly PhoneAttempt[]): number {
  return new Set(attempts.filter(settles).map((attempt) => attempt.cell)).size;
}

/** The first cell in the declared order that is not settled and has an attempt left. */
export function nextRun(
  cells: PhoneCells,
  attempts: readonly PhoneAttempt[],
): { index: number; attempt: number } | null {
  for (const [index, { cell }] of cells.cells.entries()) {
    const mine = attempts.filter((attempt) => attempt.cell === cell);
    if (mine.some(settles) || mine.length >= cells.settings.attempts) continue;
    return { index, attempt: mine.length };
  }
  return null;
}
