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

/** The rules a ready card adds at once; every other card opens its fields first. */
const PLAIN_KINDS: readonly Constraint["kind"][] = [
  "hold_transfers",
  "no_hits",
  "save_chips",
  "wildcard",
];

/**
 * Adds one rule from the page's ready cards, the way a member chooses it: a plain card adds
 * its rule at once, a card with fields opens them for the player, club, points and week. The
 * new rule's row, the last in the list, then gives it its strength, its week in a three-week
 * plan, and a preference's limit and priority or a comparison's choice of both plans.
 */
export async function addRule(page: Page, rule: Rule, strength: Strength = "hard") {
  const copy = await words(page);
  const picker = page.locator('[data-zone="llmopt-rules"]');
  const card = picker.getByRole("button", { name: copy.rules[rule.kind], exact: true });
  if (PLAIN_KINDS.includes(rule.kind)) {
    await card.click();
    await expect(card).toHaveAttribute("aria-pressed", "true");
  } else {
    if ((await card.getAttribute("aria-expanded")) !== "true") await card.click();
    const fields = picker.getByRole("group", { name: copy.rules[rule.kind], exact: true });
    const choice = (name: string) => fields.getByRole("combobox", { name, exact: true });
    if ("player_id" in rule) await choice(copy.player).selectOption(String(rule.player_id));
    if (rule.kind === "club_count") {
      await choice(copy.club).selectOption(rule.club);
      await choice(copy.clubCount).selectOption(String(rule.count));
      await choice(copy.clubCountScope).selectOption(rule.scope ?? "squad");
    }
    if (rule.kind === "hit_budget")
      await fields
        .getByRole("spinbutton", { name: copy.hitBudget, exact: true })
        .fill(String(rule.points));
    // A purchase always has its week: the fields offer no "every week" for it.
    else if (rule.kind !== "buy_player" || rule.week !== undefined)
      await choice(copy.ruleWeek).selectOption(rule.week === undefined ? "" : String(rule.week));
    await fields.getByRole("button", { name: copy.add, exact: true }).click();
    // The fields close once the rule is in the list.
    await expect(fields).toHaveCount(0);
  }
  // A new rule's row is the last in the list.
  const row = page.locator('[data-zone="llmopt-rule-list"] li').last();
  // A plain rule takes its week in its row, which asks for one in a three-week plan.
  if (PLAIN_KINDS.includes(rule.kind) && rule.week !== undefined)
    await row.getByRole("combobox", { name: copy.ruleWeek }).selectOption(String(rule.week));
  if (strength === "hard") return;
  await row
    .getByRole("group", { name: copy.strength })
    .getByRole("button", { name: copy[strength], exact: true })
    .click();
  if (strength === "soft") {
    if (rule.max_cost_tenths !== undefined)
      await row
        .getByRole("textbox", { name: copy.preferenceLimit })
        .fill(String(rule.max_cost_tenths / 10));
    // The priority field is there only while the page offers priorities.
    if (rule.priority !== undefined)
      await row.getByRole("combobox", { name: copy.priority }).selectOption(String(rule.priority));
  }
  if (strength === "comparison" && rule.kind === "include_player")
    await row
      .getByRole("checkbox", { name: copy.both, exact: true })
      .setChecked(rule.both === true);
}

/**
 * Chooses a whole draft on the page: its plan window, then each rule from the cards, then the
 * total limit. The compared rule comes first, since it needs no room in a full list; the
 * required and preferred rules then land in the order given, as the page's draft keeps them.
 */
export async function chooseRules(page: Page, draft: ChosenDraft) {
  const copy = await words(page);
  // The cards are there once the squad is read; the roster fills the player lists.
  await expect(page.locator('[data-zone="llmopt-rules"]')).toBeVisible();
  if (draft.window !== undefined)
    await page
      .getByRole("combobox", { name: copy.window, exact: true })
      .selectOption(String(draft.window));
  if (draft.comparison) await addRule(page, draft.comparison, "comparison");
  for (const rule of draft.hard ?? []) await addRule(page, rule, "hard");
  for (const rule of draft.soft ?? []) await addRule(page, rule, "soft");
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
 * Loads the page on a whole draft from the tab's saved session. For a draft the cards do not
 * build: a locked week, a bank floor, a scenario, or two counts for one club.
 */
export async function restoreDraft(page: Page, draft: PlanDraft) {
  if (!(await savedSession(page))) {
    const copy = await words(page);
    // The page saves its session on the first rule.
    await page
      .locator('[data-zone="llmopt-rules"]')
      .getByRole("button", { name: copy.rules.hold_transfers, exact: true })
      .click();
  }
  await restoreSession(page, (saved) => ({ ...saved, draft }));
}

/**
 * Puts a draft on the page: its rules from the cards, and a locked week, a bank floor or a
 * scenario, which the cards do not build, through the tab's saved session.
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
