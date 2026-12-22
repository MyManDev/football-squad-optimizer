/**
 * What the DecisionOPT workspace derives from its state on each render, as plain functions:
 * what the service's grant allows, what a failed run offers to repair, and the prices of the
 * member's preferences with the plan that takes them all.
 */

import type { UseQueryResult } from "@tanstack/react-query";
import type { Language } from "../../../i18n/messages";
import {
  capabilitiesForPage,
  llmoptEnabledForWindow,
  type AdviceCapabilities,
} from "../advice/adviceCapabilities";
import type { ComputePhase } from "../advice/adviceJob";
import { priorityOutcomes, type PreferenceBundleResult } from "../advice/preferenceBundle";
import type { EntrySquad } from "../types";
import { combinedCandidates, prepareCombined } from "./combinedPlan";
import { ruleLabel, type LLMOptCopy } from "./copy";
import type { CatalogPlayer, PlanDraft } from "./intent";
import { expectedNet, samePlan } from "./planComparison";
import { explainDraftConflict, type ConflictContext } from "./planConflicts";
import type { PreferencePrice } from "./PlanResult";
import { preferencePrice } from "./planResults";
import type { PlanRevision } from "./planRevision";
import {
  requestFor,
  restoreRun,
  type PlanRequest,
  type PlanRun,
  type PreparedPlans,
} from "./planRun";
import type { PlanConfirmation, PlanSession } from "./planSession";
import { alternativeStates, isWorking, type PlanJobs, type SlotName } from "./planSlots";
import { preferencePlanProblem } from "./preferenceExecution";
import { confirmationProblem } from "./releaseRun";
import { ruleRepairChoices } from "./ruleRepairChoices";

/**
 * The prices of the member's preferences and the plan with all of them: each preference's
 * price against the base plan, whether every single price is in (`singlesIn`) and which
 * preferences the combined plan takes (`combinedChoice`), and what the page shows of them
 * (`priceRows`, `combinedRules`, `combinedCost`, a problem with the priority plan).
 */
