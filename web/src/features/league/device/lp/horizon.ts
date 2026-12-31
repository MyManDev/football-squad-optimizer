/** The captured-calendar horizon, with the server's weekly resource accounting. */
import { chipCoefficients, rebuilds } from "../strategies/chips";
import {
  benchCoefficient,
  type DeviceChip,
  type DevicePlanDocument,
  type DevicePlanEntry,
} from "../types";
import { DevicePlanRefused } from "../solve/week";
import { row, term, type LpProblem, type LpTerm } from "./problem";
import { reduceHorizonPool } from "./reduce";

export type HorizonPoolMode = "reduced" | "full";
/** "transport" adds the budget rows of `transportBudget`; "plain" is the product's model. */
export type HorizonBudget = "plain" | "transport";

export interface HorizonProblem extends LpProblem {
  /** Full-document indices: neither variable ids nor lexicographic ranks are compacted. */
  playerIndices: number[];
}

export interface HorizonPlayer {
  id: number;
  buy_tenths: number;
  expected_points: number;
  coefficients: [number, number, number];
  appearance_probability?: number;
  /** His points this week under each Top 100 weight, on the integer scale, by weight as text. */
  top100_scaled?: Record<string, number>;
}

export interface HorizonInputs {
  contract_version: "league_device_horizon_v1";
  windows: number[];
  rules: {
    max_transfers_per_gameweek: number;
    free_transfer_accrual: number;
    bench_weight: number;
    objective_weight_scale: number;
    horizon_discount_factor: number;
    banked_transfer_value_scaled: number;
    acquisition_sell_on_fee: number;
  };
  weeks: Array<{ gameweek: number; discount_weight: number; players: HorizonPlayer[] }>;
}

function fail(): never {
  throw new DevicePlanRefused("unsupported horizon inputs", "plan");
}

/** Old documents still solve H1; a horizon solve requires its own complete contract. */
export function horizonInputs(document: DevicePlanDocument, window: 3 | 5): HorizonInputs {
  const candidate = (document as DevicePlanDocument & { horizon?: HorizonInputs }).horizon;
  if (
    !candidate ||
    candidate.contract_version !== "league_device_horizon_v1" ||
    !Array.isArray(candidate.windows) ||
    !candidate.windows.includes(window) ||
    !candidate.rules ||
    candidate.rules.max_transfers_per_gameweek !== 1 ||
    candidate.rules.free_transfer_accrual !== 1 ||
    candidate.rules.banked_transfer_value_scaled !== 0 ||
    !Number.isSafeInteger(candidate.rules.objective_weight_scale) ||
    candidate.rules.objective_weight_scale < 1 ||
    !Number.isFinite(candidate.rules.bench_weight) ||
    candidate.rules.bench_weight < 0 ||
    candidate.rules.bench_weight > 1 ||
    !Number.isFinite(candidate.rules.horizon_discount_factor) ||
    candidate.rules.horizon_discount_factor <= 0 ||
    !Number.isFinite(candidate.rules.acquisition_sell_on_fee) ||
    !Array.isArray(candidate.weeks) ||
    candidate.weeks.length < window
  )
    return fail();
  const ids = document.players.map((player) => player.id);
  if (new Set(ids).size !== ids.length) return fail();
  for (const [index, week] of candidate.weeks.slice(0, window).entries()) {
    if (
      week.gameweek !== document.gameweek + index ||
      !Number.isSafeInteger(week.discount_weight) ||
      week.discount_weight < 1 ||
      !Array.isArray(week.players) ||
      week.players.length !== ids.length
    )
      return fail();
    const points = new Map(week.players.map((player) => [player.id, player]));
    if (points.size !== ids.length) return fail();
    for (const player of document.players) {
      const value = points.get(player.id);
      if (
        !value ||
        value.buy_tenths !== player.buy_tenths ||
        !Number.isFinite(value.expected_points) ||
        !Array.isArray(value.coefficients) ||
        value.coefficients.length !== 3 ||
        !value.coefficients.every(Number.isSafeInteger) ||
        (index === 0 &&
          (value.expected_points !== player.expected_points ||
            value.coefficients.some((coefficient, at) => coefficient !== player.coefficients[at])))
      )
        return fail();
    }
  }
  return candidate;
}

