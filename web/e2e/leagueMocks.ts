import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import type { Page, Route } from "@playwright/test";

import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../src/fixtures/league";
import type { AdviceStrategy } from "../src/features/league/types";
import type { WindowSize } from "../src/lib/decisionVocabulary";
import { shippedTrees } from "../src/testSupport/shippedTrees";
import { claimMember, EXAMPLE_CLAIM, type SeededClaim } from "./identity";

const STRATEGIES: readonly AdviceStrategy[] = [
  "saf-puan",
  "ortak-koru",
  "fark-yarat",
  "garantici",
  "agresif",
  "asiri-agresif",
];
const WINDOWS: readonly WindowSize[] = [1, 3, 5];

function isStrategy(value: string | null): value is AdviceStrategy {
  return STRATEGIES.some((strategy) => strategy === value);
}

function fulfill(route: Route, value: unknown) {
  return route.fulfill({ contentType: "application/json", body: JSON.stringify(value) });
}

function missing(route: Route) {
  return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
}

/**
 * The advice service's answer to a GET for a plan it has not stored: 204 with no body,
 * under the CORS headers it sends the site. A service released before that answered 404
 * NOT_COMPUTED, which the page reads the same way (`advice-not-stored.spec.ts`).
 */
export function adviceNotStored(route: Route, headers: Record<string, string>) {
  return route.fulfill({ status: 204, headers });
}

/**
 * A calendar in which the mocked league's gameweek is still open. The member page reads
 * the published calendar to say when a deadline has passed and then stops offering
 * Compute; a spec that mocks a league must not change its outcome with the wall clock,
 * so the mocked week never closes. A spec about a closed week routes its own calendar
 * after calling `installLeagueMocks`.
 */
export function openCalendar() {
  const { season, gameweek } = mockLeagueMembersEnvelope.payload;
  return {
    contract_version: "fixtures_v1",
    generated_at_utc: mockLeagueMembersEnvelope.generated_at_utc,
    source_kind: mockLeagueMembersEnvelope.source_kind,
    payload: {
      season,
      source_snapshot_id: "fpl-live-mock",
      captured_at_utc: mockLeagueMembersEnvelope.generated_at_utc,
      current_gameweek: gameweek,
      unscheduled_count: 0,
      gameweeks: [{ gameweek, deadline_utc: "2999-01-01T00:00:00Z", fixtures: [] }],
    },
  };
}

/**
 * The published league, served from the fixtures, with the advice API refused.
 *
 * CI builds the site with the production API origin (`VITE_ADVICE_API_ORIGIN`), so a member
 * page asks that backend for its capabilities as soon as it opens. No spec may reach it:
 * every `/api/v1/` request is aborted as a refused connection, which the page reads as a
 * backend that is down. The abort is registered first, and Playwright tries the most
 * recently registered route first, so a spec that needs the API routes it after this call.
 *
 * The visitor has also said who they are: the example league's first member, seeded in the
 * tab (storageState cannot carry sessionStorage). A spec that serves its own member list
 * passes a member it serves, and a spec about the picker passes `claim: null`.
 */
export async function installLeagueMocks(
  page: Page,
  {
    claim = EXAMPLE_CLAIM,
    opening = false,
  }: { claim?: SeededClaim | null; opening?: boolean } = {},
) {
  // Ordinary feature scenarios start after the once-per-tab cover. Opening checks opt in.
  if (!opening) {
    await page.addInitScript(() => sessionStorage.setItem("squadopt.openingShown", "1"));
  }
  if (claim !== null) await claimMember(page, claim);
  // Registered first, so every route below wins over it: a document the example league
  // does not carry (the scoreboard, the histories, the device inputs) is the
  // shipped tree's, read from wherever the site publishes it. Before the directory these
  // were the files under data/league/ themselves.
  const example = mockLeagueMembersEnvelope.payload.league_id;
  const shipped = shippedTrees().find(
    ({ root }) =>
      JSON.parse(readFileSync(join(root, "members.json"), "utf-8")).payload.league_id === example,
  )?.root;
  await page.route(/\/data\/league\/([^?]+)(?:\?.*)?$/, (route) => {
    const relative =
      route
        .request()
        .url()
        .match(/\/data\/league\/([^?]+)/)?.[1] ?? "";
    const parts = relative.split("/");
    if (shipped === undefined || parts.includes("..")) return missing(route);
    const path = join(shipped, ...parts);
    return existsSync(path) ? route.fulfill({ path }) : missing(route);
  });
  await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
  // The league table reads each team's season for the chips it has left: here none is played.
  await page.route("**/api/v1/fpl/entry/*/season", (route) =>
    route.fulfill({
      headers: { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" },
      body: JSON.stringify({
        contract_version: "fpl_entry_season_v1",
        entry_id: Number(/entry\/(\d+)\/season/.exec(route.request().url())![1]),
        source_time: "2026-08-24T08:00:00Z",
        weeks: [],
        chips: [],
      }),
    }),
  );
  await page.route("**/data/fixtures.json", (route) => fulfill(route, openCalendar()));
  // No league directory: the site from before it, whose one league under `data/league/`
  // the directory fallback reads. The 404 keeps that fallback deterministic whatever the
  // preview server answers for an unpublished path.
  await page.route("**/data/leagues.json", missing);
  await page.route("**/data/league/members.json", (route) =>
    fulfill(route, mockLeagueMembersEnvelope),
  );
  await page.route(/\/data\/league\/entries\/(\d+)\.json(?:\?.*)?$/, (route) => {
    const match = route
      .request()
      .url()
      .match(/entries\/(\d+)\.json/);
    const fixture = match ? mockEntrySquadEnvelopes[Number(match[1])] : undefined;
    return fixture ? fulfill(route, fixture) : missing(route);
  });
  await page.route(/\/data\/league\/advice\/(\d+)\/index\.json(?:\?.*)?$/, (route) => {
    const match = route
      .request()
      .url()
      .match(/advice\/(\d+)\/index\.json/);
    return match ? fulfill(route, mockEntryAdviceIndex(Number(match[1]))) : missing(route);
  });
  // The producer's per-rival file: advice/{entry}/{strategy}/{window}/vs-{rival}.json.
  await page.route(
    /\/data\/league\/advice\/(\d+)\/([^/]+)\/(\d+)\/vs-(\d+)\.json(?:\?.*)?$/,
    (route) => {
      const match = route
        .request()
        .url()
        .match(/advice\/(\d+)\/([^/]+)\/(\d+)\/vs-(\d+)\.json/);
      const entryId = Number(match?.[1]);
      const mode = match?.[2] ?? null;
      const window = Number(match?.[3]);
      const rival = Number(match?.[4]);
      if (!isStrategy(mode) || !WINDOWS.includes(window as WindowSize)) return missing(route);
      return fulfill(route, mockEntryAdviceEnvelope(entryId, mode, window as WindowSize, rival));
    },
  );
  await page.route(/\/data\/league\/advice\/(\d+)\/([^/]+)\/(\d+)\.json(?:\?.*)?$/, (route) => {
    const match = route
      .request()
      .url()
      .match(/advice\/(\d+)\/([^/]+)\/(\d+)\.json/);
    const entryId = Number(match?.[1]);
    const mode = match?.[2] ?? null;
    const window = Number(match?.[3]);
    if (!isStrategy(mode) || !WINDOWS.includes(window as WindowSize)) return missing(route);
    return fulfill(route, mockEntryAdviceEnvelope(entryId, mode, window as WindowSize));
  });
}
