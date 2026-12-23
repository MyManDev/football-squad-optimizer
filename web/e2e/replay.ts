/**
 * A replay set (`scripts/record-replay.mjs`): every document the site read while a visitor
 * walked every page of a few real leagues on the live site, with every manager's and team's
 * name and every league's and team's number made up before it was written. The specs that
 * need whole leagues read it in place of hand-written mocks, with the page's clock at the
 * moment it was recorded, so each page draws what it drew then.
 *
 * Nothing leaves the page: a forwarder read or a published file the set holds is answered
 * from it, a members' seasons read the set holds in other groupings is answered from the
 * rows it holds, a week's live document the set holds only inside that week's activity view
 * is answered from the view, a week's squads read is answered from the members' bundles the
 * set holds, and anything else is answered as the forwarder and the static host answer what
 * they do not have, and is listed in `missed`: a spec that ends with a miss tells the site
 * has started reading something the set does not hold, and the set is recorded again.
 */

import { readFileSync } from "node:fs";

import type { Page, Route } from "@playwright/test";

import type { FplEntryBundle } from "../src/features/league/forwarder/documents";
import { bundleGameweek } from "../src/features/league/forwarder/squadReads";
import type { Language } from "../src/i18n/messages";

interface ReplayDocument {
  status: number;
  contentType: string;
  marked: boolean;
  body: string;
}

export interface ReplayScenario {
  name: string;
  /** The made-up number the league is entered by. */
  league: number;
  /**
   * The member the walk said it was: its made-up number, and the names its button in the
   * picker shows (null where the league has none for it). Absent where the league had no
   * member to pick.
   */
  member?: number;
  manager?: string | null;
  team?: string | null;
}

export interface ReplaySet {
  recorded_at: string;
  scenarios: ReplayScenario[];
  documents: Record<string, ReplayDocument>;
}

/** The set recorded on `name`'s date, under `e2e/replay/`. */
export function readReplay(name: string): ReplaySet {
  return JSON.parse(readFileSync(new URL(`./replay/${name}.json`, import.meta.url), "utf8"));
}

export function scenario(set: ReplaySet, name: string): ReplayScenario {
  const found = set.scenarios.find((candidate) => candidate.name === name);
  if (found === undefined) throw new Error(`The replay set holds no scenario named ${name}.`);
  return found;
}

const MARK = { "x-squadopt-fpl": "1" };

/**
 * Views the forwarder gained after a set was recorded. A set recorded before one answers it as
 * the forwarder then did, with its marked 404, so the page falls back to the view it had, as it
 * does in production until the Worker is deployed.
 */
const LATER_VIEWS: readonly { key: RegExp; since: string; detail: string }[] = [
  {
    key: /^\/api\/v1\/fpl\/live\/\d+\?view=matches$/,
    since: "2026-12-23T00:00:00Z",
    detail: "a live week takes only the optional view=activity query",
  },
];

/** The refusal a view the set predates got from the forwarder of its day, or null. */
function laterView(set: ReplaySet, key: string): { detail: string } | null {
  const view = LATER_VIEWS.find(
    (candidate) =>
      candidate.key.test(key) && Date.parse(set.recorded_at) < Date.parse(candidate.since),
  );
  return view === undefined ? null : { detail: view.detail };
}

/** Every member's season row the set holds, from whichever grouping it was read in. */
function seasonRows(set: ReplaySet): Map<number, unknown> {
  const rows = new Map<number, unknown>();
  for (const [key, document] of Object.entries(set.documents)) {
    if (!key.startsWith("/api/v1/fpl/seasons?") || document.status !== 200) continue;
    const parsed = JSON.parse(document.body) as { seasons?: { entry: number }[] };
    for (const row of parsed.seasons ?? []) rows.set(row.entry, row);
  }
  return rows;
}

/**
 * A week's live document where the set holds only that week's activity view, or its matches
 * view. The Worker builds each view around the same document (its `week`), from the same
 * reads, so this is what
 * the Worker answered at that moment. Pages share the week's points: the member page keeps
 * the view's `week` for the others, so whether one of them reads the plain document itself
 * depends on how long the walk took to reach it.
 */
