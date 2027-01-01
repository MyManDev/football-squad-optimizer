import type { PublishedAdviceSelection } from "./adviceSelection";

/**
 * The cache key of one published advice document: one spelling, so the pages that read the
 * same selection share one read. It names the league, as every league key does
 * (`../queries`).
 */
export const entryAdviceKey = (selection: PublishedAdviceSelection, capture?: string | null) => {
  const { request } = selection;
  return [
    "provisional-entry-advice",
    request.leagueId,
    request.entryId,
    request.strategy,
    request.window,
    request.rivalEntryId,
    selection.path,
    selection.evidence.on,
    selection.top100.weight,
    selection.chip.chip,
    request.season,
    request.gameweek,
    capture,
  ] as const;
};
