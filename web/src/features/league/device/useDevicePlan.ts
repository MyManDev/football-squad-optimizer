/**
 * A member's plan solved on the member's own device: the week's, or the plain plan over three
 * or five weeks where the member block names that window.
 *
 * Offered for the selections the published inputs describe (`selection.ts`): this
 * member's plain pure-points plan over one week, from the fifteen the page shows, with a
 * chip the member still holds played that week, or at a Top 100 weight the member block
 * names. The shared document is read when the member asks, the solve runs in a worker,
 * and the answer is shown as the advice document the page already reads. The plain plan's run
 * also solves what the chip calendar weighs while the member holds a chip to place: the plan
 * is shown as soon as the worker posts it, and the calendar joins it when it arrives. A new
 * selection starts clean,
 * and a reset or a new selection stops a solve still running: its worker is ended, not
 * left computing an answer nobody will read. A worker that does not answer within the
 * solve's ceiling, and a grace beyond it, is ended too and the run fails. That watchdog counts only the time the
 * page is visible, not the time a hidden tab spends suspended. Each run leaves User Timing
 * marks and measures of its stages (`DeviceTimeline`); the device spec prints the measures.
 * While it runs, the state says how far it has come (`DeviceProgress`), counted in the
 * stages the run really passes, never in elapsed time.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { recordUsage } from "../../../data/usage";
import { useLeague } from "../useLeague";
import type { EntryAdvice, EntrySquad, LeagueViewEnvelope } from "../types";
import type { AdviceRequest } from "../advice/adviceClient";
import { preferencesKey } from "../types/decisionPreferences";
import type { FixturesPayload } from "../../fixtures/types";
import { LeagueDataMissing } from "../dataErrors";
import type { FplPlayers } from "../forwarder/documents";
import { livePlayersWithin } from "../livePlayers/livePlayers";
import { withLivePlayers } from "../livePlayers/liveTable";
import { withCarriedValue } from "./carriedValue";
import { deviceAdviceEnvelope } from "./deviceAdvice";
import {
  DEVICE_LOAD_ALLOWANCE_SECONDS,
  DEVICE_REPLY_GRACE_SECONDS,
  deviceCeilingSeconds,
} from "./solve/ceiling";
import { horizonAdviceEnvelope } from "./horizonAdvice";
import { horizonOnTable, loadDeviceHorizon } from "./horizonFile";
import { horizonInputs, type HorizonInputs } from "./lp/horizon";
import type { DeviceHorizonAnswer } from "./solve/horizon";
import type { DevicePlanReply, DevicePlanRequest } from "./deviceSolver.worker";
import { deviceSelection } from "./selection";
import { calendarSolves } from "./chipCalendar/fifteens";
import { calendarQuery, type SolvedCalendar } from "./chipCalendar/member";
import {
  isDevicePlanEntry,
  type DevicePlanAnswer,
  type DevicePlanDocument,
  type DevicePlanEntry,
} from "./types";

/**
 * How far a run has come, in the stages it passes: its inputs read, the solver loaded, the
 * plan solved, then each fifteen of the chip calendar. `total` is null until the inputs say
 * how many there are, so the share never goes back when they do.
 */
export interface DeviceProgress {
  /** The stage under way. */
  step: "inputs" | "solver" | "plan" | "calendar";
  /** Stages finished, of `total`. */
  done: number;
  total: number | null;
}

/** The stages before the calendar: inputs, solver and plan. */
const STAGES_BEFORE_CALENDAR = 3;

export type DevicePlanPhase =
  | { phase: "idle" }
  | { phase: "loading"; progress?: DeviceProgress }
  | { phase: "solving"; progress?: DeviceProgress }
  | {
      phase: "done";
      envelope: LeagueViewEnvelope<EntryAdvice>;
      /**
       * With the plain plan: what the chip calendar weighs, solved in the same run after the
       * plan. Null until it arrives, and where none was asked for or none came.
       */
      calendar?: SolvedCalendar | null;
      /** While the plan is shown and its calendar is still being solved. */
      progress?: DeviceProgress;
    }
  | { phase: "refused"; status: string }
  | { phase: "other-capture" }
  | { phase: "unpublished" }
  | { phase: "failed" };

