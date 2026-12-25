import type { PublishedAdviceSelection } from "./advice/adviceSelection";
import type { EntrySquad } from "./types";

/**
 * How the league feature's own reads behave, written once. Every `useQuery` call inside
 * features/league spreads one of these policies: the provisional league tree's documents
 * use LEAGUE_READ; the compute service's capabilities use CAPABILITIES_READ; a read that only
 * joins what is held uses HELD_READ.
 *
 * A published league file is there or it is not. A missing one is a normal state the page
 * says at once. A failed read is not retried: the page offers a read-again control, shows a
 * notice, or goes on without it, and the read runs again when a page that holds it is next
 * opened, or on reload. A read that succeeded in the last minute is served from the cache.
 * The member gate reads members.json in front of every league page, through
 * `useLeagueMembers`, so the pages that read it too share that one read.
 * Capabilities also refresh on focus once stale, to expose changed decision information.
 * This is a read, never a compute request, and introduces no polling interval.
 */
export const LEAGUE_READ = { retry: false, staleTime: 60_000 } as const;

export const CAPABILITIES_READ = {
  retry: LEAGUE_READ.retry,
  staleTime: LEAGUE_READ.staleTime,
  refetchOnWindowFocus: true,
} as const;

/**
 * A read that joins what the app holds and never reads it again: a document any page holds is
 * taken as it is, however old, and one nobody holds is read once. The phone bar's LIVE pill
 * reads this way, so opening a match window or turning the phone never re-reads (or, on a
 * failed answer, takes away) a document a gate draws its page from.
 */
export const HELD_READ = {
  retry: LEAGUE_READ.retry,
  staleTime: Number.POSITIVE_INFINITY,
} as const;

/**
 * The cache keys more than one league page reads: one spelling each, so the pages share one
 * read; every key names the league, so two leagues' documents never share a cache entry.
 */
export const leagueKeys = {
  restoredPlanCapabilities: (origin: string, publicTeams: boolean, squad: EntrySquad) =>
    [
      "llmopt-release",
      origin,
      publicTeams,
      squad.league_id,
      squad.entry.entry_id,
      squad.source_snapshot_id,
    ] as const,
  directory: () => ["league-directory"] as const,
  members: (leagueId: number) => ["provisional-league-members", leagueId] as const,
  /** The teams on the first page of a league's table, where the list is of one page of it. */
  firstPage: (leagueId: number) => ["fpl-first-page-members", leagueId] as const,
  scoreboard: (leagueId: number) => ["provisional-league-scoreboard", leagueId] as const,
  entrySquad: (leagueId: number, entryId: number | null | undefined) =>
    ["provisional-entry-squad", leagueId, entryId ?? null] as const,
  adviceIndex: (leagueId: number, entryId: number) =>
    ["provisional-entry-advice-index", leagueId, entryId] as const,
  entryAdvice: (selection: PublishedAdviceSelection, capture?: string | null) => {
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
  },
  suggestionHistory: (leagueId: number, entryId: number) =>
    ["suggestion-history", leagueId, entryId] as const,
};
