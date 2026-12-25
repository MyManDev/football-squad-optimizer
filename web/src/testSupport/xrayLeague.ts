/**
 * A synthetic league for Lig Röntgeni's tests: the example league's ten members, a capture's
 * table of twenty-two invented players, each member's fifteen in two gameweeks and the
 * week's points, in the forwarder's own document shapes. Never a member capture.
 *
 * Gameweek 2 is the latest. Nine squads differ from the first member's base fifteen by a few
 * swaps, so the counts are easy to read off:
 *
 * - elements 1, 11 to 14, 21 to 23 and 31 are in all ten squads;
 * - 2, 24, 25 and 32 are in nine, 33 in eight, 15 in seven;
 * - 16 is in three (the last three members), 34 in two (the last two);
 * - 3 and 27 are in the last member's alone, 26 in the ninth's, 35 in the eighth's.
 *
 * In gameweek 1 every squad is the base fifteen, but the last member holds 17 for 15.
 * A player's points in a week are his element id's last digit, plus the week.
 *
 * The season's forecast record (`xrayForecastDocument`) names the same players.
 * Gameweek 1 expected the last digit and a half of each (12.5 of element 35, alone at its
 * place in the picture) and holds the points scored; gameweek 2 expected 2 of each and holds
 * no points, so they come from the live read; gameweek 3, not yet played, expected 3 of each.
 */

import type { FixturesPayload } from "../features/fixtures/types";
import type { DevicePlanDocument } from "../features/league/device/types";
import type { ForwarderClient } from "../features/league/forwarder/client";
import type { FplEntryBundle } from "../features/league/forwarder/documents";
import { squadFromBundle } from "../features/league/forwarder/squadReads";
import type { Position, WeekLive } from "../features/liveScore/weekLive";
import { mockLeagueMembersEnvelope } from "../fixtures/league";

export const XRAY_SEASON = "2026-27";
export const XRAY_LATEST = 2;
export const XRAY_CAPTURE = "fpl-live-synthetic-xray";
/** A clock after gameweek 2's matches and before gameweek 3's deadline. */
export const XRAY_NOW = Date.parse("2026-08-25T12:00:00Z");

/** The league's human members' entry ids, in the member list's order. */
export const XRAY_ENTRIES: number[] = mockLeagueMembersEnvelope.payload.members.flatMap((member) =>
  member.member_kind === "human" ? [member.entry_id] : [],
);

const CLUBS = ["Arsenal", "Chelsea", "Liverpool", "Man City", "Spurs", "Everton"];
const LINES: [Position, number[]][] = [
  ["GK", [1, 2, 3]],
  ["DEF", [11, 12, 13, 14, 15, 16, 17]],
  ["MID", [21, 22, 23, 24, 25, 26, 27]],
  ["FWD", [31, 32, 33, 34, 35]],
];
/** Two players with a name and a short name of their own, one with Turkish letters. */
const NAMES: Record<number, [name: string, shortName: string]> = {
  16: ["Işık Demir", "Demir"],
  35: ["Zed Quill", "Quill"],
};

/** The capture's table: every element's id, position, club and price (dearer by lower id). */
export function xrayTable(): DevicePlanDocument {
  return {
    contract_version: "league_device_plan_v2",
    season: XRAY_SEASON,
    gameweek: XRAY_LATEST + 1,
    source_snapshot_id: XRAY_CAPTURE,
    policy_id: "member_planning_policy_v3",
    rules: {
      squad_size: 15,
      starting_size: 11,
      squad_position_limits: { GK: 2, DEF: 5, MID: 5, FWD: 3 },
      starting_position_min: { GK: 1, DEF: 3, MID: 2, FWD: 1 },
      starting_position_max: { GK: 1, DEF: 5, MID: 5, FWD: 3 },
      max_players_per_team: 3,
      max_free_transfers: 5,
      hit_cost_scaled: 8000,
      hit_points_charged: 4,
      expected_points_scale: 1000,
      chips: [],
      transfers_cap: null,
    },
    players: LINES.flatMap(([position, elements]) =>
      elements.map((element) => {
        const [name, shortName] = NAMES[element] ?? [`Player ${element}`, `Player ${element}`];
        return {
          id: 9000 + element,
          element_id: element,
          name,
          short_name: shortName,
          team: CLUBS[element % CLUBS.length]!,
          position,
          buy_tenths: 130 - element,
          start_tenths: 130 - element,
          expected_points: 2,
          coefficients: [200, 1800, 2000] as [number, number, number],
        };
      }),
    ),
  };
}

