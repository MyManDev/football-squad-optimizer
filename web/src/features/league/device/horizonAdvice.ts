/**
 * A three- or five-week plan the device solved, as the advice document the service writes for
 * the same window: the first week's moves and eleven, and each week's moves under
 * `plan_weeks`. The page draws it as it draws the service's.
 */
import { advicePlayer, deviceAdviceEnvelope } from "./deviceAdvice";
import { horizonInputs } from "./lp/horizon";
import type { DeviceHorizonAnswer } from "./solve/horizon";
import type { DevicePlanDocument } from "./types";

export function horizonAdviceEnvelope(
  document: DevicePlanDocument,
  squad: Parameters<typeof deviceAdviceEnvelope>[1],
  answer: DeviceHorizonAnswer,
  generatedAt: Date,
  leagueId: number,
) {
  const envelope = deviceAdviceEnvelope(document, squad, answer, generatedAt, leagueId);
  const { payload } = envelope;
  const input = horizonInputs(document, answer.window);
  const byId = new Map(document.players.map((p) => [p.id, p]));
  payload.window = answer.window;
  // Under a Top 100 weight the rows' reasons and the price are the weight's account.
  if (answer.top100 === undefined) {
    for (const move of payload.moves) move.reason_code = "window_value";
    payload.expected_points_cost = 0;
  }
  const positions = ["GK", "DEF", "MID", "FWD", "UNK"];
  payload.starting_xi?.sort(
    (a, b) =>
      positions.indexOf(a.position) - positions.indexOf(b.position) ||
      (b.expected_points ?? 0) - (a.expected_points ?? 0) ||
      a.player_id - b.player_id,
  );
  payload.plan_weeks = answer.plan_weeks.map((week, index) => {
    const points = new Map(input.weeks[index]!.players.map((p) => [p.id, p]));
    const onWeek = (id: number) => advicePlayer({ ...byId.get(id)!, ...points.get(id)! });
    return {
      gameweek: week.gameweek,
      transfers_in: week.transfers_in.map(onWeek),
      transfers_out: week.transfers_out.map(onWeek),
      transfer_hit_points: week.transfer_hit_points,
      chip: null,
      free_transfers_before: week.free_transfers_before,
      free_transfers_after: week.free_transfers_after,
      expected_points: week.expected_points,
    };
  });
  return envelope;
}