/**
 * The same window on the points a Top 100 weight chooses by: the table's and every week's
 * coefficients from the weighted integers, by the server's bench rounding. Everything else
 * is untouched, so the problem, its pool reduction and its tie-breaks are the plain window's
 * on other points. Refused where a player or a week states no points at the weight.
 */
export function weightedHorizonDocument(
  document: DevicePlanDocument,
  window: 3 | 5,
  weight: number,
): DevicePlanDocument {
  const inputs = horizonInputs(document, window);
  const weighted = <T extends { top100_scaled?: Record<string, number> }>(player: T) => {
    const scaled = player.top100_scaled?.[String(weight)];
    if (scaled === undefined || !Number.isSafeInteger(scaled)) return fail();
    const bench = benchCoefficient(scaled);
    return { ...player, coefficients: [bench, scaled - bench, scaled] as [number, number, number] };
  };
  const horizon: HorizonInputs = {
    ...inputs,
    weeks: inputs.weeks.map((week, index) =>
      index < window ? { ...week, players: week.players.map(weighted) } : week,
    ),
  };
  return { ...document, players: document.players.map(weighted), horizon } as DevicePlanDocument;
}

/**
 * The same window with a Bench Boost or a Triple Captain played in its first week: that
 * week's coefficients as the chip scores it (`chipCoefficients`), the table's with them.
 * A Wildcard and a Free Hit change the week's rules, not its points (`horizonProblem`).
 */
export function chipHorizonDocument(
  document: DevicePlanDocument,
  window: 3 | 5,
  chip: DeviceChip,
): DevicePlanDocument {
  if (rebuilds(chip)) return document;
  const inputs = horizonInputs(document, window);
  const played = <T extends { coefficients: [number, number, number] }>(player: T) => ({
    ...player,
    coefficients: chipCoefficients(player, chip),
  });
  const horizon: HorizonInputs = {
    ...inputs,
    weeks: inputs.weeks.map((week, index) =>
      index === 0 ? { ...week, players: week.players.map(played) } : week,
    ),
  };
  return { ...document, players: document.players.map(played), horizon } as DevicePlanDocument;
}

export const horizonVariable = (family: string, week: number, player?: number) =>
  `${family}${week}${player === undefined ? "" : `_${player}`}`;

/** Exact integer objective, in the same scale as the server's primary objective. */
export function horizonObjective(
  document: DevicePlanDocument,
  inputs: HorizonInputs,
  window: 3 | 5,
  indices: readonly number[] = document.players.map((_, i) => i),
): LpTerm[] {
  return inputs.weeks.slice(0, window).flatMap((week, w) => {
    const players = new Map(week.players.map((player) => [player.id, player]));
    return [
      ...indices.flatMap((i) =>
        players
          .get(document.players[i]!.id)!
          .coefficients.map((coefficient, family) =>
            term(
              coefficient * week.discount_weight,
              horizonVariable(["s", "x", "c"][family]!, w, i),
            ),
          ),
      ),
      term(-document.rules.hit_cost_scaled * week.discount_weight, horizonVariable("p", w)),
    ];
  });
}

/** Captain, starters, squad rank sums are the server's three ordered tie-break tiers. */
export function horizonRanks(
  count: number,
  window: number,
  family: "s" | "x" | "c",
  indices: readonly number[] = Array.from({ length: count }, (_, i) => i),
): LpTerm[] {
  return Array.from({ length: window }, (_, w) =>
    indices.map((i) => term(w * count + i, horizonVariable(family, w, i))),
  ).flat();
}

/**
 * `chip` is the chip played in the first week, as the planner models it
 * (`squadopt/planning/optimizer.py`). A Wildcard or a Free Hit lifts that week's cap to the
 * whole squad, charges no hit and leaves the free transfers as it found them. After a Free
 * Hit the squad, its sale lots and the bank go back to what they were before it, so the
 * second week starts from the member's own state. A Bench Boost or a Triple Captain is
 * already in the document's first-week coefficients (`chipHorizonDocument`).
 */
