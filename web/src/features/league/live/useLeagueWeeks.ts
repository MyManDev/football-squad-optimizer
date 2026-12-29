/**
 * Every member's week as the league's race needs it: their picks of the live week, read ten
 * to a request (`fpl_week_squads_v1`), and their season, for the hit taken and the total
 * before the week. The seasons are the ones a forwarded league's board reads, under the same
 * keys, so a member read for one is not read again for the other. A member whose picks or
 * season cannot be read or stated is left out; the others still race.
 */

import { useQueries } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";

import type { MemberWeek } from "../../liveScore/weekLive";
import { entrySeasonQuery, ForwarderRefused } from "../forwarded/reads";
import type { ForwarderClient } from "../forwarder/client";
import { MAX_SQUADS_PER_READ, type FplWeekSquads } from "../forwarder/documents";
import { LEAGUE_READ } from "../queries";
import { memberWeekOf, seasonWeek } from "./leagueRace";

/** The forwarder routes the race reads; a forwarder without them draws no race. */
export type LeagueWeekForwarder = Partial<Pick<ForwarderClient, "weekPicks" | "entrySeason">>;

export interface LeagueMemberWeek {
  week: MemberWeek;
  totalBefore: number;
}

export interface LeagueWeeks {
  /** Each member's week, by entry id, for the members that could be scored. */
  weeks: ReadonlyMap<number, LeagueMemberWeek>;
  /** A first read is still on its way. */
  pending: boolean;
  /**
   * Reads again what a member is still missing: a picks read that failed or left an entry
   * unanswered, and a season that failed or does not hold the week yet. Picks that were
   * answered are not read again: a started week's picks change only by the substitutions
   * FPL makes, which are undone before scoring.
   */
  refresh: () => void;
}

const NONE: ReadonlyMap<number, LeagueMemberWeek> = new Map();

export const leagueWeekKeys = {
  picks: (gameweek: number, entries: readonly number[]) =>
    ["fpl-week-picks", gameweek, entries.join(",")] as const,
};

export function useLeagueWeeks(
  forwarder: LeagueWeekForwarder,
  entries: readonly number[],
  season: string,
  gameweek: number | null,
  enabled: boolean,
): LeagueWeeks {
  const { weekPicks, entrySeason } = forwarder;
  const on = enabled && gameweek !== null && weekPicks !== undefined && entrySeason !== undefined;
  const parts = useMemo(() => {
    const groups: number[][] = [];
    for (let at = 0; at < entries.length; at += MAX_SQUADS_PER_READ) {
      groups.push(entries.slice(at, at + MAX_SQUADS_PER_READ));
    }
    return groups;
  }, [entries]);
  const picks = useQueries({
    queries: parts.map((part) => ({
      queryKey: leagueWeekKeys.picks(gameweek ?? 0, part),
      queryFn: async ({ signal }: { signal: AbortSignal }): Promise<FplWeekSquads> => {
        const read = await weekPicks!(part, gameweek!, { signal });
        if (!read.ok) throw new ForwarderRefused(read.reason);
        return read.document;
      },
      enabled: on,
      ...LEAGUE_READ,
    })),
  });
  const seasons = useQueries({
    queries: entries.map((entry) => ({
      ...entrySeasonQuery(season, entry, entrySeason),
      enabled: on,
      ...LEAGUE_READ,
    })),
  });
  // When each document was read, as one word: a render that brings no newer one builds no
  // new map, however many members there are.
  const read = `${picks.map((query) => query.dataUpdatedAt).join(",")}|${seasons
    .map((query) => query.dataUpdatedAt)
    .join(",")}`;
  const weeks = useMemo(() => {
    if (!on) return NONE;
    const squads = picks.map((query) => query.data);
    const answers = seasons.map((query) => query.data);
    const hits = new Map<number, { transferCost: number; totalBefore: number }>();
    entries.forEach((entry, index) => {
      const answer = answers[index];
      if (answer === undefined || !answer.ok) return;
      const week = seasonWeek(answer.document, gameweek);
      if (week !== null) hits.set(entry, week);
    });
    const scored = new Map<number, LeagueMemberWeek>();
    for (const document of squads) {
      if (document === undefined) continue;
      for (const row of document.squads) {
        const hit = hits.get(row.entry);
        if (row.status !== "ok" || hit === undefined) continue;
        const week = memberWeekOf(row.entry, gameweek, row.picks, hit.transferCost);
        if (week !== null) scored.set(row.entry, { week, totalBefore: hit.totalBefore });
      }
    }
    return scored;
    // The documents are read through `read`, which changes when one of them does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on, entries, gameweek, read]);
  const pending =
    on && (picks.some((query) => query.isPending) || seasons.some((query) => query.isPending));
  const refresh = useCallback(() => {
    if (!on) return;
    for (const query of picks) {
      const rows = query.data?.squads;
      if (rows === undefined || rows.some((row) => row.status !== "ok")) void query.refetch();
    }
    for (const query of seasons) {
      const answer = query.data;
      const held = answer?.ok === true && seasonWeek(answer.document, gameweek) !== null;
      // An entry the game does not have stays so; anything else without the week is read again.
      if (!held && (answer === undefined || answer.ok)) void query.refetch();
    }
    // The queries are read through `read`, which changes when one of their documents does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parts, on, gameweek, read]);
  return { weeks, pending, refresh };
}
