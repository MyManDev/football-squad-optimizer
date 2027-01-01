/** Exact pool reduction for the frozen-price horizon, retaining original indices. */
import type { DevicePlanDocument, DevicePlanEntry } from "../types";
import type { HorizonInputs } from "./horizon";

export interface HorizonPoolReduction {
  /** Indices in the full, unchanged solver-order document, never compacted ranks. */
  indices: number[];
  before: number;
  after: number;
  purchaseUnionLimit: number;
  fullClubUnionLimit: number;
}

/**
 * Let N be squad size, C the club limit and T the most purchases a plan can make:
 * the weekly transfer cap * window, or, where the first week rebuilds the squad (a
 * Wildcard or a Free Hit buys up to N there), N + cap * the weeks after it. Nothing below
 * uses the cap itself, only T.
 * A dropped p is not held initially. Any plan containing p therefore buys p at
 * least once. Among dominators q which are also absent initially, at most T-1
 * distinct q can occur anywhere in that plan's initial-plus-window squad union.
 * Removing p leaves at most N+T-1 distinct players in that union. Thus at most
 * F=floor((N+T-1)/C) different clubs other than p's can ever be full while p is
 * held: each such club consumes C distinct players from the p-free union, and
 * club identities are fixed. A q from p's own club has no club obstruction.
 *
 * We can bound blocked dominators more tightly using the initial club counts.
 * For c != p.club, let h_c be the initial holdings and d_c=max(0,C-h_c).
 * A club that becomes full in ANY p-held week needs at least d_c different
 * noninitial purchases. Clubs are disjoint and p's own purchase uses another
 * slot, so the set of such clubs has sum(d_c) <= B=T-1. These purchases are
 * disjoint from purchases of q OUTSIDE those clubs. For a full-club set S,
 * at most B-cost(S) outside q can occur in the plan union. Hence the union
 * of full-club-blocked q and held q is bounded by
 *   value(S) + B - cost(S) = B + sum(q_count_c - d_c).
 * A 0/1 knapsack maximizes this surplus under cost<=B over the WHOLE window.
 * The empty set has surplus zero; negative-profit clubs are optional, never
 * forced, and zero-cost clubs are included only once. p's own club is exempt
 * because replacing p cannot increase its club count.
 * For legal h_c<=C this also implies the earlier F bound: C*club_count equals
 * sum(h_c+d_c) <= N+T-1. Thus this is a tighter sufficient bound, no heuristic.
 *
 * If total_q > B + maximum_surplus, one q is absent from the entire plan union
 * and its club is never full in a p-held week (or is p's own club).
 * Single-week counts, or q merely absent in p-held weeks, would not suffice.
 *
 * Replace p by this same q in every held week and copy p's exact i/o/x/c pattern.
 * Neither is an initial lot; q was never held, including adjacent weeks. Every
 * transfer count, paid hit and FT state is unchanged. With frozen buy prices,
 * bank(q)-bank(p) = (buy(p)-buy(q))*held(p) >= 0 each week. Nonnegative remaining
 * lot values also keep bank below the original initial-wealth bound. Position,
 * lineup and captain constraints persist, and the club argument covers all
 * affected weeks. No primary coefficient decreases, including bench/squad
 * coefficients and every positive discount weight. If primary ties, captain,
 * starter and squad rank sums never worsen; the last tier strictly improves
 * because q's ORIGINAL rank is smaller and p is held at least once. Therefore
 * NO full lexicographic optimum contains p, so all separately certified p can
 * be removed together, even when one dominator is itself removable. Dominance
 * is a strict acyclic order because original ranks strictly decrease.
 *
 * A chip in the first week keeps every step. A Bench Boost or a Triple Captain only
 * changes that week's coefficients, and dominance is read on the coefficients the problem
 * is given. Under a Wildcard the copied i/o pattern still leaves every count, hit and FT
 * state as it was. Under a Free Hit the union is the initial squad, the Free Hit squad
 * and the later weeks' purchases, the copy is made in the Free Hit week and in every later
 * week p is held, and each week's bank, wherever it starts from, gains
 * (buy(p)-buy(q)) >= 0 per held p.
 *
 * A rebuilt week makes T large, so the held q are also counted by position. Every q has
 * p's position and is absent initially, so each q in the plan union is a purchase of that
 * position, and so is p. A squad holds exactly the position's quota, so the rebuilt week
 * buys at most that many of the position and every later week at most the cap: with
 * T_pos = quota + cap * the weeks after, at most B_pos = T_pos - 1 of the q occur in the
 * union. Both counts hold at once, so for a full-club set S the q outside S that occur in
 * the union number at most min(B_pos, B - cost(S)), and the union of full-club-blocked q
 * and held q is bounded by
 *   max over S of value(S) + min(B_pos, B - cost(S)).
 * Without a rebuilt week T_pos is T and this is the bound above.
 *
 * This is only for the horizon dispatched without rival/preferences.
 * Original holdings/sale lots, explicit protected players and grandfathered
 * club cases are never pruned. A future model with additional pinned-player
 * constraints needs its own exchange proof before using this reduction.
 */
