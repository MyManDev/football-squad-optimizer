import type { FixturesPayload } from "../../fixtures/types";
import type { MemberWeek, WeekLive } from "../../liveScore/weekLive";
import type { DevicePlanDocument } from "../device/types";
import type { FplEntryBundle } from "../forwarder/documents";
import { memberLiveScore, type MemberLiveScore } from "../live/memberLiveScore";
import type { EntryAdvice } from "../types";
import type { ActualScore, PlayerReview, WeekReview } from "./historyData";
import { planMemberWeek } from "./playedReview";

type Score = MemberLiveScore["score"];
const multiplier = (id: number, picks: MemberWeek, score: Score) =>
  Number(score.counted.includes(id)) +
  (score.captain === id ? (picks.active_chip === "3xc" ? 2 : 1) : 0);

function actualDetails(
  bundle: FplEntryBundle,
  member: MemberWeek,
  score: Score,
  table: DevicePlanDocument,
  live: WeekLive,
): ActualScore["details"] {
  const elements = new Map(live.elements.map((row) => [row.element_id, row]));
  const players = new Map(table.players.map((row) => [row.element_id, row]));
  const contribution = (id: number) => {
    const player = players.get(id);
    const element = elements.get(id);
    if (!player || !element) return null;
    const times = multiplier(id, member, score);
    return {
      player_id: player.id,
      name: player.name,
      points: element.points,
      multiplier: times,
      counted_points: times * element.points,
    };
  };
  const captain = contribution(score.captain ?? member.captain);
  if (!captain) return null;
  const transfers = [];
  for (const move of bundle.transfers.filter((move) => move.event === member.gameweek)) {
    const incoming = contribution(move.element_in);
    const outgoing = players.get(move.element_out);
    if (!outgoing || !incoming) return null;
    transfers.push({ player_in: incoming, player_out: outgoing.name });
  }
  return { source_snapshot_id: live.source_time, captain, transfers };
}

/** Score two fifteens against the same read using the LIVE card's rules. */
export function scorePlayedReview(
  published: WeekReview | undefined,
  plan: EntryAdvice,
  path: string,
  bundle: FplEntryBundle,
  live: WeekLive,
  table: DevicePlanDocument,
  fixtures: FixturesPayload,
): WeekReview | null {
  const member = bundle.current_week;
  const picks = planMemberWeek(plan, table);
  if (
    !picks ||
    !member ||
    member.entry_id !== picks.entry_id ||
    member.gameweek !== picks.gameweek ||
    bundle.entry_id !== picks.entry_id ||
    bundle.gameweek !== picks.gameweek
  )
    return null;
  const actual = memberLiveScore({ live, table, fixtures, member });
  const suggested = memberLiveScore({ live, table, fixtures, member: picks });
  if (!actual.ok || !suggested.ok) return null;
  const score = suggested.live.score;
  const elements = new Map(live.elements.map((row) => [row.element_id, row]));
  const players: PlayerReview[] = [];
  for (const [index, player] of [...plan.starting_xi!, ...plan.bench!].entries()) {
    const id = picks.pick_order[index]!;
    const element = elements.get(id)!; // The scorer checked all fifteen.
    if (player.position === "UNK") return null;
    const times = multiplier(id, picks, score);
    players.push({
      player_id: player.player_id,
      name: player.name,
      position: player.position,
      role: index < 11 ? "starter" : "bench",
      captain: id === picks.captain,
      vice_captain: id === picks.vice,
      expected_points: player.expected_points ?? null,
      realized_points: element.points,
      minutes: element.minutes,
      multiplier: times,
      counted_points: times * element.points,
      forecast_error:
        player.expected_points === undefined ? null : element.points - player.expected_points,
    });
  }
  return {
    gameweek: live.gameweek,
    status: "available",
    reason: null,
    deadline_utc:
      published?.deadline_utc ??
      fixtures.gameweeks.find((w) => w.gameweek === live.gameweek)?.deadline_utc ??
      null,
    advice_snapshot_id: plan.source_snapshot_id,
    advice_captured_at_utc: published?.advice_captured_at_utc ?? null,
    advice_generated_at_utc: published?.advice_generated_at_utc ?? null,
    advice_sha256: null,
    outcome_snapshot_id: null,
    outcome_captured_at_utc: live.source_time,
    expected_own_points: plan.expected_own_points ?? null,
    suggested: {
      gross_points: score.gross,
      transfer_hit_points: score.transfer_cost,
      net_points: score.net,
      captain_bonus_points: score.captain_bonus_points * (picks.active_chip === "3xc" ? 2 : 1),
      autosub_points: score.autosubs.reduce(
        (sum, [, incoming]) => sum + elements.get(incoming)!.points,
        0,
      ),
      chip: picks.active_chip,
    },
    actual: {
      gross_points: actual.live.score.gross,
      transfer_hit_points: member.transfer_cost,
      net_points: actual.live.score.net,
      details: actualDetails(bundle, member, actual.live.score, table, live),
    },
    actual_reason: null,
    net_difference: score.net - actual.live.score.net,
    players,
    recorded_plans: [
      {
        published_path: path,
        strategy: plan.mode,
        window: 1,
        rival_entry_id: null,
        chip: picks.active_chip,
        captain: plan.captain!.name,
        moves: plan.moves.map((move) => ({
          player_in: move.player_in?.name ?? null,
          player_out: move.player_out?.name ?? null,
        })),
      },
    ],
  };
}
