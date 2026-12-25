/** The league reads a page makes, as hooks over the keys and read options of `queries.ts`. */

import { useQuery } from "@tanstack/react-query";
import type { AdviceClient } from "./advice/adviceClient";
import { loadSuggestionHistory } from "./history/historyData";
import { CAPABILITIES_READ, LEAGUE_READ, leagueKeys } from "./queries";
import type { EntrySquad } from "./types";
import { useLeague } from "./useLeague";

/** Restoring unfinished work requires a current release decision, even with a warm cache. */
export function useRestoredPlanCapabilities(
  client: AdviceClient,
  origin: string,
  publicTeams: boolean,
  squad: EntrySquad,
  enabled: boolean,
) {
  return useQuery({
    queryKey: leagueKeys.restoredPlanCapabilities(origin, publicTeams, squad),
    queryFn: async ({ signal }) =>
      (publicTeams
        ? await client.readPublicCapabilities?.(squad.league_id, squad.entry.entry_id, { signal })
        : await client.readCapabilities?.(squad.league_id, { signal })) ?? null,
    enabled: !!origin && enabled,
    ...CAPABILITIES_READ,
    refetchOnMount: "always",
  });
}

export function useLeagueMembers() {
  const { league, tree } = useLeague();
  return useQuery({
    queryKey: leagueKeys.members(league.leagueId),
    queryFn: () => tree.members(),
    ...LEAGUE_READ,
  });
}

/**
 * The teams a league's own page counts: its list, or the first page of its table where the
 * site does not publish the league. There the tree above a member's page lists the page his
 * team was opened from, and `useLeagueMembers` keeps that list under the league's one key, so
 * the first page is kept under a key of its own.
 */
export function useCountedMembers() {
  const { league, tree } = useLeague();
  return useQuery({
    queryKey: tree.holds.publicTeams
      ? leagueKeys.firstPage(league.leagueId)
      : leagueKeys.members(league.leagueId),
    queryFn: () => tree.members(),
    ...LEAGUE_READ,
  });
}

export function useLeagueScoreboard(enabled = true) {
  const { league, tree } = useLeague();
  return useQuery({
    queryKey: leagueKeys.scoreboard(league.leagueId),
    queryFn: () => tree.scoreboard(),
    enabled,
    ...LEAGUE_READ,
  });
}

/**
 * One member's weekly suggestion history, as their history page reads it and as the member
 * page's latest-week card reads it: one key, so opening the one after the other reads the
 * document once.
 */
export function useSuggestionHistory(entryId: number, enabled = true) {
  const { league, tree } = useLeague();
  return useQuery({
    queryKey: leagueKeys.suggestionHistory(league.leagueId, entryId),
    queryFn: ({ signal }) => loadSuggestionHistory(tree, entryId, { signal }),
    enabled,
    ...LEAGUE_READ,
  });
}

/** One entry's squad document; nothing is read while there is no entry to read. */
export function useEntrySquad(entryId: number | null | undefined, enabled = true) {
  const { league, tree } = useLeague();
  return useQuery({
    queryKey: leagueKeys.entrySquad(league.leagueId, entryId),
    queryFn: () => tree.entrySquad(entryId!),
    enabled: enabled && entryId != null,
    ...LEAGUE_READ,
  });
}
