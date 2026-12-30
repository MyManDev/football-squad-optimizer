/// <reference types="node" />
// @vitest-environment node
/**
 * The league feature's folders stand in one order, and an import goes down it.
 *
 * `features/league/` holds most of the site. Its folders are the modules inside it, and
 * `LAYERS` names every one of them from the top to the bottom, the feature's own top-level
 * files included (`"."`). A production module may import from its own folder and from any
 * folder below it. An import of a folder above it is an upward import, whatever its kind:
 * a type-only import, a value import and a lazy `import()` all say the lower folder needs
 * the higher one, so all three count, as they do between features.
 *
 * The order is the one with the fewest upward imports in the tree it was first read from
 * (35 of 704). Those are listed in `KNOWN_UPWARD`, one line for each pair of files, and the
 * list is held exactly:
 *
 * - a new upward import fails here, so it is moved or its target is, not added to the list;
 * - an upward import that is removed fails here too, until its line is struck, so the list
 *   only gets shorter and says what is left to do.
 *
 * A new folder fails the first test until it is given a place in the order.
 */
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { posix } from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL(".", import.meta.url));
const LEAGUE = "features/league/";

/** The feature's own top-level files: the league's context, loaders, reads and shapes. */
const ROOT = ".";

/** Every folder of the league feature, from the top of the order to the bottom. */
const LAYERS = [
  "players",
  "xray",
  "llmopt",
  "pages",
  "history",
  "halfTime",
  "chips",
  "live",
  "forwarded",
  "race",
  "identity",
  "device",
  "components",
  "livePlayers",
  "forwarder",
  "entryState",
  "advice",
  ROOT,
  "types",
] as const;

/**
 * The upward imports that exist today, as `from -> to` under `features/league/`. A line
 * leaves this list when its import is gone; no line is added.
 */
const KNOWN_UPWARD = [
  "advice/AdviceRequestPanel.tsx -> device/DeviceProgressPanel.tsx",
  "advice/AdviceRequestPanel.tsx -> device/useDevicePlan.ts",
  "advice/adviceClient.ts -> device/priorityWitness.ts",
  "chips/ChipFinderPage.tsx -> pages/fplId.ts",
  "components/ScoreboardCard.tsx -> pages/playedBoard.ts",
  "data.ts -> advice/chipChoice.ts",
  "data.ts -> advice/top100.ts",
  "data.ts -> device/types.ts",
  "entryState/rules.ts -> device/types.ts",
  "forwarded/ForwardedLeagueGate.tsx -> pages/LeagueEntryPage.tsx",
  "forwarded/ForwardedLeaguePage.tsx -> pages/usePlayedBoard.ts",
  "forwarded/ForwardedLeagueStep.tsx -> pages/MemberGate.tsx",
  "forwarded/ForwardedMemberGate.tsx -> pages/MemberGate.tsx",
  "forwarded/ForwardedMemberGate.tsx -> pages/MemberPageSkeleton.tsx",
  "forwarded/forwardedScoreboard.ts -> history/historyData.ts",
  "forwarded/memberSquad.ts -> live/memberLineup.ts",
  "live/LivePage.tsx -> pages/MemberTopBar.tsx",
  "live/LivePage.tsx -> pages/memberWeekPolicy.ts",
  "live/liveMotion.ts -> pages/boardMotion.ts",
  "livePlayers/liveTable.ts -> device/strategies/top100.ts",
  "livePlayers/liveTable.ts -> device/types.ts",
  "livePlayers/usePlayerTable.ts -> device/types.ts",
  "livePlayers/usePlayerTable.ts -> forwarded/useForwardedReads.ts",
  "prefetch.ts -> history/historyData.ts",
  "queries.ts -> advice/adviceSelection.ts",
  "race/leagueRace.ts -> pages/playedBoard.ts",
  "types/index.ts -> advice/decisionPreferences.ts",
  "types/index.ts -> advice/informationFacts.ts",
  "types/index.ts -> advice/officialInjuryFacts.ts",
  "types/index.ts -> advice/preferenceBundle.ts",
  "types/index.ts -> advice/top100.ts",
  "types/index.ts -> device/types.ts",
  "useLeagueReads.ts -> advice/adviceClient.ts",
  "useLeagueReads.ts -> history/historyData.ts",
];

