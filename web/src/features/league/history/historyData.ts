import type { LeagueTree } from "../data";
import type { RequestOptions } from "../../../data/request";
import { LeagueDataError, LeagueDataMissing } from "../dataErrors";
import { isMemberStrategy } from "../types";
import { isMemberChip } from "../advice/chipChoice";
import { isTop100Weight } from "../advice/top100";

/**
 * The reasons a week carries when the system gave no advice for it: no record at all, none
 * before the deadline, none for the capture the page was built from, or a record without
 * the plan. Such a week still carries the member's own score once it settles.
 */
export const NO_ADVICE_REASONS: ReadonlySet<string> = new Set([
  "no_record",
  "no_pre_deadline_record",
  "not_published",
  "missing_advice",
]);

/** Whether the system gave no advice for this week. */
export function isNoAdvice(week: Pick<WeekReview, "status" | "reason">): boolean {
  return (
    week.status === "unavailable" && week.reason !== null && NO_ADVICE_REASONS.has(week.reason)
  );
}

export interface WeeklyScore {
  gross_points: number;
  transfer_hit_points: number;
  net_points: number;
}

export interface ActualContribution {
  player_id: number;
  name: string;
  points: number;
  multiplier: number;
  counted_points: number;
}

export interface ActualScore extends WeeklyScore {
  details?: {
    source_snapshot_id: string;
    captain: ActualContribution;
    transfers: { player_out: string; player_in: ActualContribution }[];
  } | null;
}

export interface SuggestedScore extends WeeklyScore {
  captain_bonus_points: number;
  autosub_points: number;
  chip: "wildcard" | "freehit" | "bboost" | "3xc" | null;
}

export interface PlayerReview {
  player_id: number;
  name: string;
  position: "GK" | "DEF" | "MID" | "FWD";
  role: "starter" | "bench";
  captain: boolean;
  vice_captain: boolean;
  expected_points: number | null;
  realized_points: number;
  minutes: number;
  multiplier: number;
  counted_points: number;
  forecast_error: number | null;
}

export interface RecordedPlan {
  published_path: string;
  strategy: string;
  window: number;
  rival_entry_id: number | null;
  chip: SuggestedScore["chip"];
  captain: string | null;
  moves: { player_out: string | null; player_in: string | null }[];
  top100_weight?: number;
  managers_word?: true;
}

export interface WeekReview {
  /** The ordered internal player ids of the published baseline before it has a score. */
  recorded_lineup?: {
    starting_xi: number[];
    bench: number[];
    captain: number;
    vice_captain: number;
    chip: SuggestedScore["chip"];
    transfer_hit_points: number;
    moves: { player_in: number | null; player_out: number | null }[];
  };
  gameweek: number;
  status: "available" | "unsettled" | "unavailable";
  reason: string | null;
  deadline_utc: string | null;
  advice_snapshot_id: string | null;
  advice_captured_at_utc: string | null;
  advice_generated_at_utc: string | null;
  advice_sha256: string | null;
  outcome_snapshot_id: string | null;
  outcome_captured_at_utc: string | null;
  expected_own_points: number | null;
  suggested: SuggestedScore | null;
  actual: ActualScore | null;
  actual_reason: string | null;
  net_difference: number | null;
  players: PlayerReview[];
  recorded_plans?: RecordedPlan[];
  advice_source?: "requested_server";
  request_cache_key?: string;
}

export interface SuggestionHistory {
  contract_version: "weekly_suggestion_history_v1";
  generated_at_utc: string;
  payload: {
    league_id: number;
    entry_id: number;
    season: string;
    as_of_snapshot_id: string;
    weeks: WeekReview[];
  };
}

