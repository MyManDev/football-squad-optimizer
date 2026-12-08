/**
 * The phone bar's LIVE pill (the owner's yes of 2026-11-11): the address of the LIVE page it
 * opens, only while one of the member's matches is in its window (`liveWindow`), else null.
 * The member is the claimed one on a league page and the team itself on `/entry/<id>`.
 *
 * Nothing is read outside a match window: the calendar alone says whether any match of the
 * live week is on. Only then are the member's clubs read, from the documents the forwarded
 * gate reads under the same keys (the directory, its newest capture table and the member's
 * bundle for that table's week). Every one of its reads joins what the app holds
 * (`HELD_READ`): a document a page holds is taken as it is, however old, so opening a window
 * or turning the phone never reads it again, and a failed answer can never take away the
 * copy a gate draws its page from. Where the clubs cannot be read, every match of the live
 * week counts, as the live window's own rule for an unknown club has it. The app shell
 * computes this and hands the shell the address: the shell itself reads no league data.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useSyncExternalStore } from "react";

import type { WeekEvent } from "../../../lib/weekState";
import { FIXTURES_QUERY } from "../../fixtures/data";
import type { FixturesPayload } from "../../fixtures/types";
import type { DevicePlanDocument } from "../device/types";
import type { BundleReason, ForwarderResult } from "../forwarder/client";
import type { FplEntryBundle } from "../forwarder/documents";
import {
  captureTableQuery,
  directoryQuery,
  entryBundleQuery,
  newestDeviceTable,
} from "../forwarded/reads";
import { HELD_READ, leagueKeys } from "../queries";
import type { LeagueViewEnvelope, Scoreboard } from "../types";
import { useLivePhase } from "./useLivePhase";
import { useLiveWindow } from "./useLiveWindow";
import { useReadAgain } from "./useReadAgain";

export interface LivePillTarget {
  entryId: number;
  /** The LIVE page the pill opens. */
  to: string;
}

/** The clubs of the member's live-week picks, or null where a document does not say them. */
export function memberClubs(
  bundle: ForwarderResult<FplEntryBundle, BundleReason> | undefined,
  table: DevicePlanDocument | undefined,
  calendar: FixturesPayload | null,
): ReadonlySet<number> | null {
  if (!bundle?.ok || bundle.document.current_week === null || !table || calendar === null) {
    return null;
  }
  const teams = new Map(table.players.map((player) => [player.element_id, player.team]));
  const ids = new Map<string, number>();
  for (const week of calendar.gameweeks) {
    for (const fixture of week.fixtures) {
      ids.set(fixture.home.name, fixture.home.team_id);
      ids.set(fixture.away.name, fixture.away.team_id);
    }
  }
  const clubs = new Set<number>();
  for (const elementId of bundle.document.current_week.pick_order) {
    const team = teams.get(elementId);
    const club = team === undefined ? undefined : ids.get(team);
    if (club === undefined) return null;
    clubs.add(club);
  }
  return clubs;
}

/** The league in a LIVE address, or 0 for a team's own page. */
const leagueOf = (target: LivePillTarget | null): number =>
  Number(target?.to.match(/^\/league\/([1-9]\d*)\//)?.[1] ?? 0);

/**
 * The site's calendar and the week flags a page already holds for the league, the two things
 * that say where the live week stands. The calendar joins what the app holds (`HELD_READ`);
 * the flags come from the cache alone, with no read of their own. Nothing is read while
 * `active` is false.
 */
function useHeldCalendar(
  active: boolean,
  leagueId: number,
): { calendar: FixturesPayload | null; events: readonly WeekEvent[] } {
  const fixtures = useQuery({ ...FIXTURES_QUERY, ...HELD_READ, enabled: active });
  const calendar = active ? (fixtures.data ?? null) : null;
  const client = useQueryClient();
  // A cache subscription joins flags a page already holds, with no additional read.
  const held = useSyncExternalStore(
    (notify) => client.getQueryCache().subscribe(() => notify()),
    () =>
      client.getQueryData<LeagueViewEnvelope<Scoreboard>>(leagueKeys.scoreboard(leagueId)) ?? null,
  );
  const events =
    held !== null &&
    calendar !== null &&
    held.payload.league_id === leagueId &&
    held.payload.season === calendar.season
      ? held.payload.gameweeks
      : NO_EVENTS;
  return { calendar, events };
}

const NO_EVENTS: readonly WeekEvent[] = [];

/**
 * Whether the sidebar shows its LIVE link (the owner's request of 2026-12-04): only while the
 * live week is being played, from its first kickoff until its last match's window ends, the
 * same span the LIVE page follows (`livePhase`). Between weeks the link stays away. With no
 * target there is no link to decide on, and nothing is read.
 */
export function useLiveWeekOn(target: LivePillTarget | null): boolean {
  const active = target !== null;
  const { calendar, events } = useHeldCalendar(active, leagueOf(target));
  const phase = useLivePhase(calendar, events);
  return active && phase.on;
}

/** `enabled` is false where the pill cannot be drawn (no phone bar): nothing is read then. */
export function useLivePill(target: LivePillTarget | null, enabled: boolean): string | null {
  const active = enabled && target !== null;
  const { calendar, events } = useHeldCalendar(active, leagueOf(target));
  const any = useLiveWindow(calendar, {}, events);
  const open = active && any.open;
  const directory = useQuery({ ...directoryQuery(), ...HELD_READ, enabled: open });
  const tableRef = open && directory.data ? newestDeviceTable(directory.data) : null;
  const table = useQuery({
    ...captureTableQuery(tableRef),
    ...HELD_READ,
    enabled: tableRef !== null,
  });
  const gameweek = open ? (table.data?.payload.gameweek ?? null) : null;
  const entryId = target?.entryId ?? 0;
  const bundle = useQuery({
    ...entryBundleQuery(entryId, gameweek),
    ...HELD_READ,
    enabled: gameweek !== null && entryId > 0,
  });
  // A bundle held from before a deadline names the week before: its clubs stand until the live
  // week's come, and it is read again by itself, less and less often, while it is behind or
  // refused (a refused read keeps the bundle held).
  const heldWeek = bundle.data?.ok ? (bundle.data.document.current_week?.gameweek ?? null) : null;
  const behind =
    open &&
    (bundle.isError || (heldWeek !== null && any.gameweek !== null && heldWeek !== any.gameweek));
  useReadAgain(behind, bundle.refetch, bundle.isFetching, entryId);
  const clubs = useMemo(
    () => (open ? memberClubs(bundle.data, table.data?.payload, calendar) : null),
    [open, bundle.data, table.data, calendar],
  );
  const mine = useLiveWindow(calendar, { clubs }, events);
  if (!open || target === null) return null;
  if (clubs !== null) return mine.open ? target.to : null;
  // While the member's clubs are being read the pill waits; where they cannot be read, every
  // match of the live week counts.
  const reading =
    directory.isPending ||
    (tableRef !== null && table.isPending) ||
    (gameweek !== null && bundle.isPending);
  return reading ? null : target.to;
}
