import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it } from "vitest";
import fixture from "../../../fixtures/weeklySuggestionHistory.json";
import planRows from "../../../fixtures/recordedPlanRows.json";
import { PHONE_QUERY } from "../../../design/shell/layout";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { type Language, MESSAGES } from "../../../i18n/messages";
import type { SuggestionHistory, WeekReview } from "../history/historyData";
import { LeagueMemberHistoryView } from "./LeagueMemberHistoryPage";
import { mockSuggestionOverview } from "../../../fixtures/weeklySuggestionOverview";
import { withLeagueQueries as withLeague } from "../../../testSupport/league";

afterEach(() => {
  cleanup();
  delete (window as { matchMedia?: unknown }).matchMedia;
});
it.each<Language>(["tr", "en"])("labels requested weeks concisely in %s", async (language) => {
  const value = history();
  Object.assign(value.payload.weeks[0], {
    advice_source: "requested_server",
    request_cache_key: "a".repeat(64),
  });
  show(value, language);
  const copy = MESSAGES[language].suggestionHistory;
  expect(screen.getByText(copy.requested)).toBeInTheDocument();
  await openWeek(4, language);
  const week = weekShown(4, language);
  expect(within(week).getByText(copy.requested)).toBeInTheDocument();
  expect(within(week).getByText(`${copy.difference}:`).textContent).toMatch(/−2[,.]0/);
});
it.each<Language>(["tr", "en"])(
  "keeps only the plain plan, collapsed and without a price, in %s",
  async (language) => {
    const value = history();
    Object.assign(value.payload.weeks[0], { recorded_plans: planRows });
    show(value, language);
    const { suggestionHistory: copy, leagueMembers, decision } = MESSAGES[language];
    await openWeek(4, language);
    const summary = screen.getByText(copy.recordedPlans);
    const section = summary.closest("details")!;
    expect(section).not.toHaveAttribute("open");
    await userEvent.click(summary);
    expect(section).toHaveAttribute("open");
    expect(section).toHaveTextContent(
      `${leagueMembers.strategies["saf-puan"].name}, ${decision.week(1)}`,
    );
    expect(section).toHaveTextContent(`${copy.captain}: Player 8`);
    expect(section).toHaveTextContent(copy.noRecordedMoves);
    // The fixture's other two rows are the same week's plans under a setting and a chip.
    expect(section).not.toHaveTextContent("Player 1");
    expect(section).not.toHaveTextContent("#17");
    expect(section).not.toHaveTextContent("Top 100");
    expect(section).not.toHaveTextContent(leagueMembers.chipNames.bboost);
    expect(section).not.toHaveTextContent(/gives? up|vazgeç/);
  },
);
it("lists the plain plan's moves by name and leaves out a move the record cannot name", async () => {
  const value = history();
  Object.assign(value.payload.weeks[0], {
    recorded_plans: [
      {
        ...planRows[0],
        moves: [
          { player_out: "Player 1", player_in: "Player 17" },
          { player_out: "Player 2", player_in: null },
        ],
      },
    ],
  });
  show(value, "en");
  await openWeek(4, "en");
  const summary = screen.getByText(MESSAGES.en.suggestionHistory.recordedPlans);
  await userEvent.click(summary);
  expect(
    within(summary.closest("details")!)
      .getAllByRole("listitem")
      .map((move) => move.textContent),
  ).toEqual(["Out: Player 1; In: Player 17"]);
});
it("does not say a plan has no moves when its only moves cannot be named", async () => {
  const value = history();
  Object.assign(value.payload.weeks[0], {
    recorded_plans: [{ ...planRows[0], moves: [{ player_out: null, player_in: null }] }],
  });
  show(value, "en");
  await openWeek(4, "en");
  const copy = MESSAGES.en.suggestionHistory;
  const summary = screen.getByText(copy.recordedPlans);
  await userEvent.click(summary);
  const section = summary.closest("details")!;
  expect(within(section).queryByRole("list")).not.toBeInTheDocument();
  expect(section).not.toHaveTextContent(copy.noRecordedMoves);
});
it("leaves no plan card when no recorded plan is the plain one", async () => {
  const value = history();
  Object.assign(value.payload.weeks[0], {
    recorded_plans: [
      planRows[1],
      planRows[2],
      { ...planRows[0], strategy: "ortak-koru", rival_entry_id: 202 },
    ],
  });
  show(value);
  await openWeek(4);
  expect(weekShown(4)).toBeInTheDocument();
  expect(screen.queryByText(MESSAGES.tr.suggestionHistory.recordedPlans)).not.toBeInTheDocument();
});
const history = () => structuredClone(fixture) as SuggestionHistory;
function view(value: SuggestionHistory, language: Language, played?: WeekReview) {
  return (
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter>
        {withLeague(<LeagueMemberHistoryView history={value} played={played} />)}
      </MemoryRouter>
    </LanguageProvider>
  );
}
function show(value = history(), language: Language = "tr") {
  return render(view(value, language));
}
/** The overview's button for a week, by the name it is read out by. */
function weekButton(gameweek: number, language: Language = "tr") {
  const { common, suggestionHistory: copy } = MESSAGES[language];
  return screen.getByRole("button", {
    name: `${common.gameweekShort(gameweek)}, ${copy.gameweek(gameweek)}`,
  });
}
/** Opens a week from its row's button, as a tap or the keyboard does. */
async function openWeek(gameweek: number, language: Language = "tr") {
  await userEvent.click(weekButton(gameweek, language));
}
/** The opened week's own part of the page, under its name. */
function weekShown(gameweek: number, language: Language = "tr") {
  const name = MESSAGES[language].suggestionHistory.gameweek(gameweek);
  return screen.getByRole("heading", { level: 2, name }).closest("section")!;
}
function onPhone() {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: (query: string) => ({
      matches: query === PHONE_QUERY,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }),
  });
}

