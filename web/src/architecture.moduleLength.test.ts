/// <reference types="node" />
// @vitest-environment node
/**
 * No production module is longer than `LIMIT` lines, beyond the ones listed.
 *
 * A module that long holds more than one thing, and whoever reads it has to hold all of
 * them. Every production module (anything that is not a test, `test/` or `testSupport/`)
 * is counted by its lines. A module over the limit fails unless `LONG` names it.
 *
 * `LONG` holds the modules that are over the limit today, each with a ceiling: its length
 * when it was listed, rounded up to the next hundred. A listed module may not pass its
 * ceiling, so what is long stops growing and what is added goes beside it. A listed module
 * that is back under the limit fails until its line is struck, so the list only shrinks.
 * No line is added.
 */
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL(".", import.meta.url));

/** The most lines a production module holds. */
const LIMIT = 600;

/** The modules over the limit today, each with the length it may not pass. */
const LONG: Record<string, number> = {
  "data/usageBehaviour.ts": 800,
  "features/league/advice/adviceClient.ts": 700,
  "features/league/advice/adviceSelection.ts": 800,
  "features/league/device/adviceClient.ts": 700,
  "features/league/device/useDevicePlan.ts": 700,
  "features/league/forwarder/documents.ts": 700,
  "features/league/live/liveMotion.ts": 700,
  "features/league/live/useMemberLiveScore.ts": 700,
  "features/league/llmopt/LLMOptPage.tsx": 1400,
  "features/league/llmopt/RuleEditor.tsx": 800,
  "features/league/pages/LeagueMemberView.tsx": 800,
  "features/league/types/index.ts": 800,
  "fixtures/league.ts": 900,
};

const isProduction = (path: string): boolean =>
  !/\.(test|spec)\.tsx?$/.test(path) && !/(^|\/)(test|testSupport|__tests__)\//.test(path);

const LINES = new Map<string, number>(
  (readdirSync(SRC, { recursive: true }) as string[])
    .map((name) => name.replace(/\\/g, "/"))
    .filter((name) => /\.tsx?$/.test(name) && !name.endsWith(".d.ts") && isProduction(name))
    .map((name) => [name, readFileSync(`${SRC}${name}`, "utf8").split("\n").length - 1]),
);

describe("production module length", () => {
  it("counts the modules", () => {
    // The count is of real files, so the empty lists below are findings.
    expect(LINES.size).toBeGreaterThan(400);
    expect(LINES.get("features/league/llmopt/LLMOptPage.tsx")).toBeGreaterThan(LIMIT);
  });

  it("has no module over the limit beyond the listed ones", () => {
    const over = [...LINES].filter(([name, lines]) => lines > LIMIT && !(name in LONG));
    expect(over.map(([name, lines]) => `${name}: ${lines}`)).toEqual([]);
  });

  it("lists no module that is back under the limit, or gone", () => {
    const short = Object.keys(LONG).filter((name) => (LINES.get(name) ?? 0) <= LIMIT);
    expect(short).toEqual([]);
  });

  it("lets no listed module pass its ceiling", () => {
    const grown = Object.entries(LONG).filter(([name, ceiling]) => LINES.get(name)! > ceiling);
    expect(grown.map(([name, ceiling]) => `${name}: ${LINES.get(name)} > ${ceiling}`)).toEqual([]);
  });
});
