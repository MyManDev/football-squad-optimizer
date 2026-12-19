/**
 * What a declared stage reading compares, for diagnostic builds only: the four integers
 * a plain horizon answer is ranked by, and the model that asks whether another plan has
 * all four.
 */
import { horizonProblem, horizonRanks, horizonVariable } from "../lp/horizon";
import { row, term, type LpProblem, type LpRow, type LpTerm } from "../lp/problem";
import type { DeviceHorizonAnswer } from "../solve/horizon";
import { inSolverOrder } from "../solve/week";
import type { HorizonRequest } from "./horizonRequest";

/** The primary optimum and the three rank sums, in the order `solveHorizon` fixes them. */
export interface HorizonTiers {
  objective_scaled: number;
  captain: number;
  starter: number;
  squad: number;
}

/** The families that make a published plan: squads, elevens, captains and both moves. */
const PLAN_FAMILIES = ["s", "x", "c", "i", "o"] as const;

function solverIndex(request: HorizonRequest) {
  const document = inSolverOrder(request.document);
  return { document, index: new Map(document.players.map((player, i) => [player.id, i])) };
}

/** The rank sums of an answer, with the full-pool solver-order index `horizonRanks` uses. */
export function horizonTiers(request: HorizonRequest, answer: DeviceHorizonAnswer): HorizonTiers {
  const { document, index } = solverIndex(request);
  const count = document.players.length;
  const sum = (pick: (week: DeviceHorizonAnswer["plan_weeks"][number]) => number[]) =>
    answer.plan_weeks.reduce(
      (total, week, w) =>
        total + pick(week).reduce((part, id) => part + w * count + index.get(id)!, 0),
      0,
    );
  return {
    objective_scaled: answer.objective_scaled,
    captain: sum((week) => [week.captain]),
    starter: sum((week) => week.starting_xi),
    squad: sum((week) => week.squad),
  };
}

/** The plan's binaries that are one, by column name. */
export function planColumns(request: HorizonRequest, answer: DeviceHorizonAnswer): Set<string> {
  const { index } = solverIndex(request);
  const chosen = new Set<string>();
  answer.plan_weeks.forEach((week, w) => {
    const add = (family: string, ids: number[]) => {
      for (const id of ids) chosen.add(horizonVariable(family, w, index.get(id)!));
    };
    add("s", week.squad);
    add("x", week.starting_xi);
    add("c", [week.captain]);
    add("i", week.transfers_in);
    add("o", week.transfers_out);
  });
  return chosen;
}

/**
 * The question "is there another plan with the same four integers?" as a model: the
 * horizon rows, the primary and the three rank sums fixed at the answer's values, and one
 * cut that excludes the answer's own squads, elevens, captains and moves. The objective
 * is zero, so a proof of optimality is a second plan and infeasibility proves uniqueness.
 */
export function anotherPlanProblem(
  request: HorizonRequest,
  answer: DeviceHorizonAnswer,
): LpProblem {
  const { document } = solverIndex(request);
  const problem = horizonProblem(document, request.entry, request.window);
  const tiers = horizonTiers(request, answer);
  const binaries = new Set(problem.binaries);
  const chosen = planColumns(request, answer);
  for (const name of chosen)
    if (!binaries.has(name)) throw new Error(`The answer uses ${name}, which the model lacks`);
  const terms: LpTerm[] = [];
  for (let w = 0; w < request.window; w += 1)
    for (const family of PLAN_FAMILIES)
      for (const i of problem.playerIndices) {
        const name = horizonVariable(family, w, i);
        terms.push(term(chosen.has(name) ? -1 : 1, name));
      }
  const ranks = (family: "c" | "x" | "s") =>
    horizonRanks(document.players.length, request.window, family, problem.playerIndices);
  const fixed: LpRow[] = [
    row("primary_optimum", problem.objective, "=", tiers.objective_scaled),
    row("rank_c", ranks("c"), "=", tiers.captain),
    row("rank_x", ranks("x"), "=", tiers.starter),
    row("rank_s", ranks("s"), "=", tiers.squad),
    row("another_plan", terms, ">=", 1 - chosen.size),
  ];
  return { ...problem, sense: "Minimize", objective: [], rows: [...problem.rows, ...fixed] };
}
