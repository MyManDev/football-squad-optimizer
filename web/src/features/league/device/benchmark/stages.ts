/**
 * Opt-in stage-split diagnostics for the plain horizon. The app never imports this file.
 *
 * `solveHorizon` makes four horizon solves (the primary, then the captain, starter and
 * squad rank sums) and then small lineup solves for the published rows. A declared
 * reading runs those same calls in one of three ways:
 *
 * - "A": HiGHS's legacy one-shot `solve` over the LP text, exactly as the product calls it;
 * - "B0": the persistent Model API of the same wasm, the same LP text and the same options,
 *   with no start, so that a change between A and B can be attributed;
 * - "B": as B0, with a complete feasible start for each horizon stage: the hold plan for
 *   the primary, and the previous stage's proven solution for each tie-break stage.
 *
 * Every call is timed. The persistent arms also read HiGHS's own counters after the run
 * and the times of its improving solutions. Nothing here changes a row, a bound or an
 * option the product sets, apart from the declared `random_seed`.
 */
import type { Highs, OptionValue } from "highs";

import { horizonProblem, type HorizonBudget } from "../lp/horizon";
import type { LpSolver, Solution } from "../lp/problem";
import { withinCeiling } from "../solve/ceiling";
import { inSolverOrder } from "../solve/week";
import { holdStart } from "./holdStart";
import { horizonReply, type HorizonRequest } from "./horizonRequest";
import { horizonTiers } from "./reference";

export type StageArm = "A" | "B0" | "B";

/** The calls `solveHorizon` makes, in order; every later call is a publication lineup. */
export const HORIZON_STAGES = ["primary", "captain", "starter", "squad"] as const;

export interface StageRecord {
  call: number;
  stage: (typeof HORIZON_STAGES)[number] | "publication";
  status: string;
  objective: number | null;
  /** Wall seconds around the whole call: model read, run and solution extraction. */
  seconds: number;
  time_limit: number | null;
  columns: number | null;
  rows: number | null;
  /** HiGHS's counters after the run; persistent arms only. */
  nodes: number | null;
  lp_iterations: number | null;
  dual_bound: number | null;
  gap: number | null;
  run_seconds: number | null;
  /** Improving solutions reported during the run; persistent arms only. */
  incumbents: number | null;
  first_incumbent_seconds: number | null;
  first_incumbent_objective: number | null;
  last_incumbent_seconds: number | null;
  /** Arm B: the start given, its objective under this call's objective, and its use. */
  start_given: boolean;
  start_objective: number | null;
  start_accepted: boolean | null;
}

/** The legacy wrapper's status text for HiGHS's model status codes. */
const STATUS_TEXT: Record<number, string> = {
  0: "Not Set",
  1: "Load error",
  2: "Model error",
  3: "Presolve error",
  4: "Solve error",
  5: "Postsolve error",
  6: "Empty",
  7: "Optimal",
  8: "Infeasible",
  9: "Primal infeasible or unbounded",
  10: "Unbounded",
  11: "Bound on objective reached",
  12: "Target for objective reached",
  13: "Time limit reached",
  14: "Iteration limit reached",
  15: "Unknown",
  16: "Solution limit reached",
  17: "Interrupted",
};

/** Native output, routed to the call that is running; the loader's `print` feeds it. */
export class LogSink {
  private current: string[] | null = null;
  readonly calls: string[][] = [];

  readonly write = (message: string) => {
    this.current?.push(message);
  };

  begin() {
    this.current = [];
    this.calls.push(this.current);
  }

  end() {
    this.current = null;
  }
}

export interface StageSolverOptions {
  arm: StageArm;
  seed: number;
  /** Arm B only: the complete start of the primary, by column name. */
  primaryStart?: ReadonlyMap<string, number>;
  /** Overrides `output_flag` on every call; the product's EXACT leaves it false. */
  outputFlag?: boolean;
  sink?: LogSink;
  now?: () => number;
}

export interface StageSolver {
  solver: LpSolver;
  records: StageRecord[];
  /** The rounded solution of each horizon stage, by column name, in call order. */
  solutions: Map<string, number>[];
}

const finite = (value: unknown): number | null =>
  typeof value === "bigint"
    ? Number(value)
    : typeof value === "number" && Number.isFinite(value)
      ? value
      : null;

function infoValue(model: { info: { get(name: string): number | bigint } }, name: string) {
  try {
    return finite(model.info.get(name));
  } catch {
    return null;
  }
}

function rounded(columns: Solution["Columns"]): Map<string, number> {
  return new Map(Object.entries(columns).map(([name, value]) => [name, Math.round(value.Primal)]));
}

