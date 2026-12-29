import { expect, test, type Page } from "@playwright/test";

import fixture from "../src/fixtures/device-plan/instances.json" with { type: "json" };
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { installLeagueMocks } from "./leagueMocks";

// The member's own value for a kept transfer, in a real browser: the choice goes into the
// link and the device solves the week again on it. The member holds one free transfer. The
// table publishes one point for a kept transfer, as the policy does, and beside it a model's
// list that prices one just under what a paid transfer costs, so the choices stand far apart.
const ENTRY = 35249001;
const member = fixture.members[3]!;
const POLICY = [0, 1000, 1000, 1000, 1000];
const MODEL = [0, 7900, 7900, 7900, 7900];

async function open(page: Page): Promise<void> {
  await page.setViewportSize({ width: 390, height: 844 });
  await installLeagueMocks(page);
  const squad = mockEntrySquadEnvelopes[ENTRY]!;
  await page.route(/\/data\/league\/entries\/35249001\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ...squad,
        payload: {
          ...squad.payload,
          source_snapshot_id: fixture.document.source_snapshot_id,
          device_plan: member.entry,
        },
      }),
    }),
  );
  await page.route(/\/data\/league\/device-plan\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        contract_version: "provisional_league_ui_v1",
        generated_at_utc: "2026-10-03T00:00:00Z",
        source_kind: "live",
        payload: {
          ...fixture.document,
          league_id: squad.payload.league_id,
          rules: {
            ...fixture.document.rules,
            banked_values_scaled: POLICY,
            banked_values_model_scaled: MODEL,
          },
        },
      }),
    }),
  );
  await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=1`);
}

// The one player the member's free transfer brings in, by the name the table gives him.
const ARRIVAL = fixture.document.players.find(
  (player) => player.id === member.reference.moves[0]!.in,
)!.name;

/** Solve the week as the page stands and say whether the plan brings the player in. */
async function arrives(page: Page): Promise<boolean> {
  await page.getByRole("button", { name: "Haftanın planını çıkar" }).click();
  await expect(page.locator("[data-device-state='done']")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator("[data-device-progress]")).toHaveCount(0, { timeout: 30_000 });
  return (await page.getByText(ARRIVAL).count()) > 0;
}

const option = (page: Page, value: string) =>
  page.locator(`input[name="banked"][value="${value}"]`);

/** Press a choice; the link changes and the page draws the control again, chosen. */
async function choose(page: Page, value: string): Promise<void> {
  await option(page, value).click();
  await expect(option(page, value)).toBeChecked();
}

test("the kept-transfer value is the member's choice, and the week is solved on it", async ({
  page,
}) => {
  await open(page);
  await expect(page.getByText("Elde kalan transferin değeri")).toBeVisible();
  await expect(option(page, "1")).toBeChecked();
  expect(new URL(page.url()).searchParams.has("banked")).toBe(false);
  const atOne = await arrives(page);

  await choose(page, "0");
  await expect(page).toHaveURL(/banked=0/);
  const atZero = await arrives(page);

  await choose(page, "model");
  await expect(page).toHaveURL(/banked=model/);
  const atModel = await arrives(page);

  // The model's list keeps the transfer; at one point and at nothing it is spent.
  expect(atModel).toBe(false);
  expect(atOne).toBe(true);
  expect(atZero).toBe(true);

  await choose(page, "1");
  await expect(page).not.toHaveURL(/banked=/);
});

test("a longer window switches the choice off", async ({ page }) => {
  await open(page);
  await page.goto(`/league/352490/members/${ENTRY}?mode=saf-puan&window=3`);
  await expect(option(page, "1")).toBeDisabled();
  await expect(option(page, "0")).toBeDisabled();
});
