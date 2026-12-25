/**
 * Lig Röntgeni's reads. The member list and the capture's table (names, clubs, positions,
 * prices, expected points, element ids) come from the league's tree, the calendar from the
 * site's fixture list. While the table's deadline is ahead, FPL's newest status and price of
 * each player, one more read of the forwarder kept ten minutes, are laid over it
 * (`usePlayerTable.ts`). A published league's tree lists every member; a league the site does
 * not publish lists the first page of its table, fifty teams at most, and the viewer is counted
 * with them wherever in the table they stand.
 *
 * A week's squads are not published, so each member's fifteen is read from the FPL forwarder
 * (ADR 0012): the picks frozen at that week's deadline, asked for one member at a time and
 * read ten to a request (`squadReads.ts`), and the week before's the same way for the change
 * in each count. Where the forwarder reads them from bundles one by one instead, a league
 * whose two weeks of squads do not fit one window of its request budget reads most of them in
 * the bulk lane, a window's share at a time (`squadLane`), so the zone's rate rule does not
 * refuse the page. A week's points come from the forwarder's live week. A player's season
 * points and his share of all the game's teams come from the capture's player figures, where
 * the site publishes them.
 *
 * A fifteen frozen at a deadline does not change, so it is read once and kept for the visit;
 * a week is read only when the viewer steps to it. The live week's points are read again
 * once a minute while one of its matches is played and the page is in view, as LIVE reads
 * them.
 *
 * The Oyuncular page counts the league's teams from the same reads, and asks for the latest
 * week's squads alone (`XrayReading`).
 */

import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { clubCodesFromFixtures, type ClubCodes } from "../../../lib/clubs";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { useFixtures } from "../../fixtures/useFixtures";
import { FOLLOW_INTERVAL_MS, liveWindow } from "../../liveScore/liveWindow";
import type { DevicePlanRules } from "../device/types";
import { forwarder as siteForwarder, type ForwarderClient } from "../forwarder/client";
import { BULK_READ_LIMIT, PAGE_READ_LIMIT, type RequestLane } from "../forwarder/requestBudget";
import { weekPoints, liveWeekQuery, ForwarderRefused } from "../forwarded/reads";
import {
  usePlayerTable,
  type PlayerTable,
  type PlayerTableDependencies,
} from "../livePlayers/usePlayerTable";
import { HELD_READ, LEAGUE_READ } from "../queries";
import { useCountedMembers } from "../useLeagueReads";
import type { RosterEntry } from "../identity/useLeagueIdentity";
import type { HumanEntryView } from "../types";
import { useLeague } from "../useLeague";
import {
  figuresWithWeek,
  loadPlayerFigures,
  playerFiguresPath,
  type PlayerFigures,
} from "./playerFigures";
import { playersByElement, type WeekSquads, type XrayMember, type XrayPlayer } from "./xrayModel";

export interface XrayDependencies extends PlayerTableDependencies {
  /**
   * The forwarder's squad, bundle and live reads (the forecast reads the viewer's bundle); the
   * site's own client unless a test injects one.
   */
  forwarder?: Pick<ForwarderClient, "weekSquad" | "entryBundle" | "liveWeek">;
  /** The read of the capture's player figures; the site's own unless a test injects one. */
  figures?: typeof loadPlayerFigures;
}

/**
 * What a page draws of the week: its squads with the change since the week before, the
 * week's points and the players' figures (`week`), its squads alone (`squads`), or neither
 * squads nor points (`none`).
 */
export type XrayReading = "week" | "squads" | "none";

