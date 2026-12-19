import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Language } from "../../../i18n/messages";
import { LLMOPT_COPY, ruleLabel, type LLMOptCopy } from "./copy";
import { MAX_CONSTRAINTS, type CatalogPlayer, type PlanDraft } from "./intent";
import { RuleEditor } from "./RuleEditor";

const PLAYERS: CatalogPlayer[] = [
  { id: 1, name: "First", team: "Arsenal", held: true },
  { id: 2, name: "Second", team: "Arsenal" },
  { id: 3, name: "Third", team: "Brighton" },
];
const en = LLMOPT_COPY.en;

afterEach(cleanup);

/** The editor on a page that keeps each draft it is given, as the DecisionOPT page does. */
function editor(
  initial: PlanDraft,
  {
    copy = en,
    players = PLAYERS,
    priorities = false,
  }: { copy?: LLMOptCopy; players?: CatalogPlayer[]; priorities?: boolean } = {},
) {
  const change = vi.fn<(draft: PlanDraft) => void>();
  function Page() {
    const [draft, setDraft] = useState(initial);
    return (
      <RuleEditor
        draft={draft}
        players={players}
        copy={copy}
        priorities={priorities}
        disabled={false}
        change={(next) => {
          change(next);
          setDraft(next);
        }}
      />
    );
  }
  render(<Page />);
  return { change, latest: () => change.mock.calls.at(-1)?.[0] };
}

const card = (name: string) => screen.getByRole("button", { name });
const fields = (name: string) => screen.getByRole("group", { name });
const strengths = (name: string, copy: LLMOptCopy = en) =>
  screen.getByRole("group", { name: `${copy.strength} · ${name}` });
const chosenNames = () =>
  within(screen.getByRole("heading", { name: en.yourRules }).parentElement!)
    .getAllByRole("listitem")
    .map((row) => row.querySelector("span")?.textContent);

describe("a plain card", () => {
  it("adds its rule as required at once, and drops it on a second tap", async () => {
    const { latest } = editor({ hard: [], soft: [] });
    const hold = card(en.rules.hold_transfers);
    expect(hold).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("heading", { name: en.yourRules })).toBeNull();

    await userEvent.click(hold);
    expect(latest()).toEqual({ hard: [{ kind: "hold_transfers" }], soft: [] });
    expect(hold).toHaveAttribute("aria-pressed", "true");
    expect(hold).toHaveAttribute("data-chosen", "true");
    expect(
      within(strengths(en.rules.hold_transfers)).getByRole("button", { name: en.hard }),
    ).toHaveAttribute("aria-pressed", "true");

    await userEvent.click(hold);
    expect(latest()).toEqual({ hard: [], soft: [] });
    expect(hold).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("heading", { name: en.yourRules })).toBeNull();
  });

  it("drops its rule from whichever strength holds it", async () => {
    const { latest } = editor({
      hard: [],
      soft: [{ kind: "no_hits", max_cost_tenths: 10 }],
      comparison: { kind: "save_chips" },
    });
    expect(card(en.rules.no_hits)).toHaveAttribute("aria-pressed", "true");
    expect(card(en.rules.save_chips)).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(card(en.rules.no_hits));
    expect(latest()).toEqual({ hard: [], soft: [], comparison: { kind: "save_chips" } });
    await userEvent.click(card(en.rules.save_chips));
    expect(latest()).toMatchObject({ hard: [], soft: [], comparison: undefined });
  });
});

