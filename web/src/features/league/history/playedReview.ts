import type { MemberWeek } from "../../liveScore/weekLive";
import { DEVICE_PLAN_TABLE_CONTRACT_VERSION, type DevicePlanDocument } from "../device/types";
import type { AdviceMove, AdvicePlayer, EntryAdvice } from "../types";
import type { SuggestionHistory, WeekReview } from "../historyData";

export type ReviewPlan = Pick<
  EntryAdvice,
  | "entry_id"
  | "season"
  | "gameweek"
  | "window"
  | "source_snapshot_id"
  | "captain"
  | "vice_captain"
  | "bench"
  | "starting_xi"
  | "transfer_hit_points"
  | "chip"
  | "mode"
  | "expected_own_points"
> & { moves: Pick<AdviceMove, "player_out" | "player_in">[] };

/** Join a device-only tree's recorded decision to the player identities of its own capture. */
export function recordedReviewPlan(
  history: SuggestionHistory,
  row: WeekReview,
  table: DevicePlanDocument,
): ReviewPlan | null {
  const saved = row.recorded_lineup;
  if (!saved || row.status !== "unsettled" || row.advice_snapshot_id !== table.source_snapshot_id)
    return null;
  const byId = new Map(table.players.map((player) => [player.id, player]));
  function player(id: number): AdvicePlayer {
    const known = byId.get(id);
    if (!known || !["GK", "DEF", "MID", "FWD"].includes(known.position))
      throw new Error("Missing recorded pick");
    return {
      player_id: id,
      name: known.name,
      short_name: known.short_name,
      position: known.position as AdvicePlayer["position"],
      team: known.team,
      expected_points: known.expected_points,
    };
  }
  return {
    entry_id: history.payload.entry_id,
    season: history.payload.season,
    gameweek: row.gameweek,
    window: 1,
    source_snapshot_id: row.advice_snapshot_id,
    mode: "saf-puan",
    expected_own_points: row.expected_own_points,
    starting_xi: saved.starting_xi.map(player),
    bench: saved.bench.map(player),
    captain: player(saved.captain),
    vice_captain: player(saved.vice_captain),
    transfer_hit_points: saved.transfer_hit_points,
    chip: saved.chip,
    moves: saved.moves.map((move) => ({
      player_out: move.player_out === null ? null : player(move.player_out),
      player_in: move.player_in === null ? null : player(move.player_in),
    })),
  };
}

/** Resolve the published one-week decision's internal player ids to this capture's FPL ids. */
export function planMemberWeek(plan: ReviewPlan, table: DevicePlanDocument): MemberWeek | null {
  if (
    plan.window !== 1 ||
    plan.season !== table.season ||
    plan.gameweek !== table.gameweek ||
    plan.source_snapshot_id !== table.source_snapshot_id ||
    table.contract_version !== DEVICE_PLAN_TABLE_CONTRACT_VERSION ||
    plan.starting_xi?.length !== 11 ||
    plan.bench?.length !== 4 ||
    !plan.captain ||
    !plan.vice_captain ||
    plan.transfer_hit_points === undefined
  )
    return null;
  const ids = new Map(table.players.map((row) => [row.id, row.element_id]));
  const picks = [...plan.starting_xi, ...plan.bench].map((player) => ids.get(player.player_id));
  const captain = ids.get(plan.captain.player_id);
  const vice = ids.get(plan.vice_captain.player_id);
  if (!captain || !vice || !picks.every((id): id is number => id !== undefined)) return null;
  return {
    entry_id: plan.entry_id,
    gameweek: plan.gameweek,
    pick_order: picks,
    captain,
    vice,
    active_chip: plan.chip ?? null,
    transfer_cost: plan.transfer_hit_points,
  };
}
