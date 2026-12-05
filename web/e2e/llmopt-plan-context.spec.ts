import { expect, test, type Route } from "@playwright/test";
import fixture from "../src/fixtures/device-plan/instances.json" with { type: "json" };
import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { installLeagueMocks } from "./leagueMocks";
import { EXAMPLE_CLAIM } from "./identity";
import { chooseRules } from "./llmoptRules";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import { LLMOPT_COPY } from "../src/features/league/llmopt/copy";

const API = process.env.VITE_ADVICE_API_ORIGIN?.replace(/\/$/, "");
const ENTRY = EXAMPLE_CLAIM.entryId,
  LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, OPTIONS",
  "access-control-allow-headers": "content-type, idempotency-key",
};
const answer = (route: Route, json: unknown) =>
  route.request().method() === "OPTIONS"
    ? route.fulfill({ status: 204, headers: CORS })
    : route.fulfill({ json, headers: CORS });

for (const language of ["en", "tr"] as const)
  for (const width of [1280, 375]) {
    test(`computed plan identities survive selection, reload and undo (${language}, ${width})`, async ({
      page,
    }) => {
      test.skip(!API, "API build required");
      await installLeagueMocks(page);
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
      const original = mockEntrySquadEnvelopes[ENTRY]!,
        block = fixture.members[0]!.entry;
      const table = {
        ...structuredClone(fixture.document),
        league_id: LEAGUE,
        season: original.payload.season,
        gameweek: original.payload.gameweek,
        source_snapshot_id: original.payload.source_snapshot_id!,
      };
      const byId = new Map(table.players.map((p) => [p.id, p])),
        held = block.held.map((id) => byId.get(id)!);
      const chosen = [
        ...held.filter((p) => p.position === "GK").slice(0, 1),
        ...held.filter((p) => p.position === "DEF").slice(0, 3),
        ...held.filter((p) => p.position === "MID").slice(0, 4),
        ...held.filter((p) => p.position === "FWD").slice(0, 3),
      ];
      const starters = new Set(chosen.map((p) => p.id)),
        captain = chosen.find((p) => p.position === "MID")!.id;
      const row = (p: (typeof held)[number]) => ({
        ...original.payload.starting_xi[0]!,
        player_id: p.id,
        name: p.name,
        short_name: p.short_name,
        team: p.team,
        position: p.position,
        expected_points: p.expected_points,
        is_captain: p.id === captain,
        is_vice_captain: false,
      });
      const squad = {
        ...original,
        payload: {
          ...original.payload,
          device_plan: block,
          bank_tenths: block.bank_tenths,
          free_transfers: block.free_transfers,
          starting_xi: chosen.map(row),
          bench: held.filter((p) => !starters.has(p.id)).map(row),
        },
      };
      await page.route(`**/data/league/entries/${ENTRY}.json*`, (route) =>
        route.fulfill({ json: squad }),
      );
      await page.route("**/data/league/device-plan.json*", (route) =>
        route.fulfill({
          json: {
            contract_version: "provisional_league_ui_v1",
            generated_at_utc: original.generated_at_utc,
            source_kind: "example",
            payload: table,
          },
        }),
      );
      let release = true;
      let grantReads = 0;
      await page.route(`${API}/api/v1/leagues/${LEAGUE}/capabilities`, (route) => {
        if (route.request().method() === "GET") grantReads++;
        return answer(route, {
          contract_version: "league_capabilities_v1",
          league_id: LEAGUE,
          season: table.season,
          gameweek: table.gameweek,
          capture_snapshot_id: table.source_snapshot_id,
          strategies: { "saf-puan": { windows: [1], requires_rival: false } },
          preferences: { available: true },
          top100: { available: false, weights: [] },
          managers_word: { available: false },
          ...(release ? { llmopt_vnext: true } : {}),
        });
      });
      let jobs = 0,
        workers = 0;
      page.on("worker", () => workers++);
      await page.route(`${API}/api/v1/leagues/${LEAGUE}/entries/${ENTRY}/advice**`, (route) => {
        if (route.request().method() === "POST") jobs++;
        return route.abort();
      });
      await page.route(`${API}/api/v1/contributions/players`, (route) =>
        answer(route, {
          season: table.season,
          players: table.players.map((p) => ({ id: p.id, name: p.name, team: p.team })),
        }),
      );
      const copy = LLMOPT_COPY[language];
      await page.goto(`/league/${LEAGUE}/members/${ENTRY}/decisionopt`);
      await chooseRules(page, { hard: [{ kind: "keep_player", player_id: block.held[0]! }] });
      await page.getByRole("button", { name: copy.compute, exact: true }).click();
      const cards = page.locator("article[data-plan-ready][data-plan-id]");
      await expect(cards).toHaveCount(3);
      const ids = await cards.evaluateAll((cards) =>
        cards.map((c) => c.getAttribute("data-plan-id")!),
      );
      expect(new Set(ids).size).toBe(3);
      for (const id of ids) expect(id).toMatch(/^[0-9a-f]{64}$/);
      const selected = page.locator("article[data-selected=true]");
      const saved = page.getByRole("combobox", { name: copy.planHistory, exact: true });
      const beforeSelect = grantReads;
      await saved.selectOption(ids[1]!);
      await expect(selected).toHaveAttribute("data-plan-id", ids[1]!);
      expect(grantReads - beforeSelect).toBe(1);
      const workBefore = workers;
      await page.reload();
      await expect(cards).toHaveCount(3);
      await expect(selected).toHaveAttribute("data-plan-id", ids[1]!);
      expect(
        await cards.evaluateAll((cards) => cards.map((c) => c.getAttribute("data-plan-id")!)),
      ).toEqual(ids);
      await page.getByRole("button", { name: copy.undoPlan, exact: true }).click();
      await expect(selected).toHaveAttribute("data-plan-id", ids[0]!);
      await page.getByRole("button", { name: copy.redoPlan, exact: true }).click();
      await expect(selected).toHaveAttribute("data-plan-id", ids[1]!);
      await saved.selectOption(ids[0]!);
      await expect(selected).toHaveAttribute("data-plan-id", ids[0]!);
      expect(jobs).toBe(0);
      expect(workers).toBe(workBefore);
      if (width === 1280) {
        const readHistory = () =>
          page.evaluate(
            () =>
              JSON.parse(
                Object.entries(sessionStorage).find(([key]) =>
                  key.startsWith("squadopt.llmopt:"),
                )![1],
              ).history,
          );
        const history = await readHistory();
        release = false;
        await page.reload();
        await expect(page.locator("article[data-plan-ready]").first()).toBeVisible();
        await expect(cards).toHaveCount(0);
        await expect(page.getByRole("region", { name: copy.planHistory })).toHaveCount(0);
        expect(await readHistory()).toEqual(history);
        release = true;
        await page.reload();
        await expect(selected).toHaveAttribute("data-plan-id", ids[0]!);
        expect(workers).toBe(workBefore);
        expect(jobs).toBe(0);
      }
      await expectNoSidewaysOverflow(page);
    });
  }
