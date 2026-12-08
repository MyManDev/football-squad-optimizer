/** Opt-in diagnostic build only. The app never imports this worker. */
import { highs } from "../lp/highs";
import { horizonReply, type HorizonRequest } from "./horizonRequest";
import { withinCeiling } from "../solve/ceiling";
import { kernel, probe } from "./kernel";
import type { LpSolver } from "../lp/problem";

const loaded = await highs();
self.postMessage({ kind: "loaded" });
self.onmessage = async (
  event: MessageEvent<
    | { kind: "probe"; count: number; warmup: number }
    | { kind: "solve"; request: HorizonRequest; audit?: boolean }
  >,
) => {
  if (event.data.kind === "probe") {
    kernel(event.data.warmup);
    self.postMessage({ kind: "probe", ...probe(event.data.count) });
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
  const bytes =
    primary === undefined
      ? null
      : await crypto.subtle.digest("SHA-256", new TextEncoder().encode(primary));
  self.postMessage({
    kind: "model",
    sha256:
      bytes === null
        ? null
        : Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join(""),
  });
  self.postMessage(reply);
};