/**
 * The same table with figures to put the players in order by: an eighth of a point expected for
 * each unit of the element's id, and the id's last digit as the top hundred's count of him.
 */
export function xrayRankedTable(): DevicePlanDocument {
  const table = xrayTable();
  return {
    ...table,
    rules: {
      ...table.rules,
      top100: {
        weights: [10],
        cohort_size: 100,
        cohort_snapshot_id: XRAY_CAPTURE,
        picks_snapshot_id: XRAY_CAPTURE,
        table_sha256: "0".repeat(64),
        picks_gameweek: XRAY_LATEST,
      },
    },
    players: table.players.map((player) => ({
      ...player,
      expected_points: player.element_id! / 8,
      top100_count: player.element_id! % 10,
    })),
  };
}

const BASE = [1, 11, 12, 13, 14, 21, 22, 23, 24, 31, 32, 2, 15, 25, 33];

function swapped(squad: readonly number[], swaps: Record<number, number>): number[] {
  return squad.map((element) => swaps[element] ?? element);
}

/** The fifteen the member at `index` of `XRAY_ENTRIES` holds in `week`. */
export function xraySquad(index: number, week: number): number[] {
  if (week === 1) return index === 9 ? swapped(BASE, { 15: 17 }) : [...BASE];
  if (index === 7) return swapped(BASE, { 15: 16, 32: 35 });
  if (index === 8) return swapped(BASE, { 15: 16, 33: 34, 24: 26 });
  if (index === 9) return swapped(BASE, { 15: 16, 33: 34, 25: 27, 2: 3 });
  return [...BASE];
}

/** A player's points in `week`. */
export function xrayPoints(element: number, week: number): number {
  return (element % 10) + week;
}

/** The entry's bundle at a table gameweek: the picks of the week before it, as FPL names them. */
export function xrayBundle(entryId: number, tableGameweek: number): FplEntryBundle {
  const index = XRAY_ENTRIES.indexOf(entryId);
  const week = tableGameweek - 1;
  const fifteen = xraySquad(index, week);
  return {
    contract_version: "fpl_entry_bundle_v1",
    entry_id: entryId,
    gameweek: tableGameweek,
    source_time: "2026-08-25T10:00:00Z",
    entry: { id: entryId, name: "Synthetic XI", started_event: 1 },
    history: {
      current: Array.from({ length: week }, (_, at) => ({
        event: at + 1,
        event_transfers: 0,
        event_transfers_cost: 0,
        bank: 0,
      })),
      chips: [],
    },
    transfers: [],
    picks: [
      {
        active_chip: null,
        automatic_subs: [],
        entry_history: { event: week, bank: 0, value: 1000 },
        picks: fifteen.map((element, at) => ({
          element,
          position: at + 1,
          multiplier: at === 0 ? 2 : at < 11 ? 1 : 0,
          is_captain: at === 0,
          is_vice_captain: at === 1,
        })),
      },
    ],
    current_week: null,
  };
}

/** A week's live points as the forwarder serves them: every element of the table. */
export function xrayLive(week: number): WeekLive {
  return {
    contract_version: "week_live_v1",
    season: XRAY_SEASON,
    gameweek: week,
    source_time: "2026-08-25T10:00:00Z",
    fixtures: [{ id: 100 + week, home_club: 1, away_club: 2, finished: true }],
    elements: LINES.flatMap(([, elements]) =>
      elements.map((element) => ({
        element_id: element,
        points: xrayPoints(element, week),
        minutes: 90,
        card_shown: false,
      })),
    ),
  };
}

