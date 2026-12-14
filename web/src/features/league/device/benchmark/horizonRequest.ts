/** The unadmitted worker's plain horizon request, outside the member page's bundle. */
import type { LpSolver } from "../lp/problem";
import type { DevicePlanRequest } from "../requests";
import { solveHorizon, type DeviceHorizonAnswer } from "../solve/horizon";
import { DevicePlanRefused } from "../solve/week";

export type HorizonRequest = DevicePlanRequest & { window: 3 | 5 };

export const HORIZON_CEILING_SECONDS = 60;

export type HorizonReply =
  | { id: number; kind: "answer"; answer: DeviceHorizonAnswer }
  | { id: number; kind: "refused"; status: string; stage: string }
  | { id: number; kind: "failed"; inputsUnavailable?: true };

export function horizonReply(solver: LpSolver, request: HorizonRequest): HorizonReply {
  const { id, document, entry, window } = request;
  try {
    if (
      (window !== 3 && window !== 5) ||
      request.chip != null ||
      (request.top100Weight ?? 0) !== 0 ||
      request.chipGains?.length ||
      request.preferences ||
      request.preferenceBundle ||
      request.alternatives ||
      request.priorityReference ||
      request.priorityMain
    )
      throw new DevicePlanRefused("unsupported horizon selection", "plan");
    return { id, kind: "answer", answer: solveHorizon(solver, document, entry, window) };
  } catch (error) {
    if (error instanceof DevicePlanRefused) {
      return { id, kind: "refused", status: error.status, stage: error.stage };
    }
    return { id, kind: "failed" };
  }
}