function requireThat(condition: unknown): asserts condition {
  if (!condition) throw new LeagueDataError("The weekly suggestion history is inconsistent.");
}
function object(value: unknown): Record<string, unknown> {
  requireThat(typeof value === "object" && value !== null && !Array.isArray(value));
  return value as Record<string, unknown>;
}
const number = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
const nullableNumber = (value: unknown) => value === null || number(value);
const text = (value: unknown): value is string => typeof value === "string" && value.length > 0;
/** A UTC instant, written with "Z" or with the explicit "+00:00" offset. */
const stamp = (value: unknown): value is string =>
  text(value) && /(Z|\+00:00)$/.test(value) && Number.isFinite(Date.parse(value));
const same = (left: number, right: number) => Math.abs(left - right) < 1e-8;

function score(value: unknown): WeeklyScore {
  const row = object(value);
  requireThat(
    number(row.gross_points) && number(row.transfer_hit_points) && number(row.net_points),
  );
  requireThat(
    row.transfer_hit_points >= 0 &&
      same(row.gross_points - row.transfer_hit_points, row.net_points),
  );
  return row as unknown as WeeklyScore;
}

function contribution(value: unknown) {
  const row = object(value);
  requireThat(Number.isSafeInteger(row.player_id) && Number(row.player_id) > 0 && text(row.name));
  requireThat(number(row.points) && number(row.counted_points));
  requireThat(
    Number.isInteger(row.multiplier) && Number(row.multiplier) >= 0 && Number(row.multiplier) <= 3,
  );
  requireThat(same(row.points * Number(row.multiplier), row.counted_points));
}

function actualDetails(value: unknown) {
  if (value === undefined || value === null) return;
  const detail = object(value);
  requireThat(text(detail.source_snapshot_id));
  contribution(detail.captain);
  requireThat(Array.isArray(detail.transfers));
  const counted = new Set<number>();
  for (const item of detail.transfers) {
    const move = object(item);
    requireThat(text(move.player_out));
    contribution(move.player_in);
    const player = object(move.player_in);
    if (Number(player.multiplier) > 0) {
      requireThat(!counted.has(Number(player.player_id)));
      counted.add(Number(player.player_id));
    }
  }
}

/** Validate identity, settled state and published arithmetic before displaying a score. */
/**
 * The history document as the page reads it, for `entryId` and, when given, for the
 * league `leagueId`: a tree never carries another league's history.
 */
