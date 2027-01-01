import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const BUILT = fileURLToPath(new URL("../dist/_headers", import.meta.url));
const SOURCE = fileURLToPath(new URL("../public/_headers", import.meta.url));

/** The word public/_headers carries where a build writes its compute origin (vite/sitePolicy.ts). */
const ORIGIN_WORD = "{advice-api-origin}";

/** The rule of a headers file that lists the hosts a page may send to. */
function sendRule(file: string): string {
  const rules = readFileSync(file, "utf-8")
    .split(/\r?\n/)
    .filter((line) => !line.trim().startsWith("#"));
  return rules.find((line) => line.includes("connect-src"))?.trim() ?? "";
}

/**
 * Whether the build under test names a compute origin; null when there is no build yet. A
 * build without one drops the word from the rule, and a build with one writes the origin in
 * its place, so the built rule differs from the word-less one only in the second case.
 */
export function builtWithAdviceOrigin(
  built: string = BUILT,
  source: string = SOURCE,
): boolean | null {
  if (!existsSync(built)) return null;
  return sendRule(built) !== sendRule(source).replace(` ${ORIGIN_WORD}`, "");
}

/**
 * The specs read VITE_ADVICE_API_ORIGIN from this process and the pages have it from the
 * build, and the two need not agree: a dist/ left by a build with the variable, run from a
 * shell without it, failed specs that have nothing wrong with them (14 on 8 Nov). One
 * sentence about the build says more than those do.
 */
export function refuseMismatchedBuild(
  origin: string | undefined = process.env.VITE_ADVICE_API_ORIGIN,
): void {
  const built = builtWithAdviceOrigin();
  if (built === null || built === Boolean(origin)) return;
  throw new Error(
    built
      ? "dist/ was built with VITE_ADVICE_API_ORIGIN and this run does not set it. Run `npm run build` in this shell, or set the variable to the same origin."
      : "This run sets VITE_ADVICE_API_ORIGIN and dist/ was built without it. Run `npm run build` in this shell, or unset the variable.",
  );
}