export function priceState({
  baseState,
  jobs,
  states,
  run,
  players,
  copy,
  closed,
  restoredRun,
  restored,
  draft,
  conflictContext,
  computing,
  execution,
  bundleResult,
  savedRun,
  bundleState,
}: {
  baseState: ComputePhase;
  jobs: PlanJobs;
  states: Record<SlotName, ComputePhase>;
  run: PlanRun | null;
  players: readonly CatalogPlayer[];
  copy: LLMOptCopy;
  closed: boolean;
  restoredRun: PlanRun | null;
  restored: PlanSession | null;
  draft: PlanDraft;
  conflictContext: ConflictContext;
  computing: boolean;
  execution: PlanRequest | null;
  bundleResult: PreferenceBundleResult | undefined;
  savedRun: PlanConfirmation | undefined;
  bundleState: ComputePhase;
}) {
  const baseAnswer = baseState.phase === "done" ? baseState.envelope.payload : undefined;
  const alternatives = alternativeStates({ ...jobs, states });
  const priceReview =
    run?.prices.map((target) => {
      const price = preferencePrice(
        target,
        ruleLabel(target.rule, players, copy),
        baseState,
        alternatives,
        !closed && (run !== restoredRun || restored?.confirmation?.followups === undefined),
      );
      if (target.outcome === "conflict")
        price.detail = explainDraftConflict(
          { ...draft, hard: [...draft.hard, target.rule] },
          conflictContext,
        );
      return { outcome: target.outcome, price };
    }) ?? [];
  // The plan with all preferences starts once the base and every single price are in, so no
  // more than three jobs run at once and a run makes at most four.
  const answered = (state: ComputePhase) =>
    state.phase === "done" || state.phase === "failed" || state.phase === "unavailable";
  const singlesIn =
    !!run &&
    !run.scenario &&
    run.prices.length > 0 &&
    baseState.phase === "done" &&
    baseState.request === run.baseRequest &&
    !computing &&
    run.slots.every((slot, index) => !slot.request || answered(alternatives[index]!));
  const combinedChoice = run && singlesIn ? combinedCandidates(run, priceReview) : null;
  // A rule with no slot of its own is priced in the plan with all preferences, or named as
  // left out of it.
  const program = execution?.preferenceBundle?.program;
  const combined =
    bundleResult?.selected?.status === "done"
      ? bundleResult.applied
      : run && savedRun?.combined
        ? prepareCombined(run, savedRun.combined).applied
        : undefined;
  const combinedPending =
    !closed &&
    (isWorking(baseState.phase) ||
      (baseState.phase === "done" &&
        (computing || singlesIn || savedRun?.followups === undefined)));
  const priceRows = priceReview.map(({ outcome, price }, index): PreferencePrice => {
    if (outcome !== "skipped") return price;
    const { key, label, ceiling } = price;
    if (combined)
      return { key, label, ceiling, status: combined.includes(index) ? "combined" : "leftOut" };
    return combinedPending ? { key, label, ceiling, status: "pending" } : price;
  });
  const softRules = run?.inputs.draft.soft ?? [];
  const combinedState = states.combined;
  const priorityResult =
    combinedState.phase === "done"
      ? combinedState.envelope.payload.priority_preferences
      : undefined;
  const outcomes =
    program && priorityResult ? priorityOutcomes(priorityResult, program) : undefined;
  const combinedRules = softRules.map((rule, index) => ({
    label: ruleLabel(rule, players, copy),
    outcome: program
      ? outcomes?.[index]
      : combined?.includes(index)
        ? ("applied" as const)
        : ("left-out" as const),
  }));
  if (!program)
    combinedRules.sort(
      (a, b) => Number(a.outcome === "left-out") - Number(b.outcome === "left-out"),
    );
  const problem = program ? preferencePlanProblem(bundleState) : undefined;
  const combinedNet =
    combinedState.phase === "done" ? expectedNet(combinedState.envelope.payload) : null;
  const baseNet = baseAnswer ? expectedNet(baseAnswer) : null;
  const combinedCost =
    combinedState.phase === "done" && combinedState.envelope.payload.priority_preferences
      ? combinedState.envelope.payload.priority_preferences.total_cost
      : combinedNet === null || baseNet === null
        ? undefined
        : samePlan(baseState, combinedState)
          ? 0
          : Math.max(0, baseNet - combinedNet);
  return {
    singlesIn,
    combinedChoice,
    alternatives,
    priceReview,
    baseAnswer,
    combinedState,
    priceRows,
    priorityResult,
    problem,
    combined,
    combinedRules,
    combinedCost,
  } as const;
}

/**
 * What the page offers when the base plan failed or a saved search for repairs is there: the
 * failure and its diagnosis, the verified repairs to choose from (`analysis`), a saved conflict
 * the grant no longer repairs, and whether the main compute button waits for a repair
 * (`mainBlocked`) or retries the failed run (`retryRunId`).
 */
export function repairState({
  vNext,
  currentCapabilities,
  savedRun,
  baseState,
  run,
  draft,
  reference,
  held,
  squad,
  publicTeams,
  conflictContext,
  language,
  copy,
}: {
  vNext: boolean;
  currentCapabilities: AdviceCapabilities | null;
  savedRun: PlanConfirmation | undefined;
  baseState: ComputePhase;
  run: PlanRun | null;
  draft: PlanDraft;
  reference: PlanRevision | undefined;
  held: Set<number>;
  squad: EntrySquad;
  publicTeams: boolean;
  conflictContext: ConflictContext;
  language: Language;
  copy: LLMOptCopy;
}) {
  const repairsEnabled = vNext && currentCapabilities?.verifiedRepairs === true;
  const oldSearch = savedRun?.repairSearch;
  const failure =
    baseState.phase === "failed" || baseState.phase === "unavailable" ? baseState : null;
  const failureCode = failure?.reason ?? oldSearch?.failureCode;
  const failureDetails = failure?.phase === "failed" ? failure.infeasibility : oldSearch?.diagnosis;
  const diagnosedRequest =
    failure?.request ??
    run?.baseRequest ??
    (oldSearch?.diagnosis && savedRun
      ? restoreRun(
          { draft, reference, confirmation: { ...savedRun, repairSearch: undefined } },
          held,
          (window) => requestFor(squad, publicTeams, window),
        )?.baseRequest
      : undefined);
  const heldChipsForRepair = currentCapabilities?.chipsByEntry?.[String(squad.entry.entry_id)];
  const repairAnalysis =
    currentCapabilities && (repairsEnabled || oldSearch) && !draft.scenario
      ? ruleRepairChoices(draft, {
          ...conflictContext,
          language,
          heldChips: heldChipsForRepair ?? (oldSearch && savedRun.wildcardNotHeld ? [] : null),
          freeTransfers: squad.free_transfers_known ? squad.free_transfers : null,
          heldClubs: new Map(
            [...squad.starting_xi, ...squad.bench].map((player) => [player.player_id, player.team]),
          ),
          bankTenths: squad.bank_tenths,
          request: diagnosedRequest ?? undefined,
          failureCode,
          diagnosis: failureDetails,
        })
      : null;
  const analysis = repairsEnabled ? repairAnalysis : null;
  const savedConflict =
    oldSearch && currentCapabilities && !repairsEnabled
      ? repairAnalysis?.status === "conflict"
        ? repairAnalysis.sentence
        : copy.repairs.conflict
      : null;
  const retryRunId =
    failure && analysis && analysis.status !== "conflict" ? failure.request.run?.run_id : undefined;
  const mainBlocked = !!analysis && !retryRunId;
  return {
    failure,
    heldChipsForRepair,
    failureDetails,
    failureCode,
    repairsEnabled,
    mainBlocked,
    retryRunId,
    savedConflict,
    analysis,
  };
}

