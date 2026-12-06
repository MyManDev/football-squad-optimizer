/**
 * The place the member's page keeps for the live week's card while the card's first read is
 * on its way (MemberLiveWeekView), decided from what the page holds when that read begins:
 *
 * - the member's bundle as the app's cache holds it, under the forwarded gate's key: the gate
 *   reads it before a forwarded member's page is drawn, and the phone bar's LIVE pill reads
 *   it in a match window. The first read shows the week the bundle names (useMemberLiveScore),
 *   so a bundle that names one says a card comes; one that names none, or a last read of it
 *   that was refused, says none does. Where the cache also holds the capture's table the first
 *   read takes, a week the scorer cannot take with that table and the calendar says none does
 *   too (scorable);
 * - without a bundle, the calendar: a card is to be expected once the live week has kicked
 *   off. Between a deadline and the first kickoff FPL is often still updating and the read
 *   brings no week.
 *
 * Where no card is to be expected the page keeps no place, so a read that brings no week moves
 * nothing; a card that does come then arrives as it did before the place was kept.
 *
 * The players: the card lists the member's counted picks whose match is being played, and
 * those with a goal or an assist, so none before the live week's first kickoff. After it, where
 * the cache holds the bundle and the capture's table, room is kept for the counted picks whose
 * club's match is in its window by the calendar, and for one at least; elsewhere for one, for
 * the goals and assists of the matches played.
 */

import { useContext } from "react";
import { QueryClientContext, type QueryState } from "@tanstack/react-query";

import { weekState } from "../../../lib/weekState";
import type { FixturesPayload } from "../../fixtures/types";
import { MATCH_WINDOW_MS } from "../../liveScore/liveWindow";
import type { MemberWeek } from "../../liveScore/weekLive";
import { forecastSource } from "../device/chipForecast/member";
import { DEVICE_PLAN_TABLE_CONTRACT_VERSION, type DevicePlanDocument } from "../device/types";
import type { BundleReason, ForwarderResult } from "../forwarder/client";
import type { FplEntryBundle } from "../forwarder/documents";
import { forwardedKeys } from "../forwarded/reads";
import type { EntrySquad, LeagueViewEnvelope } from "../types";
import { useLeague } from "../useLeague";

export interface LiveCardPlace {
  /** Whether a card is to be expected: only then is its place kept while it is read. */
  expected: boolean;
  /** How many players the kept place has room for, in the card's own grid of them. */
  players: number;
}

/** No card to expect, so no place kept. */
export const NO_PLACE: LiveCardPlace = { expected: false, players: 0 };

/**
 * The first table week a bundle is asked for: the bundle carries the picks of the weeks before
 * it (readEntryBundle), so the season's first week has none to read.
 */
const FIRST_BUNDLE_WEEK = 2;

/** The positions the scorer takes a pick in (memberLiveScore). */
const POSITIONS: readonly string[] = ["GK", "DEF", "MID", "FWD"];

const instant = (value: string | null): number | null => {
  const time = value === null ? NaN : Date.parse(value);
  return Number.isFinite(time) ? time : null;
};

/**
 * Whether the scorer (memberLiveScore) can take the member's week with this table and calendar,
 * by the checks it makes before it looks at the live points: the table and the calendar of the
 * squad's season, a table that names each element id once, and each of the fifteen named in it
 * with a position and a club the calendar names. A week it cannot take shows no card.
 */
function scorable(
  member: MemberWeek,
  table: DevicePlanDocument,
  fixtures: FixturesPayload,
  season: string,
): boolean {
  if (table.season !== season || fixtures.season !== season) return false;
  if (table.contract_version !== DEVICE_PLAN_TABLE_CONTRACT_VERSION) return false;
  const players = new Map(table.players.map((player) => [player.element_id, player]));
  if (players.size !== table.players.length) return false;
  const calendar = forecastSource(fixtures);
  if (calendar === null || calendar.unavailable_reason !== null) return false;
  return member.pick_order.every((elementId) => {
    const player = players.get(elementId);
    return (
      player !== undefined &&
      POSITIONS.includes(player.position) &&
      calendar.club_ids_by_name.has(player.team)
    );
  });
}

/**
 * How many of the member's counted picks play in a match that is in its window by the
 * calendar (from its kickoff until MATCH_WINDOW_MS after it), for a week the table can score
 * (scorable); null where the calendar does not hold the member's week.
 */
function picksInPlay(
  member: MemberWeek,
  table: DevicePlanDocument,
  fixtures: FixturesPayload,
  clock: number,
): number | null {
  const week = fixtures.gameweeks.find((row) => row.gameweek === member.gameweek);
  if (week === undefined) return null;
  const playing = new Set<string>();
  for (const fixture of week.fixtures) {
    const kickoff = instant(fixture.kickoff_utc);
    if (kickoff === null || kickoff > clock || clock >= kickoff + MATCH_WINDOW_MS) continue;
    playing.add(fixture.home.name);
    playing.add(fixture.away.name);
  }
  const clubs = new Map(table.players.map((player) => [player.element_id, player.team]));
  const counted = member.pick_order.slice(0, member.active_chip === "bboost" ? 15 : 11);
  return counted.filter((elementId) => playing.has(clubs.get(elementId) ?? "")).length;
}

export function liveCardPlace({
  squad,
  fixtures,
  bundle,
  table,
  now,
}: {
  squad: Pick<EntrySquad, "gameweek" | "season">;
  fixtures: FixturesPayload | null;
  /** The member's bundle for the squad's table week, as the app's cache holds it. */
  bundle: Pick<QueryState<ForwarderResult<FplEntryBundle, BundleReason>>, "data" | "status"> | null;
  /** The capture's table the cache holds and the first read takes, or null. */
  table: DevicePlanDocument | null;
  now: number;
}): LiveCardPlace {
  if (squad.gameweek < FIRST_BUNDLE_WEEK || fixtures === null) return NO_PLACE;
  const policy = weekState({ treeGameweek: squad.gameweek, events: [], fixtures, now });
  const kickedOff = policy.phase === "playing" || policy.phase === "played";
  const held = bundle?.data;
  const member = held?.ok ? held.document.current_week : null;
  const expected =
    held !== undefined ? member !== null : bundle?.status === "error" ? false : kickedOff;
  if (!expected) return NO_PLACE;
  if (member !== null && table !== null && !scorable(member, table, fixtures, squad.season)) {
    return NO_PLACE;
  }
  if (!kickedOff) return { expected, players: 0 };
  const playing =
    member !== null && table !== null ? picksInPlay(member, table, fixtures, policy.clock) : null;
  return { expected, players: Math.max(1, playing ?? 1) };
}

/** The live card's place for the member's squad, from what the app's cache holds now. */
export function useLiveCardPlace(
  squad: EntrySquad,
  fixtures: FixturesPayload | null,
  now: number,
): LiveCardPlace {
  const client = useContext(QueryClientContext);
  const { league } = useLeague();
  const bundle =
    client?.getQueryState<ForwarderResult<FplEntryBundle, BundleReason>>(
      forwardedKeys.bundle(squad.entry.entry_id, squad.gameweek),
    ) ?? null;
  // The first read takes the table the cache holds only where the league's line names the
  // squad's own capture (sharedTable); it reads another one otherwise.
  const ref = league.devicePlan;
  const table =
    ref === undefined || ref.path.split("/")[1] !== squad.source_snapshot_id
      ? undefined
      : client?.getQueryData<LeagueViewEnvelope<DevicePlanDocument>>(forwardedKeys.table(ref));
  return liveCardPlace({ squad, fixtures, bundle, table: table?.payload ?? null, now });
}