function liveWeekFromActivity(set: ReplaySet, key: string): ReplayDocument | undefined {
  if (!/^\/api\/v1\/fpl\/live\/\d+$/.test(key)) return undefined;
  const view = set.documents[`${key}?view=activity`] ?? set.documents[`${key}?view=matches`];
  if (view === undefined || view.status !== 200) return undefined;
  const { week } = JSON.parse(view.body) as { week?: unknown };
  return week === undefined ? undefined : { ...view, body: JSON.stringify(week) };
}

/**
 * A week's squads as the forwarder's squads route answers them (`fpl_week_squads_v1`), from the
 * bundles the set holds of the table gameweek after it: each entry's picks of that week, or
 * that the game has none. Null when the set holds no bundle answer for one of the entries.
 */
function squadsFromBundles(set: ReplaySet, gameweek: number, entries: readonly number[]) {
  const rows = entries.map((entry) => {
    const held = set.documents[`/api/v1/fpl/entry/${entry}/bundle?gw=${bundleGameweek(gameweek)}`];
    if (held === undefined) return null;
    const none = { entry, status: "not_found", copy: null, picks: null };
    if (held.status !== 200) return none;
    const bundle = JSON.parse(held.body) as FplEntryBundle;
    const picks = bundle.picks.find((week) => week.entry_history.event === gameweek);
    return picks === undefined ? none : { entry, status: "ok", copy: "hit", picks };
  });
  if (rows.some((row) => row === null)) return null;
  return {
    contract_version: "fpl_week_squads_v1",
    gameweek,
    source_time: set.recorded_at,
    squads: rows,
  };
}

/**
 * Answers the page's reads from the set, with the clock at the moment it was recorded and the
 * opening cover already seen. Returns the list of reads the set did not hold.
 */
export async function installReplay(
  page: Page,
  set: ReplaySet,
  { language = "tr" }: { language?: Language } = {},
): Promise<{ missed: string[] }> {
  const missed: string[] = [];
  const rows = seasonRows(set);
  await page.clock.setFixedTime(new Date(set.recorded_at));
  await page.addInitScript((value) => {
    sessionStorage.setItem("squadopt.openingShown", "1");
    localStorage.setItem("squadopt.language", value);
  }, language);
  const answer = (route: Route, document: ReplayDocument) =>
    route.fulfill({
      status: document.status,
      headers: { "content-type": document.contentType, ...(document.marked ? MARK : {}) },
      body: document.body,
    });
  await page.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    // The advice service is not part of a replay, as it is not part of the mocked site.
    if (!url.pathname.startsWith("/api/v1/fpl/")) return route.abort("connectionrefused");
    const key = `${url.pathname}${url.search}`;
    const held = set.documents[key] ?? liveWeekFromActivity(set, key);
    if (held !== undefined) return answer(route, held);
    if (url.pathname === "/api/v1/fpl/seasons") {
      const wanted = (url.searchParams.get("entries") ?? "").split(",").map(Number);
      if (wanted.every((entry) => rows.has(entry))) {
        return route.fulfill({
          status: 200,
          headers: { "content-type": "application/json; charset=utf-8", ...MARK },
          body: JSON.stringify({
            contract_version: "fpl_entry_seasons_v1",
            source_time: set.recorded_at,
            seasons: wanted.map((entry) => rows.get(entry)),
          }),
        });
      }
    }
    if (url.pathname === "/api/v1/fpl/squads") {
      const gameweek = Number(url.searchParams.get("gw"));
      const wanted = (url.searchParams.get("entries") ?? "").split(",").map(Number);
      const squads = squadsFromBundles(set, gameweek, wanted);
      if (squads !== null) {
        return route.fulfill({
          status: 200,
          headers: { "content-type": "application/json; charset=utf-8", ...MARK },
          body: JSON.stringify(squads),
        });
      }
    }
    const later = laterView(set, key);
    if (later !== null) {
      return route.fulfill({
        status: 404,
        headers: { "content-type": "application/json; charset=utf-8", ...MARK },
        body: JSON.stringify({ error: "not_found", detail: later.detail }),
      });
    }
    missed.push(key);
    return route.fulfill({
      status: 404,
      headers: { "content-type": "application/json; charset=utf-8", ...MARK },
      body: JSON.stringify({ error: "not_found" }),
    });
  });
  await page.route("**/data/**", (route) => {
    const url = new URL(route.request().url());
    const key = `${url.pathname}${url.search}`;
    const held = set.documents[key];
    if (held !== undefined) return answer(route, held);
    missed.push(key);
    return route.fulfill({ status: 404, body: "" });
  });
  return { missed };
}
