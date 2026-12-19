/** Only this owned launcher and its browser descendants enter the temporary CPU job. */
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, extname, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createInterface } from "node:readline";
import { guardedBrowserSolve } from "./watchdog.mjs";

const here = fileURLToPath(new URL(".", import.meta.url));
const web = resolve(here, "../../../../..");
const project = resolve(web, "..");
const poolMode = process.argv.includes("--pool-mode=full") ? "full" : "reduced";
// A reading that runs beside another one builds into its own directories.
const buildName = process.argv.find((arg) => arg.startsWith("--build-name="))?.slice(13);
if (buildName !== undefined && !/^[a-z0-9]+$/.test(buildName)) throw new Error("Bad build name");
const suffix = (poolMode === "full" ? "-full" : "") + (buildName ? `-${buildName}` : "");
const browserDist = resolve(project, `.codex-tmp/real-horizon${suffix}-browser`);
const nodeDist = resolve(web, "node_modules/.cache/device-horizon");
const nodeBundle = resolve(nodeDist, `real-horizon${suffix}-node.mjs`);
const emit = (value) => process.stdout.write(`${JSON.stringify(value)}\n`);

/** One line_crossed row once this clock reaches the line, read from the clock itself. */
function watchLine(label, seconds) {
  const started = performance.now();
  let timer;
  const check = () => {
    const elapsed = (performance.now() - started) / 1000;
    if (elapsed >= seconds) emit({ event: "line_crossed", label, seconds: elapsed });
    else timer = setTimeout(check, Math.ceil((seconds - elapsed) * 1000));
  };
  timer = setTimeout(check, seconds * 1000);
  return () => clearTimeout(timer);
}

