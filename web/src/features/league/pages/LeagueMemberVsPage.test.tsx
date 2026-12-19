/**
 * VS SQUADOPT, one week in detail: the sentence that says what the member would have scored
 * with the plan against what they scored, what the plan said beside what the member did,
 * where the difference came from, and SquadOpt's squad with its points, closed until a tap
 * opens it, as a member's list of more than three transfers is. The latest settled week opens
 * first; the selector moves to another.
 */

import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/weeklySuggestionHistory.json";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { withLeagueQueries as withLeague } from "../../../testSupport/league";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import type { SuggestionHistory, WeekReview } from "../history/historyData";
import { LeagueMemberVsView } from "./LeagueMemberVsPage";
import { breakdown } from "./vsBreakdown";

afterEach(cleanup);

const BASE = fixture as unknown as SuggestionHistory;
const WEEK = BASE.payload.weeks[0]!;

/** Week 4 with both sides in detail, week 5 with totals only, week 6 unsettled. */
function history(): SuggestionHistory {
  const four: WeekReview = {
    ...WEEK,
    gameweek: 4,
    recorded_plans: [
      {
        published_path: "advice/101/saf-puan/1.json",
        strategy: "saf-puan",
        window: 1,
        rival_entry_id: null,
        chip: null,
        captain: "Player 8",
        moves: [{ player_out: "Player 20", player_in: "Player 8" }],
      },
      {
        published_path: "advice/101/fark-yarat/3.json",
        strategy: "fark-yarat",
        window: 3,
        rival_entry_id: 102,
        chip: null,
        captain: "Player 2",
        moves: [{ player_out: "Player 20", player_in: "Player 2" }],
      },
    ],
    actual: {
      gross_points: 30,
      transfer_hit_points: 8,
      net_points: 22,
      details: {
        source_snapshot_id: "fpl-live-outcome",
        captain: { player_id: 9, name: "Player 9", points: 6, multiplier: 2, counted_points: 12 },
        transfers: [
          {
            player_out: "Player 21",
            player_in: {
              player_id: 3,
              name: "Player 3",
              points: 2,
              multiplier: 1,
              counted_points: 2,
            },
          },
          {
            player_out: "Player 22",
            player_in: {
              player_id: 5,
              name: "Player 5",
              points: 1,
              multiplier: 1,
              counted_points: 1,
            },
          },
        ],
      },
    },
  };
  const five: WeekReview = {
    ...WEEK,
    gameweek: 5,
    suggested: { ...WEEK.suggested!, net_points: 40, gross_points: 40, transfer_hit_points: 0 },
    actual: { gross_points: 35, transfer_hit_points: 0, net_points: 35, details: null },
    net_difference: 5,
    recorded_plans: [],
  };
  const six: WeekReview = {
    ...WEEK,
    gameweek: 6,
    status: "unsettled",
    suggested: null,
    actual: null,
    net_difference: null,
    players: [],
  };
  return { ...BASE, payload: { ...BASE.payload, weeks: [four, six, five] } };
}

function open(language: "tr" | "en", document: SuggestionHistory) {
  return render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[`/league/352490/members/101/vs`]}>
        {withLeague(<LeagueMemberVsView history={document} />)}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

