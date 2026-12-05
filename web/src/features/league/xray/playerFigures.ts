/**
 * The capture's player figures (`docs/contracts/player_figures_v1.md`): what the game states
 * about each player beside his price, his points over the season so far and the share of all
 * the game's teams that hold him. The weekly publication writes the document beside the
 * capture's device-plan table, and it is optional: a site from before it, or a capture whose
 * document cannot be read as its own, reads as null and the page draws without these figures.
 */

import { isTimeoutError, type RequestOptions } from "../../../data/request";
import type { DevicePlanTableRef } from "../directory";
import { assertEnvelope } from "../publicationShape";
import { fetchPublishedJson } from "../publishedJson";

export const PLAYER_FIGURES_CONTRACT_VERSION = "player_figures_v1";
const TABLE_FILE = "device-plan.json";
const FIGURES_FILE = "player-figures.json";
/** The share's upper bound: 100 per cent, in tenths. */
const WHOLE_TENTHS = 1000;

export interface PlayerFigure {
  /** The player's points over the season so far, as the game states them at the capture. */
  totalPoints: number;
  /** The share of all the game's teams that hold him, in tenths of a per cent. */
  selectedByTenths: number;
}

/** The figures by the season's element id. */
export type PlayerFigures = ReadonlyMap<number, PlayerFigure>;

/**
 * The figures with one week's points added to each season total: the week the capture's
 * table is for, which is played after the capture and so is not in its totals. A player
 * with no points stated for the week keeps his total.
 */
export function figuresWithWeek(
  figures: PlayerFigures,
  weekPoints: ReadonlyMap<number, number>,
): PlayerFigures {
  return new Map(
    [...figures].map(([element, figure]) => [
      element,
      { ...figure, totalPoints: figure.totalPoints + (weekPoints.get(element) ?? 0) },
    ]),
  );
}

/** The figures' path beside the table a directory line names; null where it names no table. */
export function playerFiguresPath(table: DevicePlanTableRef | null): string | null {
  const parts = table?.path.split("/") ?? [];
  if (parts.length !== 3 || parts[0] !== "device" || parts[2] !== TABLE_FILE) return null;
  return `device/${parts[1]}/${FIGURES_FILE}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * The payload as the figures of `capture`, or null where it is not that document: another
 * contract, another capture, or a row that is not three whole numbers in their bounds.
 */
export function readPlayerFigures(payload: unknown, capture: string): PlayerFigures | null {
  if (
    !isRecord(payload) ||
    payload.contract_version !== PLAYER_FIGURES_CONTRACT_VERSION ||
    payload.source_snapshot_id !== capture ||
    !Array.isArray(payload.players)
  ) {
    return null;
  }
  const figures = new Map<number, PlayerFigure>();
  for (const row of payload.players as unknown[]) {
    if (!isRecord(row)) return null;
    const { element_id: element, total_points: points, selected_by_tenths: share } = row;
    if (
      !Number.isSafeInteger(element) ||
      (element as number) < 1 ||
      !Number.isSafeInteger(points) ||
      !Number.isSafeInteger(share) ||
      (share as number) < 0 ||
      (share as number) > WHOLE_TENTHS ||
      figures.has(element as number)
    ) {
      return null;
    }
    figures.set(element as number, {
      totalPoints: points as number,
      selectedByTenths: share as number,
    });
  }
  return figures.size > 0 ? figures : null;
}

/**
 * The figures of the capture whose table the directory line names. Anything but that
 * capture's own document reads as null; an abort is not an absence, and neither is a read
 * that ran out of time.
 */
export async function loadPlayerFigures(
  table: DevicePlanTableRef,
  options?: RequestOptions,
): Promise<PlayerFigures | null> {
  const path = playerFiguresPath(table);
  if (path === null) return null;
  try {
    // The table's digest versions the address: a republish of the capture replaces both.
    const envelope = assertEnvelope<unknown>(
      await fetchPublishedJson(
        `${import.meta.env.BASE_URL}data/`,
        `${path}?v=${table.sha256}`,
        options,
      ),
    );
    return readPlayerFigures(envelope.payload, path.split("/")[1]!);
  } catch (error) {
    options?.signal?.throwIfAborted();
    if (isTimeoutError(error)) throw error;
    return null;
  }
}

/**
 * The share of all the game's teams that hold a player, from tenths of a per cent: the one
 * per cent the page prints, the game's own figure, written as the reader's language writes
 * it ("%12,3" in Turkish, "12.3%" in English). It is drawn beside the ownership label.
 */
export function ownedShare(tenths: number, locale: string): string {
  return (tenths / 1000).toLocaleString(locale, {
    style: "percent",
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}
