import { isDecisionInformation, type DecisionInformation } from "../types/informationFacts";
/**
 * What the compute service will answer right now: `league_capabilities_v1`, checked.
 *
 * The published index says what was solved and written to the static tree. This document
 * is the other authority, and only a build with a configured service ever reads it: the
 * strategies and windows the service computes, and whether the current capture has the
 * input the Top 100 setting and the manager's word are each computed from. It is validated
 * like every other document the page reads; a shape this module does not recognise is no
 * capabilities at all, and the page stays what the static site is.
 *
 * The contract names no windows per switch, so the two rules the service applies are
 * written here once: a Top 100 setting may be asked wherever the plan itself may, and the
 * manager's word on the one-week pure-points plan only.
 */

import type { WindowSize } from "../../../lib/decisionVocabulary";
import { LeagueDataError } from "../dataErrors";
import type { EntrySquad } from "../types";
import { isMemberChip, type MemberChip } from "../types/chipChoice";
import { isTop100Weight, type Top100Weight } from "../types/top100";

export const LEAGUE_CAPABILITIES_CONTRACT = "league_capabilities_v1";

/**
 * What the service answers for a team outside its published leagues (#1327): the plain
 * one-week plan through its public route, on the capture the member's squad names. The
 * service publishes no capabilities document for such a team yet, so the page states this
 * one itself; a public capabilities route replaces it when the service answers more.
 */
export function publicEntryCapabilities(squad: EntrySquad): AdviceCapabilities {
  return {
    leagueId: squad.league_id,
    captureSnapshotId: squad.source_snapshot_id ?? "",
    season: squad.season,
    gameweek: squad.gameweek,
    strategies: { "saf-puan": { windows: [1], requiresRival: false } },
    preferences: false,
    top100Weights: [0],
    managersWord: false,
  };
}

export interface StrategyCapability {
  windows: WindowSize[];
  requiresRival: boolean;
}

export interface AdviceCapabilities {
  verifiedRepairs?: true;
  transferPackages?: true;
  threeWeekPaths?: true;
  planDataId?: string;
  llmoptVNext?: true;
  llmoptVNextThreeWeek?: true;
  decisionInformation?: DecisionInformation;
  leagueId: number;
  captureSnapshotId: string;
  season: string;
  gameweek: number;
  strategies: Record<string, StrategyCapability>;
  /** The settings the service would accept now; zero is always one of them. */
  preferences?: boolean;
  preferenceBundles?: boolean;
  /** Browser-private support; it does not advertise a server capability at three weeks. */
  devicePreferenceBundles?: true;
  models?: ("current" | "football")[];
  top100Weights: Top100Weight[];
  managersWord: boolean;
  /** Missing member means unknown history; an empty list means no held chips. */
  chipStrategyWindows?: WindowSize[];
  chipsByEntry?: Record<string, MemberChip[]>;
}

export class AdviceCapabilitiesError extends LeagueDataError {}

