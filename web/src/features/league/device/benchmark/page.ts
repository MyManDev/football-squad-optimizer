import { horizonReply, type HorizonReply, type HorizonRequest } from "./horizonRequest";
import { highs } from "../lp/highs";
import { withinCeiling } from "../solve/ceiling";
import { kernel, probe } from "./kernel";
import type { StagesCommand } from "./stages";

let worker: Worker;
let loaded: Promise<void> | undefined;
function workerReady() {
  loaded ??= new Promise<void>((resolve, reject) => {
    worker = new Worker(new URL("./diagnostic.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }: MessageEvent<{ kind: string }>) => {
      if (data.kind === "loaded") resolve();
    };
    worker.onerror = () => reject(new Error("Diagnostic worker did not load"));
  });
  return loaded;
}

async function workerProbe(count: number, warmup: number) {
  await workerReady();
  return new Promise<{ milliseconds: number; checksum: number }>((resolve, reject) => {
    worker.onmessage = ({ data }) => resolve(data);
    worker.onerror = () => reject(new Error("Worker calibration failed"));
    worker.postMessage({ kind: "probe", count, warmup });
  });
}

let stagesWorker: Worker;
let stagesLoaded: Promise<string> | undefined;
/** Resolves with the loaded solver's version once the stage worker is ready. */
function stagesReady() {
  stagesLoaded ??= new Promise<string>((resolve, reject) => {
    stagesWorker = new Worker(new URL("./stages.worker.ts", import.meta.url), { type: "module" });
    stagesWorker.onmessage = ({ data }: MessageEvent<{ kind: string; version?: string }>) => {
      if (data.kind === "loaded") resolve(data.version ?? "");
    };
    stagesWorker.onerror = () => reject(new Error("Stage worker did not load"));
  });
  return stagesLoaded;
}

/** A new stage worker: a fresh solver instance and heap for the next declared run. */
function stagesFresh() {
  if (stagesLoaded) stagesWorker.terminate();
  stagesLoaded = undefined;
  return stagesReady();
}

/** One declared stage-split run; the page's own clock waits for the worker's reply. */
async function stages(command: Omit<StagesCommand, "kind">, watchdogMilliseconds: number) {
  await stagesReady();
  const started = performance.now();
  return new Promise<Record<string, unknown>>((resolve) => {
    const timeout = window.setTimeout(() => {
      stagesWorker.terminate();
      stagesLoaded = undefined;
      resolve({
        reply: { kind: "timeout" },
        elapsed_seconds: (performance.now() - started) / 1000,
      });
    }, watchdogMilliseconds);
    stagesWorker.onmessage = ({ data }: MessageEvent<{ kind: string }>) => {
      if (data.kind !== "stages") return;
      window.clearTimeout(timeout);
      resolve({ ...data, elapsed_seconds: (performance.now() - started) / 1000 });
    };
    stagesWorker.onerror = () => {
      window.clearTimeout(timeout);
      resolve({ reply: { kind: "failed" }, elapsed_seconds: (performance.now() - started) / 1000 });
    };
    stagesWorker.postMessage({ kind: "stages", ...command });
  });
}

async function stagesProbe(count: number, warmup: number) {
  await stagesReady();
  return new Promise<{ milliseconds: number; checksum: number }>((resolve, reject) => {
    stagesWorker.onmessage = ({ data }) => {
      if (data.kind === "probe") resolve(data);
    };
    stagesWorker.onerror = () => reject(new Error("Stage worker probe failed"));
    stagesWorker.postMessage({ kind: "probe", count, warmup });
  });
}

const benchmark = {
  stagesReady,
  stagesFresh,
  stages,
  stagesProbe,
  ready: workerReady,
  readyMain: () => highs().then(() => undefined),
  async fingerprint(request: HorizonRequest) {
    await workerReady();
    return new Promise<string>((resolve, reject) => {
      worker.onmessage = ({ data }) => resolve(data.sha256);
      worker.onerror = () => reject(new Error("Worker model fingerprint failed"));
      worker.postMessage({ kind: "fingerprint", request });
    });
  },
  async calibrate(count: number, repeats: number) {
    await Promise.all([workerReady(), highs()]);
    // Long warmup in both contexts before the repeated long CPU-only kernel.
    kernel(200_000_000);
    await workerProbe(200_000_000, 2_000_000);
    const main = [],
      dedicatedWorker = [];
    for (let repeat = 0; repeat < repeats; repeat += 1) {
      main.push(probe(count));
      dedicatedWorker.push(await workerProbe(count, 0));
    }
    return { main, dedicatedWorker };
  },
  async solve(request: HorizonRequest, audit = false) {
    await workerReady();
    const started = performance.now();
    let model: string | null | undefined;
    return new Promise<{
      reply: HorizonReply | { kind: "timeout" };
      elapsed_seconds: number;
      model_sha256?: string | null;
    }>((resolve) => {
      const timeout = window.setTimeout(() => {
        worker.terminate();
        resolve({
          reply: { kind: "timeout" },
          elapsed_seconds: (performance.now() - started) / 1000,
        });
      }, 315_000);
      worker.onmessage = ({
        data,
      }: MessageEvent<
        HorizonReply | { kind: "ready" } | { kind: "model"; sha256: string | null }
      >) => {
        if (data.kind === "model") {
          model = data.sha256;
          return;
        }
        if (data.kind !== "answer" && data.kind !== "refused" && data.kind !== "failed") return;
        window.clearTimeout(timeout);
        resolve({
          reply: data,
          elapsed_seconds: (performance.now() - started) / 1000,
          ...(audit ? { model_sha256: model } : {}),
        });
      };
      worker.onerror = () => {
        window.clearTimeout(timeout);
        resolve({
          reply: { id: request.id, kind: "failed" },
          elapsed_seconds: (performance.now() - started) / 1000,
        });
      };
      worker.postMessage({ kind: "solve", request, audit });
    });
  },
  async solveMain(request: HorizonRequest) {
    const solver = await highs();
    const started = performance.now();
    const reply = horizonReply(withinCeiling(solver, 300), request);
    return { reply, elapsed_seconds: (performance.now() - started) / 1000 };
  },
};

declare global {
  interface Window {
    deviceBenchmark: typeof benchmark;
  }
}
window.deviceBenchmark = benchmark;