export interface XrayWeek {
  /**
   * `loading` while the page's first documents are read; `unavailable` where the tree names
   * no capture table with element ids or the calendar names no started week; `unreadable`
   * where the table, the member list or a member's squad could not be read; `ready` otherwise.
   */
  status: "loading" | "unavailable" | "unreadable" | "ready";
  /** The latest gameweek whose deadline has passed. */
  latest: number | null;
  /** The week shown: the one asked for, or the latest. */
  week: number | null;
  members: XrayMember[];
  /** The capture's table, of its own gameweek whichever week is shown. */
  table: PlayerTable;
  players: ReadonlyMap<number, XrayPlayer>;
  rules: DevicePlanRules | null;
  squads: WeekSquads;
  /** The week before's squads, once every one is read; null in week 1 and until then. */
  previous: WeekSquads | null;
  /** The shown week's points by element id; null until read. */
  weekPoints: ReadonlyMap<number, number> | null;
  /** The capture's player figures; null until read and where the site publishes none. */
  figures: PlayerFigures | null;
  clubCodes: ClubCodes;
  /** Reads again what could not be read. */
  retry: () => void;
}

/**
 * The lane the squad of the team at `at` of the list is read in. A league whose two weeks of
 * squads fit the page share of one window reads them all as page reads. A larger league
 * reads the shown week's first `BULK_READ_LIMIT` squads as page reads and every other in the
 * bulk lane, a window's share at a time: no two windows next to each other then carry more
 * than the rate rule allows, and a table's full first page is drawn after one wait, not two.
 */
export function squadLane(teams: number, at: number, shown: boolean): RequestLane {
  if (teams * 2 < PAGE_READ_LIMIT) return "page";
  return shown && at < BULK_READ_LIMIT ? "page" : "bulk";
}

const NO_PLAYERS: ReadonlyMap<number, XrayPlayer> = new Map();
const NO_SQUADS: WeekSquads = new Map();

/** A week's squads once every member's read has answered; null while any is on its way. */
function squadsOf(
  members: readonly XrayMember[],
  reads: readonly { data: number[] | null | undefined; isPending: boolean; isError: boolean }[],
): { squads: WeekSquads; failed: boolean } | null {
  if (reads.some((read) => read.isPending)) return null;
  const squads = new Map<number, readonly number[]>();
  members.forEach((member, index) => {
    const squad = reads[index]?.data;
    if (squad != null) squads.set(member.entryId, squad);
  });
  return { squads, failed: reads.some((read) => read.isError) };
}