export function checkedHistory(
  value: unknown,
  entryId: number,
  leagueId?: number,
): SuggestionHistory {
  const envelope = object(value);
  requireThat(
    envelope.contract_version === "weekly_suggestion_history_v1" &&
      stamp(envelope.generated_at_utc),
  );
  const payload = object(envelope.payload);
  requireThat(
    Number.isSafeInteger(payload.league_id) &&
      (payload.league_id as number) > 0 &&
      (leagueId === undefined || payload.league_id === leagueId) &&
      payload.entry_id === entryId &&
      Number.isSafeInteger(entryId) &&
      entryId > 0,
  );
  requireThat(
    text(payload.season) && /^\d{4}-\d{2}$/.test(payload.season) && text(payload.as_of_snapshot_id),
  );
  requireThat(Array.isArray(payload.weeks));
  const seen = new Set<number>();
  for (const item of payload.weeks) {
    const row = object(item);
    requireThat(
      number(row.gameweek) &&
        Number.isInteger(row.gameweek) &&
        row.gameweek > 0 &&
        !seen.has(row.gameweek),
    );
    seen.add(row.gameweek);
    if (row.advice_source !== undefined || row.request_cache_key !== undefined) {
      requireThat(
        row.advice_source === "requested_server" &&
          text(row.request_cache_key) &&
          /^[a-f0-9]{64}$/.test(row.request_cache_key),
      );
    }
    requireThat(["available", "unsettled", "unavailable"].includes(String(row.status)));
    requireThat(nullableNumber(row.expected_own_points) && nullableNumber(row.net_difference));
    requireThat(row.reason === null || text(row.reason));
    requireThat(row.actual_reason === null || text(row.actual_reason));
    for (const key of [
      "deadline_utc",
      "advice_captured_at_utc",
      "advice_generated_at_utc",
      "outcome_captured_at_utc",
    ]) {
      requireThat(row[key] === null || stamp(row[key]));
    }
    for (const key of ["advice_snapshot_id", "outcome_snapshot_id"])
      requireThat(row[key] === null || text(row[key]));
    requireThat(
      row.advice_sha256 === null ||
        (text(row.advice_sha256) && /^[a-f0-9]{64}$/.test(row.advice_sha256)),
    );
    requireThat(Array.isArray(row.players));
    if (row.recorded_plans !== undefined) {
      requireThat(Array.isArray(row.recorded_plans));
      const supportedPlans = row.recorded_plans.filter((item) => {
        const plan = object(item);
        return (
          (isMemberStrategy(plan.strategy) ||
            ["garantici", "agresif", "asiri-agresif"].includes(String(plan.strategy))) &&
          (plan.top100_weight === undefined || isTop100Weight(plan.top100_weight))
        );
      });
      row.recorded_plans = supportedPlans;
      const paths = new Set<string>();
      for (const item of supportedPlans) {
        const plan = object(item);
        requireThat(
          text(plan.published_path) &&
            plan.published_path.startsWith(`advice/${entryId}/`) &&
            !paths.has(plan.published_path),
        );
        paths.add(plan.published_path);
        requireThat(plan.window === 1);
        requireThat(
          plan.rival_entry_id === null ||
            (Number.isSafeInteger(plan.rival_entry_id) && Number(plan.rival_entry_id) > 0),
        );
        requireThat(plan.chip === null || isMemberChip(plan.chip));
        requireThat(plan.captain === null || text(plan.captain));
        requireThat(plan.managers_word === undefined || plan.managers_word === true);
        requireThat(Array.isArray(plan.moves));
        for (const value of plan.moves) {
          const move = object(value);
          requireThat(move.player_out === null || text(move.player_out));
          requireThat(move.player_in === null || text(move.player_in));
        }
      }
    }
    if (row.status !== "available") {
      requireThat(
        text(row.reason) &&
          row.suggested === null &&
          row.net_difference === null &&
          row.players.length === 0,
      );
      if (row.actual !== null) {
        // Only a week with no advice carries the member's own settled score.
        requireThat(
          row.status === "unavailable" &&
            NO_ADVICE_REASONS.has(row.reason as string) &&
            row.actual_reason === null &&
            text(row.outcome_snapshot_id) &&
            stamp(row.outcome_captured_at_utc),
        );
        score(row.actual);
      }
      continue;
    }
    requireThat(
      row.reason === null &&
        stamp(row.deadline_utc) &&
        stamp(row.advice_generated_at_utc) &&
        stamp(row.advice_captured_at_utc),
    );
    // The advice is built from a capture taken before the deadline. A plan a member
    // requested is also generated before it. The server's own baseline may be generated
    // later: a week whose published page was never recorded is solved again after the
    // deadline, from the capture that page was built from.
    requireThat(
      Date.parse(row.advice_captured_at_utc) <= Date.parse(row.advice_generated_at_utc) &&
        Date.parse(row.advice_captured_at_utc) < Date.parse(row.deadline_utc) &&
        (row.advice_source !== "requested_server" ||
          Date.parse(row.advice_generated_at_utc) < Date.parse(row.deadline_utc)),
    );
    requireThat(
      stamp(row.outcome_captured_at_utc) &&
        Date.parse(row.outcome_captured_at_utc) >= Date.parse(row.deadline_utc),
    );
    requireThat(
      text(row.advice_snapshot_id) && text(row.advice_sha256) && text(row.outcome_snapshot_id),
    );
    const suggested = score(row.suggested);
    const detail = object(row.suggested);
    requireThat(number(detail.captain_bonus_points) && number(detail.autosub_points));
    requireThat(
      [null, "wildcard", "freehit", "bboost", "3xc"].includes(detail.chip as string | null),
    );
    if (row.actual !== null) {
      const actual = score(row.actual);
      actualDetails(object(row.actual).details);
      requireThat(
        row.actual_reason === null &&
          number(row.net_difference) &&
          same(row.net_difference, suggested.net_points - actual.net_points),
      );
    } else requireThat(text(row.actual_reason) && row.net_difference === null);
    const players = new Set<number>();
    let counted = 0;
    for (const value of row.players) {
      const player = object(value);
      requireThat(
        number(player.player_id) &&
          Number.isSafeInteger(player.player_id) &&
          player.player_id > 0 &&
          !players.has(player.player_id),
      );
      players.add(player.player_id);
      requireThat(
        text(player.name) && ["GK", "DEF", "MID", "FWD"].includes(String(player.position)),
      );
      requireThat(
        ["starter", "bench"].includes(String(player.role)) &&
          typeof player.captain === "boolean" &&
          typeof player.vice_captain === "boolean",
      );
      requireThat(
        number(player.minutes) && Number.isInteger(player.minutes) && player.minutes >= 0,
      );
      requireThat(
        number(player.multiplier) &&
          Number.isInteger(player.multiplier) &&
          player.multiplier >= 0 &&
          player.multiplier <= 3,
      );
      requireThat(
        number(player.realized_points) &&
          number(player.counted_points) &&
          same(player.counted_points, player.realized_points * player.multiplier),
      );
      requireThat(nullableNumber(player.expected_points) && nullableNumber(player.forecast_error));
      requireThat(
        player.expected_points === null
          ? player.forecast_error === null
          : number(player.forecast_error) &&
              same(
                player.forecast_error,
                player.realized_points - (player.expected_points as number),
              ),
      );
      counted += player.counted_points;
    }
    requireThat(players.size === 15 && same(counted, suggested.gross_points));
  }
  return envelope as unknown as SuggestionHistory;
}

