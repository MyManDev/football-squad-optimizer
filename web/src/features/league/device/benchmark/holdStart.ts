/**
 * The hold plan as a complete start for the primary horizon model, for diagnostic builds
 * only. Every week keeps the fifteen held, makes no move, keeps the bank and lets free
 * transfers accrue; its eleven and captain are the best by the week's own coefficients
 * under the eleven's position bounds. The values are checked against every row exactly,
 * so a start is either feasible or the run stops.
 */
import { horizonInputs, horizonVariable, type HorizonProblem } from "../lp/horizon";
import { holds } from "../priorityWitness";
import type { DevicePlanDocument, DevicePlanEntry } from "../types";

/** `document` is in solver order, as `solveHorizon` builds its problem. */
export function holdStart(
  document: DevicePlanDocument,
  entry: DevicePlanEntry,
  window: 3 | 5,
  problem: HorizonProblem,
): Map<string, number> {
  const { players, rules } = document;
  const inputs = horizonInputs(document, window);
  const held = new Set(entry.held);
  const values = new Map<string, number>();
  for (const name of problem.binaries) values.set(name, 0);
  for (const bound of problem.generals) values.set(bound.variable, bound.lower);
  const heldIndices = problem.playerIndices.filter((i) => held.has(players[i]!.id));
  if (heldIndices.length !== rules.squad_size) throw new Error("The hold plan is not a squad");
  let free = entry.free_transfers;
  for (let w = 0; w < window; w += 1) {
    const v = (family: string, i?: number) => horizonVariable(family, w, i);
    const coefficients = new Map(
      inputs.weeks[w]!.players.map((player) => [player.id, player.coefficients]),
    );
    const starter = (i: number) => coefficients.get(players[i]!.id)![1];
    const captain = (i: number) => coefficients.get(players[i]!.id)![2];
    for (const i of heldIndices) {
      values.set(v("s", i), 1);
      values.set(v("l", i), 1);
    }
    // The best eleven: each position's minimum first, then the best of the rest under the maxima.
    const best = (a: number, b: number) => starter(b) - starter(a) || a - b;
    const eleven: number[] = [];
    const count = new Map<string, number>();
    for (const [position, minimum] of Object.entries(rules.starting_position_min)) {
      const chosen = heldIndices
        .filter((i) => players[i]!.position === position)
        .sort(best)
        .slice(0, minimum);
      eleven.push(...chosen);
      count.set(position, chosen.length);
    }
    for (const i of heldIndices.filter((index) => !eleven.includes(index)).sort(best)) {
      if (eleven.length === rules.starting_size) break;
      const position = players[i]!.position;
      if ((count.get(position) ?? 0) >= rules.starting_position_max[position]!) continue;
      eleven.push(i);
      count.set(position, (count.get(position) ?? 0) + 1);
    }
    for (const i of eleven) values.set(v("x", i), 1);
    const chosenCaptain = [...eleven].sort((a, b) => captain(b) - captain(a) || a - b)[0]!;
    values.set(v("c", chosenCaptain), 1);
    values.set(v("b"), entry.bank_tenths);
    values.set(v("m"), 0);
    const unused = free;
    const cap = rules.max_free_transfers;
    values.set(v("f"), free);
    values.set(v("z"), free === 0 ? 1 : 0);
    values.set(v("p"), 0);
    values.set(v("u"), unused);
    values.set(v("k"), unused + 1 > cap ? 1 : 0);
    free = Math.min(cap, unused + 1);
    values.set(v("n"), free);
  }
  const columns = Object.fromEntries([...values].map(([name, value]) => [name, { Primal: value }]));
  const bounded = problem.generals.every(
    ({ variable, lower, upper }) =>
      values.get(variable)! >= lower && values.get(variable)! <= upper,
  );
  if (!bounded || !holds(problem.rows, columns))
    throw new Error("The hold plan is not feasible for the horizon model");
  return values;
}
