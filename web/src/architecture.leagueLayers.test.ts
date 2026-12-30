/// <reference types="node" />
// @vitest-environment node
/**
 * The league feature's folders stand in one order, and every import goes down it.
 *
 * `features/league/` holds most of the site. Its folders are the modules inside it, and
 * `LAYERS` names every one of them from the top to the bottom, the feature's own top-level
 * files included (`"."`). A production module may import from its own folder and from any
 * folder below it. An import of a folder above it is an upward import, whatever its kind:
 * a type-only import, a value import and a lazy `import()` all say the lower folder needs
 * the higher one, so all three count, as they do between features. So does what is not
 * code: a stylesheet or a document a module imports, and a worker it starts by its file.
 *
 * There is no upward import, and the test holds that at none: one that appears fails here,
 * so the module is moved to where its readers are, or what it reads is moved below it. A
 * new folder fails the first test until it is given a place in the order.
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
  // The pages that stand on everything else.
  "players", // Oyuncular: every player of the capture's table
  "xray", // Lig Röntgeni: the league's squads read together
  "llmopt", // DecisionOPT: the member's own rules and the plans solved under them
  "pages", // the league's and the member's pages, and the gates in front of them
  // What those pages are built from.
  "history", // the played weeks' review and the season report
  "halfTime", // the half-time report and its posters
  "chips", // the chip calendar and the chip finder
  "live", // LIVE's parts and the member's live score
  "forwarded", // a league the site does not publish, read as a league tree
  "race", // the league race card
  "identity", // who the visitor is in which league
  "device", // the plan solved on the visitor's own device
  "components", // drawing parts more than one page shares
  // What they read.
  "livePlayers", // FPL's newest word on the players, laid over the capture's table
  "forwarder", // the forwarder's client and the documents it answers with
  "entryState", // an entry's state rebuilt from its own season
  "advice", // the advice a member selects, asks for and is answered with
  ROOT, // the league's context, loaders, read hooks and checks
  "types", // the vocabulary every folder shares: the contract's shapes and checks, the member's choices and how they are spelled
] as const;

const FILES = (readdirSync(SRC, { recursive: true }) as string[]).map((name) =>
  name.replace(/\\/g, "/"),
);
const SOURCES = FILES.filter((name) => /\.tsx?$/.test(name) && !name.endsWith(".d.ts"));

const isProduction = (path: string): boolean =>
  !/\.(test|spec)\.tsx?$/.test(path) && !/(^|\/)(test|testSupport|__tests__)\//.test(path);

const PRODUCTION = SOURCES.filter((path) => path.startsWith(LEAGUE) && isProduction(path));
/** Every file an import can name: modules, and the stylesheets and documents beside them. */
const KNOWN = new Set(FILES);

/**
 * Every file a module names: imports, re-exports, `import()`, `import("x").T`, and the file
 * of a `new URL("x", import.meta.url)`, which is how a worker is started.
 */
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
    } else if (
      ts.isNewExpression(node) &&
      ts.isIdentifier(node.expression) &&
      node.expression.text === "URL" &&
      node.arguments?.length === 2
    ) {
      add(node.arguments[0]);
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
    // The reader sees the downward imports the order allows, so the empty list below is a
    // finding and not a reader that found no edges at all.
    const pairs = new Set(EDGES.map(({ fromFolder, toFolder }) => `${fromFolder} -> ${toFolder}`));
    expect(pairs).toContain("pages -> advice");
    expect(pairs).toContain("llmopt -> advice");
    expect(pairs).toContain(`advice -> ${ROOT}`);
    // A stylesheet and a worker's file are read as imports too.
    expect(EDGES.map(({ to }) => to)).toContain("live/LivePage.module.css");
    expect(specifiers(`${LEAGUE}device/adviceClient.ts`)).toContain("./deviceSolver.worker.ts");
    expect(EDGES.filter((edge) => !isUpward(edge)).length).toBeGreaterThan(500);
  });

  it("has no upward import", () => {
    const upward = EDGES.filter(isUpward).map(({ from, to }) => `${from} -> ${to}`);
    expect([...new Set(upward)].sort()).toEqual([]);
  });
});
