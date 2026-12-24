/**
 * The capture's device table and a member's block, with FPL's newest word on each player
 * applied before the device solves (`docs/contracts/league_device_plan_v1.md`, "A newer
 * status and a newer price").
 *
 * Two things change and nothing else:
 *
 * - In each group (a club's goalkeepers, or its outfield players) where a player's newest status
 *   gives another multiplier than the capture's, every player's points are taken again from the
 *   producer's stated numbers through the capture's own two steps with the newer multipliers:
 *   the availability rule (`src/squadopt/prediction/availability.py`), and, where the table's
 *   points include it, the return of what the flagged players lose to the group's fit players
 *   (`src/squadopt/prediction/appearance_return.py`, restated in `returnedPoints`). A group no
 *   newer status changes keeps its published points. The solver's integers are derived from
 *   the new points by the server's own scaling and rounding. A club with no match this week
 *   has its players' next-match points taken again the same way, from their own stated pairs.
 * - A player whose price moved gets the new price; a held one gets the game's selling rule on
 *   what was paid where the block carries it, and otherwise never more than his price.
 *
 * A players document older than the capture is not applied, and a table nothing changes comes
 * back as the very same objects, so its solve, its fingerprint and every parity test are
 * exactly the published table's.
 */

import { benchCoefficient } from "../device/strategies/top100";
import type { DevicePlanDocument, DevicePlanEntry, DevicePlanPlayer } from "../device/types";
import { sellPriceTenths } from "../entryState/prices";
import type { FplPlayer, FplPlayers } from "../forwarder/documents";
import { newerThanCapture } from "./capture";
import { availabilityShare } from "./playerFlags";

export const CAPTURED_AVAILABILITY_CONTRACT = "captured_availability_rule_v1";