type DevicePlanDone = Extract<DevicePlanPhase, { phase: "done" }>;

/** A finished plan with no count still running beside it. */
function withoutProgress(state: DevicePlanDone): DevicePlanDone {
  return {
    phase: "done",
    envelope: state.envelope,
    ...(state.calendar !== undefined ? { calendar: state.calendar } : {}),
  };
}

/**
 * Whether the device's last run ended without a plan: it failed, refused the selection,
 * found inputs from another capture or found none. The page then stops offering the
 * device as the way to this selection.
 */
export function deviceEndedWithoutPlan(state: DevicePlanPhase): boolean {
  return (
    state.phase === "failed" ||
    state.phase === "refused" ||
    state.phase === "other-capture" ||
    state.phase === "unpublished"
  );
}

export interface DevicePlan {
  /** Whether this selection is one the device can solve from the published inputs. */
  available: boolean;
  state: DevicePlanPhase;
  /** Starts a run; while this selection's run is loading or solving, it starts nothing. */
  run: () => void;
  reset: () => void;
}

/**
 * Whether a press on the page's button solves the selection here: where the device can, but
 * not once a run on it has ended without a plan that the service could still give.
 */
export function computesOnDevice(device: DevicePlan | undefined, service: boolean): boolean {
  return device?.available === true && !(service && deviceEndedWithoutPlan(device.state));
}

/** A worker-shaped solver: the real worker, or a test double answering in process. */
export interface DeviceSolver {
  postMessage(request: DevicePlanRequest): void;
  onmessage: ((event: MessageEvent<DevicePlanReply>) => void) | null;
  /** A worker that could not load or evaluate reports here; the page treats it as failed. */
  onerror?: ((event: unknown) => void) | null;
  terminate(): void;
}

export interface DevicePlanDependencies {
  loadDocument?: () => Promise<LeagueViewEnvelope<DevicePlanDocument>>;
  /**
   * FPL's newest word on every player, applied to the table before it is solved
   * (`livePlayers/liveTable.ts`); null solves the published table as it is. The forwarder's,
   * waited for a few seconds at most, unless a test gives its own.
   */
  readLivePlayers?: () => Promise<FplPlayers | null>;
  /**
   * The capture's longer windows (`horizonFile.ts`), read only for a three- or five-week
   * plan; null where the capture published none. The site's own file unless a test gives one.
   */
  loadHorizon?: (capture: string) => Promise<HorizonInputs | null>;
  createSolver?: () => DeviceSolver;
  now?: () => Date;
  /** Timers, for tests; the page's own otherwise. */
  setTimer?: (callback: () => void, milliseconds: number) => unknown;
  clearTimer?: (handle: unknown) => void;
  /** Where a run leaves its marks and measures, for tests; the page's own otherwise. */
  timeline?: DeviceTimeline;
  /** Whether the page is hidden, for tests; the page's own otherwise. */
  visibility?: PageVisibility;
  /** The watchdog's clock in milliseconds, for tests; the page's own otherwise. */
  clock?: () => number;
}

/** Whether the page is hidden, and a way to hear each time it is hidden or shown. */
export interface PageVisibility {
  hidden(): boolean;
  /** Calls `changed` on each change, until the function it returns is called. */
  listen(changed: () => void): () => void;
}

/**
 * User Timing, as a run writes it. A run marks, as far as it gets, the press, its inputs
 * read, its request posted, the worker ready and the reply (`answer`, `refused` or
 * `failed`, as a watchdog or a worker error also ends it), each mark named for the run
 * (`device:<n>:press`). A run that ends before it posts its request, or that a reset or a
 * new selection ends, has no reply mark. It measures `device:inputs` (press to inputs),
 * `device:load` (posted to ready) and `device:solve` (ready to reply) between its own marks.
 */
export interface DeviceTimeline {
  mark(name: string): void;
  /** A measure from the mark named `start` to the mark named `end`. */
  measure(name: string, start: string, end: string): void;
}