export function horizonProblem(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  window: 3 | 5,
  poolMode: HorizonPoolMode = "reduced",
  budget: HorizonBudget = "plain",
  chip: DeviceChip | null = null,
): HorizonProblem {
  const inputs = horizonInputs(document, window);
  const rebuild = chip !== null && rebuilds(chip);
  const { players, rules } = document;
  const held = new Set(entry.held);
  if (
    held.size !== rules.squad_size ||
    entry.held.some((id) => !players.some((player) => player.id === id)) ||
    !Number.isSafeInteger(entry.bank_tenths) ||
    entry.bank_tenths < 0 ||
    !Number.isSafeInteger(entry.free_transfers) ||
    entry.free_transfers < 0 ||
    entry.free_transfers > rules.max_free_transfers ||
    entry.held.some((id) => !Number.isSafeInteger(entry.sell_tenths[String(id)]))
  )
    return fail();
  const indices =
    poolMode === "full"
      ? players.map((_, i) => i)
      : reduceHorizonPool(document, entry, inputs, window, [], rebuild).indices;
  const active = new Set(indices);
  const problem: HorizonProblem = {
    playerIndices: indices,
    sense: "Maximize",
    objective: horizonObjective(document, inputs, window, indices),
    rows: [],
    binaries: [],
    generals: [],
  };
  const add = (name: string, terms: LpTerm[], sense: "=" | "<=" | ">=", rhs: number) =>
    problem.rows.push(row(name, terms, sense, rhs));
  const ones = (variables: string[]) => variables.map((variable) => term(1, variable));
  const wealth =
    entry.bank_tenths + entry.held.reduce((sum, id) => sum + entry.sell_tenths[id]!, 0);
  const clubs = [...new Set(players.map((player) => player.team))];
  const grandfathered = clubs.some(
    (club) =>
      players.filter((player) => player.team === club && held.has(player.id)).length >
      rules.max_players_per_team,
  );
  // A squad over the club limit is carried by a zero-or-one move count, and the transport
  // rows count one move a week: neither holds in a week that rebuilds the squad.
  if (rebuild && (grandfathered || budget === "transport")) return fail();
  for (let w = 0; w < window; w += 1) {
    // The week the chip rebuilds in, and the weeks that start from the member's own state.
    const lifted = rebuild && w === 0;
    const fresh = w === 0 || (chip === "freehit" && w === 1);
    const v = (family: string, i?: number) => horizonVariable(family, w, i);
    const family = (prefix: string) => indices.map((i) => v(prefix, i));
    for (const prefix of ["s", "x", "c", "i", "o"]) problem.binaries.push(...family(prefix));
    problem.binaries.push(v("z"), v("p"), v("k"));
    for (const prefix of ["f", "u", "n"])
      problem.generals.push({ variable: v(prefix), lower: 0, upper: rules.max_free_transfers });
    problem.generals.push({
      variable: v("m"),
      lower: 0,
      upper: lifted ? rules.squad_size : 1,
    });
    problem.generals.push({ variable: v("b"), lower: 0, upper: wealth });
    add(v("size"), ones(family("s")), "=", rules.squad_size);
    add(v("starting"), ones(family("x")), "=", rules.starting_size);
    add(v("captain"), ones(family("c")), "=", 1);
    for (const [position, quota] of Object.entries(rules.squad_position_limits)) {
      const selected = indices.filter((i) => players[i]!.position === position);
      add(v(`quota_${position}`), ones(selected.map((i) => v("s", i))), "=", quota);
      add(
        v(`min_${position}`),
        ones(selected.map((i) => v("x", i))),
        ">=",
        rules.starting_position_min[position]!,
      );
      add(
        v(`max_${position}`),
        ones(selected.map((i) => v("x", i))),
        "<=",
        rules.starting_position_max[position]!,
      );
    }
    for (const [clubIndex, club] of clubs.entries()) {
      const selected = indices.filter((i) => players[i]!.team === club);
      add(
        v(`club_${clubIndex}`),
        [
          ...ones(selected.map((i) => v("s", i))),
          ...(grandfathered ? [term(rules.squad_size - rules.max_players_per_team, v("m"))] : []),
        ],
        "<=",
        grandfathered ? rules.squad_size : rules.max_players_per_team,
      );
    }
    const bank: LpTerm[] = [term(1, v("b"))];
    if (!fresh) bank.push(term(-1, horizonVariable("b", w - 1)));
    players.forEach((player, i) => {
      if (!active.has(i)) return;
      const original = held.has(player.id);
      const prior = fresh ? [] : [term(-1, horizonVariable("s", w - 1, i))];
      add(
        v("continuity", i),
        [term(1, v("s", i)), term(-1, v("i", i)), term(1, v("o", i)), ...prior],
        "=",
        fresh && original ? 1 : 0,
      );
      add(v("one_direction", i), [term(1, v("i", i)), term(1, v("o", i))], "<=", 1);
      add(v("starter_held", i), [term(1, v("x", i)), term(-1, v("s", i))], "<=", 0);
      add(v("captain_starts", i), [term(1, v("c", i)), term(-1, v("x", i))], "<=", 0);
      bank.push(term(player.buy_tenths, v("i", i)), term(-player.buy_tenths, v("o", i)));
      if (original) {
        // An original lot keeps its captured sale basis until its first sale. A
        // repurchase is a new lot at the frozen market price, as on the server.
        problem.binaries.push(v("l", i), v("a", i));
        const previousLot = fresh ? [] : [term(-1, horizonVariable("l", w - 1, i))];
        add(
          v("lot", i),
          [term(1, v("l", i)), term(1, v("a", i)), ...previousLot],
          "=",
          fresh ? 1 : 0,
        );
        add(v("sale_out", i), [term(1, v("a", i)), term(-1, v("o", i))], "<=", 0);
        add(v("lot_kept", i), [term(1, v("l", i)), term(1, v("o", i))], "<=", 1);
        bank.push(term(player.buy_tenths - entry.sell_tenths[player.id]!, v("a", i)));
      }
    });
    add(v("bank"), bank, "=", fresh ? entry.bank_tenths : 0);
    add(
      v("moves"),
      [term(1, v("m")), ...family("i").map((variable) => term(-1, variable))],
      "=",
      0,
    );
    add(
      v("free_before"),
      [term(1, v("f")), ...(w > 0 ? [term(-1, horizonVariable("n", w - 1))] : [])],
      "=",
      w === 0 ? entry.free_transfers : 0,
    );
    add(
      v("free_zero_upper"),
      [term(1, v("f")), term(rules.max_free_transfers, v("z"))],
      "<=",
      rules.max_free_transfers,
    );
    add(v("free_zero_lower"), [term(1, v("f")), term(1, v("z"))], ">=", 1);
    if (lifted) {
      // No move is paid for, and the week ends with the free transfers it began with.
      add(v("paid_none"), [term(1, v("p"))], "=", 0);
      add(v("unused_kept"), [term(1, v("u")), term(-1, v("f"))], "=", 0);
      add(v("next_kept"), [term(1, v("n")), term(-1, v("f"))], "=", 0);
      add(v("next_flag"), [term(1, v("k"))], "=", 0);
      continue;
    }
    add(v("paid_move"), [term(1, v("p")), term(-1, v("m"))], "<=", 0);
    add(v("paid_zero"), [term(1, v("p")), term(-1, v("z"))], "<=", 0);
    add(v("paid_exact"), [term(1, v("p")), term(-1, v("m")), term(-1, v("z"))], ">=", -1);
    add(
      v("unused"),
      [term(1, v("u")), term(-1, v("f")), term(1, v("m")), term(-1, v("p"))],
      "=",
      0,
    );
    const bound = rules.max_free_transfers + 1;
    add(v("next_upper"), [term(1, v("n")), term(-1, v("u"))], "<=", 1);
    add(v("next_lower"), [term(1, v("n")), term(-1, v("u")), term(bound, v("k"))], ">=", 1);
    add(
      v("next_cap"),
      [term(1, v("n")), term(-bound, v("k"))],
      ">=",
      rules.max_free_transfers - bound,
    );
  }
  if (budget === "transport") transportBudget(document, entry, window, problem);
  return problem;
}

