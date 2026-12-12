/** Opt-in stage-split diagnostic worker. The app never imports this worker. */
import loadHighs from "highs";
import wasmUrl from "highs/runtime?url";

import { kernel, probe } from "./kernel";
import { LogSink, runStages, type StagesCommand } from "./stages";

const sink = new LogSink();
const loaded = await loadHighs({
  locateFile: () => wasmUrl,
  print: sink.write,
  printErr: sink.write,
});
self.postMessage({ kind: "loaded", version: loaded.version.string });

self.onmessage = (
  event: MessageEvent<{ kind: "probe"; count: number; warmup: number } | StagesCommand>,
) => {
  const data = event.data;
  if (data.kind === "probe") {
    kernel(data.warmup);
    self.postMessage({ kind: "probe", ...probe(data.count) });
    return;
  }
  self.postMessage({ kind: "stages", ...runStages(loaded, sink, data) });
};
