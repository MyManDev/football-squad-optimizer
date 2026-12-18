/**
 * What the worker posts for one request once its solver has loaded: the answer, or why
 * there is none. A request with a chip calendar is answered in steps, so the plan is not
 * held back by the chips: the plain plan as soon as it is solved (`plan`), with its own
 * solving time, a count as each of the calendar's fifteens is solved (`fifteen`), then all of
 * them (`calendar`). All come from the one run, so the plain plan is solved once and every
 * solve shares the run's one ceiling. A failure after the plan was posted loses the
 * calendar, never the plan.
 */

import type { LpSolver } from "./lp/problem";
import { solveRequest, type DevicePlanRequest } from "./requests";
import { DevicePlanRefused, DeviceWeekInfeasible } from "./solve/week";
import { MissingDevicePreferenceInput } from "./preferences";
import type { CalendarFifteens } from "./chipCalendar/fifteens";
import type { DevicePlanAnswer } from "./types";

export type DevicePlanReply =
  | { id: number; kind: "ready" }
  | { id: number; kind: "answer"; answer: DevicePlanAnswer }
  | { id: number; kind: "plan"; answer: DevicePlanAnswer }
  /** After the plan, how many of the calendar's fifteens are solved. */
  | { id: number; kind: "fifteen"; done: number }
  | {
      id: number;
      kind: "calendar";
      /** Null where a fifteen was refused or the run failed. */
      fifteens: CalendarFifteens | null;
      /** The whole run's solving time: the plain plan and every fifteen. */
      seconds: number;
    }
  | { id: number; kind: "refused"; status: string; stage: string; primaryInfeasible?: true }
  | { id: number; kind: "failed"; inputsUnavailable?: true };

export function replyTo(
  solver: LpSolver,
  request: DevicePlanRequest,
  post: (reply: DevicePlanReply) => void,
  now: () => number = () => performance.now(),
): void {
  const { id } = request;
  const started = now();
  let planned: DevicePlanAnswer | undefined;
  const onPlan = (answer: DevicePlanAnswer) => {
    planned = answer;
    post({ id, kind: "plan", answer });
  };
  let reply: DevicePlanReply;
  try {
    const answer = solveRequest(solver, request, now, onPlan, (done) =>
      post({ id, kind: "fifteen", done }),
    );
    reply =
      planned && !request.alternatives
        ? { id, kind: "calendar", fifteens: answer.fifteens ?? null, seconds: answer.seconds }
        : { id, kind: "answer", answer };
  } catch (error) {
    if (planned) {
      reply = request.alternatives
        ? { id, kind: "answer", answer: planned }
        : { id, kind: "calendar", fifteens: null, seconds: (now() - started) / 1000 };
    } else if (error instanceof DevicePlanRefused) {
      reply = {
        id,
        kind: "refused",
        status: error.status,
        stage: error.stage,
        ...(error instanceof DeviceWeekInfeasible ? { primaryInfeasible: true } : {}),
      };
    } else {
      reply = {
        id,
        kind: "failed",
        ...(error instanceof MissingDevicePreferenceInput ? { inputsUnavailable: true } : {}),
      };
    }
  }
  post(reply);
}