it("counts the played week once, opens its score and retains the selection when settlement arrives", async () => {
  const value = history();
  const old = value.payload.weeks[0]!;
  const played = { ...old, gameweek: old.gameweek + 1 };
  value.payload.weeks.unshift({
    ...played,
    status: "unsettled",
    suggested: null,
    actual: null,
    net_difference: null,
    players: [],
  });
  const { rerender } = render(view(value, "en", played));
  const copy = MESSAGES.en.suggestionHistory;
  const overview = screen.getByRole("region", { name: copy.overview });
  expect(within(overview).getAllByText(MESSAGES.en.leagueMembers.liveWeek)).toHaveLength(1);
  expect(within(overview).queryByText(copy.unsettled)).toBeNull();
  expect(within(overview).getByRole("row", { name: /^Total/ })).toHaveTextContent(
    /40\.0.*44\.0.*−4\.0/,
  );
  await openWeek(played.gameweek, "en");
  const scores = () => within(screen.getByRole("region", { name: copy.title })).getAllByRole("row");
  expect(scores()[1]).toHaveTextContent(/20\.0.*22\.0/);
  const live = within(weekShown(played.gameweek, "en"));
  expect(live.getByText(MESSAGES.en.leagueMembers.liveWeek)).toBeVisible();
  expect(value.payload.weeks[0].suggested).toBeNull();
  // A new document for the open week keeps it open and leaves focus where the visitor put it.
  const back = screen.getByRole("link", { name: copy.back });
  back.focus();
  const settled = { ...value, payload: { ...value.payload, weeks: [played, old] } };
  rerender(view(settled, "en"));
  expect(weekButton(played.gameweek, "en")).toHaveAttribute("aria-pressed", "true");
  expect(scores()[1]).toHaveTextContent(/20\.0.*22\.0/);
  expect(screen.queryByText(MESSAGES.en.leagueMembers.liveWeek)).toBeNull();
  expect(back).toHaveFocus();
});

