/**
 * The forecast tab's reads. The season's record comes from the published tree and the
 * calendar from the site's fixture list. A gameweek whose deadline has passed and whose
 * points the record does not hold yet is read from the FPL forwarder's live week (ADR 0012),
 * the same read LIVE draws its points from: once for a week that is over, and again once a
 * minute while one of the live week's matches is played and the page is in view.
 *
 * The viewer's own team is read a gameweek at a time. The forwarder's bundle for a table
 * gameweek holds the picks of the week before it (and of gameweek 1, and of the weeks a Free
 * Hit makes it walk back past), never the whole season, so each recorded gameweek that has
 * started is one read of the viewer's bundle, and that week's team is taken from it. A team
 * named at a deadline does not change, so a past week is read once and kept for the visit;
 * the latest week is read as any league document is.
 */

import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { clubCodesFromFixtures, type ClubCodes } from "../../../lib/clubs";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { useFixtures } from "../../fixtures/data";
import { FOLLOW_INTERVAL_MS, liveWindow } from "../../liveScore/liveWindow";
import { forwarder as siteForwarder } from "../forwarder/client";
import { ForwarderRefused } from "../forwarded/reads";
import { HELD_READ, LEAGUE_READ } from "../queries";
import { useLeague } from "../useLeague";
import {
  lineupsOf,
  playerSeasons,
  type Lineup,
  squadSeason,
  weekActuals,
  weekTotals,
  type ComparedWeek,
  type PlayerSeason,
  type SquadSeason,
  type WeekPoints,
} from "./forecastModel";
import { forecastRecordKey, loadForecastRecord } from "./forecastRecord";
import type { XrayDependencies } from "./useXrayWeek";
import { bundleGameweek } from "./xrayModel";

export interface Forecast {
  /**
   * `loading` while the record, the calendar or a week's points are read; `unreadable` where
   * the tree has no record or no gameweek has both figures; `ready` otherwise.
   */
  status: "loading" | "unreadable" | "ready";
  /** What one point is in the expected figures. */
  scale: number;
  /** Every player with a compared gameweek, the one who scored the most first. */
  players: PlayerSeason[];
  /** Each compared gameweek over all players together. */
  totals: ComparedWeek[];
  /**
   * The viewer's own team over the gameweeks whose team was read; null with no viewer, until
   * every gameweek's read has answered, and where none of them holds a team.
   */
  squad: SquadSeason | null;
  clubCodes: ClubCodes;
  /** Reads what could not be read again. */
  retry: () => void;
}

const SEASON = /^\d{4}-\d{2}$/;

export function useForecast(viewer: number | null, dependencies: XrayDependencies = {}): Forecast {
  const { forwarder = siteForwarder, now: clock = Date.now } = dependencies;
  const { season } = useLeague().league;
  const record = useQuery({
    queryKey: forecastRecordKey(season),
    queryFn: ({ signal }) => (SEASON.test(season) ? loadForecastRecord(season, signal) : null),
    ...LEAGUE_READ,
  });
  const fixtures = useFixtures();
  const now = useMinuteClock(clock);
  const played = liveWindow(fixtures.data ?? null, now);
  const latest = played.gameweek;
  const clubCodes = useMemo(() => clubCodesFromFixtures(fixtures.data), [fixtures.data]);

  // The gameweeks already under way or over whose points the record does not hold yet.
  const unread = useMemo(
    () =>
      record.data == null || latest === null
        ? []
        : record.data.gameweeks
            .filter((week) => week.actual === null && week.gameweek <= latest)
            .map((week) => week.gameweek),
    [record.data, latest],
  );
  const reads = useQueries({
    queries: unread.map((gameweek) => ({
      queryKey: ["forecast-week-points", gameweek] as const,
      queryFn: async ({ signal }: { signal: AbortSignal }): Promise<WeekPoints> => {
        const answer = await forwarder.liveWeek(gameweek, { signal });
        if (!answer.ok) throw new ForwarderRefused(answer.reason);
        return new Map(answer.document.elements.map((row) => [row.element_id, row.points]));
      },
      ...LEAGUE_READ,
      refetchInterval: gameweek === latest && played.open ? FOLLOW_INTERVAL_MS : (false as const),
    })),
  });

  // The recorded gameweeks that have started: each has a team the viewer named.
  const started = useMemo(
    () =>
      record.data == null || latest === null
        ? []
        : record.data.gameweeks
            .filter((week) => week.gameweek <= latest)
            .map((week) => week.gameweek),
    [record.data, latest],
  );
  const own = useQueries({
    queries: started.map((gameweek) => ({
      queryKey: ["forecast-own-lineup", viewer, gameweek] as const,
      queryFn: async ({ signal }: { signal: AbortSignal }): Promise<Lineup | null> => {
        const answer = await forwarder.entryBundle(viewer!, bundleGameweek(gameweek), { signal });
        if (!answer.ok) throw new ForwarderRefused(answer.reason);
        return lineupsOf(answer.document).get(gameweek) ?? null;
      },
      enabled: viewer !== null,
      // A past week's team is the same whenever it is read; the latest week's is read as now.
      ...(gameweek === latest ? LEAGUE_READ : { ...HELD_READ, gcTime: Number.POSITIVE_INFINITY }),
    })),
  });

  // A read's points change only when it answers again, so its time stands for them.
  const answered = reads.map((read) => read.dataUpdatedAt).join(",");
  const seasons = useMemo(() => {
    if (record.data == null) return [];
    const live = new Map<number, WeekPoints>();
    unread.forEach((gameweek, index) => {
      const points = reads[index]?.data;
      if (points !== undefined) live.set(gameweek, points);
    });
    return playerSeasons(record.data, weekActuals(record.data, live));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `answered` stands for `reads`.
  }, [record.data, unread, answered]);
  const totals = useMemo(() => weekTotals(seasons), [seasons]);
  // The row stands once every gameweek's read has answered, so its totals do not move as
  // they come in. A gameweek whose read failed or holds no team is left out of it.
  const ownAnswered = own.map((read) => `${read.status}:${read.dataUpdatedAt}`).join(",");
  const squad = useMemo(() => {
    if (viewer === null || own.length === 0 || own.some((read) => read.isPending)) return null;
    const lineups = new Map<number, Lineup>();
    started.forEach((gameweek, index) => {
      const lineup = own[index]?.data;
      if (lineup != null) lineups.set(gameweek, lineup);
    });
    return squadSeason(seasons, lineups);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `ownAnswered` stands for `own`.
  }, [seasons, viewer, started, ownAnswered]);

  const retry = () => {
    if (record.data == null) void record.refetch();
    for (const read of reads) if (read.isError) void read.refetch();
  };
  const base = { scale: record.data?.scale ?? 1, clubCodes, retry };
  const none = { players: [], totals: [], squad: null };
  if (record.isPending || fixtures.isPending || reads.some((read) => read.isPending)) {
    return { status: "loading", ...base, ...none };
  }
  if (seasons.length === 0) return { status: "unreadable", ...base, ...none };
  return { status: "ready", ...base, players: seasons, totals, squad };
}
