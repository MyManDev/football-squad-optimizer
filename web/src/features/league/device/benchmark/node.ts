/** Built separately for an opt-in Node run, never imported by the app. */
import loadHighs from "highs";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { horizonReply, type HorizonRequest } from "./horizonRequest";
import type { LpSolver } from "../lp/problem";
import { withinCeiling } from "../solve/ceiling";
import { horizonProblem } from "../lp/horizon";
import { EXACT, lpText, type Solution } from "../lp/problem";
import { checkedColumns } from "../priorityWitness";
import type { DeviceHorizonAnswer } from "../solve/horizon";
import { inSolverOrder } from "../solve/week";
import { anotherPlanProblem, planColumns } from "./reference";
import { LogSink, runStages, type StagesCommand } from "./stages";

export function modelDetails(request: HorizonRequest) {
  const problem = horizonProblem(inSolverOrder(request.document), request.entry, request.window);
  return {
    sha256: createHash("sha256").update(lpText(problem)).digest("hex"),
    pool_before: request.document.players.length,
    pool_after: problem.playerIndices.length,
  };
}

export function modelFingerprint(request: HorizonRequest) {
  return modelDetails(request).sha256;
}

export async function nodeSolver() {
  const require = createRequire(import.meta.url);
  const solver = (await loadHighs({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
  })) as unknown as LpSolver;
  return (request: HorizonRequest) => {
    const started = performance.now();
    const reply = horizonReply(withinCeiling(solver, 300), request);
    return { reply, elapsed_seconds: (performance.now() - started) / 1000 };
  };
}

/**
 * The Node side of a declared stage reading: the same runs as the stage worker, and the
 * question whether another plan has an answer's four integers. Never timed for a claim.
 */
export async function nodeStages() {
  const require = createRequire(import.meta.url);
  const sink = new LogSink();
  const loaded = await loadHighs({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
    print: sink.write,
    printErr: sink.write,
  });
  return {
    version: loaded.version.string,
    run: (command: Omit<StagesCommand, "kind">) => runStages(loaded, sink, command),
    anotherPlan(request: HorizonRequest, answer: DeviceHorizonAnswer, capSeconds: number) {
      const problem = anotherPlanProblem(request, answer);
      const started = performance.now();
      const solution = loaded.solve(lpText(problem), {
        ...EXACT,
        time_limit: capSeconds,
      }) as Solution;
      const seconds = (performance.now() - started) / 1000;
      // A second plan must hold every row exactly and differ from the answer.
      const second = solution.Status === "Optimal" ? checkedColumns(problem, solution) : null;
      const chosen = planColumns(request, answer);
      const differs =
        second !== null &&
        Object.entries(second).some(
          ([name, value]) => /^[sxcio]\d+_/.test(name) && (value.Primal === 1) !== chosen.has(name),
        );
      return {
        status: solution.Status,
        seconds,
        verdict:
          solution.Status === "Infeasible"
            ? "UNIQUE"
            : solution.Status === "Optimal" && differs
              ? "NOT_UNIQUE"
              : solution.Status === "Optimal"
                ? "INVALID_WITNESS"
                : "UNKNOWN",
      };
    },
  };
}
