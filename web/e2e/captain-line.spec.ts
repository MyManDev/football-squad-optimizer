import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

import {
  DEVICE_REPLY_GRACE_SECONDS,
  DEVICE_SOLVE_CEILING_SECONDS,
} from "../src/features/league/device/solve/ceiling";
import { PUBLIC_ROOT, shippedTrees } from "../src/testSupport/shippedTrees";
import { dismissOpening } from "./dismissOpening";
import { claimMember, shippedClaim } from "./identity";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * The decision's captain line on a phone, over the published tree rather than the example
 * plan: every published member, every strategy and window their index offers, at the three
 * common phone widths. The armband and the vice-captain stay on one line, nothing spills
 * past the line's edge and no type in it is smaller than 12 px.
 *
 * GW6 showed why the example plan is not enough: member 3832237's three and five week plans
 * captain Semenyo (MCI, 4,79 xP) with Magalhães as vice, and that pair wrapped at 360 px
 * while every other member's fitted.
 */

const WIDTHS = [360, 375, 390] as const;

// This spec is about the line, and the cover is only what stands in front of it. The cover
// goes when the chip gains have arrived or the page's own watchdog has ended the run, so that
// is the wait: alone a run takes about 12 s, with sixteen browsers solving at once on a
// developer's machine a chip stage passed 30 s (9 Nov).
const COVER_GONE_MS = (DEVICE_SOLVE_CEILING_SECONDS + DEVICE_REPLY_GRACE_SECONDS) * 1000;

type Published = {
  entry: number;
  strategy: string;
  window: number;
  armband: boolean;
  device?: boolean;
};

/** Each page a tree's indexes offer, and whether its plan names a captain and a vice. */
function publishedPages(root: string): {
  leagueId: number;
  gameweek: number;
  pages: Map<number, Published[]>;
} {
  const read = (relative: string) => JSON.parse(readFileSync(join(root, relative), "utf-8"));
  const members = read("members.json").payload;
  const pages = new Map<number, Published[]>();
  for (const member of members.members) {
    if (member.member_kind !== "human") continue;
    const entry = member.entry_id as number;
    const index = `advice/${entry}/index.json`;
    if (!existsSync(join(root, index))) continue;
    const payload = read(index).payload;
    if (payload.menu === "device") {
      expect(payload.computed).toEqual([]);
      pages.set(entry, [{ entry, strategy: "saf-puan", window: 1, armband: true, device: true }]);
      continue;
    }
    const windows = (payload.windows ?? {}) as Record<string, number[]>;
    pages.set(
      entry,
      Object.entries(windows).flatMap(([strategy, sizes]) =>
        sizes.map((window) => {
          const plan = `advice/${entry}/${strategy}/${window}.json`;
          const payload = existsSync(join(root, plan)) ? read(plan).payload : null;
          return {
            entry,
            strategy,
            window,
            armband: !!payload?.captain && !!payload?.vice_captain,
          };
        }),
      ),
    );
  }
  return { leagueId: members.league_id as number, gameweek: members.gameweek as number, pages };
}

// Every tree the site lists, each member and each page its index offers.
const TREES = shippedTrees().map(({ root }) => publishedPages(root));

test("the published trees have members to check", () => {
  for (const { pages } of TREES) {
    expect(pages.size).toBeGreaterThan(0);
    expect([...pages.values()].flat().filter((page) => page.armband).length).toBeGreaterThan(0);
  }
});

for (const language of ["tr", "en"] as const) {
  for (const [LEAGUE_ID, gameweek, entry, pages] of TREES.flatMap(({ leagueId, gameweek, pages }) =>
    [...pages].map(([entry, rows]) => [leagueId, gameweek, entry, rows] as const),
  )) {
    test(`the captain line holds one line on a phone for ${entry} of ${LEAGUE_ID} in ${language}`, async ({
      page,
    }) => {
      if (pages.some((row) => row.device)) test.setTimeout(60_000 + COVER_GONE_MS + 30_000);
      await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
      const calendar = JSON.parse(
        readFileSync(join(PUBLIC_ROOT, "data", "fixtures.json"), "utf-8"),
      ) as {
        payload: { gameweeks: { gameweek: number; deadline_utc: string }[] };
      };
      const deadline = calendar.payload.gameweeks.find(
        (week) => week.gameweek === gameweek,
      )!.deadline_utc;
      await page.clock.setFixedTime(new Date(Date.parse(deadline) - 86_400_000));
      await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
      // The visitor has entered the league and said who they are.
      await claimMember(page, shippedClaim());
      for (const { strategy, window, armband, device } of pages) {
        if (!armband) continue;
        await page.setViewportSize({ width: WIDTHS[0], height: 800 });
        await page.goto(`/league/${LEAGUE_ID}/members/${entry}?mode=${strategy}&window=${window}`);
        if (device) {
          const compute = page.locator("[data-device-compute]");
          await expect(compute).toBeVisible();
          await dismissOpening(page);
          await compute.click();
          await expect(page.locator('[data-device-state="done"]')).toBeVisible({ timeout: 60_000 });
          await expect(page.locator("[data-device-progress]")).toHaveCount(0, {
            timeout: COVER_GONE_MS,
          });
        }
        const line = page.locator('[data-mark="decision"] p[class*="_captain_"]');
        await expect(line).toBeVisible();
        // The club codes come from the calendar, and the widths from the page's own faces:
        // measure once both have arrived, so nothing moves between two readings. The rail,
        // drawn from the calendar, stands beside the page from 1180 px (a phone has none).
        await page.setViewportSize({ width: 1180, height: 800 });
        await expect(page.locator('[data-mark="rail-xi"]')).toBeAttached();
        await page.evaluate(async () => {
          await Promise.all([...document.fonts].map((face) => face.load().catch(() => undefined)));
          await document.fonts.ready;
        });
        for (const width of WIDTHS) {
          await page.setViewportSize({ width, height: 800 });
          const reading = await line.evaluate((element) => {
            const box = element.getBoundingClientRect();
            const armbands = [...element.children].map((child) => child.getBoundingClientRect());
            // Centred in one row, the armbands overlap vertically; wrapped, the second
            // starts below the first ends.
            return {
              oneLine:
                Math.max(...armbands.map((band) => band.top)) <
                Math.min(...armbands.map((band) => band.bottom)),
              spill: Math.max(...armbands.map((band) => band.right)) - box.right,
              smallest: Math.min(
                ...[element, ...element.querySelectorAll("*")].map((node) =>
                  parseFloat(getComputedStyle(node).fontSize),
                ),
              ),
            };
          });
          const where = `${entry} ${strategy} ${window} at ${width} px`;
          expect(reading.oneLine, `${where}: the armbands share one line`).toBe(true);
          expect(reading.spill, `${where}: nothing spills past the line`).toBeLessThanOrEqual(0.5);
          expect(reading.smallest, `${where}: no type under 12 px`).toBeGreaterThanOrEqual(12);
          await expectNoSidewaysOverflow(page, `${where}: nothing crosses the screen's edge`);
        }
      }
    });
  }
}