it("keeps its current comparison total while retaining a new checked week's available suggestion", async () => {
  const value = history();
  const first = show(value, "en");
  const total = first.container.querySelector("tfoot")!.textContent;
  cleanup();
  const old = value.payload.weeks[0]!;
  const next = old.gameweek + 1;
  value.payload.weeks.unshift({
    ...structuredClone(old),
    gameweek: next,
    actual: null,
    actual_reason: "not_available",
    net_difference: null,
  });
  const second = show(value, "en");
  expect(second.container.querySelector("tfoot")!.textContent).toBe(total);
  const copy = MESSAGES.en.suggestionHistory;
  await openWeek(next, "en");
  const detail = screen.getByRole("region", { name: copy.title });
  expect(within(detail).getAllByRole("row")[1]).toHaveTextContent(/20[,.]0.*—/);
  expect(weekButton(next, "en")).toHaveAttribute("aria-pressed", "true");
});

it.each<Language>(["tr", "en"])(
  "shows only the two net scores and their signed difference in %s",
  async (language) => {
    show(history(), language);
    const copy = MESSAGES[language].suggestionHistory;
    await openWeek(4, language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    const week = weekShown(4, language);
    const rows = within(within(week).getByRole("region", { name: copy.title })).getAllByRole("row");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent(`${copy.suggested}${copy.actual}`);
    expect(within(rows[1]!).getByRole("rowheader")).toHaveTextContent(copy.net);
    expect(rows[1]).toHaveTextContent(/20[,.]0.*22[,.]0/);
    expect(within(week).getByText(`${copy.difference}:`).textContent).toMatch(/−2[,.]0/);
    // Gross points (24 and 30), the transfer costs (4 and 8), the captain's bonus, the
    // automatic substitutes and the chip are not drawn.
    expect(week.querySelector("dl")).toBeNull();
    expect(week).not.toHaveTextContent(/24[,.]0|30[,.]0|[^0-9]4[,.]0|8[,.]0/);
  },
);

it.each<Language>(["tr", "en"])(
  "keeps a week's suggested players closed until a tap opens them in %s",
  async (language) => {
    show(history(), language);
    const copy = MESSAGES[language].suggestionHistory;
    await openWeek(4, language);
    const summary = screen.getByText(copy.players, { selector: "summary" });
    const section = summary.closest("details")!;
    expect(section).not.toHaveAttribute("open");
    expect(screen.getByRole("region", { name: copy.players })).not.toBeVisible();
    await userEvent.click(summary);
    expect(section).toHaveAttribute("open");
    const players = screen.getByRole("region", { name: copy.players });
    expect(players).toBeVisible();
    expect(within(players).getAllByRole("row")).toHaveLength(16);
    expect(within(players).getByText(new RegExp(`${copy.captain} \\(x2\\)`))).toBeVisible();
    expect(
      within(players)
        .getAllByRole("columnheader")
        .map((header) => header.textContent),
    ).toEqual([copy.player, copy.role, copy.realized]);
    await userEvent.click(summary);
    expect(section).not.toHaveAttribute("open");
  },
);

it("labels unknown actual scores without suggesting a zero-point result", async () => {
  const value = history();
  Object.assign(value.payload.weeks[0], {
    actual: null,
    net_difference: null,
    actual_reason: "actual_score_missing",
  });
  show(value);
  await openWeek(4);
  const table = screen.getByRole("region", { name: MESSAGES.tr.suggestionHistory.title });
  expect(within(table).getAllByText("—")).toHaveLength(1);
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(/20,0.*—/);
});

it("opens only recorded weeks, one at a time, and hides unsettled scores", async () => {
  const value = history();
  value.payload.weeks.unshift({
    ...value.payload.weeks[0],
    gameweek: 5,
    status: "unsettled",
    reason: "not_settled",
    suggested: null,
    actual: null,
    net_difference: null,
    players: [],
  });
  show(value);
  const copy = MESSAGES.tr.suggestionHistory;
  // No week is open until a row opens one, and the page has no other way to a week.
  expect(screen.queryByRole("heading", { level: 2, name: copy.gameweek(5) })).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  const overview = screen.getByRole("region", { name: copy.overview });
  expect(within(overview).getAllByRole("button")).toHaveLength(2);
  await openWeek(5);
  const five = weekShown(5);
  expect(within(five).getByText(copy.unsettled)).toBeInTheDocument();
  expect(within(five).queryByRole("table")).not.toBeInTheDocument();
  await openWeek(4);
  expect(screen.queryByRole("heading", { level: 2, name: copy.gameweek(5) })).toBeNull();
  expect(weekButton(5)).toHaveAttribute("aria-pressed", "false");
  const four = weekShown(4);
  expect(within(four).getAllByRole("table")).toHaveLength(1);
  expect(within(four).queryByText(copy.unsettled)).not.toBeInTheDocument();
});

it.each<Language>(["tr", "en"])(
  "names a week it cannot compare only when that week is opened in %s",
  async (language) => {
    const value = history();
    value.payload.weeks.unshift({
      ...value.payload.weeks[0],
      gameweek: 5,
      status: "unavailable",
      reason: "invalid_record",
      advice_snapshot_id: null,
      advice_captured_at_utc: null,
      advice_generated_at_utc: null,
      advice_sha256: null,
      outcome_snapshot_id: null,
      outcome_captured_at_utc: null,
      expected_own_points: null,
      suggested: null,
      actual: null,
      actual_reason: null,
      net_difference: null,
      players: [],
    });
    show(value, language);
    const copy = MESSAGES[language].suggestionHistory;
    expect(screen.queryByText(copy.unavailable)).not.toBeInTheDocument();
    await openWeek(5, language);
    const five = weekShown(5, language);
    expect(within(five).getByText(copy.unavailable)).toBeInTheDocument();
    expect(within(five).queryByRole("table")).not.toBeInTheDocument();
  },
);

it.each<Language>(["tr", "en"])(
  "says a week had no advice, in the overview and when opened, with the member's score in %s",
  async (language) => {
    const value = history();
    const scored = value.payload.weeks[0]!;
    value.payload.weeks.unshift({
      ...scored,
      gameweek: 5,
      status: "unavailable",
      reason: "no_record",
      advice_snapshot_id: null,
      advice_captured_at_utc: null,
      advice_generated_at_utc: null,
      advice_sha256: null,
      expected_own_points: null,
      suggested: null,
      actual: { gross_points: 61, transfer_hit_points: 4, net_points: 57 },
      actual_reason: null,
      net_difference: null,
      players: [],
      recorded_plans: [],
    });
    show(value, language);
    const copy = MESSAGES[language].suggestionHistory;
    expect(screen.getByText(copy.noAdvice)).toBeInTheDocument();
    await openWeek(5, language);
    const five = weekShown(5, language);
    expect(within(five).getByText(copy.noAdvice)).toBeInTheDocument();
    expect(within(five).getByText(new RegExp(`${copy.memberNet}: 57`))).toBeInTheDocument();
    expect(within(five).queryByRole("table")).not.toBeInTheDocument();
  },
);

it("lists every recorded week with the totals, and a week's button opens it under the table", async () => {
  show(mockSuggestionOverview());
  const overview = screen.getByRole("region", { name: "Genel bakış" });
  expect(within(overview).getAllByRole("row")).toHaveLength(13);
  expect(
    within(within(overview).getByRole("row", { name: /^Toplam/ }))
      .getAllByRole("cell")
      .map((cell) => cell.textContent),
  ).toEqual(["624,0", "610,0", "+14,0", "+14,0"]);
  expect(within(overview).getByText("Sonuç kesinleşmedi")).toBeInTheDocument();
  // A week's name starts with what the button prints, so a voice command for it finds it.
  for (const button of within(overview).getAllByRole("button")) {
    expect(button).toHaveAccessibleName(expect.stringMatching(/^OH\d+, Oyun haftası \d+$/));
    expect(button.getAttribute("aria-label")!.startsWith(button.textContent!)).toBe(true);
    expect(button).toHaveAttribute("aria-pressed", "false");
  }
  await userEvent.click(within(overview).getByRole("button", { name: "OH5, Oyun haftası 5" }));
  // The table stays, its week pressed; the week opens under it, with focus on its name.
  expect(screen.getByRole("region", { name: "Genel bakış" })).toBe(overview);
  expect(weekButton(5)).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("heading", { level: 2, name: "Oyun haftası 5" })).toHaveFocus();
  expect(
    overview.compareDocumentPosition(weekShown(5)) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.getByText("Fark:")).toHaveTextContent("+6,0");
  expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
});