/** One of the three arms as the `LpSolver` `solveHorizon` takes, recording every call. */
export function stageSolver(highs: Highs, options: StageSolverOptions): StageSolver {
  const now = options.now ?? (() => performance.now());
  const records: StageRecord[] = [];
  const solutions: Map<string, number>[] = [];
  const callbackType = highs.constants.callbackType;

  function persistent(
    text: string,
    settings: Record<string, OptionValue>,
    start: ReadonlyMap<string, number> | undefined,
    record: StageRecord,
  ): Solution {
    const model = highs.createModel();
    try {
      // The legacy wrapper reads the model before it applies the options; so does this.
      model.readModel({ format: "lp", data: text });
      model.options.set(settings);
      const { numCols, numRows } = model.getDimensions();
      record.columns = numCols;
      record.rows = numRows;
      const names = Array.from({ length: numCols }, (_, index) => model.getColName(index));
      let startValues: Float64Array | null = null;
      if (start) {
        startValues = Float64Array.from(names, (name) => {
          const value = start.get(name);
          if (value === undefined) throw new Error(`The start has no value for ${name}`);
          return value;
        });
        model.setSolution({ colValue: startValues });
        record.start_given = true;
      }
      const improving: Array<[number, number]> = [];
      const result = model.run({
        [callbackType.mipImprovingSolution](event) {
          improving.push([
            finite(event.data.running_time) ?? NaN,
            finite(event.data.objective_function_value) ?? NaN,
          ]);
          return undefined;
        },
      });
      const status = STATUS_TEXT[result.modelStatus] ?? "Unknown";
      const solution = model.getSolution();
      const Columns: Solution["Columns"] = {};
      names.forEach((name, index) => {
        Columns[name] = { Primal: solution.colValue[index]! };
      });
      record.nodes = infoValue(model, "mip_node_count");
      record.lp_iterations = infoValue(model, "simplex_iteration_count");
      record.dual_bound = infoValue(model, "mip_dual_bound");
      record.gap = infoValue(model, "mip_gap");
      record.run_seconds = finite(model.getRunTime());
      record.incumbents = improving.length;
      record.first_incumbent_seconds = improving[0]?.[0] ?? null;
      record.first_incumbent_objective = improving[0]?.[1] ?? null;
      record.last_incumbent_seconds = improving.at(-1)?.[0] ?? null;
      if (startValues) {
        const { colCost, offset } = model.getLp();
        let objective = offset;
        for (let index = 0; index < startValues.length; index += 1)
          objective += colCost[index]! * startValues[index]!;
        record.start_objective = objective;
        // HiGHS reports an accepted start as its first incumbent.
        record.start_accepted = improving.length > 0 && improving[0]![1] === objective;
      }
      return { Status: status, ObjectiveValue: model.getObjectiveValue(), Columns };
    } finally {
      model.dispose();
    }
  }

  const solver: LpSolver = {
    solve(problem, settings) {
      const call = records.length;
      const stage: StageRecord["stage"] =
        call < HORIZON_STAGES.length ? HORIZON_STAGES[call]! : "publication";
      const merged: Record<string, OptionValue> = {
        ...(settings as Record<string, OptionValue>),
        random_seed: options.seed,
        ...(options.outputFlag === undefined ? {} : { output_flag: options.outputFlag }),
      };
      const record: StageRecord = {
        call,
        stage,
        status: "Not Set",
        objective: null,
        seconds: 0,
        time_limit: typeof merged.time_limit === "number" ? merged.time_limit : null,
        columns: null,
        rows: null,
        nodes: null,
        lp_iterations: null,
        dual_bound: null,
        gap: null,
        run_seconds: null,
        incumbents: null,
        first_incumbent_seconds: null,
        first_incumbent_objective: null,
        last_incumbent_seconds: null,
        start_given: false,
        start_objective: null,
        start_accepted: null,
      };
      records.push(record);
      const start =
        options.arm !== "B" || stage === "publication"
          ? undefined
          : call === 0
            ? options.primaryStart
            : solutions[call - 1];
      if (options.arm === "B" && stage !== "publication" && !start)
        throw new Error(`Arm B has no start for the ${stage} stage`);
      options.sink?.begin();
      const started = now();
      let solution: Solution;
      try {
        solution =
          options.arm === "A"
            ? (highs.solve(problem, merged as Parameters<Highs["solve"]>[1]) as Solution)
            : persistent(problem, merged, start, record);
      } finally {
        record.seconds = (now() - started) / 1000;
        options.sink?.end();
      }
      record.status = solution.Status;
      record.objective = finite(solution.ObjectiveValue);
      if (stage !== "publication") solutions.push(rounded(solution.Columns));
      return solution;
    },
  };
  return { solver, records, solutions };
}

/** One declared run of the plain horizon under one arm and seed. */
export interface StagesCommand {
  kind: "stages";
  request: HorizonRequest;
  arm: StageArm;
  seed: number;
  cap_seconds: number;
  output_flag?: boolean;
  /** The budget rows of the reading that declares them; absent is the plain model. */
  budget?: HorizonBudget;
}

/**
 * The run itself, as the stage worker and the Node reference both make it: arm B's start
 * is built first and timed apart, then `horizonReply` runs inside the declared cap.
 */
export function runStages(highs: Highs, sink: LogSink, command: Omit<StagesCommand, "kind">) {
  const { request, arm, seed, cap_seconds, output_flag, budget = "plain" } = command;
  const started = performance.now();
  sink.calls.length = 0;
  let primaryStart: Map<string, number> | undefined;
  if (arm === "B") {
    const document = inSolverOrder(request.document);
    primaryStart = holdStart(
      document,
      request.entry,
      request.window,
      horizonProblem(document, request.entry, request.window, "reduced", budget),
    );
  }
  const startSeconds = (performance.now() - started) / 1000;
  const stages = stageSolver(highs, { arm, seed, primaryStart, outputFlag: output_flag, sink });
  const reply = horizonReply(withinCeiling(stages.solver, cap_seconds), request, budget);
  return {
    reply,
    tiers: reply.kind === "answer" ? horizonTiers(request, reply.answer) : null,
    records: stages.records,
    start_seconds: startSeconds,
    worker_seconds: (performance.now() - started) / 1000,
    logs: output_flag ? sink.calls.map((lines) => [...lines]) : null,
  };
}
