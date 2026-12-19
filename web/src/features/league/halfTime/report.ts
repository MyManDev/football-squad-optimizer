/**
 * A league's half-time report (`half_time_report_v1`): each member's first half in a few
 * figures, and the league's awards. It is written once a season into the league's own tree,
 * so most of the year there is none.
 */

import type { RequestOptions } from "../../../data/request";
import { createLeagueTree } from "../data";
import { LeagueDataError, LeagueDataMissing } from "../dataErrors";
import { loadLeagueDirectory } from "../directory";

export const HALF_TIME_CONTRACT_VERSION = "half_time_report_v1";

export interface HalfTimeWeek {
  gameweek: number;
  points: number;
  /** Where those points stood in the league that week. */
  place: number;
  over_average: number;
}

export interface HalfTimeTransfer {
  gameweek: number;
  sold: string;
  bought: string;
  points: number;
  /** The weeks the new player stayed, up to the end of the half. */
  weeks: number;
}

export interface HalfTimeMember {
  entry_id: number;
  team_name: string;
  manager_name: string;
  total_points: number;
  place: number;
  /** One value for each of the report's gameweeks; null before the member joined. */
  places: (number | null)[];
  points: (number | null)[];
  best_week: HalfTimeWeek;
  worst_week: HalfTimeWeek;
  captain: {
    points: number;
    place: number;
    big_weeks: number;
    best: { gameweek: number; name: string; points: number } | null;
  };
  transfers: { count: number; best: HalfTimeTransfer | null; worst: HalfTimeTransfer | null };
  bench: { points: number; place: number; most: { gameweek: number; points: number } | null };
  chips: { name: string; gameweek: number; points: number | null }[];
}

export const AWARDS = [
  "captain",
  "week",
  "climb",
  "fall",
  "best_transfer",
  "worst_transfer",
  "bench",
] as const;
export type AwardName = (typeof AWARDS)[number];

export interface HalfTimeHolder extends Partial<HalfTimeTransfer> {
  entry_id: number;
  from?: number;
  to?: number;
}

export interface HalfTimeReport {
  contract_version: typeof HALF_TIME_CONTRACT_VERSION;
  season: string;
  league_id: number;
  league_name: string | null;
  gameweeks: number[];
  members: HalfTimeMember[];
  awards: { award: AwardName; holders: HalfTimeHolder[] }[];
}

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const count = (value: unknown): value is number => Number.isSafeInteger(value);
const text = (value: unknown): value is string => typeof value === "string" && value !== "";

const week = (value: unknown) =>
  record(value) && [value.gameweek, value.points, value.place, value.over_average].every(count);
const transfer = (value: unknown) =>
  value === null ||
  (record(value) &&
    [value.gameweek, value.points, value.weeks].every(count) &&
    text(value.sold) &&
    text(value.bought));

function isMember(value: unknown, weeks: number): value is HalfTimeMember {
  if (!record(value)) return false;
  const { captain, transfers, bench } = value;
  const series = (list: unknown) =>
    Array.isArray(list) &&
    list.length === weeks &&
    list.every((item) => item === null || count(item)) &&
    count(list.at(-1));
  return (
    [value.entry_id, value.total_points, value.place].every(count) &&
    text(value.team_name) &&
    text(value.manager_name) &&
    series(value.places) &&
    series(value.points) &&
    week(value.best_week) &&
    week(value.worst_week) &&
    record(captain) &&
    [captain.points, captain.place, captain.big_weeks].every(count) &&
    (captain.best === null ||
      (record(captain.best) &&
        text(captain.best.name) &&
        [captain.best.gameweek, captain.best.points].every(count))) &&
    record(transfers) &&
    count(transfers.count) &&
    transfer(transfers.best) &&
    transfer(transfers.worst) &&
    record(bench) &&
    [bench.points, bench.place].every(count) &&
    (bench.most === null ||
      (record(bench.most) && [bench.most.gameweek, bench.most.points].every(count))) &&
    Array.isArray(value.chips) &&
    value.chips.every(
      (chip) =>
        record(chip) &&
        text(chip.name) &&
        count(chip.gameweek) &&
        (chip.points === null || count(chip.points)),
    )
  );
}

export function isHalfTimeReport(value: unknown): value is HalfTimeReport {
  if (!record(value) || value.contract_version !== HALF_TIME_CONTRACT_VERSION) return false;
  const { gameweeks, members, awards } = value;
  if (!Array.isArray(gameweeks) || gameweeks.length === 0 || !gameweeks.every(count)) return false;
  if (!Array.isArray(members) || members.length === 0 || !Array.isArray(awards)) return false;
  if (!members.every((member) => isMember(member, gameweeks.length))) return false;
  const entries = new Set(members.map((member) => member.entry_id));
  return (
    entries.size === members.length &&
    text(value.season) &&
    count(value.league_id) &&
    (value.league_name === null || text(value.league_name)) &&
    awards.every(
      (award) =>
        record(award) &&
        AWARDS.some((name) => name === award.award) &&
        Array.isArray(award.holders) &&
        award.holders.length > 0 &&
        award.holders.every((holder) => record(holder) && entries.has(holder.entry_id as number)),
    )
  );
}

/** The report of the first league of the site that has one. */
export async function loadHalfTimeReport(options?: RequestOptions): Promise<HalfTimeReport> {
  const { leagues } = await loadLeagueDirectory(options);
  for (const league of leagues) {
    let document: unknown;
    try {
      document = await createLeagueTree(league).raw("half-time.json", options);
    } catch (error) {
      if (error instanceof LeagueDataMissing) continue;
      throw error;
    }
    const payload = record(document) ? document.payload : undefined;
    if (!isHalfTimeReport(payload) || payload.league_id !== league.leagueId) {
      throw new LeagueDataError("The published half-time report is not the expected shape.");
    }
    return payload;
  }
  throw new LeagueDataMissing("leagues/*/half-time.json");
}
