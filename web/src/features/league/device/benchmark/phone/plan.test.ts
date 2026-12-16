/** The phone reading's page: the order it runs in, and what it repeats. */
import { describe, expect, it } from "vitest";

import { nextRun, settledCells, voidReason, type PhoneAttempt, type PhoneCells } from "./plan";
import { attemptKey, saved } from "./store";

const cells = {
  cells: [{ cell: "one" }, { cell: "two" }],
  settings: { attempts: 2, clock_slack_seconds: 1 },
} as unknown as PhoneCells;

const attempt = (cell: string, number: number, rest: Partial<PhoneAttempt> = {}) => ({
  cell,
  attempt: number,
  started_at: "2026-12-16T09:00:00Z",
  ...rest,
});
const reported = { reported_at: "2026-12-16T09:00:20Z", void: null };

describe("the phone reading's page", () => {
  it("runs the cells in their declared order, one attempt each", () => {
    expect(nextRun(cells, [])).toEqual({ index: 0, attempt: 0 });
    const first = attempt("one", 0, reported);
    expect(nextRun(cells, [first])).toEqual({ index: 1, attempt: 0 });
    expect(nextRun(cells, [first, attempt("two", 0, reported)])).toBeNull();
    expect(settledCells([first])).toBe(1);
  });

  it("repeats an attempt that was void or never reported, and no other", () => {
    const hidden = attempt("one", 0, { ...reported, void: "hidden" });
    const lost = attempt("one", 0);
    for (const again of [hidden, lost])
      expect(nextRun(cells, [again])).toEqual({ index: 0, attempt: 1 });
    // A slow or wrong run settles its cell: the page never looks at what it found.
    const slow = attempt("one", 0, { ...reported, elapsed_seconds: 130 });
    expect(nextRun(cells, [slow])).toEqual({ index: 1, attempt: 0 });
    // After the last attempt the cell stays open and the next one runs.
    expect(nextRun(cells, [hidden, attempt("one", 1)])).toEqual({ index: 1, attempt: 0 });
  });

  it("voids a run the page was hidden in, or whose two clocks disagree", () => {
    const run = { hidden: false, elapsed_seconds: 20, clock_seconds: 20.4 };
    expect(voidReason(run, cells.settings)).toBeNull();
    expect(voidReason({ ...run, hidden: true }, cells.settings)).toBe("hidden");
    expect(voidReason({ ...run, clock_seconds: 21.5 }, cells.settings)).toBe("clock");
    expect(voidReason({ ...run, clock_seconds: 18.5 }, cells.settings)).toBe("clock");
  });

  it("stores every attempt under its own name and tries a failed write again", async () => {
    expect(attemptKey(attempt("one", 1))).toBe("one-a1");
    let calls = 0;
    const write = async () => {
      calls += 1;
      if (calls < 3) throw new Error("no signal");
    };
    await saved(write, [0, 0, 0]);
    expect(calls).toBe(3);
    await expect(saved(() => Promise.reject(new Error("gone")), [0])).rejects.toThrow("gone");
  });
});
