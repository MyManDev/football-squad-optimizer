/** One phone's run of the declared three-week plans. The app never loads this page. */
import wasmUrl from "highs/runtime?url";

import { nextRun, settledCells, voidReason, type PhoneAttempt, type PhoneCells } from "./plan";
import type { PhoneCommand } from "./phone.worker";
import { openStore, saved } from "./store";

type Reply = { kind: string } & Record<string, unknown>;

const view = (id: string) => document.getElementById(id)!;
const button = view("run") as HTMLButtonElement;
const bar = view("bar") as HTMLProgressElement;
const say = (text: string) => (view("state").textContent = text);
const wait = (seconds: number) => new Promise((done) => setTimeout(done, seconds * 1000));

/** One phone and one build have one name on every visit, without keeping anything there. */
function phoneName(head: string): string {
  const { userAgent, hardwareConcurrency } = navigator;
  const text = [userAgent, hardwareConcurrency, screen.width, screen.height].join("|");
  let value = 2166136261;
  for (const letter of text) value = Math.imul(value ^ letter.codePointAt(0)!, 16777619);
  return `${head.slice(0, 8)}-${(value >>> 0).toString(16).padStart(8, "0")}`;
}

/** One message to a worker and its reply; a worker that breaks or runs over says so. */
function ask(worker: Worker, command: PhoneCommand, seconds: number) {
  return new Promise<Reply>((resolve) => {
    const timer = setTimeout(() => resolve({ kind: "timeout" }), seconds * 1000);
    const end = (reply: Reply) => {
      clearTimeout(timer);
      resolve(reply);
    };
    worker.onmessage = ({ data }) => end(data as Reply);
    worker.onerror = ({ message }) => end({ kind: "error", message });
    worker.postMessage(command);
  });
}

async function main() {
  const [cells, wasm, store] = await Promise.all([
    fetch("./cells.json").then((reply) => reply.json() as Promise<PhoneCells>),
    fetch(wasmUrl).then((reply) => reply.arrayBuffer()),
    openStore(),
  ]);
  const { settings } = cells;
  const phone = phoneName(cells.head);
  const unsaved = new Set<PhoneAttempt>();
  let attempts: PhoneAttempt[] = [];
  let running = false;
  let hidden = false;
  let lock: WakeLockSentinel | null = null;

  /** Where the browser allows it; a screen that goes dark anyway voids one attempt. */
  async function keepScreenOn() {
    lock = (await navigator.wakeLock?.request("screen").catch(() => null)) ?? null;
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") hidden = true;
    else if (running) void keepScreenOn();
  });

  /** Stores an attempt, and before it any that an earlier loss of signal left behind. */
  async function keep(attempt?: PhoneAttempt) {
    if (attempt) unsaved.add(attempt);
    for (const each of unsaved) {
      await saved(() => store.save(phone, each));
      unsaved.delete(each);
    }
  }

  function show() {
    const done = settledCells(attempts);
    bar.max = cells.cells.length;
    bar.value = done;
    view("count").textContent = `${done} / ${cells.cells.length} plan bitti`;
    button.textContent = running ? "Duraklat" : attempts.length ? "Devam et" : "Başlat";
    button.hidden = !running && !nextRun(cells, attempts);
  }

  /** A worker of its own with the solver loaded, before any clock starts. */
  async function freshWorker() {
    const worker = new Worker(new URL("./phone.worker.ts", import.meta.url), { type: "module" });
    const loaded = await ask(worker, { kind: "load", wasm }, 60);
    if (loaded.kind === "loaded") return { worker, version: loaded.version };
    worker.terminate();
    throw new Error(`The solver did not load: ${JSON.stringify(loaded)}`);
  }

  async function attemptRun(index: number, attempt: number) {
    const { cell, document: name, entry } = cells.cells[index]!;
    const { worker, version } = await freshWorker();
    try {
      const row: PhoneAttempt = { cell, attempt, started_at: new Date().toISOString() };
      await keep(row);
      attempts.push(row);
      hidden = document.visibilityState === "hidden";
      const clock = Date.now();
      const started = performance.now();
      const reply = await ask(
        worker,
        {
          kind: "stages",
          request: {
            id: index + 1,
            document: cells.documents[name]!,
            entry,
            window: settings.window,
          },
          arm: settings.arm,
          budget: settings.budget,
          seed: settings.seed,
          cap_seconds: settings.cap_seconds,
        },
        settings.cap_seconds + 15,
      );
      const elapsed_seconds = (performance.now() - started) / 1000;
      const clock_seconds = (Date.now() - clock) / 1000;
      const why = voidReason({ hidden, elapsed_seconds, clock_seconds }, settings);
      const solved = reply.kind === "stages";
      const probe = solved ? await ask(worker, { kind: "probe", ...settings.probe }, 60) : null;
      Object.assign(row, solved ? reply : { reply }, {
        reported_at: new Date().toISOString(),
        void: why,
        elapsed_seconds,
        clock_seconds,
        solver_version: version,
        probe,
        head: cells.head,
      });
      await keep(row);
      return row;
    } finally {
      worker.terminate();
    }
  }

  async function run() {
    running = true;
    show();
    void keepScreenOn();
    await keep();
    for (let next = nextRun(cells, attempts); running && next; next = nextRun(cells, attempts)) {
      say("Plan çözülüyor");
      const row = await attemptRun(next.index, next.attempt);
      show();
      say(row.void ? "Ekran kapandı, bu plan yeniden çözülecek" : "Kısa ara");
      if (running && nextRun(cells, attempts)) await wait(settings.rest_seconds);
    }
  }

  const resting = () =>
    nextRun(cells, attempts) ? "Duraklatıldı" : "Bitti, sayfayı kapatabilirsin";

  button.addEventListener("click", () => {
    if (running) {
      running = false;
      button.disabled = true;
      say("Bu plan bitince duracak");
      return;
    }
    run()
      .then(
        () => resting(),
        () => "Kayıt yazılamadı, internetini kontrol edip devam et",
      )
      .then((text) => {
        running = false;
        button.disabled = false;
        void lock?.release().catch(() => undefined);
        show();
        say(text);
      });
  });

  // The phone's own description, and a check that the store and the solver both work here.
  const opened_at = new Date().toISOString();
  const describe = (error: string | null) =>
    saved(() =>
      store.describe(phone, {
        user_agent: navigator.userAgent,
        processors: navigator.hardwareConcurrency ?? null,
        memory_gb: (navigator as { deviceMemory?: number }).deviceMemory ?? null,
        screen: [screen.width, screen.height, devicePixelRatio],
        opened_at,
        head: cells.head,
        error,
      }),
    );
  attempts = await store.attempts(phone);
  await describe(null);
  try {
    (await freshWorker()).worker.terminate();
  } catch (error) {
    await describe(String(error));
    throw error;
  }
  show();
  button.disabled = false;
  say(attempts.length ? resting() : "Hazır");
}

main().catch((error: unknown) => say(`Sayfa yüklenemedi, yeniden aç. ${String(error)}`));