export function reduceHorizonPool(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  inputs: HorizonInputs,
  window: 3 | 5,
  protectedPlayerIds: readonly number[] = [],
  rebuild = false,
): HorizonPoolReduction {
  const { players, rules } = document;
  const all = players.map((_, index) => index);
  const cap = inputs.rules.max_transfers_per_gameweek;
  const later = cap * (rebuild ? window - 1 : window);
  const purchases = (rebuild ? rules.squad_size : 0) + later;
  const fullClubs = Math.floor((rules.squad_size + purchases - 1) / rules.max_players_per_team);
  const result = (indices: number[]): HorizonPoolReduction => ({
    indices,
    before: players.length,
    after: indices.length,
    purchaseUnionLimit: purchases,
    fullClubUnionLimit: fullClubs,
  });
  const held = new Set(entry.held);
  const heldClubs = new Map<string, number>();
  for (const player of players)
    if (held.has(player.id)) heldClubs.set(player.team, (heldClubs.get(player.team) ?? 0) + 1);
  if (
    !Number.isSafeInteger(purchases) ||
    purchases < 1 ||
    !Number.isSafeInteger(rules.squad_size) ||
    rules.squad_size < 1 ||
    !Number.isSafeInteger(rules.max_players_per_team) ||
    rules.max_players_per_team < 1 ||
    held.size !== rules.squad_size ||
    entry.held.some((id) => !players.some((player) => player.id === id)) ||
    players.some((player) => !Number.isSafeInteger(player.buy_tenths) || player.buy_tenths < 0) ||
    Object.values(entry.sell_tenths).some((value) => !Number.isSafeInteger(value) || value < 0) ||
    [...heldClubs.values()].some((count) => count > rules.max_players_per_team)
  )
    return result(all);
  const protectedIds = new Set([
    ...entry.held,
    ...Object.keys(entry.sell_tenths).map(Number),
    ...protectedPlayerIds,
  ]);
  const weeks = inputs.weeks
    .slice(0, window)
    .map((week) => new Map(week.players.map((player) => [player.id, player.coefficients])));
  const indices = all.filter((p) => {
    const player = players[p]!;
    if (protectedIds.has(player.id)) return true;
    const byClub = new Map<string, number>();
    for (let q = 0; q < p; q += 1) {
      const other = players[q]!;
      if (
        protectedIds.has(other.id) ||
        other.position !== player.position ||
        other.buy_tenths > player.buy_tenths ||
        weeks.some((week) => {
          const original = week.get(player.id)!;
          return week.get(other.id)!.some((coefficient, family) => coefficient < original[family]!);
        })
      )
        continue;
      byClub.set(other.team, (byClub.get(other.team) ?? 0) + 1);
    }
    const dominatedBy = [...byClub.values()].reduce((sum, count) => sum + count, 0);
    const budget = purchases - 1;
    const quota = rules.squad_position_limits[player.position];
    const ofPosition =
      rebuild && Number.isSafeInteger(quota) ? Math.min(budget, quota! + later - 1) : budget;
    // blocked[r]: the most q a set of full clubs can hold when filling it costs at most r.
    const blocked = Array.from({ length: budget + 1 }, () => 0);
    for (const [club, count] of byClub) {
      if (club === player.team) continue;
      const cost = Math.max(0, rules.max_players_per_team - (heldClubs.get(club) ?? 0));
      const previous = [...blocked];
      // Read only the previous club state, including when cost=0: each club
      // contributes its count once, rather than an unbounded number.
      for (let spent = cost; spent <= budget; spent += 1)
        blocked[spent] = Math.max(previous[spent]!, previous[spent - cost]! + count);
    }
    const bound = blocked.reduce(
      (most, held, spent) => Math.max(most, held + Math.min(ofPosition, budget - spent)),
      0,
    );
    return dominatedBy <= bound;
  });
  return result(indices);
}