describe.each(["tr", "en"] as const)("VS SQUADOPT in %s", (language) => {
  const copy = MESSAGES[language].vsSquadopt;
  const weekWord = MESSAGES[language].suggestionHistory.gameweek;

  it("opens on the latest settled week and says when no advice was given for it", async () => {
    const document = history();
    const latest = Math.max(...document.payload.weeks.map((week) => week.gameweek));
    const scored = document.payload.weeks.find((week) => week.gameweek === latest)!;
    document.payload.weeks.unshift({
      ...structuredClone(scored),
      gameweek: latest + 1,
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
    open(language, document);
    const noAdvice = MESSAGES[language].suggestionHistory.noAdvice;
    const week = screen.getByTestId("vs-week");
    expect(within(week).getByText(weekWord(latest + 1))).toBeInTheDocument();
    expect(within(week).getByText(noAdvice)).toBeInTheDocument();
    const strip = screen.getByTestId("vs-week-strip");
    expect(
      within(strip).getByRole("button", { name: `${weekWord(latest + 1)}, ${noAdvice}` }),
    ).toHaveAttribute("aria-pressed", "true");
    const other = within(strip)
      .getAllByRole("button")
      .find((button) => button.getAttribute("aria-pressed") === "false")!;
    await userEvent.click(other);
    expect(within(screen.getByTestId("vs-week")).queryByText(noAdvice)).not.toBeInTheDocument();
  });

  it("keeps C until its new comparison row arrives and preserves an explicit older week", async () => {
    const document = history();
    const old = document.payload.weeks.find((week) => week.gameweek === 5)!;
    const next = { ...structuredClone(old), gameweek: 6 };
    const tree = (value: SuggestionHistory) => (
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={["/league/352490/members/101/vs"]}>
          {withLeague(<LeagueMemberVsView history={value} />)}
        </MemoryRouter>
      </LanguageProvider>
    );
    const shown = render(tree(document));
    expect(screen.getByRole("heading", { level: 2, name: weekWord(5) })).toBeVisible();
    const update = (six: WeekReview, later: WeekReview[] = []) =>
      shown.rerender(
        tree({
          ...document,
          payload: { ...document.payload, weeks: [document.payload.weeks[0]!, old, six, ...later] },
        }),
      );
    update({ ...next, actual: null, actual_reason: "not_available", net_difference: null });
    expect(screen.getByRole("heading", { level: 2, name: weekWord(5) })).toBeVisible();
    expect(screen.getByTestId("vs-net-bars")).toHaveAccessibleName(
      `${copy.squadopt} 40, ${copy.you} 35`,
    );
    update(next);
    expect(screen.getByRole("heading", { level: 2, name: weekWord(6) })).toBeVisible();
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[0]!);
    expect(screen.getByRole("heading", { level: 2, name: weekWord(4) })).toBeVisible();
    update(next, [{ ...structuredClone(next), gameweek: 7 }]);
    expect(screen.getByRole("heading", { level: 2, name: weekWord(4) })).toBeVisible();
    expect(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")).toHaveLength(4);
  });

  it("opens on the latest settled week, says what the plan would have scored, and offers the other weeks", async () => {
    open(language, history());
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: weekWord(5) })).toBeInTheDocument();
    // Week 5: the plan 40, the member 35, in SquadOpt's favour.
    expect(screen.getByTestId("vs-net-bars")).toHaveAccessibleName(
      `${copy.squadopt} 40, ${copy.you} 35`,
    );
    // The bars say it; no sentence repeats the two scores under them.
    expect(screen.queryByTestId("vs-headline")).toBeNull();
    expect(screen.getByTestId("vs-week").querySelector("figcaption")).toBeNull();
    expect(screen.getByText(copy.noDetails)).toBeInTheDocument();
    expect(screen.queryByTestId("vs-breakdown")).toBeNull();
    expect(screen.getByTestId("vs-net-bars")).toBeInTheDocument();
    const strip = within(screen.getByTestId("vs-week-strip"));
    const weeksInStrip = strip.getAllByRole("button");
    expect(weeksInStrip.map((b) => b.getAttribute("aria-pressed"))).toEqual(["false", "true"]);
    expect(weeksInStrip[1]).toHaveAccessibleName(`${weekWord(5)}, +5`);
    await userEvent.click(weeksInStrip[0]!);
    expect(screen.getByRole("heading", { level: 2, name: weekWord(4) })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(AS_A_CHANCE);
    expect(document.body.textContent).not.toMatch(AS_A_CAVEAT);
  });

  it("shows, for a week with details, what the plan said, what the member did and the squad", async () => {
    open(language, history());
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[0]!);
    // Week 4: the plan 20, the member 22, in the member's favour.
    expect(screen.getByTestId("vs-net-bars")).toHaveAccessibleName(
      `${copy.squadopt} 20, ${copy.you} 22`,
    );
    const said = within(screen.getByRole("heading", { name: copy.said }).closest("section")!);
    expect(said.getAllByText(/Player 20 →/).length).toBeGreaterThan(0);
    expect(said.getAllByText("Player 8").length).toBeGreaterThan(0);
    // The first plan is the one shown: no list of the week's other plans follows it.
    expect(said.queryByRole("heading", { level: 3 })).toBeNull();
    expect(said.queryByText(/Fark yarat|Make the Difference|Ortak koru|Hold the Gap/)).toBeNull();
    const did = within(screen.getByRole("heading", { name: copy.did }).closest("section")!);
    expect(did.getByText("Player 9")).toBeInTheDocument();
    expect(did.getByText("Player 3")).toBeInTheDocument();
    expect(did.getByText("Player 5")).toBeInTheDocument();
    // Hidden by its wrapper: a table hidden on its own kept its full width and made the
    // page scroll sideways.
    const table = screen.getByTestId("vs-breakdown");
    expect(table).not.toHaveClass("visually-hidden");
    expect(table.parentElement).toHaveClass("visually-hidden");
    expect(screen.getByTestId("vs-difference-bars")).toBeInTheDocument();
    // SquadOpt's squad stands closed under its name until a tap opens it.
    const squadName = screen.getByText(copy.squad, { selector: "summary" });
    expect(squadName.closest("details")).not.toHaveAttribute("open");
    expect(squadName.closest("details")).toHaveAttribute("data-zone", "vs-squad");
    expect(screen.getByRole("region", { name: copy.squad })).not.toBeVisible();
    await userEvent.click(squadName);
    const squad = screen.getByRole("region", { name: copy.squad });
    expect(squad).toBeVisible();
    expect(within(squad).getAllByRole("row").length).toBeGreaterThan(11);
    // One points column: its heading and its figures share the right-aligned column class.
    const headings = within(squad).getAllByRole("columnheader");
    expect(headings).toHaveLength(2);
    const firstRow = within(squad).getAllByRole("row")[1]!;
    for (const cell of [headings[1]!, within(firstRow).getByRole("cell")]) {
      expect(cell.className).toMatch(/number/);
    }
    // The eleven first, then the bench, then the total the plan's points add up to.
    const rows = within(squad).getAllByRole("row").slice(1);
    expect(rows.slice(0, 11).every((row) => row.dataset.role === "starter")).toBe(true);
    expect(rows.slice(11, 15).every((row) => row.dataset.role === "bench")).toBe(true);
    const total = rows.at(-1)!;
    expect(total).toHaveTextContent(MESSAGES[language].suggestionHistory.total);
    const week = history().payload.weeks[0]!;
    expect(within(total).getByRole("cell")).toHaveTextContent(String(week.suggested!.gross_points));
    // The captain's points stand as they counted.
    const captain = week.players.find((player) => player.captain)!;
    const captainRow = rows.find((row) => row.textContent!.includes(`${captain.name} C`))!;
    expect(within(captainRow).getByRole("cell")).toHaveTextContent(String(captain.counted_points));
  });

  it("opens each week with SquadOpt's squad closed, whatever the last week left open", async () => {
    open(language, history());
    const squadName = () => screen.getByText(copy.squad, { selector: "summary" });
    await userEvent.click(squadName());
    expect(squadName().closest("details")).toHaveAttribute("open");
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[0]!);
    expect(screen.getByRole("heading", { level: 2, name: weekWord(4) })).toBeInTheDocument();
    expect(squadName().closest("details")).not.toHaveAttribute("open");
  });

  it("keeps the member's transfers open up to three and closed under their count from four", async () => {
    /** Week 4 alone, the member's transfers `count` long. */
    const transfers = (count: number): SuggestionHistory => {
      const document = history();
      const week = document.payload.weeks[0]!;
      week.actual!.details!.transfers = Array.from({ length: count }, (_, index) => ({
        player_out: `Former ${index + 1}`,
        player_in: {
          player_id: 40 + index,
          name: `Arrival ${index + 1}`,
          points: index,
          multiplier: 1,
          counted_points: index,
        },
      }));
      return { ...document, payload: { ...document.payload, weeks: [week] } };
    };
    const did = () => screen.getByRole("heading", { name: copy.did }).closest("section")!;

    open(language, transfers(3));
    expect(did().querySelector("details")).toBeNull();
    expect(within(did()).queryByText(copy.transferCount(3))).toBeNull();
    const three = within(did()).getAllByRole("listitem");
    expect(three).toHaveLength(3);
    for (const move of three) expect(move).toBeVisible();
    cleanup();

    open(language, transfers(4));
    const count = within(did()).getByText(copy.transferCount(4));
    expect(count.tagName).toBe("SUMMARY");
    const list = count.closest("details")!;
    expect(list).not.toHaveAttribute("open");
    expect(within(did()).getByText("Arrival 4")).not.toBeVisible();
    await userEvent.click(count);
    expect(list).toHaveAttribute("open");
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(within(did()).getByText("Arrival 4")).toBeVisible();
  });

  it("shows no figure for a move whose player shares his name with another of the plan's", async () => {
    const base = history();
    const [four, ...rest] = base.payload.weeks;
    // The game names two of the plan's players "Player 8": the move cannot tell which came in.
    const twin = four!.players.find((player) => player.name !== "Player 8" && !player.captain)!;
    const document: SuggestionHistory = {
      ...base,
      payload: {
        ...base.payload,
        weeks: [
          {
            ...four!,
            players: four!.players.map((player) =>
              player === twin ? { ...player, name: "Player 8" } : player,
            ),
          },
          ...rest,
        ],
      },
    };
    open(language, document);
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[0]!);
    const said = within(screen.getByRole("heading", { name: copy.said }).closest("section")!);
    const move = said.getAllByText(/Player 20 →/)[0]!.closest("li")!;
    expect(move).toHaveTextContent(copy.pointsOf("—"));
  });
  it("names a chip or a transfer penalty only on the side that had one", async () => {
    open(language, history());
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[0]!);
    // Week 4: both sides paid a penalty and nobody played a chip.
    const side = (title: string) =>
      within(screen.getByRole("heading", { name: title }).closest("section")!);
    expect(side(copy.said).getByText(copy.hits)).toBeInTheDocument();
    expect(side(copy.did).getByText(copy.hits)).toBeInTheDocument();
    expect(screen.queryByText(copy.chip)).toBeNull();
    expect(document.body.textContent).not.toMatch(/sayıldı|counted/);
    // Week 5: nobody paid one, so neither card nor the difference names it.
    await userEvent.click(within(screen.getByTestId("vs-week-strip")).getAllByRole("button")[1]!);
    expect(screen.queryByText(copy.hits)).toBeNull();
  });

  it("names the chip on each side that played one", () => {
    const document = structuredClone(history());
    const week = document.payload.weeks[0]!;
    week.suggested!.chip = "bboost";
    week.actual!.details!.captain = {
      ...week.actual!.details!.captain,
      multiplier: 3,
      counted_points: 18,
    };
    open(language, { ...document, payload: { ...document.payload, weeks: [week] } });
    const words = MESSAGES[language].suggestionHistory;
    const side = (title: string) =>
      within(screen.getByRole("heading", { name: title }).closest("section")!);
    expect(side(copy.said).getByText(words.bboost)).toBeInTheDocument();
    expect(side(copy.did).getByText(words.triple)).toBeInTheDocument();
  });

  it("says there is no record where no week has both sides", () => {
    const document = history();
    document.payload.weeks = [document.payload.weeks[1]!];
    open(language, document);
    expect(screen.getByText(MESSAGES[language].suggestionHistory.empty)).toBeInTheDocument();
  });
});

describe("where the difference came from", () => {
  it("splits the week's difference into captain, transfers, hits and the rest, which add up", () => {
    const week = history().payload.weeks[0]!;
    const parts = breakdown(week)!;
    // Captain: the plan's bonus (2) less the member's (12 counted − 6 points = 6).
    expect(parts.captain).toBe(2 - 6);
    // Transfers: the plan brought in Player 8 (his points that week) less the member's two.
    const eight = week.players.find((player) => player.name === "Player 8")!.realized_points;
    expect(parts.transfers).toBe(eight - 3);
    // Hits: the member paid 8, the plan 4; the plan saved 4.
    expect(parts.hits).toBe(4);
    expect(parts.captain + parts.transfers + parts.hits + parts.lineup).toBeCloseTo(
      week.net_difference!,
      9,
    );
  });

  it("is nothing without the member's details", () => {
    expect(breakdown(history().payload.weeks[2]!)).toBeNull();
  });
});
