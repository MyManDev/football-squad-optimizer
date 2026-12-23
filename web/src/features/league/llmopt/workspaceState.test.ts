import { describe, expect, it } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import type { AdviceCapabilities } from "../advice/adviceCapabilities";
import type { EntrySquad } from "../types";
import { EMPTY_DRAFT, preparePlans } from "./intent";
import { capabilityState } from "./workspaceState";

const squad: EntrySquad = Object.values(mockEntrySquadEnvelopes)[0]!.payload;
const plans = preparePlans(EMPTY_DRAFT, new Set());

/** A grant for this squad's league, week and capture, with what a test adds. */
function grant(extra: Partial<AdviceCapabilities> = {}): AdviceCapabilities {
  return {
    leagueId: squad.league_id,
    captureSnapshotId: squad.source_snapshot_id!,
    season: squad.season,
    gameweek: squad.gameweek,
    strategies: {},
    top100Weights: [],
    managersWord: false,
    ...extra,
  };
}

function read(
  data: AdviceCapabilities | null,
  { isError = false, isFetchedAfterMount = true } = {},
) {
  return capabilityState({
    restoreCapabilities: { data, isError, isFetchedAfterMount },
    squad,
    plans,
    draft: EMPTY_DRAFT,
    run: null,
    restoredRun: null,
  });
}

describe("what the service's grant lets the plan page do", () => {
  it("holds a grant from the cache, but acts on none until it is read again on this visit", () => {
    const state = read(grant({ llmoptVNext: true }), { isFetchedAfterMount: false });
    expect(state.currentCapabilities).toBeNull();
    expect(state.vNext).toBe(false);
  });

  it("turns the rule-led plans on with a current grant for the week", () => {
    const state = read(grant({ llmoptVNext: true }));
    expect(state.currentCapabilities).not.toBeNull();
    expect(state.vNext).toBe(true);
    expect(state.prioritiesEnabled).toBe(false);
  });

  it("takes no grant made for another week", () => {
    const state = read(grant({ llmoptVNext: true, gameweek: squad.gameweek + 1 }));
    expect(state.currentCapabilities).toBeNull();
    expect(state.vNext).toBe(false);
  });

  it("offers priorities once the grant takes preference bundles", () => {
    expect(read(grant({ llmoptVNext: true, preferenceBundles: true })).prioritiesEnabled).toBe(
      true,
    );
  });

  it("lets a page with no run go on where the grant names no rule-led run, or none was read", () => {
    expect(read(grant()).canContinue).toBe(true);
    expect(read(null).canContinue).toBe(true);
    expect(read(grant({ llmoptVNext: true })).canContinue).toBe(false);
  });
});
