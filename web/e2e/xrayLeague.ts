import type { Page } from "@playwright/test";

import type { DevicePlanDocument } from "../src/features/league/device/types";
import type { FplPlayers } from "../src/features/league/forwarder/documents";
import type { Language } from "../src/i18n/messages";
import {
  XRAY_ENTRIES,
  XRAY_NOW,
  xrayBundle,
  xrayCalendar,
  xrayFigures,
  xrayLive,
  xrayTable,
} from "../src/testSupport/xrayLeague";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { closedWeek, LISTED, MARKED } from "./liveWeek";

const BLOCKING = new Set(["critical", "serious"]);

/**
 * The synthetic league (`testSupport/xrayLeague.ts`) as the site and the forwarder serve it:
 * its calendar and table, the capture's player figures unless `figures` is false, the squads,
 * the bundles and the week's points, and FPL's newest word on the players where one is given.
 * Answers with every forwarder address asked, in order.
 */
export async function serveXrayLeague(
  page: Page,
  {
    figures = true,
    table = xrayTable(),
    players = null,
    language = "tr",
  }: {
    figures?: boolean;
    table?: DevicePlanDocument;
    players?: FplPlayers | null;
    language?: Language;
  } = {},
) {
  await page.clock.install({ time: XRAY_NOW });
  await page.addInitScript((chosen) => localStorage.setItem("squadopt.language", chosen), language);
  await closedWeek(page, xrayCalendar(), table);
  if (figures) {
    await page.route(/\/data\/device\/[^/]+\/player-figures\.json/, (route) =>
      route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          contract_version: "provisional_league_ui_v1",
          generated_at_utc: "2026-08-24T08:00:00Z",
          source_kind: "live",
          // The directory names the table under the example league's capture.
          payload: { ...xrayFigures(), source_snapshot_id: LISTED.source_snapshot_id },
        }),
      }),
    );
  }
  const asked: string[] = [];
  await page.route("**/api/v1/fpl/**", (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    const path = pathname.replace("/api/v1/fpl", "");
    asked.push(`${path}${searchParams.size > 0 ? `?${searchParams}` : ""}`);
    const bundle = path.match(/^\/entry\/(\d+)\/bundle$/);
    if (bundle !== null && XRAY_ENTRIES.includes(Number(bundle[1]))) {
      const document = xrayBundle(Number(bundle[1]), Number(searchParams.get("gw")));
      return route.fulfill({ headers: MARKED, body: JSON.stringify(document) });
    }
    if (path === "/squads") {
      // Each entry's picks of the week, as its bundle of the table gameweek after names them.
      const gameweek = Number(searchParams.get("gw"));
      const squads = searchParams
        .get("entries")!
        .split(",")
        .map((entry) => ({
          entry: Number(entry),
          status: "ok",
          copy: "hit",
          picks: xrayBundle(Number(entry), gameweek + 1).picks[0],
        }));
      return route.fulfill({
        headers: MARKED,
        body: JSON.stringify({
          contract_version: "fpl_week_squads_v1",
          gameweek,
          source_time: "2026-08-25T10:00:00Z",
          squads,
        }),
      });
    }
    if (path === "/players" && players !== null) {
      return route.fulfill({ headers: MARKED, body: JSON.stringify(players) });
    }
    const live = path.match(/^\/live\/(\d+)$/);
    if (live !== null) {
      return route.fulfill({ headers: MARKED, body: JSON.stringify(xrayLive(Number(live[1]))) });
    }
    return route.fulfill({ status: 404, headers: MARKED, body: '{"error":"not_found"}' });
  });
  return asked;
}

/** What axe finds on the page at rest that would stop somebody from using it. */
export async function blocking(page: Page) {
  await atRest(page);
  return (await axeViolations(page))
    .filter((violation) => BLOCKING.has(violation.impact ?? ""))
    .map((violation) => ({
      id: violation.id,
      targets: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
    }));
}