/**
 * What the service's grant, read on this visit, lets the page do: the capabilities that hold
 * for this squad and week (`currentCapabilities`, null until read after mount), whether the
 * rule-led plans (`vNext`) and priorities are on, whether a saved draft holds priorities the
 * grant no longer takes, and whether a run can go on (`canContinue`).
 */
export function capabilityState({
  restoreCapabilities,
  squad,
  plans,
  draft,
  run,
  restoredRun,
}: {
  restoreCapabilities: Pick<
    UseQueryResult<AdviceCapabilities | null>,
    "data" | "isError" | "isFetchedAfterMount"
  >;
  squad: EntrySquad;
  plans: PreparedPlans;
  draft: PlanDraft;
  run: PlanRun | null;
  restoredRun: PlanRun | null;
}) {
  const restoreMode = capabilitiesForPage(restoreCapabilities.data, {
    leagueId: squad.league_id,
    season: squad.season,
    gameweek: squad.gameweek,
    snapshotId: squad.source_snapshot_id,
  });
  const currentCapabilities =
    restoreCapabilities.isFetchedAfterMount && !restoreCapabilities.isError ? restoreMode : null;
  const vNext = llmoptEnabledForWindow(currentCapabilities, plans.window);
  const prioritiesEnabled =
    vNext &&
    (currentCapabilities?.preferenceBundles === true ||
      (plans.window === 1 && currentCapabilities?.devicePreferenceBundles === true));
  const incompatiblePriorities =
    restoreCapabilities.isFetchedAfterMount &&
    !!restoreMode &&
    confirmationProblem(draft, plans.window, restoreMode) === "individualLimitsOnly";
  const canContinue =
    (run !== restoredRun && !run?.inputs.request.run) ||
    (!!currentCapabilities &&
      llmoptEnabledForWindow(currentCapabilities, run?.inputs.request.window ?? plans.window) ===
        !!run?.inputs.request.run &&
      (!run?.inputs.request.deviceRun || currentCapabilities.devicePreferenceBundles === true) &&
      (!run?.inputs.paths3w || currentCapabilities.threeWeekPaths === true) &&
      (!run?.inputs.bundleMode ||
        (run.inputs.request.deviceRun
          ? currentCapabilities.devicePreferenceBundles === true
          : currentCapabilities.preferenceBundles === true))) ||
    // Older confirmations can retry their identity-free requests after a failed capability read.
    (run === restoredRun &&
      !run?.inputs.request.run &&
      !run?.inputs.bundleMode &&
      restoreCapabilities.isFetchedAfterMount &&
      (restoreCapabilities.isError || restoreCapabilities.data === null));
  return { incompatiblePriorities, vNext, currentCapabilities, canContinue, prioritiesEnabled };
}
