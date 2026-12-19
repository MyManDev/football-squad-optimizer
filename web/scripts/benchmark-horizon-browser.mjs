// Run from web with "node scripts/benchmark-horizon-browser.mjs [--smoke]".
// Bundle the diagnostic worker in memory, outside the visitor build and its web server.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { build } from "vite";

const root = fileURLToPath(new URL("../", import.meta.url));
const { output } = await build({
  configFile: false,
  root,
  publicDir: false,
  logLevel: "error",
  build: {
    write: false,
    assetsInlineLimit: 0,
    rolldownOptions: {
      input: "src/features/league/device/benchmark/horizon.worker.ts",
      output: { entryFileNames: "worker.js" },
    },
  },
});
const assets = new Map(output.map((file) => ["/" + file.fileName, file]));
const server = createServer((request, response) => {
  if (request.url === "/") {
    response
      .writeHead(200, { "Content-Type": "text/html" })
      .end("<!doctype html><title>Benchmark</title>");
    return;
  }
  const file = assets.get(request.url);
  if (!file) {
    response.writeHead(404).end();
    return;
  }
  response
    .writeHead(200, {
      "Content-Type": file.type === "chunk" ? "application/javascript" : "application/wasm",
    })
    .end(file.type === "chunk" ? file.code : file.source);
});

const smoke = process.argv.includes("--smoke");
const repeats = smoke ? 1 : 3;
const browser = await chromium.launch();
let failed = false;
try {
  await new Promise((resolve, reject) =>
    server.once("error", reject).listen(0, "127.0.0.1", resolve),
  );
  const page = await browser.newPage();
  await page.goto("http://127.0.0.1:" + server.address().port);
  for (const filename of smoke ? ["horizons"] : ["horizons", "horizons-scale"]) {
    const url = new URL("../src/fixtures/device-plan/" + filename + ".json", import.meta.url);
    const { document, members } = JSON.parse(await readFile(url, "utf8"));
    for (const member of smoke ? members.slice(0, 1) : members) {
      for (const window of [3, 5]) {
        for (let repeat = 1; repeat <= repeats; repeat++) {
          const request = { id: repeat, document, entry: member.entry, window };
          const sample = await page.evaluate((request) => {
            return new Promise((resolve) => {
              const worker = new Worker("/worker.js", { type: "module" });
              const started = performance.now();
              let ready;
              const done = (reply) => {
                const end = performance.now();
                clearTimeout(timer);
                worker.terminate();
                resolve({
                  reply,
                  wall_ms: end - started,
                  solve_ms: ready == null ? null : end - ready,
                });
              };
              const timer = setTimeout(() => done({ kind: "timeout" }), 135_000);
              worker.onerror = (event) => done({ kind: "failed", reason: event.message });
              worker.onmessage = ({ data }) => {
                if (data.id !== request.id) return;
                if (data.kind === "ready") ready = performance.now();
                else done(data);
              };
              worker.postMessage(request);
            });
          }, request);
          const { reply, wall_ms, solve_ms } = sample;
          console.log(
            JSON.stringify({
              browser: browser.version(),
              players: document.players.length,
              member: member.entry_id,
              window,
              repeat,
              wall_ms,
              solve_ms,
              result: reply.kind,
              status: reply.status ?? reply.reason,
              stage: reply.stage,
            }),
          );
          if (reply.kind !== "answer") {
            failed = true;
            continue;
          }
          assert.equal(reply.answer.plan_weeks.length, window);
          const reference = member.reference?.[String(window)];
          if (reference) {
            assert.equal(reply.answer.objective_scaled, reference.objective_scaled);
            assert.ok(Math.abs(reply.answer.objective - reference.objective) <= 1e-6);
          }
        }
      }
    }
  }
} finally {
  await browser.close();
  server.close();
}
if (failed) process.exitCode = 1;
