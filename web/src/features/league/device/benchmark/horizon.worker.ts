/** Dedicated horizon worker for measurements; the member page loads its existing one-week worker. */
import { highs } from "../lp/highs";
import { withinCeiling } from "../solve/ceiling";
import {
  HORIZON_CEILING_SECONDS,
  horizonReply,
  type HorizonRequest,
  type HorizonReply,
} from "./horizonRequest";

self.onmessage = async ({ data }: MessageEvent<HorizonRequest>) => {
  const { id } = data;
  let solver: Awaited<ReturnType<typeof highs>>;
  try {
    solver = await highs();
  } catch {
    self.postMessage({ id, kind: "failed", inputsUnavailable: true } satisfies HorizonReply);
    return;
  }
  self.postMessage({ id, kind: "ready" });
  self.postMessage(horizonReply(withinCeiling(solver, HORIZON_CEILING_SECONDS), data));
};