export function useXrayWeek(
  asked: number | null,
  dependencies: XrayDependencies = {},
  reading: XrayReading = "week",
  /** The claimed member: one of the league's teams even where its list does not reach them. */
  viewer: RosterEntry | null = null,
): XrayWeek {
  const {
    forwarder = siteForwarder,
    now: clock = Date.now,
    figures: readFigures = loadPlayerFigures,
  } = dependencies;
  const { league } = useLeague();
  const memberList = useCountedMembers();
  const table = usePlayerTable(league.devicePlan ?? null, dependencies, reading !== "none");
  const fixtures = useFixtures();
  const now = useMinuteClock(clock);

  const viewerId = viewer?.entryId ?? null;
  const viewerManager = viewer?.managerName ?? null;
  const viewerTeam = viewer?.teamName ?? null;
  const members = useMemo<XrayMember[]>(() => {
    if (!memberList.data) return [];
    const listed = memberList.data.payload.members
      .filter((member): member is HumanEntryView => member.member_kind === "human")
      .map((member) => ({
        entryId: member.entry_id,
        managerName: member.manager_name,
        teamName: member.team_name,
      }));
    if (viewerId === null || listed.some((member) => member.entryId === viewerId)) return listed;
    return [...listed, { entryId: viewerId, managerName: viewerManager, teamName: viewerTeam }];
  }, [memberList.data, viewerId, viewerManager, viewerTeam]);
  const plan = table.document;
  const players = useMemo(() => (plan === null ? null : playersByElement(plan)), [plan]);
  const clubCodes = useMemo(() => clubCodesFromFixtures(fixtures.data), [fixtures.data]);

  const played = liveWindow(fixtures.data ?? null, now);
  const latest = played.gameweek;
  const week = asked !== null && latest !== null && asked >= 1 && asked <= latest ? asked : latest;
  const able = reading !== "none" && players !== null && week !== null && members.length > 0;
  const whole = able && reading === "week";

  const squadQuery = (entryId: number, of: number, enabled: boolean, lane: RequestLane) => ({
    queryKey: ["xray-squad", entryId, of] as const,
    queryFn: async ({ signal }: { signal: AbortSignal }) => {
      const answer = await forwarder.weekSquad(entryId, of, { signal, lane });
      if (answer.ok) return answer.document;
      // A team the game no longer has is a member without a squad, not a page that failed.
      if (answer.reason === "entry_not_found" || answer.reason === "not_found") return null;
      throw new ForwarderRefused(answer.reason);
    },
    enabled,
    // Kept for the visit: a fifteen frozen at its deadline is the same whenever it is read.
    gcTime: Number.POSITIVE_INFINITY,
  });
  const shown = useQueries({
    queries: members.map((member, at) => ({
      ...squadQuery(member.entryId, week ?? 0, able, squadLane(members.length, at, true)),
      ...HELD_READ,
    })),
  });
  const current = able ? squadsOf(members, shown) : null;
  // The week before is read once the shown week is drawn, so the first picture is not
  // queued behind it in the forwarder's request budget.
  const before = useQueries({
    queries: members.map((member, at) => ({
      ...squadQuery(
        member.entryId,
        (week ?? 1) - 1,
        whole && current !== null && week! > 1,
        squadLane(members.length, at, false),
      ),
      ...HELD_READ,
    })),
  });
  const earlier = whole && current !== null && week! > 1 ? squadsOf(members, before) : null;

  const following = week !== null && week === latest && played.open;
  const live = useQuery({
    ...liveWeekQuery(league.season, week, forwarder.liveWeek.bind(forwarder)),
    select: weekPoints,
    enabled: whole,
    ...LEAGUE_READ,
    refetchInterval: following ? FOLLOW_INTERVAL_MS : false,
  });

  // Optional, and never waited for: the page draws without the figures until they are read.
  const figuresTable = league.devicePlan ?? null;
  const figures = useQuery({
    queryKey: ["xray-player-figures", playerFiguresPath(figuresTable), figuresTable?.sha256],
    queryFn: ({ signal }) => readFigures(figuresTable!, { signal }),
    enabled: reading !== "squads" && playerFiguresPath(figuresTable) !== null,
    ...LEAGUE_READ,
  });

  // The capture's season totals stop before the week its table is for. While that week is
  // the one shown, its points so far are added, so the season column stands with the week's.
  const captured = figures.data ?? null;
  const weekRead = live.data ?? null;
  const tableWeek = plan?.gameweek ?? null;
  const seasonFigures = useMemo(
    () =>
      captured !== null && weekRead !== null && week !== null && week === tableWeek
        ? figuresWithWeek(captured, weekRead)
        : captured,
    [captured, weekRead, week, tableWeek],
  );

  const retry = () => {
    if (plan === null) table.retry();
    if (memberList.isError) void memberList.refetch();
    for (const read of [...shown, ...before]) if (read.isError) void read.refetch();
  };
  const base = {
    latest,
    week,
    members,
    table,
    players: players ?? NO_PLAYERS,
    rules: plan?.rules ?? null,
    figures: seasonFigures,
    clubCodes,
    retry,
  };
  const none = { squads: NO_SQUADS, previous: null, weekPoints: null };
  if (memberList.isPending || table.pending || fixtures.isPending) {
    return { status: "loading", ...base, ...none };
  }
  // A forwarded league's list is a read of its table, which can fail and be read again. So is
  // the capture's table, which each publication replaces.
  const unread =
    memberList.data === undefined || (plan === null && league.devicePlan !== undefined);
  if (unread) return { status: "unreadable", ...base, ...none };
  if (!able) return { status: "unavailable", ...base, ...none };
  if (current === null) return { status: "loading", ...base, ...none };
  if (current.failed) return { status: "unreadable", ...base, ...none };
  return {
    status: "ready",
    ...base,
    squads: current.squads,
    previous: earlier !== null && !earlier.failed ? earlier.squads : null,
    weekPoints: live.data ?? null,
  };
}