it("opens a week from a tap anywhere on its row, and from its button with the keyboard", async () => {
  show(mockSuggestionOverview());
  const row = weekButton(6).closest("tr")!;
  await userEvent.click(within(row).getAllByRole("cell")[1]!);
  expect(screen.getByRole("heading", { level: 2, name: "Oyun haftası 6" })).toHaveFocus();
  expect(weekButton(6)).toHaveAttribute("aria-pressed", "true");
  expect(row).toHaveAttribute("data-chosen");

  weekButton(7).focus();
  await userEvent.keyboard("{Enter}");
  expect(screen.getByRole("heading", { level: 2, name: "Oyun haftası 7" })).toHaveFocus();
  expect(screen.queryByRole("heading", { level: 2, name: "Oyun haftası 6" })).toBeNull();
  expect(weekButton(6)).toHaveAttribute("aria-pressed", "false");
  expect(row).not.toHaveAttribute("data-chosen");

  // The open week's row, tapped again, keeps the week and brings focus back to its name.
  weekButton(7).focus();
  await userEvent.click(within(weekButton(7).closest("tr")!).getAllByRole("cell")[0]!);
  expect(screen.getByRole("heading", { level: 2, name: "Oyun haftası 7" })).toHaveFocus();
});

it("opens each week with its suggested players closed, whatever the last week left open", async () => {
  show(mockSuggestionOverview());
  const players = () =>
    screen.getByText(MESSAGES.tr.suggestionHistory.players, { selector: "summary" });
  await openWeek(5);
  await userEvent.click(players());
  expect(players().closest("details")).toHaveAttribute("open");
  await openWeek(6);
  expect(players().closest("details")).not.toHaveAttribute("open");
});

it("on a phone, folds a week's differences out from its chevron without opening the week", async () => {
  onPhone();
  show(mockSuggestionOverview());
  const copy = MESSAGES.tr.suggestionHistory;
  const row = weekButton(5).closest("tr")!;
  const chevron = within(row).getByRole("button", { expanded: false });
  await userEvent.click(chevron);
  expect(chevron).toHaveAttribute("aria-expanded", "true");
  expect(screen.queryByRole("heading", { level: 2, name: copy.gameweek(5) })).toBeNull();
  // The figures folded out under the row are the week's too: a tap on them opens it.
  const figures = document.getElementById(chevron.getAttribute("aria-controls")!)!;
  await userEvent.click(within(figures).getByText(copy.weekDifference));
  expect(screen.getByRole("heading", { level: 2, name: copy.gameweek(5) })).toHaveFocus();
  expect(figures).toHaveAttribute("data-chosen");
});

it("shows no-record state without creating any historical weeks", () => {
  const value = history();
  value.payload.weeks = [];
  show(value);
  expect(screen.getByText(MESSAGES.tr.suggestionHistory.empty)).toBeInTheDocument();
  expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});
