/** Built separately for an opt-in Node run, never imported by the app. */
import loadHighs from "highs";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { horizonReply, type HorizonRequest } from "./horizonRequest";
import type { LpSolver } from "../lp/problem";
import { withinCeiling } from "../solve/ceiling";
import { horizonProblem } from "../lp/horizon";
import { lpText } from "../lp/problem";
import { inSolverOrder } from "../solve/week";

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
