/**
 * The weekly scoreboard at the bottom of the League page, where the League Analysis page's
 * one table now stands: under the table and the race, with each column it has a figure for
 * (the Top-100 mean and the highest score among them), the notice in its place while it is
 * not published, and no caveat.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { forgetIdentity, stubTree, withLeague } from "../../../testSupport/league";
import { raceScoreboard, raceWeek } from "../../../testSupport/raceScoreboard";
import type { LeagueTree } from "../data";
import { LeagueDataMissing } from "../dataErrors";
import { forwarder } from "../forwarder/client";
import type { Scoreboard } from "../types";
import { LeagueMembersPage } from "./LeagueMembersPage";

const VIEW = mockLeagueMembersEnvelope.payload;
const HUMANS = VIEW.members.filter((member) => member.member_kind === "human");
const totals = (base: number) =>
  Object.fromEntries(HUMANS.map((member, index) => [member.entry_id!, base - index * 3]));

/** Two finished weeks, each column with a figure in some week and the cumulative row. */
const BOARD: Scoreboard = {
  ...raceScoreboard([
    {
      ...raceWeek(1, totals(60)),
      members_mean_net: 54.3,
      average_entry_score: 50,
      highest_score: 131,
      top100: { gameweek: 1, basis: "net", mean_score: 71.2, cohort_size: 100, final: true },
    },
    { ...raceWeek(2, totals(120)), members_mean_net: 58.1, average_entry_score: 48 },
  ]),
  season: VIEW.season,
  league_id: VIEW.league_id,
  cumulative: {
    through_gameweek: 2,
    gameweeks: [1, 2],
    members_mean_total_points: 112.4,
    members_counted: HUMANS.length,
    average_entry_score: 98,
  },
};

const published = () =>
  vi
    .fn<LeagueTree["scoreboard"]>()
    .mockResolvedValue({ ...mockLeagueMembersEnvelope, payload: BOARD });
const notPublished = () =>
  vi.fn<LeagueTree["scoreboard"]>().mockRejectedValue(new LeagueDataMissing("scoreboard.json"));

beforeEach(() => {
  forgetIdentity();
  // The table reads each team's season for the chips it has left: here the game has none.
  vi.spyOn(forwarder, "entrySeason").mockResolvedValue({ ok: false, reason: "entry_not_found" });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function page(language: Language, scoreboard: LeagueTree["scoreboard"]) {
  stubTree({ scoreboard });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={["/league/352490/members"]}>
          {withLeague(<LeagueMembersPage />)}
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

describe.each(["tr", "en"] as const)("the League page's weekly scoreboard in %s", (language) => {
  const copy = MESSAGES[language];
  const board = copy.leagueScoreboard;
  const figures = [
    board.figures.members,
    board.figures.top100,
    board.figures.average,
    board.figures.highest,
  ];

  it("closes the page, under the table and the race, with every column it has figures for", async () => {
    const { container } = page(language, published());
    const scoreboard = await screen.findByRole("table", { name: board.caption(figures) });
    // The league's name heads the page; the race and then the scoreboard come under it.
    expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual([
      VIEW.league_name,
      copy.leagueMembers.raceTitle,
      board.title,
    ]);
    const tables = screen.getAllByRole("table");
    expect(tables.at(-1)).toBe(scoreboard);
    expect(
      within(scoreboard)
        .getAllByRole("columnheader")
        .map((header) => header.textContent),
    ).toEqual([board.gameweek, board.members, board.top100, board.average, board.highest]);
    expect(
      within(scoreboard)
        .getAllByRole("rowheader")
        .map((header) => header.textContent),
    ).toEqual(["1", "2", board.cumulative(2)]);
    // Nothing in it leaves the page.
    expect(scoreboard.closest("section")!.querySelector("a")).toBeNull();
    const text = container.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });

  it("says in its place that it is not published yet, under the league's table", async () => {
    const { container } = page(language, notPublished());
    expect(await screen.findByText(board.notPublished)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: board.title })).toBeInTheDocument();
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(screen.queryByRole("region", { name: copy.leagueMembers.raceTitle })).toBeNull();
    const text = container.textContent ?? "";
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toMatch(AS_A_CAVEAT);
  });
});