describe("a card with fields", () => {
  it("opens its fields under the cards, adds the rule as required and closes", async () => {
    const { latest } = editor({ hard: [], soft: [] });
    const keep = card(en.rules.keep_player);
    expect(keep).toHaveAttribute("aria-expanded", "false");
    expect(keep).not.toHaveAttribute("aria-pressed");

    await userEvent.click(keep);
    expect(keep).toHaveAttribute("aria-expanded", "true");
    const open = fields(en.rules.keep_player);
    expect(keep).toHaveAttribute("aria-controls", open.id);
    const add = within(open).getByRole("button", { name: en.add });
    expect(add).toBeDisabled();
    // A keep rule names a player already in the squad.
    expect(
      within(within(open).getByLabelText(en.player))
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual([en.selectPlayer, "First · Arsenal"]);
    await userEvent.selectOptions(within(open).getByLabelText(en.player), "1");
    await userEvent.click(add);

    expect(latest()).toEqual({ hard: [{ kind: "keep_player", player_id: 1 }], soft: [] });
    expect(screen.queryByRole("group", { name: en.rules.keep_player })).toBeNull();
    expect(keep).toHaveAttribute("aria-expanded", "false");
    expect(keep).toHaveAttribute("data-chosen", "true");
    expect(keep).toHaveAccessibleName(en.rules.keep_player);
    expect(keep).toHaveAccessibleDescription("First");
    expect(chosenNames()).toEqual([`${en.rules.keep_player} · First`]);
  });

  it("closes on a second tap and opens another card's fields in its place", async () => {
    editor({ hard: [], soft: [] });
    await userEvent.click(card(en.rules.include_player));
    expect(fields(en.rules.include_player)).toBeVisible();
    await userEvent.click(card(en.rules.club_count));
    expect(screen.queryByRole("group", { name: en.rules.include_player })).toBeNull();
    expect(within(fields(en.rules.club_count)).getByLabelText(en.club)).toBeVisible();
    await userEvent.click(card(en.rules.club_count));
    expect(screen.queryByRole("group", { name: en.rules.club_count })).toBeNull();
  });

  it("moves the plan to three weeks for a rule in a later week", async () => {
    const { latest } = editor({ hard: [], soft: [] });
    await userEvent.click(card(en.rules.include_player));
    const open = fields(en.rules.include_player);
    await userEvent.selectOptions(within(open).getByLabelText(en.player), "2");
    await userEvent.selectOptions(within(open).getByLabelText(en.ruleWeek), "2");
    await userEvent.click(within(open).getByRole("button", { name: en.add }));
    expect(latest()).toEqual({
      hard: [{ kind: "include_player", player_id: 2, week: 2 }],
      soft: [],
      window: 3,
    });
  });

  it("gives a transfer its week, this week unless another is chosen", async () => {
    const { latest } = editor({ hard: [], soft: [] });
    await userEvent.click(card(en.rules.buy_player));
    const open = fields(en.rules.buy_player);
    const week = within(open).getByLabelText(en.ruleWeek);
    expect(week).toHaveValue("1");
    expect(within(week).queryByRole("option", { name: en.everyWeek })).toBeNull();
    await userEvent.selectOptions(within(open).getByLabelText(en.player), "3");
    await userEvent.click(within(open).getByRole("button", { name: en.add }));
    expect(latest()).toEqual({ hard: [{ kind: "buy_player", player_id: 3, week: 1 }], soft: [] });
  });

  it("adds a penalty limit in points, which replaces the required limit before it", async () => {
    const { latest } = editor({ hard: [{ kind: "hit_budget", points: 4 }], soft: [] });
    expect(card(en.rules.hit_budget)).toHaveAccessibleDescription(en.hitBudgetPoints(4));
    await userEvent.click(card(en.rules.hit_budget));
    const points = within(fields(en.rules.hit_budget)).getByRole("spinbutton", {
      name: en.hitBudget,
    });
    expect(points).toHaveValue(4);
    expect(
      within(fields(en.rules.hit_budget)).getByRole("button", { name: en.add }),
    ).toBeDisabled();
    await userEvent.clear(points);
    await userEvent.type(points, "8");
    await userEvent.click(
      within(fields(en.rules.hit_budget)).getByRole("button", { name: en.add }),
    );
    expect(latest()).toEqual({ hard: [{ kind: "hit_budget", points: 8 }], soft: [] });
  });

  it("sends the keyboard to its first field when opened from the keyboard", async () => {
    editor({ hard: [], soft: [] });
    card(en.rules.avoid_player).focus();
    await userEvent.keyboard("{Enter}");
    expect(within(fields(en.rules.avoid_player)).getByLabelText(en.findPlayer)).toHaveFocus();
  });
});

describe("the club rule reads as an exact count", () => {
  it.each([
    ["en", "Exact number of players", "Arsenal · Final squad · exactly 2"],
    ["tr", "Tam olarak kaç oyuncu", "Arsenal · Son kadro · tam olarak 2"],
  ] as const)("in %s", async (language: Language, field, listed) => {
    const copy = LLMOPT_COPY[language];
    const draft: PlanDraft = {
      hard: [{ kind: "club_count", club: "Arsenal", count: 2 }],
      soft: [],
    };
    const { latest } = editor(draft, { copy });

    expect(screen.getByText(listed, { exact: true })).toBeVisible();
    expect(ruleLabel(draft.hard[0]!, PLAYERS, copy)).toBe(listed);

    expect(copy.rules.club_count).toMatch(language === "en" ? /\bExact\b/ : /\btam olarak\b/);
    await userEvent.click(card(copy.rules.club_count));
    const open = fields(copy.rules.club_count);
    await userEvent.selectOptions(within(open).getByLabelText(copy.club), "Brighton");
    await userEvent.selectOptions(within(open).getByLabelText(field), "3");
    await userEvent.click(within(open).getByRole("button", { name: copy.add }));

    expect(latest()).toEqual({
      hard: [
        { kind: "club_count", club: "Arsenal", count: 2 },
        { kind: "club_count", club: "Brighton", count: 3 },
      ],
      soft: [],
    });
  });
});

describe("the strength of a chosen rule", () => {
  it("moves the rule between the three strengths", async () => {
    const { latest } = editor({ hard: [{ kind: "no_hits" }], soft: [] });
    const control = strengths(en.rules.no_hits);
    const choice = (name: string) => within(control).getByRole("button", { name });
    expect(control).toHaveAccessibleName(`${en.strength} · ${en.rules.no_hits}`);
    expect(
      [en.hard, en.soft, en.comparison].map((name) => choice(name).getAttribute("aria-pressed")),
    ).toEqual(["true", "false", "false"]);

    await userEvent.click(choice(en.soft));
    expect(latest()).toEqual({ hard: [], soft: [{ kind: "no_hits" }] });
    expect(choice(en.soft)).toHaveAttribute("aria-pressed", "true");
    expect(choice(en.soft)).toHaveFocus();

    await userEvent.click(choice(en.comparison));
    expect(latest()).toMatchObject({ hard: [], soft: [], comparison: { kind: "no_hits" } });
    expect(choice(en.comparison)).toHaveAttribute("aria-pressed", "true");

    await userEvent.click(choice(en.hard));
    expect(latest()).toMatchObject({ hard: [{ kind: "no_hits" }], soft: [] });
    expect(latest()?.comparison).toBeUndefined();
  });

  it("keeps each row in its place while its strength changes", async () => {
    editor({
      hard: [{ kind: "hold_transfers" }, { kind: "no_hits" }],
      soft: [{ kind: "save_chips" }],
    });
    const order = [en.rules.hold_transfers, en.rules.no_hits, en.rules.save_chips];
    expect(chosenNames()).toEqual(order);
    await userEvent.click(
      within(strengths(en.rules.hold_transfers)).getByRole("button", { name: en.soft }),
    );
    await userEvent.click(
      within(strengths(en.rules.save_chips)).getByRole("button", { name: en.hard }),
    );
    expect(chosenNames()).toEqual(order);
    // A new rule joins at the end.
    await userEvent.click(card(en.rules.wildcard));
    expect(chosenNames()).toEqual([...order, en.rules.wildcard]);
  });

  it("compares one rule at a time: the rule compared until now takes the moved rule's place", async () => {
    const { latest } = editor({
      hard: [{ kind: "hold_transfers" }],
      soft: [{ kind: "save_chips" }, { kind: "no_hits", max_cost_tenths: 5 }],
      comparison: { kind: "include_player", player_id: 2, both: true },
    });
    await userEvent.click(
      within(strengths(en.rules.save_chips)).getByRole("button", { name: en.comparison }),
    );
    expect(latest()).toEqual({
      hard: [{ kind: "hold_transfers" }],
      soft: [
        { kind: "include_player", player_id: 2 },
        { kind: "no_hits", max_cost_tenths: 5 },
      ],
      comparison: { kind: "save_chips" },
    });
    // One more tap puts both back, with the comparison's choice kept.
    await userEvent.click(
      within(strengths(`${en.rules.include_player} · Second`)).getByRole("button", {
        name: en.comparison,
      }),
    );
    expect(latest()).toEqual({
      hard: [{ kind: "hold_transfers" }],
      soft: [{ kind: "save_chips" }, { kind: "no_hits", max_cost_tenths: 5 }],
      comparison: { kind: "include_player", player_id: 2, both: true },
    });
  });

  it("shows a preferred rule's priority and limit, keeps them in the draft, and gives them back", async () => {
    const { latest } = editor({ hard: [{ kind: "save_chips" }], soft: [] }, { priorities: true });
    const name = en.rules.save_chips;
    const priority = () => screen.queryByRole("combobox", { name: `${en.priority} · ${name}` });
    const limit = () => screen.queryByRole("textbox", { name: `${en.preferenceLimit} · ${name}` });
    expect(priority()).toBeNull();
    expect(limit()).toBeNull();

    await userEvent.click(within(strengths(name)).getByRole("button", { name: en.soft }));
    expect(priority()).toHaveValue("");
    expect(limit()).toHaveValue("");
    await userEvent.selectOptions(priority()!, "1");
    await userEvent.type(limit()!, "2,5");
    expect(latest()).toEqual({
      hard: [],
      soft: [{ kind: "save_chips", priority: 1, max_cost_tenths: 25 }],
    });
    expect(
      screen.getByRole("button", {
        name: `${en.remove} · ${name} · ${en.preferenceLimitLabel(25)}`,
      }),
    ).toBeVisible();

    await userEvent.click(within(strengths(name)).getByRole("button", { name: en.hard }));
    expect(latest()).toEqual({ hard: [{ kind: "save_chips" }], soft: [] });
    expect(priority()).toBeNull();
    expect(limit()).toBeNull();

    await userEvent.click(within(strengths(name)).getByRole("button", { name: en.soft }));
    expect(latest()).toEqual({
      hard: [],
      soft: [{ kind: "save_chips", max_cost_tenths: 25, priority: 1 }],
    });
    expect(priority()).toHaveValue("1");
    expect(limit()).toHaveValue("2.5");
  });

  it("marks a limit that is no number and keeps the last one", async () => {
    const { change } = editor({ hard: [], soft: [{ kind: "no_hits", max_cost_tenths: 10 }] });
    const limit = screen.getByRole("textbox", {
      name: `${en.preferenceLimit} · ${en.rules.no_hits}`,
    });
    expect(limit).toHaveValue("1");
    await userEvent.type(limit, "x");
    expect(limit).toHaveAttribute("aria-invalid", "true");
    expect(change).not.toHaveBeenCalled();
    await userEvent.tab();
    expect(limit).toHaveValue("1");
    expect(limit).not.toHaveAttribute("aria-invalid");
    await userEvent.clear(limit);
    expect(change).toHaveBeenLastCalledWith({ hard: [], soft: [{ kind: "no_hits" }] });
  });

  it("gives a compared player the choice of a plan with and without him", async () => {
    const { latest } = editor({
      hard: [],
      soft: [],
      comparison: { kind: "include_player", player_id: 3, both: true },
    });
    const both = screen.getByRole("checkbox", { name: en.both });
    expect(both).toBeChecked();
    await userEvent.click(both);
    expect(latest()).toMatchObject({ comparison: { kind: "include_player", player_id: 3 } });
    expect(latest()?.comparison).not.toHaveProperty("both");
    await userEvent.click(both);
    expect(latest()).toMatchObject({
      comparison: { kind: "include_player", player_id: 3, both: true },
    });
    await userEvent.click(
      within(strengths(`${en.rules.include_player} · Third`)).getByRole("button", {
        name: en.hard,
      }),
    );
    expect(latest()).toMatchObject({ hard: [{ kind: "include_player", player_id: 3 }] });
    expect(screen.queryByRole("checkbox", { name: en.both })).toBeNull();
  });
});

it.each(["en", "tr"] as const)(
  "distinguishes an unset priority from normal on a preferred rule in %s",
  async (language) => {
    const copy = LLMOPT_COPY[language];
    const { change } = editor(
      { hard: [], soft: [{ kind: "no_hits" }] },
      { copy, priorities: true },
    );
    // A rule chosen from a card and moved to the preferred rules starts without a priority.
    await userEvent.click(card(copy.rules.save_chips));
    await userEvent.click(
      within(strengths(copy.rules.save_chips, copy)).getByRole("button", { name: copy.soft }),
    );
    const saved = screen.getByRole("combobox", {
      name: `${copy.priority} · ${copy.rules.no_hits}`,
    });
    const added = screen.getByRole("combobox", {
      name: `${copy.priority} · ${copy.rules.save_chips}`,
    });
    for (const select of [saved, added]) {
      expect(select).toHaveValue("");
      expect(within(select).getByRole("option", { name: copy.noPriority })).toHaveValue("");
      expect(within(select).getByRole("option", { name: copy.priorityLevels[2] })).toHaveValue("2");
    }
    await userEvent.selectOptions(saved, "2");
    expect(change).toHaveBeenLastCalledWith({
      hard: [],
      soft: [{ kind: "no_hits", priority: 2 }, { kind: "save_chips" }],
    });
  },
);

describe("a preferred rule", () => {
  it("carries its points limit in tenths", async () => {
    const { latest } = editor({ hard: [], soft: [] });
    await userEvent.click(card(en.rules.include_player));
    await userEvent.selectOptions(
      within(fields(en.rules.include_player)).getByLabelText(en.player),
      "2",
    );
    await userEvent.click(
      within(fields(en.rules.include_player)).getByRole("button", { name: en.add }),
    );
    const name = `${en.rules.include_player} · Second`;
    await userEvent.click(within(strengths(name)).getByRole("button", { name: en.soft }));
    await userEvent.type(
      screen.getByRole("textbox", { name: `${en.preferenceLimit} · ${name}` }),
      "1,5",
    );

    expect(latest()).toEqual({
      hard: [],
      soft: [{ kind: "include_player", player_id: 2, max_cost_tenths: 15 }],
    });
  });

  it("stays one rule when moved from the required rules, and is listed with its limit", async () => {
    const rule = { kind: "include_player", player_id: 2 } as const;
    const { change } = editor({ hard: [rule], soft: [{ kind: "no_hits", max_cost_tenths: 10 }] });
    expect(
      screen.getByRole("button", {
        name: `${en.remove} · ${en.rules.no_hits} · ${en.preferenceLimitLabel(10)}`,
      }),
    ).toBeVisible();
    await userEvent.click(
      within(strengths(`${en.rules.include_player} · Second`)).getByRole("button", {
        name: en.soft,
      }),
    );

    expect(change).toHaveBeenCalledWith({
      hard: [],
      soft: [{ kind: "no_hits", max_cost_tenths: 10 }, rule],
    });
  });

  it("is removed on its own", async () => {
    const { change } = editor({
      hard: [{ kind: "no_hits" }],
      soft: [{ kind: "hold_transfers" }, { kind: "save_chips" }],
    });
    await userEvent.click(
      screen.getByRole("button", { name: `${en.remove} · ${en.rules.hold_transfers}` }),
    );
    expect(change).toHaveBeenCalledWith({
      hard: [{ kind: "no_hits" }],
      soft: [{ kind: "save_chips" }],
    });
    // The keyboard goes on to the next rule's remove button.
    expect(
      screen.getByRole("button", { name: `${en.remove} · ${en.rules.save_chips}` }),
    ).toHaveFocus();
  });
});

describe("the list refuses", () => {
  const many: CatalogPlayer[] = Array.from({ length: MAX_CONSTRAINTS + 2 }, (_, index) => ({
    id: index + 1,
    name: `Player ${index + 1}`,
    team: "Arsenal",
    held: true,
  }));

  it(`a rule past ${MAX_CONSTRAINTS}, though a chosen card can still drop its rule`, async () => {
    const hard = [
      { kind: "no_hits" as const },
      ...many
        .slice(0, MAX_CONSTRAINTS - 1)
        .map(({ id }) => ({ kind: "avoid_player" as const, player_id: id })),
    ];
    const { latest } = editor(
      { hard, soft: [], comparison: { kind: "include_player", player_id: MAX_CONSTRAINTS + 1 } },
      { players: many },
    );
    for (const kind of ["hold_transfers", "keep_player", "hit_budget"] as const)
      expect(card(en.rules[kind])).toBeDisabled();
    // The compared rule cannot join the full list either.
    const compared = strengths(`${en.rules.include_player} · Player ${MAX_CONSTRAINTS + 1}`);
    expect(within(compared).getByRole("button", { name: en.hard })).toBeDisabled();
    expect(within(compared).getByRole("button", { name: en.soft })).toBeDisabled();

    const noHits = card(en.rules.no_hits);
    expect(noHits).toBeEnabled();
    await userEvent.click(noHits);
    expect(latest()?.hard).toHaveLength(MAX_CONSTRAINTS - 1);
    expect(card(en.rules.hold_transfers)).toBeEnabled();
    expect(within(compared).getByRole("button", { name: en.hard })).toBeEnabled();
  });

  it("a rule chosen already, in any strength", async () => {
    editor({
      hard: [],
      soft: [{ kind: "include_player", player_id: 2 }],
      comparison: { kind: "include_player", player_id: 3 },
    });
    await userEvent.click(card(en.rules.include_player));
    const open = fields(en.rules.include_player);
    const add = within(open).getByRole("button", { name: en.add });
    const player = within(open).getByLabelText(en.player);
    await userEvent.selectOptions(player, "2");
    expect(add).toBeDisabled();
    await userEvent.selectOptions(player, "3");
    expect(add).toBeDisabled();
    await userEvent.selectOptions(player, "1");
    expect(add).toBeEnabled();
    // The same player in another week is another rule.
    await userEvent.selectOptions(player, "2");
    await userEvent.selectOptions(within(open).getByLabelText(en.ruleWeek), "1");
    expect(add).toBeEnabled();
  });
});

describe("the week of a chosen rule", () => {
  it("is chosen in the rule's row in a three-week plan", async () => {
    const { latest } = editor({ window: 3, hard: [{ kind: "no_hits" }], soft: [] });
    const week = screen.getByRole("combobox", { name: `${en.ruleWeek} · ${en.rules.no_hits}` });
    expect(week).toHaveValue("");
    await userEvent.selectOptions(week, "2");
    expect(latest()).toEqual({ window: 3, hard: [{ kind: "no_hits", week: 2 }], soft: [] });
    const moved = screen.getByRole("combobox", {
      name: `${en.ruleWeek} · ${en.rules.no_hits} · ${en.relativeWeek(2)}`,
    });
    expect(moved).toHaveValue("2");
    expect(moved).toHaveFocus();
    // The plan-wide rule is free again, so its card adds it beside the week's rule.
    expect(card(en.rules.no_hits)).toHaveAttribute("aria-pressed", "false");
  });

  it("offers no week that would repeat another rule", () => {
    editor({ window: 3, hard: [{ kind: "no_hits" }, { kind: "no_hits", week: 2 }], soft: [] });
    const week = screen.getByRole("combobox", { name: `${en.ruleWeek} · ${en.rules.no_hits}` });
    expect(within(week).getByRole("option", { name: en.relativeWeek(2) })).toBeDisabled();
    expect(within(week).getByRole("option", { name: en.relativeWeek(3) })).toBeEnabled();
  });

  it("is not asked in a one-week plan", () => {
    editor({ hard: [{ kind: "no_hits" }], soft: [] });
    expect(screen.queryByRole("combobox", { name: new RegExp(en.ruleWeek) })).toBeNull();
  });
});

describe("finding a player by typing", () => {
  const copy = LLMOPT_COPY.tr;
  const players: CatalogPlayer[] = [
    { id: 1, name: "Erling Haaland", team: "Man City" },
    { id: 2, name: "Pascal Groß", team: "Brighton" },
    { id: 3, name: "Çağlar Söyüncü", team: "Brighton", held: true },
  ];

  const open = (kind: "include_player" | "avoid_player" | "keep_player") =>
    userEvent.click(card(copy.rules[kind]));
  const listed = () =>
    within(screen.getByLabelText(copy.player))
      .getAllByRole("option")
      .slice(1)
      .map((option) => option.textContent);

  it("lists only the players a name or a club finds, without case or accents", async () => {
    editor({ hard: [], soft: [] }, { copy, players });
    await open("include_player");
    expect(listed()).toHaveLength(3);
    await userEvent.type(screen.getByLabelText(copy.findPlayer), "brigh");
    expect(listed()).toEqual(["Pascal Groß · Brighton", "Çağlar Söyüncü · Brighton"]);
    await userEvent.clear(screen.getByLabelText(copy.findPlayer));
    await userEvent.type(screen.getByLabelText(copy.findPlayer), "caglar soy");
    expect(listed()).toEqual(["Çağlar Söyüncü · Brighton"]);
  });

  it("takes the one player left, so the rule is added without opening the list", async () => {
    const { change } = editor({ hard: [], soft: [] }, { copy, players });
    await open("include_player");
    await userEvent.type(screen.getByLabelText(copy.findPlayer), "haal");
    expect(screen.getByLabelText(copy.player)).toHaveValue("1");
    await userEvent.click(screen.getByRole("button", { name: copy.add }));
    expect(change).toHaveBeenCalledWith({
      hard: [{ kind: "include_player", player_id: 1 }],
      soft: [],
    });
  });

  it("adds the one player left when Enter is pressed in the search", async () => {
    const { change } = editor({ hard: [], soft: [] }, { copy, players });
    await open("avoid_player");
    await userEvent.type(screen.getByLabelText(copy.findPlayer), "pascal{Enter}");
    expect(change).toHaveBeenCalledWith({
      hard: [{ kind: "avoid_player", player_id: 2 }],
      soft: [],
    });
  });

  it("drops a choice the typed text no longer finds, and starts over with another card", async () => {
    editor({ hard: [], soft: [] }, { copy, players });
    await open("include_player");
    await userEvent.selectOptions(screen.getByLabelText(copy.player), "1");
    await userEvent.type(screen.getByLabelText(copy.findPlayer), "bri");
    expect(screen.getByLabelText(copy.player)).toHaveValue("");
    await open("avoid_player");
    expect(screen.getByLabelText(copy.findPlayer)).toHaveValue("");
    expect(listed()).toHaveLength(3);
    await open("keep_player");
    expect(listed()).toEqual(["Çağlar Söyüncü · Brighton"]);
  });
});
