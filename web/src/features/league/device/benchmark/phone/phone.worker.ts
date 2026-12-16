/**
 * The phone reading's worker. The app never imports it.
 *
 * It runs what `../stages.worker.ts` runs, in a worker of its own for every attempt. The
 * page hands it the solver's bytes, so that a phone downloads them once for all attempts.
 */
import loadHighs, { type Highs } from "highs";

import { kernel, probe } from "../kernel";
import { LogSink, runStages, type StagesCommand } from "../stages";

export type PhoneCommand =
  | { kind: "load"; wasm: ArrayBuffer }
  | { kind: "probe"; count: number; warmup: number }
  | StagesCommand;

const sink = new LogSink();
let solver: Highs;

async function answer(data: PhoneCommand) {
  if (data.kind === "load") {
    solver = await loadHighs({ wasmBinary: data.wasm, print: sink.write, printErr: sink.write });
    return { kind: "loaded", version: solver.version.string };
  }
  if (data.kind === "probe") {
    kernel(data.warmup);
    return { kind: "probe", ...probe(data.count) };
  }
  return { kind: "stages", ...runStages(solver, sink, data) };
}

self.onmessage = async ({ data }: MessageEvent<PhoneCommand>) => {
  self.postMessage(
    await answer(data).catch((error: unknown) => ({ kind: "error", message: String(error) })),
  );
};
