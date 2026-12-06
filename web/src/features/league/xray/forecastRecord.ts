/**
 * The season's forecast record as the page reads it (`forecast_record_v1`,
 * docs/contracts/forecast_record_v1.md): every player of the game, and for each gameweek the
 * points the last table published before its deadline expected of him beside the points he
 * scored. The columns are lists as long as the player list, in its order.
 *
 * A record the page cannot read as one is no record: the tab says so and draws nothing from it.
 */

import { discardBody, withRequestDeadline } from "../../../data/request";
import type { Position } from "../../liveScore/weekLive";

export const FORECAST_RECORD_CONTRACT = "forecast_record_v1";

const POSITIONS: readonly string[] = ["GK", "DEF", "MID", "FWD"];

export interface ForecastPlayer {
  /** The player's lasting code, the same in every season. */
  id: number;
  /** The season's element id, as the picks and the live points name the player. */
  elementId: number | null;
  name: string;
  team: string;
  position: Position;
}

export interface ForecastWeek {
  gameweek: number;
  /** Expected points times the record's scale, by player; null where the table had no row. */
  expectedScaled: readonly (number | null)[];
  /** Points scored, by player; null until the record holds the week's points. */
  actual: readonly (number | null)[] | null;
}

export interface ForecastRecord {
  season: string;
  /** What one point is in `expectedScaled`. */
  scale: number;
  players: ForecastPlayer[];
  /** In gameweek order. */
  gameweeks: ForecastWeek[];
}

const whole = (value: unknown): value is number => Number.isSafeInteger(value);

function column(value: unknown, length: number): (number | null)[] | null {
  if (!Array.isArray(value) || value.length !== length) return null;
  return value.every((cell) => cell === null || whole(cell)) ? (value as (number | null)[]) : null;
}

/** The document as a record, or null where it is not one. */
export function readForecastRecord(document: unknown): ForecastRecord | null {
  const envelope = document as { contract_version?: unknown; payload?: unknown } | null;
  if (typeof envelope !== "object" || envelope === null) return null;
  if (envelope.contract_version !== FORECAST_RECORD_CONTRACT) return null;
  const payload = envelope.payload as Record<string, unknown> | null;
  if (typeof payload !== "object" || payload === null) return null;
  const { season, points_scale: scale, players: playerRows, gameweeks: weekRows } = payload;
  if (typeof season !== "string" || !whole(scale) || scale < 1) return null;
  if (!Array.isArray(playerRows) || !Array.isArray(weekRows)) return null;

  const players: ForecastPlayer[] = [];
  for (const value of playerRows) {
    const row = value as Record<string, unknown> | null;
    if (typeof row !== "object" || row === null) return null;
    const { id, element_id: elementId, name, team, position } = row;
    if (!whole(id) || typeof name !== "string" || typeof team !== "string") return null;
    if (typeof position !== "string" || !POSITIONS.includes(position)) return null;
    if (!(elementId === null || elementId === undefined || whole(elementId))) return null;
    players.push({ id, elementId: elementId ?? null, name, team, position: position as Position });
  }

  const gameweeks: ForecastWeek[] = [];
  for (const value of weekRows) {
    const row = value as Record<string, unknown> | null;
    if (typeof row !== "object" || row === null) return null;
    const { gameweek } = row;
    if (!whole(gameweek) || gameweek < 1) return null;
    if (gameweeks.length > 0 && gameweek <= gameweeks[gameweeks.length - 1]!.gameweek) return null;
    const expectedScaled = column(row.expected_scaled, players.length);
    if (expectedScaled === null) return null;
    const actual = row.actual === null ? null : column(row.actual, players.length);
    if (row.actual !== null && actual === null) return null;
    gameweeks.push({ gameweek, expectedScaled, actual });
  }
  return { season, scale, players, gameweeks };
}

/**
 * The season's record from the published tree, or null where the tree has none: a missing
 * file, the host's page for an unknown path, or a document that is not a record.
 */
export async function loadForecastRecord(
  season: string,
  signal?: AbortSignal,
): Promise<ForecastRecord | null> {
  const path = `${import.meta.env.BASE_URL}data/${season}/forecast-record.json`;
  try {
    return await withRequestDeadline(
      async (deadline) => {
        const response = await fetch(path, { cache: "no-cache", signal: deadline });
        if (!response.ok) {
          await discardBody(response);
          return null;
        }
        return readForecastRecord(JSON.parse(await response.text()));
      },
      { signal },
    );
  } catch {
    return null;
  }
}

export const forecastRecordKey = (season: string) => ["forecast-record", season] as const;
