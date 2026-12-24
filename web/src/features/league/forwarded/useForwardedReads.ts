/** The forwarder's reads a page makes, as hooks over the queries and keys of `reads.ts`. */

import { useQueries, useQuery } from "@tanstack/react-query";
import type { DevicePlanTableRef } from "../directory";
import { h2hMatches, h2hStandings, standings } from "../forwarder/client";
import type { ForwardedTable, FplH2hMatches } from "../forwarder/documents";
import { LEAGUE_READ } from "../queries";
import { useForwardedLeague, type ForwardedScoring } from "./ForwardedLeagueContext";
import {
  ForwarderRefused,
  captureTableQuery,
  directoryQuery,
  entryBundleQuery,
  forwardedKeys,
} from "./reads";

/**
 * One requested page of a league's table. The gate and table share page 1; browsing never
 * downloads the intervening pages or every member of a large league. `leagueId` null reads
 * nothing. `scoring` names which table: the gate asks for "auto", the classic table first
 * and, where the forwarder names a head-to-head league, that league's own table.
 */
export function useForwardedStandings(
  leagueId: number | null,
  page = 1,
  scoring: ForwardedScoring | "auto" = "classic",
) {
  return useQuery({
    queryKey: forwardedKeys.standings(leagueId ?? 0, page),
    queryFn: async ({ signal }): Promise<ForwardedTable> => {
      if (scoring !== "h2h") {
        const classic = await standings(leagueId!, page, { signal });
        if (classic.ok) return classic.document;
        if (scoring === "classic" || classic.reason !== "head_to_head_league") {
          throw new ForwarderRefused(classic.reason);
        }
      }
      const cup = await h2hStandings(leagueId!, page, { signal });
      // A head-to-head league whose own table the forwarder cannot serve yet is still named
      // as head-to-head, so the entry form says what it always said of one.
      if (!cup.ok)
        throw new ForwarderRefused(scoring === "auto" ? "head_to_head_league" : cup.reason);
      return cup.document;
    },
    enabled: leagueId !== null,
    ...LEAGUE_READ,
  });
}

/**
 * Whether the forwarded league's table goes on past its first page, from the gate's own read
 * of page 1 under the same key; false outside a forwarded league.
 */
export function useLongTable(): boolean {
  const league = useForwardedLeague();
  const first = useForwardedStandings(league?.leagueId ?? null, 1, league?.scoring ?? "classic");
  return first.data?.has_next === true;
}

/** One page of a head-to-head league's pairings for one gameweek; nothing for a null league. */
export function useForwardedMatches(leagueId: number | null, gameweek: number | null, page = 1) {
  return useQuery({
    queryKey: forwardedKeys.matches(leagueId ?? 0, gameweek ?? 0, page),
    queryFn: async ({ signal }): Promise<FplH2hMatches> => {
      const read = await h2hMatches(leagueId!, gameweek!, page, { signal });
      if (!read.ok) throw new ForwarderRefused(read.reason);
      return read.document;
    },
    enabled: leagueId !== null && gameweek !== null,
    ...LEAGUE_READ,
  });
}

/** The published directory, under the key the league gate reads it by. */
export function useDirectory(enabled = true) {
  return useQuery({ ...directoryQuery(), enabled, ...LEAGUE_READ });
}

/** The capture's own table a directory line names: null where it cannot be read as one. */
export function useCaptureTable(table: DevicePlanTableRef | null) {
  return useQuery({ ...captureTableQuery(table), enabled: table !== null, ...LEAGUE_READ });
}

/** One entry's bundle for the table's gameweek, as the forwarder answers it. */
export function useEntryBundle(entryId: number, gameweek: number | null) {
  return useQuery({
    ...entryBundleQuery(entryId, gameweek),
    enabled: gameweek !== null && Number.isSafeInteger(entryId) && entryId > 0,
    ...LEAGUE_READ,
  });
}

/**
 * The standings pages `pages` names, each under the key the single read uses, so a page the
 * gate or table already holds is not read again. The member step reads pages 2 onward this
 * way while a visitor looks for their name beyond page 1. Each page's read fails on its own.
 */
export function useForwardedStandingsPages(
  leagueId: number | null,
  pages: readonly number[],
  scoring: ForwardedScoring = "classic",
) {
  return useQueries({
    queries: pages.map((page) => ({
      queryKey: forwardedKeys.standings(leagueId ?? 0, page),
      queryFn: async ({ signal }: { signal: AbortSignal }): Promise<ForwardedTable> => {
        const read =
          scoring === "h2h"
            ? await h2hStandings(leagueId!, page, { signal })
            : await standings(leagueId!, page, { signal });
        if (!read.ok) throw new ForwarderRefused(read.reason);
        return read.document;
      },
      enabled: leagueId !== null,
      ...LEAGUE_READ,
    })),
  });
}
