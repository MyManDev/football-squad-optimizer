/** The DecisionOPT workspace's run, started, resumed and carried on by its effects. */

import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect } from "react";
import type { AdviceCapabilities } from "../advice/adviceCapabilities";
import type { ComputePhase } from "../advice/adviceJob";
import type { EntrySquad } from "../types";
import { ORIGIN } from "./adviceOrigin";
import { prepareCombined } from "./combinedPlan";
import type { PlanDraft } from "./intent";
import { deadlineOpen } from "./planDeadline";
import type { PlanRevision } from "./planRevision";
import type { PlanRequest, PlanRun } from "./planRun";
import type { PlanSession, PlanSessionStore } from "./planSession";
import {
  ALTERNATIVE_SLOTS,
  followupRequests,
  restoredSlot,
  type JobControls,
  type SlotName,
} from "./planSlots";

/**
 * What starts and resumes a run's jobs, once its inputs allow: a restored run's jobs resumed
 * (or read from the cache, or asked again while the deadline is open), the explicit
 * alternatives after the base plan, the priority bundle, the follow-ups the base plan names,
 * and the plan with all preferences once every single price is in. Each saves what it started
 * with the session, so a reload resumes the same jobs.
 */
export function useRunDriver({
  run,
  restoredRun,
  restoreCapabilities,
  canContinue,
  restored,
  deadline,
  squad,
  controls,
  savedReplayProof,
  execution,
  incompleteRun,
  baseState,
  session,
  bundleState,
  draft,
  reference,
  singlesIn,
  combinedChoice,
}: {
  run: PlanRun | null;
  restoredRun: PlanRun | null;
  restoreCapabilities: Pick<UseQueryResult<AdviceCapabilities | null>, "isFetchedAfterMount">;
  canContinue: boolean;
  restored: PlanSession | null;
  deadline: string | null;
  squad: EntrySquad;
  controls: Record<SlotName, JobControls>;
  savedReplayProof: boolean | undefined;
  execution: PlanRequest | null;
  incompleteRun: boolean;
  baseState: ComputePhase;
  session: PlanSessionStore;
  bundleState: ComputePhase;
  draft: PlanDraft;
  reference: PlanRevision | undefined;
  singlesIn: boolean;
  combinedChoice: number[] | null;
}) {
  useEffect(() => {
    if (!run || run !== restoredRun || (!!ORIGIN && !restoreCapabilities.isFetchedAfterMount))
      return;
    let active = true;
    // A reload can land before a started job's id was stored, which leaves nothing to resume.
    // Such a slot asks again while the deadline is open: the service answers a computed request
    // from its cache and joins a request still running to its open job.
    const askAgain =
      canContinue &&
      restored?.confirmation?.sending === true &&
      deadlineOpen(deadline, squad.gameweek);
    const restore = (request: PlanRequest, job: JobControls) => {
      if (job.resume?.(request)) return;
      if (askAgain) job.compute(request);
      else job.readCached?.(request);
    };
    // React can replay mount effects. Wait until their cleanup has completed before resuming.
    queueMicrotask(() => {
      if (!active) return;
      if (run.baseRequest) restore(run.baseRequest, controls.base);
      if (!run.inputs.request.run) {
        ALTERNATIVE_SLOTS.forEach((name, index) => {
          const request = restoredSlot(run, index, restored?.confirmation?.followups?.[index]);
          if (request && !(run.scenario && savedReplayProof)) restore(request, controls[name]);
        });
        if (restored?.confirmation?.combined?.length) {
          const { request } = prepareCombined(run, restored.confirmation.combined);
          if (request) restore(request, controls.combined);
        }
      }
    });
    return () => {
      active = false;
    };
  }, [
    run,
    restoredRun,
    restored,
    savedReplayProof,
    deadline,
    squad.gameweek,
    controls,
    restoreCapabilities.isFetchedAfterMount,
    canContinue,
  ]);

  useEffect(() => {
    if (
      !run?.inputs.request.run ||
      execution ||
      incompleteRun ||
      baseState.phase !== "done" ||
      baseState.request !== run.baseRequest
    )
      return;
    const confirmed = session.confirmation;
    const restoring = run === restoredRun;
    const restore = (request: PlanRequest, slot: JobControls) => {
      if (slot.resume?.(request)) return;
      if (canContinue && confirmed?.sending && deadlineOpen(deadline, squad.gameweek))
        slot.compute(request);
      else slot.readCached?.(request);
    };
    ALTERNATIVE_SLOTS.forEach((name, index) => {
      const slot = run.slots[index];
      if (restoring) {
        const request = restoredSlot(run, index, confirmed?.followups?.[index]);
        if (request && !(run.scenario && savedReplayProof)) restore(request, controls[name]);
      } else if (canContinue && slot?.kind === "explicit" && slot.request)
        controls[name].compute(slot.request);
    });
    if (restoring && confirmed?.combined?.length) {
      const { request } = prepareCombined(run, confirmed.combined);
      if (request) restore(request, controls.combined);
    }
  }, [
    run,
    restoredRun,
    baseState,
    session,
    savedReplayProof,
    deadline,
    squad.gameweek,
    controls,
    incompleteRun,
    execution,
    canContinue,
  ]);

  useEffect(() => {
    if (
      !execution ||
      !run ||
      incompleteRun ||
      baseState.phase !== "done" ||
      baseState.request !== run.baseRequest ||
      bundleState.phase !== "idle"
    )
      return;
    if (run === restoredRun) {
      if (controls.first.resume?.(execution)) return;
      if (canContinue && session.confirmation?.sending && deadlineOpen(deadline, squad.gameweek))
        controls.first.compute(execution);
      else controls.first.readCached?.(execution);
    } else if (canContinue) controls.first.compute(execution);
  }, [
    execution,
    run,
    restoredRun,
    incompleteRun,
    baseState,
    bundleState,
    controls,
    session,
    deadline,
    squad.gameweek,
    canContinue,
  ]);

  useEffect(() => {
    const confirmed = session.confirmation;
    if (
      !canContinue ||
      !run?.automaticBasis ||
      execution ||
      incompleteRun ||
      baseState.phase !== "done" ||
      baseState.request !== run.baseRequest ||
      !confirmed ||
      confirmed.followups !== undefined
    )
      return;
    if (!deadlineOpen(deadline, squad.gameweek)) return;
    const followups = followupRequests(run, baseState.envelope.payload);
    session.save({
      draft,
      reference,
      confirmation: {
        ...confirmed,
        followups: followups.map((followup) => followup?.alternative ?? null),
        ...(followups.some(Boolean) ? { sending: true as const } : {}),
      },
    });
    ALTERNATIVE_SLOTS.forEach((slot, index) => {
      const followup = followups[index];
      if (followup) controls[slot].compute(followup.request);
    });
  }, [
    baseState,
    run,
    deadline,
    squad.gameweek,
    controls,
    session,
    draft,
    reference,
    incompleteRun,
    execution,
    canContinue,
  ]);
  useEffect(() => {
    const confirmed = session.confirmation;
    if (
      !run ||
      execution ||
      incompleteRun ||
      !canContinue ||
      !singlesIn ||
      !confirmed ||
      confirmed.followups === undefined ||
      confirmed.combined !== undefined ||
      !deadlineOpen(deadline, squad.gameweek)
    )
      return;
    const plan = combinedChoice
      ? prepareCombined(run, combinedChoice)
      : { applied: [], request: null };
    session.save({
      draft,
      reference,
      confirmation: {
        ...confirmed,
        combined: plan.applied,
        ...(plan.request ? { sending: true as const } : {}),
      },
    });
    if (plan.request) controls.combined.compute(plan.request);
  }, [
    run,
    singlesIn,
    combinedChoice,
    deadline,
    squad.gameweek,
    controls,
    session,
    draft,
    reference,
    incompleteRun,
    execution,
    canContinue,
  ]);
}