/** The table's `availability` block: whom the capture's rule reduced, and the stated numbers. */
export interface CapturedAvailability {
  contract_version: typeof CAPTURED_AVAILABILITY_CONTRACT;
  gameweek: number;
  multiplier_floor: number;
  /** Whether the table's points are also after the club appearance return. */
  appearance_return: boolean;
  /** The multiplier of each player the rule reduced, by player id as text. */
  players: Record<string, number>;
  /** Every player's stated points and appearance chance, before both steps; absent without a handoff. */
  stated?: Record<string, [number, number | null]>;
  /**
   * The same pair for the next-match points of each player whose club has no match this week;
   * absent where no player has one.
   */
  stated_next_match?: Record<string, [number, number | null]>;
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const share = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;

const points = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

/** The table's block when it is whole and for the table's own week; otherwise null. */
export function capturedAvailability(document: DevicePlanDocument): CapturedAvailability | null {
  const block = (document as DevicePlanDocument & { availability?: unknown }).availability;
  if (
    !record(block) ||
    block.contract_version !== CAPTURED_AVAILABILITY_CONTRACT ||
    block.gameweek !== document.gameweek ||
    !share(block.multiplier_floor) ||
    typeof block.appearance_return !== "boolean" ||
    !record(block.players)
  )
    return null;
  for (const multiplier of Object.values(block.players)) {
    if (!share(multiplier) || multiplier >= 1) return null;
  }
  if (block.stated !== undefined) {
    if (!pairs(block.stated)) return null;
  } else if (block.appearance_return) return null;
  if (block.stated_next_match !== undefined && !pairs(block.stated_next_match)) return null;
  return block as unknown as CapturedAvailability;
}

/** Stated rows by player id: each a pair of points and a chance, the chance null where none. */
function pairs(rows: unknown): boolean {
  return (
    record(rows) &&
    Object.values(rows).every(
      (row) =>
        Array.isArray(row) &&
        row.length === 2 &&
        points(row[0]) &&
        (row[1] === null || share(row[1])),
    )
  );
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

/**
 * `appearance_return._shared_step`: every chance moved by one shared step on the log-odds scale
 * so that they sum to `target`, by sixty halvings of a bracket forty wide.
 */
function sharedStep(chances: readonly number[], target: number): number[] {
  const logits = chances.map((chance) => Math.log(chance) - Math.log1p(-chance));
  let low = 0;
  let high = 40;
  for (let halving = 0; halving < 60; halving += 1) {
    const middle = (low + high) / 2;
    let total = 0;
    for (const logit of logits) total += 1 / (1 + Math.exp(-(logit + middle)));
    if (total < target) low = middle;
    else high = middle;
  }
  return logits.map((logit) => 1 / (1 + Math.exp(-(logit + high))));
}

/** One player of a group, as the two steps read him. */
interface GroupPlayer {
  stated: number;
  chance: number | null;
  multiplier: number;
}

/**
 * The group's points after the rule and, with `returned`, after the return: the rule scales a
 * player's points by his multiplier; the return gives the group's fit players (modelled, whole,
 * a chance strictly between nothing and certainty) what its flagged players lose, by one shared
 * step of their chances, and their points move with their chances.
 */
export function returnedPoints(group: readonly GroupPlayer[], returned: boolean): number[] {
  const decided = group.map((player) => Math.max(0, player.stated * player.multiplier));
  if (!returned) return decided;
  const modelled = (player: GroupPlayer) =>
    player.chance !== null && Number.isFinite(player.chance);
  let removed = 0;
  for (const player of group) {
    if (modelled(player) && player.multiplier < 1)
      removed += player.chance! * (1 - player.multiplier);
  }
  const fit = group.flatMap((player, index) =>
    modelled(player) && player.multiplier >= 1 && player.chance! > 0 && player.chance! < 1
      ? [index]
      : [],
  );
  if (removed <= 0 || fit.length === 0) return decided;
  const chances = fit.map((index) => group[index]!.chance!);
  const room = chances.reduce((sum, chance) => sum + (1 - chance), 0);
  const target = chances.reduce((sum, chance) => sum + chance, 0) + Math.min(removed, room);
  const lifted = sharedStep(chances, target);
  fit.forEach((index, at) => {
    decided[index] = decided[index]! * (lifted[at]! / chances[at]!);
  });
  return decided;
}

/** Which players FPL's newest word changed: their points, their price. */
export interface LiveChanges {
  points: number[];
  prices: number[];
}

/** The player's row with new points: his points, the solver's integers, the weighted ones. */
function withPoints(
  player: DevicePlanPlayer,
  value: number,
  document: DevicePlanDocument,
): DevicePlanPlayer {
  const scale = document.rules.expected_points_scale;
  const scaled = scaledPoints(value, scale);
  const bench = benchCoefficient(scaled);
  const cohort = document.rules.top100?.cohort_size;
  const weighted =
    player.top100_scaled !== undefined && player.top100_count !== undefined && cohort
      ? Object.fromEntries(
          Object.keys(player.top100_scaled).map((weight) => [
            weight,
            // weighted_projection: the points times (1 + weight / 100 * count / cohort).
            scaledPoints(
              value * (1 + (Number(weight) / 100) * (player.top100_count! / cohort)),
              scale,
            ),
          ]),
        )
      : player.top100_scaled;
  return {
    ...player,
    expected_points: value,
    coefficients: [bench, scaled - bench, scaled],
    ...(weighted !== undefined ? { top100_scaled: weighted } : {}),
  };
}

/** The appearance return's group: a club's goalkeepers, or its outfield players. */
function groupOf(player: DevicePlanPlayer): string {
  return `${player.team}\u0000${player.position === "GK" ? "GK" : "outfield"}`;
}

/** The capture's multiplier of each player, and the one his newest status gives. */
function multipliers(captured: CapturedAvailability, byCode: ReadonlyMap<number, FplPlayer>) {
  const then = (player: DevicePlanPlayer) => captured.players[String(player.id)] ?? 1;
  const now = (player: DevicePlanPlayer) => {
    const row = byCode.get(player.id);
    return row === undefined ? then(player) : availabilityShare(row, captured.multiplier_floor);
  };
  return { then, now };
}

/** Each player's points under the newest word, by index; undefined where they stand. */
function newerPoints(
  document: DevicePlanDocument,
  captured: CapturedAvailability,
  byCode: ReadonlyMap<number, FplPlayer>,
): Array<number | undefined> {
  const stated = captured.stated;
  if (stated !== undefined) return regrouped(document, captured, byCode, stated);
  // The opening week: no stated numbers, so the ratio of the two multipliers, and nothing for a
  // player the capture ruled out.
  const { then, now } = multipliers(captured, byCode);
  const result: Array<number | undefined> = document.players.map(() => undefined);
  document.players.forEach((player, index) => {
    const before = then(player);
    const after = now(player);
    if (after !== before && before > 0) result[index] = (player.expected_points / before) * after;
  });
  return result;
}

/**
 * Each next-match number under the newest word, by index; undefined where it stands. Only a
 * club with no match this week has them, and every one of its players.
 */
function newerNextMatch(
  document: DevicePlanDocument,
  captured: CapturedAvailability,
  byCode: ReadonlyMap<number, FplPlayer>,
): Array<number | undefined> {
  const stated = captured.stated_next_match;
  return stated === undefined
    ? document.players.map(() => undefined)
    : regrouped(document, captured, byCode, stated);
}

/**
 * The numbers of every group the newest word changes, taken again from `stated` through the
 * capture's two steps, by index; undefined in a group it leaves alone, and in a group not every
 * player of which has a stated pair.
 */
function regrouped(
  document: DevicePlanDocument,
  captured: CapturedAvailability,
  byCode: ReadonlyMap<number, FplPlayer>,
  stated: Record<string, [number, number | null]>,
): Array<number | undefined> {
  const { then, now } = multipliers(captured, byCode);
  const result: Array<number | undefined> = document.players.map(() => undefined);
  const changed = new Set(
    document.players.filter((player) => now(player) !== then(player)).map(groupOf),
  );
  if (changed.size === 0) return result;
  const groups = new Map<string, number[]>();
  document.players.forEach((player, index) => {
    const key = groupOf(player);
    if (!changed.has(key)) return;
    groups.set(key, [...(groups.get(key) ?? []), index]);
  });
  for (const members of groups.values()) {
    if (members.some((index) => stated[String(document.players[index]!.id)] === undefined))
      continue;
    const rows = members.map((index) => {
      const player = document.players[index]!;
      const [points, chance] = stated[String(player.id)]!;
      return { stated: points, chance, multiplier: now(player) };
    });
    const after = returnedPoints(rows, captured.appearance_return);
    members.forEach((index, at) => {
      result[index] = after[at];
    });
  }
  return result;
}

/** What selling a held player raises at a newer price. */
export function saleAt(
  price: number,
  paid: number | undefined,
  published: number | undefined,
): number | undefined {
  if (paid !== undefined && Number.isSafeInteger(paid) && Number.isSafeInteger(price))
    return sellPriceTenths(price, paid);
  // Without what was paid, the published sale price stands, but never above the price now.
  return published === undefined ? undefined : Math.min(published, price);
}

/**
 * The table and the member's block with `live` applied. Without a players document, with one
 * older than the capture, or where it changes nothing, the same table and block come back.
 */
export function withLivePlayers(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  live: FplPlayers | null,
): { document: DevicePlanDocument; entry: DevicePlanEntry; changes: LiveChanges } {
  const changes: LiveChanges = { points: [], prices: [] };
  const word = newerThanCapture(live, document.source_snapshot_id);
  if (word === null) return { document, entry, changes };
  const byCode = new Map(word.players.map((row) => [row.code, row]));
  const captured = capturedAvailability(document);
  const recomputed = captured === null ? null : newerPoints(document, captured, byCode);
  const nextMatch = captured === null ? null : newerNextMatch(document, captured, byCode);
  let nextMoved = false;
  const prices = new Map<number, number>();
  const players = document.players.map((player, index) => {
    let next = player;
    const row = byCode.get(player.id);
    if (row !== undefined && row.now_cost !== player.buy_tenths) {
      next = { ...next, buy_tenths: row.now_cost };
      prices.set(player.id, row.now_cost);
      changes.prices.push(player.id);
    }
    const value = recomputed?.[index];
    // A group taken again from the stated numbers rebuilds an untouched player's points to the
    // last few bits of a double (the 18 December table: 683 players within 3e-15 of their
    // published points); such a player keeps his published row.
    if (
      value !== undefined &&
      Math.abs(value - player.expected_points) >
        1e-9 * Math.max(1, Math.abs(player.expected_points))
    ) {
      next = withPoints(next, value, document);
      changes.points.push(player.id);
    }
    // This week's points of such a player stay nought; only the number his later weeks are
    // read from moves, so he is not counted among this week's changes.
    const later = nextMatch?.[index];
    const published = player.next_match_expected_points;
    if (
      later !== undefined &&
      published !== undefined &&
      Math.abs(later - published) > 1e-9 * Math.max(1, Math.abs(published))
    ) {
      next = { ...next, next_match_expected_points: later };
      nextMoved = true;
    }
    return next;
  });
  if (changes.points.length === 0 && changes.prices.length === 0 && !nextMoved) {
    return { document, entry, changes };
  }
  let sell = entry.sell_tenths;
  for (const id of entry.held) {
    const price = prices.get(id);
    if (price === undefined) continue;
    const sale = saleAt(price, entry.purchase_tenths?.[String(id)], entry.sell_tenths[String(id)]);
    if (sale === undefined || sale === entry.sell_tenths[String(id)]) continue;
    if (sell === entry.sell_tenths) sell = { ...entry.sell_tenths };
    sell[String(id)] = sale;
  }
  return {
    document: { ...document, players },
    entry: sell === entry.sell_tenths ? entry : { ...entry, sell_tenths: sell },
    changes,
  };
}