if (process.argv[2] === "build") {
  const { build } = await import("vite");
  // Only this diagnostic build substitutes the reducer. Production request IPC
  // and the shipped worker have no full-pool override or benchmark field.
  const alias =
    poolMode === "full"
      ? [{ find: /^\.\/reduce$/, replacement: resolve(here, "fullPool.ts") }]
      : [];
  await build({
    configFile: resolve(here, "vite.config.mts"),
    resolve: { alias },
    build: { outDir: browserDist },
  });
  await build({
    configFile: false,
    publicDir: false,
    resolve: { alias },
    ssr: { external: ["highs"] },
    build: {
      ssr: resolve(here, "node.ts"),
      outDir: nodeDist,
      emptyOutDir: false,
      target: "node22",
      rolldownOptions: { output: { entryFileNames: `real-horizon${suffix}-node.mjs` } },
    },
  });
  emit({ event: "built", browserDist, nodeBundle, pool_mode: poolMode });
} else {
  const lines = createInterface({ input: process.stdin });
  const iterator = lines[Symbol.asyncIterator]();
  emit({ event: "boot", pid: process.pid, pool_mode: poolMode });
  const gate = await iterator.next();
  if (gate.done || JSON.parse(gate.value).command !== "go") throw new Error("No launcher gate");
  const runtime = process.argv[2];
  let server, browserServer, browser, page, solve, cdp, stagesNode;
  let currentRate = 1;
  async function openPage() {
    page = await browser.newPage();
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.waitForFunction(() => !!window.deviceBenchmark);
    await page.evaluate(
      (main) => (main ? window.deviceBenchmark.readyMain() : window.deviceBenchmark.ready()),
      runtime === "main",
    );
    cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: currentRate });
    solve =
      runtime === "main"
        ? (request) => page.evaluate((value) => window.deviceBenchmark.solveMain(value), request)
        : (request, audit = false) =>
            page.evaluate(({ value, inspect }) => window.deviceBenchmark.solve(value, inspect), {
              value: request,
              inspect: audit,
            });
  }
  async function replaceOwnContext() {
    let closed = false;
    await Promise.race([
      page
        .context()
        .close()
        .then(() => {
          closed = true;
        })
        .catch(() => {}),
      new Promise((done) => setTimeout(done, 5000)),
    ]);
    if (!closed) {
      await browserServer.kill();
      browserServer = await chromium.launchServer({ headless: true });
      browser = await chromium.connect(browserServer.wsEndpoint());
    }
    await openPage();
    emit({ event: "runtime_restarted", pid: browserServer.process().pid });
    const resume = await iterator.next();
    if (resume.done || JSON.parse(resume.value).command !== "resume")
      throw new Error("Restart was not verified by the owning controller");
  }
  try {
    if (runtime === "node") {
      solve = await (await import(pathToFileURL(nodeBundle).href)).nodeSolver();
      emit({ event: "ready", node: process.version, browser: null });
    } else {
      server = createServer(async (request, response) => {
        try {
          const path = resolve(
            browserDist,
            `.${new URL(request.url, "http://localhost").pathname === "/" ? "/index.html" : new URL(request.url, "http://localhost").pathname}`,
          );
          if (!path.startsWith(browserDist + sep)) throw new Error("Path outside own build");
          const types = {
            ".js": "text/javascript",
            ".html": "text/html",
            ".wasm": "application/wasm",
          };
          response.setHeader("Content-Type", types[extname(path)] ?? "application/octet-stream");
          response.end(await readFile(path));
        } catch {
          response.writeHead(404).end();
        }
      });
      await new Promise((done) => server.listen(0, "127.0.0.1", done));
      browserServer = await chromium.launchServer({ headless: true });
      browser = await chromium.connect(browserServer.wsEndpoint());
      await openPage();
      emit({
        event: "ready",
        pid: browserServer.process().pid,
        browser: browser.version(),
        node: process.version,
        execution_context: runtime === "main" ? "chromium-main" : "dedicated-worker",
      });
    }
    for (;;) {
      const item = await iterator.next();
      if (item.done) break;
      const command = JSON.parse(item.value);
      if (command.command === "finish") break;
      if (command.command === "watchdog-smoke") {
        if (!page || runtime !== "main")
          throw new Error("Watchdog smoke needs its own main-thread tab");
        const result = await guardedBrowserSolve(
          () =>
            page.evaluate(() => {
              let value = 17;
              for (;;) value = Math.imul(value, 1597334677) | 0;
            }),
          replaceOwnContext,
          100,
        );
        emit({ event: "watchdog_smoke", ...result });
      } else if (command.command === "cdp-rate") {
        if (!cdp || runtime !== "main")
          throw new Error("CDP rate requires explicit main-thread context");
        await cdp.send("Emulation.setCPUThrottlingRate", { rate: command.rate });
        currentRate = command.rate;
        emit({ event: "cdp_rate", rate: command.rate, execution_context: "chromium-main" });
      } else if (command.command === "probe") {
        if (!page) throw new Error("CPU calibration needs a browser");
        emit({
          event: "probe",
          ...(await page.evaluate(
            ({ count, repeats }) => window.deviceBenchmark.calibrate(count, repeats),
            command,
          )),
        });
      } else if (command.command === "stage-run") {
        // One declared run: a new stage worker, an unscored warm-up, a kernel probe, then
        // the scored run with the page's clock at the cap and this clock just outside it.
        if (!page || runtime !== "browser")
          throw new Error("Stage runs need the dedicated worker context");
        const solverVersion = await page.evaluate(() => window.deviceBenchmark.stagesFresh());
        const warmup = command.warmup
          ? await page.evaluate(({ value, ms }) => window.deviceBenchmark.stages(value, ms), {
              value: command.warmup,
              ms: 120_000,
            })
          : null;
        const kernelProbe = await page.evaluate(
          ({ count, warmup }) => window.deviceBenchmark.stagesProbe(count, warmup),
          command.probe,
        );
        const pageClock = Math.round((command.run.cap_seconds + 15) * 1000);
        const result = await guardedBrowserSolve(
          () =>
            page.evaluate(({ value, ms }) => window.deviceBenchmark.stages(value, ms), {
              value: command.run,
              ms: pageClock,
            }),
          replaceOwnContext,
          pageClock + 15_000,
        );
        emit({
          event: "stage_sample",
          label: command.label,
          solver_version: solverVersion,
          warmup: warmup && {
            reply_kind: warmup.reply.kind,
            elapsed_seconds: warmup.elapsed_seconds,
          },
          probe: kernelProbe,
          ...result,
        });
      } else if (command.command === "admission-run") {
        // One declared admission run: the scored request is the first solve of a new stage
        // worker, with the page's clock at the cap and the outer clock just outside it; the
        // kernel probe follows in the same worker, under the same cap.
        if (!page || runtime !== "browser")
          throw new Error("Admission runs need the dedicated worker context");
        const solverVersion = await page.evaluate(() => window.deviceBenchmark.stagesFresh());
        const pageClock = Math.round((command.run.cap_seconds + 15) * 1000);
        const solving = guardedBrowserSolve(
          () =>
            page.evaluate(({ value, ms }) => window.deviceBenchmark.stages(value, ms), {
              value: command.run,
              ms: pageClock,
            }),
          replaceOwnContext,
          pageClock + 15_000,
        );
        // The outer clock started inside the call above, so this one starts just after it:
        // a line row means the outer clock has reached the admission line.
        const stopLine = watchLine(command.label, command.line_seconds);
        const result = await solving.finally(stopLine);
        // A probe that cannot run leaves the run without one, which the reading treats as light.
        const kernelProbe = await page
          .evaluate(
            ({ count, warmup }) => window.deviceBenchmark.stagesProbe(count, warmup),
            command.probe,
          )
          .catch((error) => ({ milliseconds: null, error: String(error) }));
        emit({
          event: "stage_sample",
          label: command.label,
          solver_version: solverVersion,
          probe: kernelProbe,
          ...result,
        });
      } else if (command.command === "stage-probe") {
        // Calibration of the CPU cap: the data-free kernel in a fresh stage worker.
        if (!page || runtime !== "browser")
          throw new Error("Stage probes need the dedicated worker context");
        await page.evaluate(() => window.deviceBenchmark.stagesFresh());
        const repeats = [];
        for (let index = 0; index < command.repeats; index += 1)
          repeats.push(
            await page.evaluate(
              ({ count, warmup }) => window.deviceBenchmark.stagesProbe(count, warmup),
              command,
            ),
          );
        emit({ event: "stage_probe", label: command.label, repeats });
      } else if (command.command === "node-stages") {
        // Untimed Node work for the declaration's step 0: references and uniqueness.
        if (runtime !== "node") throw new Error("Step 0 runs in Node only");
        stagesNode ??= await (await import(pathToFileURL(nodeBundle).href)).nodeStages();
        const result = stagesNode.run(command.run);
        const uniqueness =
          command.uniqueness_cap_seconds && result.reply.kind === "answer"
            ? stagesNode.anotherPlan(
                command.run.request,
                result.reply.answer,
                command.uniqueness_cap_seconds,
              )
            : null;
        emit({
          event: "node_stage_sample",
          label: command.label,
          solver_version: stagesNode.version,
          ...result,
          uniqueness,
        });
      } else if (command.command === "measure") {
        const { document, members } = command.problem;
        const { modelDetails } = await import(pathToFileURL(nodeBundle).href);
        const models = new Map();
        let id = 0;
        for (const member of members)
          for (const window of command.windows ?? [3, 5])
            for (let repetition = 0; repetition < command.repeats; repetition += 1) {
              const request = { id: ++id, document, entry: member.entry, window };
              const key = `${member.member}:${window}`;
              if (!models.has(key)) models.set(key, modelDetails(request));
              const model = models.get(key);
              if (command.fingerprint_only) {
                if (!page || runtime !== "browser")
                  throw new Error("Actual-worker fingerprint needs the worker context");
                const actual = await page.evaluate(
                  (value) => window.deviceBenchmark.fingerprint(value),
                  request,
                );
                emit({
                  event: "fingerprint",
                  member: member.member,
                  window,
                  pool_mode: poolMode,
                  expected_model_sha256: model.sha256,
                  model_sha256: actual,
                  pool_before: model.pool_before,
                  pool_after: model.pool_after,
                });
                if (actual !== model.sha256) throw new Error("Worker LP differs from Node LP");
                continue;
              }
              const started = performance.now();
              let result;
              try {
                if (runtime === "node") {
                  result = await solve(request);
                  result.outer_elapsed_seconds = (performance.now() - started) / 1000;
                } else
                  result = await guardedBrowserSolve(
                    () => solve(request, command.audit),
                    replaceOwnContext,
                  );
              } catch (error) {
                result = {
                  reply: { kind: "failed", status: String(error) },
                  elapsed_seconds: (performance.now() - started) / 1000,
                  outer_elapsed_seconds: (performance.now() - started) / 1000,
                };
              }
              const completed = result.reply.kind === "answer";
              emit({
                event: "sample",
                runtime,
                execution_context:
                  runtime === "node"
                    ? "node"
                    : runtime === "main"
                      ? "chromium-main"
                      : "dedicated-worker",
                purpose: command.purpose,
                expected_model_sha256: model.sha256,
                pool_before: model.pool_before,
                pool_after: model.pool_after,
                pool: command.pool,
                players: document.players.length,
                pool_mode: poolMode,
                member: member.member,
                free_transfers: member.entry.free_transfers,
                window,
                repetition,
                ...result,
                completed,
                censored:
                  !completed &&
                  (result.reply.kind === "timeout" || /time/i.test(result.reply.status ?? "")),
              });
              // A diagnostic timeout terminates that worker. Do not silently skip later shapes.
            }
        emit({ event: "measured" });
      } else throw new Error("Unknown diagnostic command");
    }
  } finally {
    lines.close();
    if (cdp) await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 }).catch(() => {});
    await browser?.close();
    await browserServer?.close();
    if (server) await new Promise((done) => server.close(done));
  }
}