export async function loadSuggestionHistory(
  tree: Pick<LeagueTree, "raw" | "league">,
  entryId: number,
  options?: RequestOptions,
): Promise<SuggestionHistory> {
  requireThat(Number.isSafeInteger(entryId) && entryId > 0);
  const reads = await Promise.allSettled([
    tree.raw(`history/${entryId}.json`, options),
    tree.raw(`history/requested/${entryId}.json`, options),
  ]);
  const histories = reads.map((result) => {
    if (result.status === "fulfilled")
      return checkedHistory(result.value, entryId, tree.league.leagueId);
    if (result.reason instanceof LeagueDataMissing) return null;
    throw result.reason;
  });
  const [published, requested] = histories;
  if (requested)
    requireThat(requested.payload.weeks.every((week) => week.advice_source === "requested_server"));
  if (!published && !requested) throw new LeagueDataMissing(`history/${entryId}.json`);
  if (!requested) return published!;
  if (!published) return requested;
  requireThat(published.payload.season === requested.payload.season);
  // Recorded plans and refusals take precedence; an explicitly absent record is a gap.
  const weeks = new Map(requested.payload.weeks.map((week) => [week.gameweek, week]));
  for (const week of published.payload.weeks) {
    // A week with no record at all; a refusal such as not_published stays visible.
    const absent =
      week.status === "unavailable" &&
      (week.reason === "no_pre_deadline_record" || week.reason === "no_record") &&
      week.advice_snapshot_id === null &&
      week.advice_sha256 === null &&
      week.advice_captured_at_utc === null &&
      week.advice_generated_at_utc === null &&
      week.expected_own_points === null &&
      !week.recorded_plans?.length;
    if (!absent || !weeks.has(week.gameweek)) weeks.set(week.gameweek, week);
  }
  const latest =
    Date.parse(requested.generated_at_utc) > Date.parse(published.generated_at_utc)
      ? requested
      : published;
  return {
    ...latest,
    payload: {
      ...latest.payload,
      weeks: [...weeks.values()].sort((a, b) => b.gameweek - a.gameweek),
    },
  };
}
