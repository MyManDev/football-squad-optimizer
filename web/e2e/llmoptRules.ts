import { expect, type Page } from "@playwright/test";

import { LLMOPT_COPY } from "../src/features/league/llmopt/copy";
import type { Constraint, PlanDraft } from "../src/features/league/llmopt/intent";

type Strength = "hard" | "soft" | "comparison";
type Rule = Constraint & { both?: boolean };

/** The draft a spec wants on the page, as the page saves it. */
export type ChosenDraft = Partial<
  Pick<PlanDraft, "hard" | "soft" | "comparison" | "window" | "max_total_cost_tenths">
>;

async function words(page: Page) {
  const language = await page.evaluate(() => document.documentElement.lang);
  return LLMOPT_COPY[language === "en" ? "en" : "tr"];
}

/** Adds one rule with the page's rule form, the way a member chooses it. */
export async function addRule(page: Page, rule: Rule, strength: Strength = "hard") {
  const copy = await words(page);
  const form = page.locator('[data-zone="llmopt-rules"]');
  const choice = (name: string) => form.getByRole("combobox", { name, exact: true });
  const number = (name: string) => form.getByRole("spinbutton", { name, exact: true });
  await choice(copy.rule).selectOption(rule.kind);
  if ("player_id" in rule) await choice(copy.player).selectOption(String(rule.player_id));
  if (rule.kind === "club_count") {
    await choice(copy.club).selectOption(rule.club);
    await choice(copy.clubCount).selectOption(String(rule.count));
    await choice(copy.clubCountScope).selectOption(rule.scope ?? "squad");
  }
  if (rule.kind === "hit_budget") await number(copy.hitBudget).fill(String(rule.points));
  // A purchase always has its week: the form offers no "every week" for it.
  else if (rule.kind !== "buy_player" || rule.week !== undefined)
    await choice(copy.ruleWeek).selectOption(rule.week === undefined ? "" : String(rule.week));
  await choice(copy.strength).selectOption(strength);
  if (strength === "soft") {
    await form
      .getByRole("textbox", { name: copy.preferenceLimit, exact: true })
      .fill(rule.max_cost_tenths === undefined ? "" : String(rule.max_cost_tenths / 10));
    // The priority field is there only while the page offers priorities.
    if (rule.priority !== undefined)
      await choice(copy.priority).selectOption(String(rule.priority));
    else if (await choice(copy.priority).count()) await choice(copy.priority).selectOption("");
  }
  if (strength === "comparison" && rule.kind === "include_player")
    await form
      .getByRole("checkbox", { name: copy.both, exact: true })
      .setChecked(rule.both === true);
  await form.getByRole("button", { name: copy.add, exact: true }).click();
}

/**
 * Chooses a whole draft on the page: its plan window, then each rule through the form, then
 * the total limit. The rules land in the order given, as the page's lists show them.
 */
export async function chooseRules(page: Page, draft: ChosenDraft) {
  const copy = await words(page);
  // The form is there once the squad is read; the roster fills its player list.
  await expect(page.locator('[data-zone="llmopt-rules"]')).toBeVisible();
  if (draft.window !== undefined)
    await page
      .getByRole("combobox", { name: copy.window, exact: true })
      .selectOption(String(draft.window));
  for (const rule of draft.hard ?? []) await addRule(page, rule, "hard");
  for (const rule of draft.soft ?? []) await addRule(page, rule, "soft");
  if (draft.comparison) await addRule(page, draft.comparison, "comparison");
  if (draft.max_total_cost_tenths !== undefined)
    await page
      .getByRole("spinbutton", { name: copy.totalLimit, exact: true })
      .fill(String(draft.max_total_cost_tenths / 10));
}

async function savedSession(page: Page) {
  return page.evaluate(() => {
    const key = Object.keys(sessionStorage).find((name) => name.startsWith("squadopt.llmopt:"));
    const raw = key ? sessionStorage.getItem(key) : null;
    return key && raw ? { key, raw } : null;
  });
}

/**
 * Changes the session the page saved in this tab and loads the page again, which restores it.
 * The page must have saved a session first, which it does on the first rule.
 */
export async function restoreSession(
  page: Page,
  change: (saved: Record<string, unknown>) => Record<string, unknown>,
) {
  const saved = await savedSession(page);
  if (!saved) throw new Error("The page has saved no LLMOPT session yet.");
  const raw = JSON.stringify(change(JSON.parse(saved.raw) as Record<string, unknown>));
  await page.evaluate(({ key, raw }) => sessionStorage.setItem(key, raw), { key: saved.key, raw });
  await page.reload();
}

/**
 * Loads the page on a whole draft from the tab's saved session. For a draft the form does not
 * build: a locked week, a bank floor, a scenario, or two counts for one club.
 */
export async function restoreDraft(page: Page, draft: PlanDraft) {
  if (!(await savedSession(page))) {
    const copy = await words(page);
    // The page saves its session on the first rule.
    await page
      .locator('[data-zone="llmopt-rules"]')
      .getByRole("button", { name: copy.add, exact: true })
      .click();
  }
  await restoreSession(page, (saved) => ({ ...saved, draft }));
}

/**
 * Puts a draft on the page: its rules through the form, and a locked week, a bank floor or a
 * scenario, which the form does not build, through the tab's saved session.
 */
export async function chooseDraft(page: Page, draft: Partial<PlanDraft>) {
  const { keep_weeks, min_bank, scenario, ...chosen } = draft;
  await chooseRules(page, chosen);
  const rest = {
    ...(keep_weeks ? { keep_weeks } : {}),
    ...(min_bank ? { min_bank } : {}),
    ...(scenario ? { scenario } : {}),
  };
  if (Object.keys(rest).length)
    await restoreSession(page, (saved) => ({
      ...saved,
      draft: { ...(saved.draft as PlanDraft), ...rest },
    }));
}