const SOURCES = (readdirSync(SRC, { recursive: true }) as string[])
  .map((name) => name.replace(/\\/g, "/"))
  .filter((name) => /\.tsx?$/.test(name) && !name.endsWith(".d.ts"));

const isProduction = (path: string): boolean =>
  !/\.(test|spec)\.tsx?$/.test(path) && !/(^|\/)(test|testSupport|__tests__)\//.test(path);

const PRODUCTION = SOURCES.filter((path) => path.startsWith(LEAGUE) && isProduction(path));
const KNOWN = new Set(SOURCES);

/** Every module specifier a file names: imports, re-exports, `import()` and `import("x").T`. */
function specifiers(path: string): string[] {
  const source = ts.createSourceFile(
    path,
    readFileSync(`${SRC}${path}`, "utf8"),
    ts.ScriptTarget.Latest,
    true,
    path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const found: string[] = [];
  const add = (literal: ts.Node | undefined): void => {
    if (literal !== undefined && ts.isStringLiteralLike(literal)) found.push(literal.text);
  };
  const visit = (node: ts.Node): void => {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      add(node.moduleSpecifier);
    } else if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
      add(node.arguments[0]);
    } else if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument)) {
      add(node.argument.literal);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

/** The folder a league module is in: its first directory, or `"."` for a top-level file. */
function folderOf(path: string): string {
  const inside = path.slice(LEAGUE.length);
  const slash = inside.indexOf("/");
  return slash < 0 ? ROOT : inside.slice(0, slash);
}

interface FolderEdge {
  from: string;
  to: string;
  fromFolder: string;
  toFolder: string;
}

const EDGES: FolderEdge[] = [];

for (const file of PRODUCTION) {
  for (const specifier of specifiers(file)) {
    if (!specifier.startsWith(".")) continue;
    const base = posix.normalize(posix.join(posix.dirname(file), specifier.replace(/\?.*$/, "")));
    const target = [
      base,
      `${base}.ts`,
      `${base}.tsx`,
      `${base}/index.ts`,
      `${base}/index.tsx`,
    ].find((candidate) => KNOWN.has(candidate));
    if (target === undefined || !target.startsWith(LEAGUE)) continue;
    const fromFolder = folderOf(file);
    const toFolder = folderOf(target);
    if (fromFolder === toFolder) continue;
    EDGES.push({
      from: file.slice(LEAGUE.length),
      to: target.slice(LEAGUE.length),
      fromFolder,
      toFolder,
    });
  }
}

const PLACE = new Map<string, number>(LAYERS.map((folder, index) => [folder, index]));

/** An import is upward when the importing folder stands below the folder it imports. */
const isUpward = ({ fromFolder, toFolder }: FolderEdge): boolean =>
  PLACE.get(fromFolder)! > PLACE.get(toFolder)!;

describe("league feature folder order", () => {
  it("gives every folder of the feature one place in the order", () => {
    expect(new Set(LAYERS).size).toBe(LAYERS.length);
    expect([...new Set(PRODUCTION.map(folderOf))].sort()).toEqual([...LAYERS].sort());
  });

  it("reads the imports between the folders", () => {
    // The reader sees the downward imports the order allows, so the list below is what is
    // left over and not a reader that found no edges at all.
    const pairs = new Set(EDGES.map(({ fromFolder, toFolder }) => `${fromFolder} -> ${toFolder}`));
    expect(pairs).toContain("pages -> advice");
    expect(pairs).toContain("llmopt -> advice");
    expect(pairs).toContain(`advice -> ${ROOT}`);
    expect(EDGES.filter((edge) => !isUpward(edge)).length).toBeGreaterThan(500);
  });

  it("has no upward import beyond the listed ones, and lists none that is gone", () => {
    const upward = [...new Set(EDGES.filter(isUpward).map(({ from, to }) => `${from} -> ${to}`))];
    expect(upward.sort()).toEqual([...KNOWN_UPWARD].sort());
  });
});