// Module-level, so the hook's callbacks keep one identity from render to render.
function startTimer(callback: () => void, milliseconds: number): unknown {
  return setTimeout(callback, milliseconds);
}

function stopTimer(handle: unknown): void {
  clearTimeout(handle as ReturnType<typeof setTimeout>);
}

// The page's own visibility; where there is no document, a page is never hidden.
const pageVisibility: PageVisibility = {
  hidden: () => globalThis.document?.visibilityState === "hidden",
  listen(changed) {
    const page = globalThis.document;
    if (!page) return () => {};
    page.addEventListener("visibilitychange", changed);
    return () => page.removeEventListener("visibilitychange", changed);
  },
};

function pageClock(): number {
  return performance.now();
}

// The page's own User Timing; a browser without it keeps no marks.
const pageTimeline: DeviceTimeline = {
  mark(name) {
    globalThis.performance?.mark?.(name);
  },
  measure(name, start, end) {
    globalThis.performance?.measure?.(name, start, end);
  },
};

// Runs are numbered across the page, not by a hook's generation, so a page that mounts
// the hook again never names two runs' marks alike.
let runsMarked = 0;

/** A new run's marks and measures. A timeline that throws loses that write, never the run. */
function runTimeline(timeline: DeviceTimeline) {
  const run = ++runsMarked;
  const named = (point: string) => `device:${run}:${point}`;
  const quietly = (write: () => void) => {
    try {
      write();
    } catch {
      // The run goes on unmarked.
    }
  };
  return {
    mark: (point: string) => quietly(() => timeline.mark(named(point))),
    measure: (name: string, from: string, to: string) =>
      quietly(() => timeline.measure(`device:${name}`, named(from), named(to))),
  };
}

/** A watchdog set for a span of the page's visible time, until it is stopped. */
interface Watchdog {
  /** Sets the span to `milliseconds`, in place of what was left of the last one. */
  set(milliseconds: number): void;
  /** Clears the timer and stops listening to the page. */
  stop(): void;
}

/**
 * A watchdog that counts only the time the page is visible. Hidden, its timer is cleared
 * and what is left of the span is kept; shown again, the timer is set for what was left.
 * It listens to the page from its first set until it is stopped.
 */
function visibleWatchdog(
  expire: () => void,
  page: Required<Pick<DevicePlanDependencies, "setTimer" | "clearTimer" | "visibility" | "clock">>,
): Watchdog {
  let left = 0;
  let since = 0;
  let timer: { handle: unknown } | null = null;
  let stopListening: (() => void) | null = null;
  const pause = () => {
    if (timer === null) return;
    page.clearTimer(timer.handle);
    timer = null;
    left -= page.clock() - since;
  };
  const resume = () => {
    if (timer !== null || page.visibility.hidden()) return;
    since = page.clock();
    timer = { handle: page.setTimer(expire, left) };
  };
  const changed = () => (page.visibility.hidden() ? pause() : resume());
  return {
    set(milliseconds) {
      pause();
      left = milliseconds;
      stopListening ??= page.visibility.listen(changed);
      resume();
    },
    stop() {
      pause();
      stopListening?.();
      stopListening = null;
    },
  };
}

function createWorker(): DeviceSolver {
  // The worker's file name is part of what the browser caches; renaming it changes its URL.
  return new Worker(new URL("./deviceSolver.worker.ts", import.meta.url), {
    type: "module",
  }) as unknown as DeviceSolver;
}