/** The calendar: gameweeks 1 and 2 played, gameweek 3's deadline ahead of `XRAY_NOW`. */
export function xrayCalendar(): FixturesPayload {
  const club = (id: number) => ({
    team_id: id,
    name: CLUBS[id - 1]!,
    short_name: CLUBS[id - 1]!.slice(0, 3).toUpperCase(),
  });
  const week = (gameweek: number, deadline: string, finished: boolean) => ({
    gameweek,
    deadline_utc: deadline,
    fixtures: [
      {
        fixture_id: 100 + gameweek,
        kickoff_utc: deadline.replace("T10:", "T12:"),
        home: club(1),
        away: club(2),
        finished,
        home_score: finished ? 1 : null,
        away_score: finished ? 0 : null,
      },
    ],
  });
  return {
    season: XRAY_SEASON,
    source_snapshot_id: XRAY_CAPTURE,
    captured_at_utc: "2026-08-24T08:00:00Z",
    current_gameweek: XRAY_LATEST,
    unscheduled_count: 0,
    gameweeks: [
      week(1, "2026-08-15T10:00:00Z", true),
      week(2, "2026-08-22T10:00:00Z", true),
      week(3, "2026-08-29T10:00:00Z", false),
    ],
  };
}

/**
 * The capture's player figures (`player_figures_v1`): a player's season points fall with his
 * element id (200 less three times it), and his share of the game's teams is seven tenths
 * of a per cent times it.
 */
export function xrayFigures() {
  return {
    contract_version: "player_figures_v1",
    season: XRAY_SEASON,
    source_snapshot_id: XRAY_CAPTURE,
    players: LINES.flatMap(([, elements]) =>
      elements.map((element) => ({
        element_id: element,
        total_points: 200 - 3 * element,
        selected_by_tenths: 7 * element,
      })),
    ),
  };
}

/**
 * The forwarder's reads the page makes, answering from the documents above. Squads are read
 * through the bundles, one member at a time, as a Worker without the squads route serves
 * them; a test that spies on `entryBundle` gives `weekSquad` its spy (`squadFromBundle`).
 */
export function xrayForwarder(): Pick<ForwarderClient, "entryBundle" | "weekSquad" | "liveWeek"> {
  const entryBundle: ForwarderClient["entryBundle"] = async (entryId, gameweek) => ({
    ok: true,
    copy: null,
    document: xrayBundle(entryId, gameweek),
  });
  return {
    entryBundle,
    weekSquad: squadFromBundle(entryBundle),
    liveWeek: async (gameweek) => ({ ok: true, copy: null, document: xrayLive(gameweek) }),
  };
}

/**
 * The entry's bundle as the forwarder serves it (workers/fpl-proxy): the picks of the week
 * before the table gameweek and of gameweek 1, never the whole season, the first of each
 * fifteen the captain and the last four on the bench.
 */
export function xrayForwarderBundle(entryId: number, tableGameweek: number): FplEntryBundle {
  const held = xrayBundle(entryId, tableGameweek);
  if (tableGameweek <= 2) return held;
  return { ...held, picks: [xrayBundle(entryId, 2).picks[0]!, ...held.picks] };
}

/** The season's forecast record over the table's players, as the site publishes it. */
export function xrayForecastDocument() {
  const elements = LINES.flatMap(([position, ids]) => ids.map((id) => ({ id, position })));
  const week = (gameweek: number, expected: (element: number) => number, scored: boolean) => ({
    gameweek,
    deadline_utc: xrayCalendar().gameweeks[gameweek - 1]!.deadline_utc,
    forecast_snapshot_id: XRAY_CAPTURE,
    forecast_generated_at_utc: "2026-08-14T08:00:00Z",
    actual_snapshot_id: scored ? XRAY_CAPTURE : null,
    actual_captured_at_utc: scored ? "2026-08-24T08:00:00Z" : null,
    actual_checked: scored,
    expected_scaled: elements.map(({ id }) => expected(id)),
    actual: scored ? elements.map(({ id }) => xrayPoints(id, gameweek)) : null,
  });
  return {
    contract_version: "forecast_record_v1",
    generated_at_utc: "2026-08-24T08:00:00Z",
    payload: {
      season: XRAY_SEASON,
      points_scale: 1000,
      players: elements.map(({ id, position }) => ({
        id: 9000 + id,
        element_id: id,
        name: NAMES[id]?.[1] ?? `Player ${id}`,
        team: CLUBS[id % CLUBS.length]!,
        position,
      })),
      gameweeks: [
        week(1, (id) => (id === 35 ? 12_500 : (id % 10) * 1000 + 500), true),
        week(2, () => 2000, false),
        week(3, () => 3000, false),
      ],
    },
  };
}
