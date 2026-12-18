/**
 * The capture's device table and a member's block, with FPL's newest word on each player
 * applied before the device solves (`docs/contracts/league_device_plan_v1.md`, "A newer
 * status and a newer price").
 *
 * Two things change and nothing else:
 *
 * - A player whose newest status gives another share under the capture's availability rule
 *   gets his points before the rule times the new share, and the solver's integers derived from
 *   them by the server's own scaling and rounding. His points before the rule are the table's
 *   `availability` block's for a player the capture reduced, and his row's own for the rest; a
 *   player the capture ruled out with no points before the rule stays at none. The points a
 *   newly ruled-out player loses are not handed to his club's fit players, as the weekly run's
 *   projection does: the next run does that.
 * - A player whose price moved gets the new price, and a held one whose purchase price the
 *   block carries gets the game's selling rule on it.
 *
 * A table nothing changes comes back as the very same objects, so its solve, its fingerprint
 * and every parity test are exactly the published table's.
 */

import { benchCoefficient } from "../device/strategies/top100";
import type { DevicePlanDocument, DevicePlanEntry, DevicePlanPlayer } from "../device/types";
import { sellPriceTenths } from "../entryState/prices";
import type { FplPlayers } from "../forwarder/documents";
import { availabilityShare } from "./playerFlags";

export const CAPTURED_AVAILABILITY_CONTRACT = "captured_availability_rule_v1";

/** The table's `availability` block: whom the capture's rule reduced, and from what. */
export interface CapturedAvailability {
  contract_version: typeof CAPTURED_AVAILABILITY_CONTRACT;
  gameweek: number;
  multiplier_floor: number;
  players: Record<string, { multiplier: number; expected_points?: number }>;
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const share = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;

/** The table's block when it is whole and for the table's own week; otherwise null. */
export function capturedAvailability(document: DevicePlanDocument): CapturedAvailability | null {
  const block = (document as DevicePlanDocument & { availability?: unknown }).availability;
  if (
    !record(block) ||
    block.contract_version !== CAPTURED_AVAILABILITY_CONTRACT ||
    block.gameweek !== document.gameweek ||
    !share(block.multiplier_floor) ||
    !record(block.players)
  )
    return null;
  for (const row of Object.values(block.players)) {
    if (
      !record(row) ||
      !share(row.multiplier) ||
      row.multiplier >= 1 ||
      (row.expected_points !== undefined &&
        !(
          typeof row.expected_points === "number" &&
          Number.isFinite(row.expected_points) &&
          row.expected_points >= 0
        ))
    )
      return null;
  }
  return block as unknown as CapturedAvailability;
}

/**
 * `round_half_up(Decimal(repr(points)) * scale)`, the server's `scale_expected_points`: the
 * shortest decimal that reads back as `points`, times the whole scale, rounded half away from
 * zero, in exact integer arithmetic.
 */
export function scaledPoints(points: number, scale: number): number {
  if (!Number.isFinite(points) || !Number.isSafeInteger(scale) || scale <= 0)
    throw new RangeError("scaledPoints needs finite points and a positive whole scale");
  const [mantissa, power] = Math.abs(points).toExponential().split("e") as [string, string];
  const digits = mantissa.replace(".", "");
  const exponent = Number(power) - (digits.length - 1);
  const numerator = BigInt(digits) * BigInt(scale);
  let magnitude: bigint;
  if (exponent >= 0) magnitude = numerator * 10n ** BigInt(exponent);
  else {
    const divisor = 10n ** BigInt(-exponent);
    magnitude = (numerator * 2n + divisor) / (2n * divisor);
  }
  const value = Number(magnitude);
  return points < 0 ? -value : value;
}

/** Which players FPL's newest word changed: their points, their price. */
export interface LiveChanges {
  points: number[];
  prices: number[];
}

/** The player's row with new points: his points, the solver's integers, the weighted ones. */
function withPoints(
  player: DevicePlanPlayer,
  points: number,
  document: DevicePlanDocument,
): DevicePlanPlayer {
  const scale = document.rules.expected_points_scale;
  const scaled = scaledPoints(points, scale);
  const bench = benchCoefficient(scaled);
  const cohort = document.rules.top100?.cohort_size;
  const weighted =
    player.top100_scaled !== undefined && player.top100_count !== undefined && cohort
      ? Object.fromEntries(
          Object.keys(player.top100_scaled).map((weight) => [
            weight,
            // weighted_projection: the points times (1 + weight / 100 * count / cohort).
            scaledPoints(
              points * (1 + (Number(weight) / 100) * (player.top100_count! / cohort)),
              scale,
            ),
          ]),
        )
      : player.top100_scaled;
  return {
    ...player,
    expected_points: points,
    coefficients: [bench, scaled - bench, scaled],
    ...(weighted !== undefined ? { top100_scaled: weighted } : {}),
  };
}

/**
 * The table and the member's block with `live` applied. Without a players document, or where it
 * changes nothing, the same table and block come back.
 */
export function withLivePlayers(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  live: FplPlayers | null,
): { document: DevicePlanDocument; entry: DevicePlanEntry; changes: LiveChanges } {
  const changes: LiveChanges = { points: [], prices: [] };
  if (live === null) return { document, entry, changes };
  const byCode = new Map(live.players.map((row) => [row.code, row]));
  const captured = capturedAvailability(document);
  const prices = new Map<number, number>();
  const players = document.players.map((player) => {
    const row = byCode.get(player.id);
    if (row === undefined) return player;
    let next = player;
    if (row.now_cost !== player.buy_tenths) {
      next = { ...next, buy_tenths: row.now_cost };
      prices.set(player.id, row.now_cost);
      changes.prices.push(player.id);
    }
    if (captured !== null) {
      const listed = captured.players[String(player.id)];
      const then = listed?.multiplier ?? 1;
      const now = availabilityShare(row, captured.multiplier_floor);
      const before = listed ? listed.expected_points : player.expected_points;
      if (now !== then && before !== undefined) {
        next = withPoints(next, before * now, document);
        changes.points.push(player.id);
      }
    }
    return next;
  });
  if (changes.points.length === 0 && changes.prices.length === 0) {
    return { document, entry, changes };
  }
  const purchases = entry.purchase_tenths;
  let sell = entry.sell_tenths;
  if (purchases !== undefined) {
    for (const id of entry.held) {
      const price = prices.get(id);
      const paid = purchases[String(id)];
      if (price === undefined || paid === undefined) continue;
      if (sell === entry.sell_tenths) sell = { ...entry.sell_tenths };
      sell[String(id)] = sellPriceTenths(price, paid);
    }
  }
  return {
    document: { ...document, players },
    entry: sell === entry.sell_tenths ? entry : { ...entry, sell_tenths: sell },
    changes,
  };
}