/** A current master grant opens one week; three weeks needs its own grant as well. */
export function llmoptEnabledForWindow(
  capabilities: AdviceCapabilities | null | undefined,
  window: number,
) {
  return (
    capabilities?.llmoptVNext === true &&
    (window === 1 || (window === 3 && capabilities.llmoptVNextThreeWeek === true))
  );
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isWindow(value: unknown): value is WindowSize {
  return value === 1 || value === 3 || value === 5;
}

/** The document as the page uses it, or an error naming the first thing that is wrong. */
export function checkedCapabilities(value: unknown, leagueId: number): AdviceCapabilities {
  if (!record(value) || value.contract_version !== LEAGUE_CAPABILITIES_CONTRACT) {
    throw new AdviceCapabilitiesError("Not a league capabilities document.");
  }
  if (value.league_id !== leagueId) {
    throw new AdviceCapabilitiesError("The capabilities answer another league.");
  }
  if (
    typeof value.capture_snapshot_id !== "string" ||
    !value.capture_snapshot_id ||
    typeof value.season !== "string" ||
    !value.season ||
    !Number.isSafeInteger(value.gameweek) ||
    (value.gameweek as number) < 1
  ) {
    throw new AdviceCapabilitiesError("The capabilities name no capture, season or gameweek.");
  }
  if (!record(value.strategies) || !record(value.top100) || !record(value.managers_word)) {
    throw new AdviceCapabilitiesError("The capabilities have no strategies or switches.");
  }
  if (
    value.plan_data_id !== undefined &&
    (typeof value.plan_data_id !== "string" || !/^[0-9a-f]{64}$/.test(value.plan_data_id))
  )
    throw new AdviceCapabilitiesError("Invalid plan data identity.");
  if (value.transfer_packages !== undefined && typeof value.transfer_packages !== "boolean")
    throw new AdviceCapabilitiesError("Invalid transfer package capability.");
  if (value.verified_repairs !== undefined && typeof value.verified_repairs !== "boolean")
    throw new AdviceCapabilitiesError("Invalid verified repair capability.");
  if (value.three_week_paths !== undefined && typeof value.three_week_paths !== "boolean")
    throw new AdviceCapabilitiesError("Invalid three-week path capability.");
  const strategies: Record<string, StrategyCapability> = {};
  for (const [slug, row] of Object.entries(value.strategies)) {
    if (
      !record(row) ||
      typeof row.requires_rival !== "boolean" ||
      !Array.isArray(row.windows) ||
      !row.windows.every(isWindow)
    ) {
      throw new AdviceCapabilitiesError(`Strategy ${slug} has an invalid capability.`);
    }
    strategies[slug] = {
      windows: [...new Set(row.windows as WindowSize[])],
      requiresRival: row.requires_rival,
    };
  }
  const { available, weights } = value.top100;
  if (
    typeof available !== "boolean" ||
    !Array.isArray(weights) ||
    !weights.every((weight) => Number.isSafeInteger(weight)) ||
    typeof value.managers_word.available !== "boolean"
  ) {
    throw new AdviceCapabilitiesError("The capabilities state a switch this page cannot read.");
  }
  // A setting this page has no radio for is not offered here; zero needs no offer.
  const offered = available ? weights.filter(isTop100Weight).filter((weight) => weight !== 0) : [];
  let chipStrategyWindows: WindowSize[] | undefined;
  let chipsByEntry: Record<string, MemberChip[]> | undefined;
  if (value.chips !== undefined) {
    if (!record(value.chips) || !record(value.chips.held_by_entry)) {
      throw new AdviceCapabilitiesError("The capabilities have no member chip list.");
    }
    if (value.chips.strategy !== undefined) {
      const strategy = value.chips.strategy;
      if (
        !record(strategy) ||
        (strategy.version !== "model_opportunity_reservation_v1" &&
          strategy.version !== "model_opportunity_reservation_v2" &&
          strategy.version !== "dated_joint_opportunity_v3") ||
        !Array.isArray(strategy.windows) ||
        !strategy.windows.every(isWindow)
      )
        throw new AdviceCapabilitiesError("Invalid chip strategy capabilities.");
      chipStrategyWindows = [...new Set(strategy.windows as WindowSize[])];
    }
    chipsByEntry = {};
    for (const [entry, chips] of Object.entries(value.chips.held_by_entry)) {
      if (
        !/^[1-9][0-9]*$/.test(entry) ||
        !Number.isSafeInteger(Number(entry)) ||
        !Array.isArray(chips) ||
        !chips.every(isMemberChip) ||
        new Set(chips).size !== chips.length
      ) {
        throw new AdviceCapabilitiesError("The capabilities have an invalid member chip list.");
      }
      chipsByEntry[entry] = chips;
    }
  }
  if (
    value.models !== undefined &&
    (!Array.isArray(value.models) ||
      !value.models.every((m) => m === "current" || m === "football"))
  )
    throw new AdviceCapabilitiesError("Invalid model capabilities.");
  if (
    value.preferences !== undefined &&
    (!record(value.preferences) || typeof value.preferences.available !== "boolean")
  )
    throw new AdviceCapabilitiesError("Invalid preference capabilities.");
  if (
    value.decision_information !== undefined &&
    !isDecisionInformation(value.decision_information)
  )
    throw new AdviceCapabilitiesError("Invalid decision information.");
  return {
    ...(value.llmopt_vnext === true && value.verified_repairs === true
      ? { verifiedRepairs: true as const }
      : {}),
    ...(value.llmopt_vnext === true ? { llmoptVNext: true as const } : {}),
    ...(value.llmopt_vnext === true && value.llmopt_vnext_three_week === true
      ? { llmoptVNextThreeWeek: true as const }
      : {}),
    ...(value.decision_information === undefined
      ? {}
      : { decisionInformation: value.decision_information as DecisionInformation }),
    ...(value.preferences === undefined
      ? {}
      : { preferences: record(value.preferences) && value.preferences.available === true }),
    ...(value.models === undefined ? {} : { models: value.models as ("current" | "football")[] }),
    ...(value.llmopt_vnext === true && typeof value.plan_data_id === "string"
      ? { planDataId: value.plan_data_id }
      : {}),
    ...(value.llmopt_vnext === true && value.transfer_packages === true
      ? { transferPackages: true }
      : {}),
    ...(value.llmopt_vnext === true &&
    value.llmopt_vnext_three_week === true &&
    value.three_week_paths === true
      ? { threeWeekPaths: true }
      : {}),
    leagueId,
    captureSnapshotId: value.capture_snapshot_id,
    season: value.season,
    gameweek: value.gameweek as number,
    strategies,
    ...(value.llmopt_vnext === true &&
    record(value.preference_bundles) &&
    value.preference_bundles.version === "llmopt_preference_bundle_v1"
      ? { preferenceBundles: true }
      : {}),
    top100Weights: [0, ...new Set(offered)],
    managersWord: value.managers_word.available,
    ...(chipStrategyWindows === undefined ? {} : { chipStrategyWindows }),
    ...(chipsByEntry === undefined ? {} : { chipsByEntry }),
  };
}

/**
 * The capabilities, if they speak about the page on screen: the same league, season and
 * gameweek, and the same capture as the squad shown. A service working from another
 * capture would answer with a plan this page has to refuse, minutes later; saying so
 * before the request is the kinder order.
 */
export function capabilitiesForPage(
  capabilities: AdviceCapabilities | null | undefined,
  page: { leagueId: number; season: string; gameweek: number; snapshotId?: string | null },
): AdviceCapabilities | null {
  if (!capabilities) return null;
  if (
    capabilities.leagueId !== page.leagueId ||
    capabilities.season !== page.season ||
    capabilities.gameweek !== page.gameweek
  ) {
    return null;
  }
  if (page.snapshotId != null && capabilities.captureSnapshotId !== page.snapshotId) return null;
  return capabilities;
}
