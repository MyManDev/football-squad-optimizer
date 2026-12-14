/** Opt-in diagnostic build only. The app never imports this worker. */
import { highs } from "../lp/highs";
import { horizonReply, type HorizonRequest } from "./horizonRequest";
import { withinCeiling } from "../solve/ceiling";
import { kernel, probe } from "./kernel";
import { lpText, type LpSolver } from "../lp/problem";
import { horizonProblem } from "../lp/horizon";
import { inSolverOrder } from "../solve/week";

async function fingerprint(text: string) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

const loaded = await highs();
self.postMessage({ kind: "loaded" });
self.onmessage = async (
  event: MessageEvent<
    | { kind: "probe"; count: number; warmup: number }
    | { kind: "solve"; request: HorizonRequest; audit?: boolean }
    | { kind: "fingerprint"; request: HorizonRequest }
  >,
) => {
  if (event.data.kind === "probe") {
    kernel(event.data.warmup);
    self.postMessage({ kind: "probe", ...probe(event.data.count) });
    return;
  }
  if (event.data.kind === "fingerprint") {
    const { document, entry, window } = event.data.request;
    const text = lpText(horizonProblem(inSolverOrder(document), entry, window));
    self.postMessage({ kind: "model", sha256: await fingerprint(text) });
    return;
  }
  // Only diagnostics get 300 seconds to distinguish a slow proof from a 60s refusal.
  // Production and ordinary regression ceilings remain unchanged.
  self.postMessage({ id: event.data.request.id, kind: "ready" });
  const clocked = withinCeiling(loaded, 300);
  if (!event.data.audit) {
    self.postMessage(horizonReply(clocked, event.data.request));
    return;
  }
  let primary: string | undefined;
  const inspected: LpSolver = {
    remainingSeconds: clocked.remainingSeconds,
    solve(problem, options) {
      primary ??= problem;
      return clocked.solve(problem, options);
    },
  };
  const reply = horizonReply(inspected, event.data.request);
  self.postMessage({
    kind: "model",
    sha256: primary === undefined ? null : await fingerprint(primary),
  });
  self.postMessage(reply);
};