export function useDevicePlan(
  squad: EntrySquad,
  request: AdviceRequest,
  dependencies: DevicePlanDependencies = {},
  /** The season's fixture list, which says what the weeks of a chip calendar hold. */
  fixtures: FixturesPayload | null = null,
): DevicePlan {
  const { tree } = useLeague();
  const {
    loadDocument = () => tree.devicePlan(squad.source_snapshot_id),
    readLivePlayers = () => livePlayersWithin(),
    loadHorizon = (capture: string) => loadDeviceHorizon(capture, tree.league.devicePlan),
    createSolver = createWorker,
    now = () => new Date(),
    setTimer = startTimer,
    clearTimer = stopTimer,
    timeline = pageTimeline,
    visibility = pageVisibility,
    clock = pageClock,
  } = dependencies;
  const entry: DevicePlanEntry | null = isDevicePlanEntry(squad.device_plan)
    ? squad.device_plan
    : null;
  const selection = deviceSelection(request, squad);
  const available = entry !== null && squad.source_snapshot_id !== null && selection !== null;
  // The state is keyed by the selection it was asked for: a new selection reads idle
  // without an effect, and a late reply for the old one is ignored by its generation.
  const [held, setHeld] = useState<{ key: string; state: DevicePlanPhase }>({
    key: "",
    state: { phase: "idle" },
  });
  const solver = useRef<DeviceSolver | null>(null);
  const generation = useRef(0);
  // The run a worker is solving now: how to end its wait, and its watchdog.
  const pending = useRef<{
    settle: (reply: DevicePlanReply | null) => void;
    watchdog: Watchdog;
  } | null>(null);
  // The run still loading or solving, by its generation. A run asked for meanwhile starts
  // nothing: it reads no inputs and posts no message. A reset or a new selection moves the
  // generation on, so the run after it starts at once.
  const inFlight = useRef<number | null>(null);
  const requestKey = JSON.stringify([
    squad.source_snapshot_id,
    request.leagueId,
    request.entryId,
    request.season ?? null,
    request.gameweek ?? null,
    squad.entry.entry_id,
    request.strategy,
    request.window,
    request.rivalEntryId ?? null,
    request.top100Weight ?? 0,
    request.carriedValue ?? null,
    request.managersWord ?? false,
    request.chip ?? null,
    request.model ?? "current",
    preferencesKey(request.preferences),
  ]);

  const state: DevicePlanPhase = held.key === requestKey ? held.state : { phase: "idle" };
  const setState = useCallback(
    (next: DevicePlanPhase) => setHeld({ key: requestKey, state: next }),
    [requestKey],
  );
  /** End a solve still running: its worker is terminated and its wait settles empty. */
  const stopSolving = useCallback(() => {
    const running = pending.current;
    if (running === null) return;
    pending.current = null;
    running.watchdog.stop();
    solver.current?.terminate();
    solver.current = null;
    running.settle(null);
  }, []);

  const reset = useCallback(() => {
    generation.current += 1;
    stopSolving();
    setState({ phase: "idle" });
  }, [setState, stopSolving]);

  // The effects below follow the selection and the page's life, not the caller's timers:
  // they read the latest stop through a ref, so timers passed inline do not re-run them.
  const stop = useRef(stopSolving);
  useEffect(() => {
    stop.current = stopSolving;
  }, [stopSolving]);

  // Leaving a selection stops its run, as a reset does: its worker is ended, and a run it
  // leaves loading or solving reads idle, so a return to that selection finds no busy
  // phase that nothing will finish. This is the old selection's cleanup, so it runs before
  // any effect of the new one, and a run started there is not the one stopped.
  useEffect(
    () => () => {
      generation.current += 1;
      stop.current();
      setHeld((last) =>
        last.state.phase === "loading" || last.state.phase === "solving"
          ? { key: last.key, state: { phase: "idle" } }
          : last.state.phase === "done" && last.state.progress
            ? { key: last.key, state: withoutProgress(last.state) }
            : last,
      );
    },
    [requestKey],
  );

  // An unmounted page keeps no worker.
  useEffect(
    () => () => {
      stop.current();
      solver.current?.terminate();
      solver.current = null;
    },
    [],
  );

  const run = useCallback(() => {
    if (!available || entry === null || selection === null) return;
    if (inFlight.current === generation.current) return;
    const run = ++generation.current;
    inFlight.current = run;
    const alive = () => generation.current === run;
    const timing = runTimeline(timeline);
    timing.mark("press");
    recordUsage({ step: "device_solve" });
    setState({ phase: "loading", progress: { step: "inputs", done: 0, total: null } });
    void (async () => {
      let document: DevicePlanDocument;
      // Read beside the table, so waiting for it adds nothing when the table takes as long.
      const live = readLivePlayers().catch(() => null);
      // A longer window's weeks, read beside the table too, and only for such a plan.
      const window = selection.kind === "horizon" ? selection.window : null;
      const weeks =
        window === null || squad.source_snapshot_id === null
          ? null
          : loadHorizon(squad.source_snapshot_id).catch(() => null);
      try {
        const envelope = await loadDocument();
        document = envelope.payload;
      } catch (error) {
        if (alive()) {
          setState({ phase: error instanceof LeagueDataMissing ? "unpublished" : "failed" });
        }
        return;
      }
      if (!alive()) return;
      timing.mark("inputs");
      timing.measure("inputs", "press", "inputs");
      // The inputs are held to the capture on screen exactly as a published plan is.
      if (document.source_snapshot_id !== squad.source_snapshot_id) {
        setState({ phase: "other-capture" });
        return;
      }
      // A longer window solves on the capture's weeks, held to the published table before
      // any newer word changes it: a capture without them, or weeks that are not this
      // table's, leave the plan to the service.
      let horizon: HorizonInputs | null = null;
      if (window !== null) {
        horizon = await weeks;
        if (!alive()) return;
        try {
          if (horizon === null) throw new Error("no longer windows");
          horizonInputs({ ...document, horizon } as DevicePlanDocument, window);
        } catch {
          setState({ phase: "unpublished" });
          return;
        }
      }
      // FPL's newest word on each player since the capture: a newer status under the
      // capture's own availability rule, a newer price. Without it the table is solved as
      // published.
      const word = await live;
      if (!alive()) return;
      let solved = entry;
      try {
        const latest = withLivePlayers(document, entry, word);
        document = latest.document;
        solved = latest.entry;
      } catch {
        // A word this page cannot apply leaves the published table as it is.
      }
      // The weeks take the same word: the first week the table's points, every week its prices.
      if (horizon !== null) {
        document = {
          ...document,
          horizon: horizonOnTable(horizon, document),
        } as DevicePlanDocument;
      }
      // A one-week plan is solved on the value the request names for a kept transfer; a
      // longer window plans its weeks outright and values nothing kept past them.
      if (window === null && request.carriedValue !== undefined) {
        document = withCarriedValue(document, request.carriedValue);
      }
      const chip =
        selection.kind === "chip" || selection.kind === "horizon" ? selection.chip : null;
      // The plain one-week plan also solves what the chip calendar weighs, in the one
      // request and under its one ceiling.
      const query =
        selection.kind === "plain" && !request.preferences
          ? calendarQuery({ ...squad, gameweek: document.gameweek }, fixtures)
          : null;
      const total = STAGES_BEFORE_CALENDAR + (query === null ? 0 : calendarSolves(query));
      setState({ phase: "loading", progress: { step: "solver", done: 1, total } });
      // A worker that cannot be created, load or evaluate answers as a failure, and the
      // next press creates a fresh one rather than reusing a dead worker.
      let worker: DeviceSolver;
      try {
        solver.current ??= createSolver();
        worker = solver.current;
      } catch {
        setState({ phase: "failed" });
        return;
      }
      // Whether the worker said it was ready: only then is there a solve to measure.
      let ready = false;
      const planDone = (answer: DevicePlanAnswer): DevicePlanDone => ({
        phase: "done",
        envelope:
          window === null
            ? deviceAdviceEnvelope(document, squad, answer, now(), tree.league.leagueId)
            : horizonAdviceEnvelope(
                document,
                squad,
                answer as DeviceHorizonAnswer,
                now(),
                tree.league.leagueId,
              ),
        calendar: null,
      });
      // With a chip calendar asked for, the plain plan the worker posts first, shown at once.
      const early: { shown: DevicePlanDone | null } = { shown: null };
      const reply = await new Promise<DevicePlanReply | null>((resolve) => {
        // A worker that never answers is ended: the load gets its allowance, and the
        // solves their ceiling, each with a grace beyond it, counted while the page is visible.
        const watchdog = visibleWatchdog(
          () => {
            if (pending.current?.settle === settle) stopSolving();
          },
          { setTimer, clearTimer, visibility, clock },
        );
        const watch = (seconds: number) =>
          watchdog.set((seconds + DEVICE_REPLY_GRACE_SECONDS) * 1000);
        const settle = (value: DevicePlanReply | null) => {
          if (pending.current?.settle === settle) {
            pending.current.watchdog.stop();
            pending.current = null;
          }
          resolve(value);
        };
        pending.current = { settle, watchdog };
        watch(DEVICE_LOAD_ALLOWANCE_SECONDS);
        worker.onmessage = (event) => {
          if (event.data.id !== run) return;
          if (event.data.kind === "ready") {
            ready = true;
            timing.mark("ready");
            timing.measure("load", "posted", "ready");
            if (pending.current?.settle === settle) watch(deviceCeilingSeconds(window));
            if (alive()) {
              setState({ phase: "solving", progress: { step: "plan", done: 2, total } });
            }
            return;
          }
          if (event.data.kind === "plan") {
            // The plan is on the page from here; the run goes on until its calendar arrives.
            timing.mark("answer");
            if (ready) timing.measure("solve", "ready", "answer");
            early.shown = planDone(event.data.answer);
            if (alive()) {
              setState({
                ...early.shown,
                progress: { step: "calendar", done: STAGES_BEFORE_CALENDAR, total },
              });
            }
            return;
          }
          if (event.data.kind === "fifteen") {
            const { done } = event.data;
            if (alive() && early.shown !== null) {
              setState({
                ...early.shown,
                progress: { step: "calendar", done: STAGES_BEFORE_CALENDAR + done, total },
              });
            }
            return;
          }
          settle(event.data);
        };
        worker.onerror = () => {
          if (!alive() || solver.current !== worker) return;
          worker.terminate();
          solver.current = null;
          settle(null);
        };
        timing.mark("posted");
        try {
          worker.postMessage({
            id: run,
            document,
            entry: solved,
            ...(request.preferences ? { preferences: request.preferences } : {}),
            chip,
            top100Weight:
              selection.kind === "top100" || selection.kind === "horizon" ? selection.weight : 0,
            ...(query !== null ? { calendar: query } : {}),
            ...(window !== null ? { window } : {}),
          });
        } catch {
          settle(null);
        }
      });
      if (!alive()) return;
      const shown = early.shown;
      if (shown !== null) {
        // The plan stands whatever follows it. The calendar comes with this run's own id, so
        // a run a reset or a new selection ended never shows it; a run that fails or is
        // stopped after its plan keeps the plan and has no calendar.
        if (reply?.kind === "calendar") {
          timing.mark("calendar");
          timing.measure("calendar", "answer", "calendar");
          if (reply.fifteens !== null && query !== null) {
            const calendar = { table: document, query, fifteens: reply.fifteens };
            setState({ ...shown, calendar });
            return;
          }
        }
        // The run ended without its calendar: the plan stays, and nothing is still counting.
        setState(shown);
        return;
      }
      const ending =
        reply === null ||
        reply.kind === "ready" ||
        reply.kind === "plan" ||
        reply.kind === "fifteen" ||
        reply.kind === "calendar"
          ? "failed"
          : reply.kind;
      timing.mark(ending);
      if (ready) timing.measure("solve", "ready", ending);
      if (reply === null || ending === "failed") {
        setState({ phase: "failed" });
      } else if (reply.kind === "refused") {
        setState({ phase: "refused", status: reply.status });
      } else if (reply.kind === "answer") {
        setState(planDone(reply.answer));
      }
    })().finally(() => {
      if (inFlight.current === run) inFlight.current = null;
    });
  }, [
    available,
    request.preferences,
    entry,
    selection,
    loadDocument,
    readLivePlayers,
    loadHorizon,
    createSolver,
    now,
    setState,
    squad,
    fixtures,
    setTimer,
    clearTimer,
    timeline,
    visibility,
    clock,
    stopSolving,
    tree.league.leagueId,
  ]);

  return { available, state, run, reset };
}