/**
 * Valid budget rows that keep every plan and tighten the relaxation.
 *
 * A week makes at most one move: a buy k paid for by a sale q of the same position, which
 * needs (p_k - v_q)^+ <= b_(w-1), where an original lot sells at its captured basis and
 * any other lot at the frozen price. For a position, let B(s) be the buy mass priced above
 * s and S(s) the sale mass valued above s. At every plan the week's move gives
 * sum over consecutive breakpoints s < s' of (s' - s) * max(0, B(s) - S(s)) = (p_k - v_q)^+,
 * so that sum, taken over positions, is at most b_(w-1); a binary t_w_position_m stands
 * above each B(s) - S(s). In the first week the bank is a constant, so no buy priced above
 * s + bank can stay without a sale valued above s. The rows remove no plan: the optimum,
 * every tie-break and the plan are the plain model's. They only remove fractional moves
 * that the plain relaxation pays for in part.
 */
function transportBudget(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  window: number,
  problem: HorizonProblem,
): void {
  const { players } = document;
  const held = new Set(entry.held);
  const basis = (i: number) => entry.sell_tenths[String(players[i]!.id)]!;
  // Market sales count above the frozen price; an original lot's sale counts above its basis.
  const sales = (w: number, i: number, s: number): LpTerm[] => {
    const market = players[i]!.buy_tenths > s ? 1 : 0;
    const terms = market ? [term(-1, horizonVariable("o", w, i))] : [];
    const original = held.has(players[i]!.id) ? (basis(i) > s ? 1 : 0) : market;
    if (original !== market) terms.push(term(market - original, horizonVariable("a", w, i)));
    return terms;
  };
  const positions = [...new Set(problem.playerIndices.map((i) => players[i]!.position))];
  for (let w = 0; w < window; w += 1) {
    const budget: LpTerm[] = [];
    for (const position of positions) {
      const pool = problem.playerIndices.filter((i) => players[i]!.position === position);
      const breaks = [
        ...new Set(
          pool.flatMap((i) =>
            held.has(players[i]!.id)
              ? [players[i]!.buy_tenths, basis(i)]
              : [players[i]!.buy_tenths],
          ),
        ),
      ].sort((a, b) => a - b);
      for (let m = 0; m + 1 < breaks.length; m += 1) {
        const s = breaks[m]!;
        const t = `t${w}_${position}${m}`;
        problem.binaries.push(t);
        const terms = [term(1, t)];
        for (const i of pool) {
          if (players[i]!.buy_tenths > s) terms.push(term(-1, horizonVariable("i", w, i)));
          terms.push(...sales(w, i, s).map((x) => term(-x.coefficient, x.variable)));
        }
        problem.rows.push(row(`transport${w}_${position}${m}`, terms, ">=", 0));
        budget.push(term(breaks[m + 1]! - s, t));
      }
      if (w > 0) continue;
      for (const s of breaks) {
        const buys = pool.filter((i) => players[i]!.buy_tenths > s + entry.bank_tenths);
        if (!buys.length) continue;
        problem.rows.push(
          row(
            `first_pair_${position}${s}`,
            [
              ...buys.map((i) => term(1, horizonVariable("i", 0, i))),
              ...pool.flatMap((i) => sales(0, i, s)),
            ],
            "<=",
            0,
          ),
        );
      }
    }
    if (w > 0) budget.push(term(-1, horizonVariable("b", w - 1)));
    problem.rows.push(row(`transport_budget${w}`, budget, "<=", w === 0 ? entry.bank_tenths : 0));
  }
}
