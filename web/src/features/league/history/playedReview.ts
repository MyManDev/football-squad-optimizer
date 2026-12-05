import type { MemberWeek } from "../../liveScore/weekLive";
import { DEVICE_PLAN_TABLE_CONTRACT_VERSION, type DevicePlanDocument } from "../device/types";
import type { EntryAdvice } from "../types";

/** Resolve the published one-week decision's internal player ids to this capture's FPL ids. */
export function planMemberWeek(plan: EntryAdvice, table: DevicePlanDocument): MemberWeek | null {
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
