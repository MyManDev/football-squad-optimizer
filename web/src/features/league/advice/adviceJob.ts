/**
 * What an advice job is and how long it waits: its phases, its patience and the reasons it
 * stops, the plain half of `useAdviceJob.ts`, so a module that plans a request needs no React.
 */

import type { WindowSize } from "../../../lib/decisionVocabulary";
import type { EntryAdvice, LeagueViewEnvelope } from "../types";
import type {
  AdviceJobProgress,
  AdviceJobWorkers,
  AdviceRequest,
  AdviceSource,
} from "./adviceClient";
import { adviceRequestKey } from "./adviceJobStore";
import type { PlanInfeasibility } from "../types/planInfeasibility";

/** The longest one refused poll waits, whatever the service's `Retry-After` asks. */
export const REFUSAL_PAUSE_CEILING_MS = 60_000;

/** How long the solver has after this client first sees it running, per window. */
export const PATIENCE_MS: Record<WindowSize, number> = { 1: 180_000, 3: 360_000, 5: 600_000 };

export const QUEUE_PATIENCE_MS = 15 * 60_000;

/** The page's own reasons for a failure, beside the service's codes. */
export const PATIENCE_EXHAUSTED = "PATIENCE_EXHAUSTED";

export const ANSWER_UNREADABLE = "ANSWER_UNREADABLE";

export const ANSWER_MISMATCH = "ANSWER_MISMATCH";

export const ANSWER_OTHER_CAPTURE = "ANSWER_OTHER_CAPTURE";

/**
 * The answer a selection already received, carried by a later attempt for that same
 * selection while it runs and after it fails or is refused. Pressing Compute again replaces
 * the state with the new attempt, and an attempt with no answer of its own would otherwise
 * take the plan off the page because a second request did not succeed.
 */
export interface EarlierAnswer {
  envelope: LeagueViewEnvelope<EntryAdvice>;
  source: AdviceSource;
}

export interface WaitingPhase {
  phase: "waiting";
  request: AdviceRequest;
  jobId: string;
  /** Where the job stands, as the service said it; null until it has, after a reload. */
  status: "queued" | "running" | null;
  fallback: LeagueViewEnvelope<EntryAdvice> | null;
  earlier?: EarlierAnswer | null;
  /** The job's place in line while it is queued; absent until the service says it. */
  queuePosition?: number;
  /** The documents solved while it runs; absent until the service says it. */
  progress?: AdviceJobProgress;
  /** The workers at work; absent until the service says it. */
  workers?: AdviceJobWorkers;
  /** How many times the service has answered this wait, so the page can mark each answer. */
  answers?: number;
}

export type ComputePhase =
  | { phase: "idle" }
  | { phase: "requesting"; request: AdviceRequest; earlier?: EarlierAnswer | null }
  | WaitingPhase
  | {
      phase: "done";
      request: AdviceRequest;
      envelope: LeagueViewEnvelope<EntryAdvice>;
      source: AdviceSource;
      deviceAlternativesPending?: boolean;
    }
  | {
      phase: "unavailable";
      request: AdviceRequest;
      reason?: string | null;
      earlier?: EarlierAnswer | null;
    }
  | {
      phase: "failed";
      request: AdviceRequest;
      /** A service code or one of the page's own; the panel turns it into a sentence. */
      reason?: string | null;
      retryAfterSeconds?: number | null;
      infeasibility?: PlanInfeasibility;
      terminalJobId?: string;
      earlier?: EarlierAnswer | null;
    };

export interface AdviceJob {
  state: ComputePhase;
  compute: (request: AdviceRequest) => void;
  /** Pick up a wait this tab began before a reload; false when there is none to pick up. */
  resume?: (request: AdviceRequest) => boolean;
  /** Read once without starting a job; an absent, stale or unreadable answer stays silent. */
  readCached?: (request: AdviceRequest) => void;
  reset: () => void;
}

/** Whether two requests ask the same question: same member, strategy, window, rival and switches. */
export function sameAdviceRequest(left: AdviceRequest, right: AdviceRequest): boolean {
  return (
    adviceRequestKey(left) === adviceRequestKey(right) &&
    left.run?.run_id === right.run?.run_id &&
    left.run?.stage === right.run?.stage &&
    (left.deviceAlternatives ?? false) === (right.deviceAlternatives ?? false) &&
    (left.deviceRun ?? false) === (right.deviceRun ?? false) &&
    left.priorityMain === right.priorityMain &&
    JSON.stringify(left.shownDeviceMain) === JSON.stringify(right.shownDeviceMain) &&
    left.leagueId === right.leagueId &&
    left.entryId === right.entryId &&
    left.strategy === right.strategy &&
    left.window === right.window &&
    left.season === right.season &&
    left.gameweek === right.gameweek &&
    (left.rivalEntryId ?? null) === (right.rivalEntryId ?? null) &&
    (left.top100Weight ?? 0) === (right.top100Weight ?? 0) &&
    (left.managersWord ?? false) === (right.managersWord ?? false) &&
    (left.chip ?? null) === (right.chip ?? null) &&
    (left.model ?? "current") === (right.model ?? "current")
  );
}
