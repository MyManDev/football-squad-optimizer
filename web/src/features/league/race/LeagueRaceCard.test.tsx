/**
 * The league race card (#1135): the viewer's line brought forward with its gained and lost
 * weeks marked, the leader's where the page knows no viewer, and nothing to choose or step
 * through: no member list, no week arrows, no list of the places that changed and no table
 * of one member's weeks. Fifty members on fixed rows that never meet over the latest eight
 * weeks, a chart as wide as its page, and the race on the league table page.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity, stubTree, withLeague } from "../../../testSupport/league";
import {
  RACE_SYSTEM,
  raceMember,
  raceScoreboard,
  raceWeek,
} from "../../../testSupport/raceScoreboard";
import { LeagueMembersPage, LeagueMembersView } from "../pages/LeagueMembersPage";
import { LeagueDataMissing } from "../dataErrors";
import type { EntryView, LeagueViewEnvelope, Scoreboard } from "../types";
import {
  leagueRace,
  RACE_COLUMN,
  RACE_COLUMN_MAX,
  RACE_LEFT,
  RACE_RIGHT,
  RACE_WEEKS,
  raceColumn,
} from "./leagueRace";
import { LeagueRaceCard, RACE_ROW } from "./LeagueRaceCard";

afterEach(cleanup);
beforeEach(() => forgetIdentity());

const COPY = MESSAGES.tr.leagueMembers;
const MEMBERS = [raceMember(11), raceMember(22), raceMember(33), RACE_SYSTEM];
// Week 2: 22 overtakes 11; week 3: nobody moves.
const RACE = leagueRace(
  raceScoreboard([
    raceWeek(1, { 11: 70, 22: 60, 33: 50 }),
    raceWeek(2, { 11: 120, 22: 125, 33: 90 }),
    raceWeek(3, { 11: 180, 22: 185, 33: 140 }),
  ]),
  MEMBERS,
)!;

function show(
  viewerEntry: number | null = null,
  language: Language = "tr",
  members: readonly EntryView[] = MEMBERS,
) {
  return render(
    <LanguageProvider initialLanguage={language}>
      <LeagueRaceCard race={RACE} members={members} viewerEntry={viewerEntry} />
    </LanguageProvider>,
  );
}

const chart = () => screen.getByRole("img");
/** The drawing of the place numbers, which stands beside the weeks and never scrolls. */
const placesOf = (container: HTMLElement) =>
  container.querySelector("text[data-place]")!.closest("svg")!;
const highlightedEntry = (container: HTMLElement) =>
  Number(container.querySelector("[data-highlighted]")!.getAttribute("data-entry"));
const marks = (container: HTMLElement) =>
  [...container.querySelectorAll("circle")].map((mark) => mark.getAttribute("data-move"));
/** The x of each gameweek's label, left to right. */
const weekLabels = (container: HTMLElement) =>
  [...container.querySelectorAll("text:not([data-place])")].map((label) =>
    Number(label.getAttribute("x")),
  );

describe("the line brought forward", () => {
  it.each(["tr", "en"] as const)(
    "is the viewer's, on top, with the week the place was gained marked (%s)",
    (language) => {
      const copy = MESSAGES[language].leagueMembers;
      const { container } = show(22, language);
      expect(highlightedEntry(container)).toBe(22);
      expect(chart()).toHaveAccessibleName(copy.raceChart("M22"));
      // Drawn last, so it runs over every other line.
      expect([...container.querySelectorAll("path")].at(-1)).toHaveAttribute("data-entry", "22");
      // Second in week 1, first from week 2.
      expect(marks(container)).toEqual([null, "gained", null]);
      expect(container.textContent).not.toMatch(AS_A_CHANCE);
      expect(container.textContent).not.toMatch(AS_A_CAVEAT);
    },
  );

  it("marks the week the viewer lost a place", () => {
    const { container } = show(11);
    expect(highlightedEntry(container)).toBe(11);
    expect(marks(container)).toEqual([null, "lost", null]);
  });

  it("is the leader's where the page knows no viewer, and a tap on another line keeps it", () => {
    const { container } = show();
    expect(highlightedEntry(container)).toBe(22);
    fireEvent.click(container.querySelector('[data-entry="11"]')!);
    expect(highlightedEntry(container)).toBe(22);
    expect(container.querySelectorAll("[data-highlighted]")).toHaveLength(1);
  });

  it("calls a member with neither a manager nor a team an unknown member, never a number", () => {
    const members = MEMBERS.map((member) =>
      member.entry_id === 33 ? { ...member, manager_name: null, team_name: null } : member,
    );
    show(33, "tr", members);
    expect(chart()).toHaveAccessibleName(COPY.raceChart(COPY.unknownMember));
    expect(screen.queryByText("33", { exact: false })).toBeNull();
  });
});

describe("the card", () => {
  it.each(["tr", "en"] as const)(
    "has no member list, no week arrows, no list of changed places and no member's table (%s)",
    (language) => {
      const { container } = show(22, language);
      expect(screen.queryByRole("combobox")).toBeNull();
      expect(screen.queryByRole("button")).toBeNull();
      expect(screen.queryByRole("list")).toBeNull();
      expect(screen.queryByRole("table")).toBeNull();
      // Its one heading is its own; no week heads a list under it.
      expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual([
        MESSAGES[language].leagueMembers.raceTitle,
      ]);
      // No band marks a chosen week, and no point gaps are listed.
      expect(container.querySelector("rect")).toBeNull();
      expect(container.querySelector("[data-gap]")).toBeNull();
    },
  );

  it("names what scrolls sideways and lets the keyboard reach it", () => {
    const { container } = show(22);
    const scrolling = screen.getByRole("region", { name: COPY.raceChart("M22") });
    expect(scrolling).toContainElement(chart());
    expect(scrolling).toHaveAttribute("tabindex", "0");
    // The place numbers stand beside what scrolls, so they stay in view at any week.
    expect(scrolling).not.toContainElement(
      container.querySelector<SVGTextElement>("text[data-place]"),
    );
  });
});

describe("a league of fifty over a season", () => {
  const members: EntryView[] = Array.from({ length: 50 }, (_, index) => raceMember(100 + index));
  const weeks = Array.from({ length: 38 }, (_, gameweek) =>
    raceWeek(
      gameweek + 1,
      Object.fromEntries(
        members.map((member, index) => [
          member.entry_id!,
          (gameweek + 1) * 50 + ((index * 7 + gameweek * 3) % 50),
        ]),
      ),
    ),
  );
  const race = leagueRace(raceScoreboard(weeks), members)!;

  it("draws the latest eight weeks, every place on its own row and every week in its own column, unscaled", () => {
    const { container } = render(
      <LanguageProvider initialLanguage="tr">
        <LeagueRaceCard race={race} members={members} />
      </LanguageProvider>,
    );
    expect(race.gameweeks).toEqual(Array.from({ length: RACE_WEEKS }, (_, index) => 31 + index));
    expect(
      [...container.querySelectorAll("text:not([data-place])")].map((label) => label.textContent),
    ).toEqual(race.gameweeks.map(String));
    // The place numbers and the weeks beside them, each drawn one to one, the weeks from
    // where the numbers end.
    const places = placesOf(container);
    const svg = chart();
    expect(places.getAttribute("viewBox")).toBe(
      `0 0 ${places.getAttribute("width")} ${places.getAttribute("height")}`,
    );
    expect(svg.getAttribute("viewBox")).toBe(
      `${places.getAttribute("width")} 0 ${svg.getAttribute("width")} ${svg.getAttribute("height")}`,
    );
    const rows = [...container.querySelectorAll("text[data-place]")].map((label) =>
      Number(label.getAttribute("y")),
    );
    expect(rows).toHaveLength(race.places);
    const gaps = rows.slice(1).map((value, index) => value - rows[index]!);
    expect(new Set(gaps)).toEqual(new Set([RACE_ROW]));
    expect(Number(places.getAttribute("width")) + Number(svg.getAttribute("width"))).toBe(
      RACE_LEFT + (RACE_WEEKS - 1) * RACE_COLUMN + RACE_RIGHT,
    );
    // One line for each member, through each of the eight weeks.
    const lines = [...container.querySelectorAll("path")];
    expect(lines).toHaveLength(members.length);
    for (const line of lines) expect(line.getAttribute("d")!.match(/[ML]/g)).toHaveLength(8);
  });
});

describe("a chart as wide as its page", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  /**
   * A chart region `width` pixels wide, as a browser's layout would report it. The function
   * it returns resizes the region to another width.
   */
  function laidOut(width: number) {
    let resized = () => {};
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          resized = callback;
        }
        observe() {}
        disconnect() {}
      },
    );
    const clientWidth = vi
      .spyOn(HTMLElement.prototype, "clientWidth", "get")
      .mockReturnValue(width);
    return (next: number) => {
      clientWidth.mockReturnValue(next);
      act(() => resized());
    };
  }

  it("fits the eight weeks on a 360 px phone and wider, and keeps the narrowest column below", () => {
    // The chart's region on a 390, a 375 and a 360 px phone: the eight weeks fit.
    expect(raceColumn(RACE_WEEKS, 358)).toBe(44);
    expect(raceColumn(RACE_WEEKS, 343)).toBe(41);
    expect(raceColumn(RACE_WEEKS, 328)).toBe(39);
    // On a 320 px phone they do not, and the chart scrolls.
    expect(raceColumn(RACE_WEEKS, 288)).toBe(RACE_COLUMN);
    expect(raceColumn(RACE_WEEKS, null)).toBe(RACE_COLUMN);
    expect(raceColumn(1, 1100)).toBe(RACE_COLUMN);
  });

  it("stretches the weeks to fill a wider page, up to the widest column", () => {
    // Eight weeks across a 600 px column, and across the members page's 1100 px content
    // column at 1440 px.
    expect(raceColumn(RACE_WEEKS, 600)).toBe(78);
    expect(raceColumn(RACE_WEEKS, 1100)).toBe(RACE_COLUMN_MAX);
    expect(raceColumn(3, 1100)).toBe(RACE_COLUMN_MAX);
  });

  it("draws every row, line and mark on the stretched column, unscaled", () => {
    laidOut(1100);
    const { container } = show();
    const places = placesOf(container);
    const svg = chart();
    const column = raceColumn(3, 1100);
    const weeks = [0, 1, 2].map((index) => RACE_LEFT + index * column);
    // The place numbers and the weeks beside them reach as far as the stretched columns, the
    // weeks drawn one to one from where the numbers end.
    expect(Number(places.getAttribute("width")) + Number(svg.getAttribute("width"))).toBe(
      weeks[2]! + RACE_RIGHT,
    );
    expect(svg.getAttribute("viewBox")).toBe(
      `${places.getAttribute("width")} 0 ${svg.getAttribute("width")} ${svg.getAttribute("height")}`,
    );
    const [start] = svg.getAttribute("viewBox")!.split(" ").map(Number);
    const placesEnd = Number(container.querySelector("text[data-place]")!.getAttribute("x"));
    expect(start!).toBeGreaterThan(placesEnd);
    // Each week's label, each of the brought-forward line's marks and every point of every
    // line stand on the stretched column.
    expect(weekLabels(container)).toEqual(weeks);
    const marks = [...container.querySelectorAll("circle")].map((mark) =>
      Number(mark.getAttribute("cx")),
    );
    expect(marks).toEqual(weeks);
    const lines = [...container.querySelectorAll("path")];
    expect(lines).toHaveLength(3);
    for (const line of lines) {
      const points = [...line.getAttribute("d")!.matchAll(/[ML](\S+) /g)].map((point) =>
        Number(point[1]),
      );
      expect(points).toEqual(weeks);
    }
    // The rows keep their height.
    const rows = [...container.querySelectorAll("text[data-place]")].map((label) =>
      Number(label.getAttribute("y")),
    );
    expect(rows.slice(1).map((value, index) => value - rows[index]!)).toEqual([RACE_ROW, RACE_ROW]);
  });

  it("draws the weeks again on the new column when the page is resized", () => {
    const resize = laidOut(1100);
    const { container } = show();
    expect(weekLabels(container)).toEqual(
      [0, 1, 2].map((index) => RACE_LEFT + index * raceColumn(3, 1100)),
    );
    resize(200);
    const column = raceColumn(3, 200);
    expect(column).not.toBe(raceColumn(3, 1100));
    expect(weekLabels(container)).toEqual([0, 1, 2].map((index) => RACE_LEFT + index * column));
  });
});

describe("the card's stylesheet", () => {
  const css = readFileSync(join(__dirname, "LeagueRaceCard.module.css"), "utf-8");
  const rule = (selector: string) =>
    css.match(
      new RegExp(`(?:^|\\n)${selector.replace(/[.[\]]/g, "\\$&")}\\s*\\{([^}]*)\\}`),
    )?.[1] ?? "";

  it("scrolls the chart inside itself, never the page", () => {
    expect(rule(".race")).toMatch(/grid-template-columns: minmax\(0, 1fr\)/);
    expect(rule(".chart")).toMatch(/overflow-x: auto/);
  });

  it("draws the line brought forward in the primary ink, over the others' hairlines", () => {
    expect(rule(".line")).toMatch(/stroke: var\(--color-line\)/);
    expect(rule(".line[data-highlighted]")).toMatch(/stroke: var\(--color-primary\)/);
  });
});

describe("on the league table page", () => {
  const humans = mockLeagueMembersEnvelope.payload.members.filter(
    (member) => member.member_kind === "human",
  );
  const totals = (base: number) =>
    Object.fromEntries(humans.map((member, index) => [member.entry_id!, base - index * 3]));
  const board = raceScoreboard([raceWeek(1, totals(60)), raceWeek(2, totals(120))]);

  function view(scoreboard: Scoreboard | null) {
    return render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={["/league/352490/members"]}>
          {withLeague(
            <LeagueMembersView envelope={mockLeagueMembersEnvelope} scoreboard={scoreboard} />,
          )}
        </MemoryRouter>
      </LanguageProvider>,
    );
  }

  it("draws the race under the table from the scoreboard it is given", () => {
    view(board);
    const race = screen.getByRole("region", { name: COPY.raceTitle });
    expect(within(race).getByRole("img")).toBeInTheDocument();
  });

  it("brings the viewer's own line forward, and the leader's for a visitor not yet known", () => {
    const viewer = humans[2]!;
    claimIn(viewer.entry_id);
    const { container, unmount } = view(board);
    expect(highlightedEntry(container)).toBe(viewer.entry_id);
    unmount();
    forgetIdentity();
    expect(highlightedEntry(view(board).container)).toBe(humans[0]!.entry_id);
  });

  it("draws nothing without a scoreboard", () => {
    view(null);
    expect(screen.queryByRole("region", { name: COPY.raceTitle })).toBeNull();
  });

  function page(scoreboard: () => Promise<LeagueViewEnvelope<Scoreboard>>) {
    stubTree({ scoreboard: vi.fn(scoreboard) });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <LanguageProvider initialLanguage="tr">
          <MemoryRouter initialEntries={["/league/352490/members"]}>
            {withLeague(<LeagueMembersPage />)}
          </MemoryRouter>
        </LanguageProvider>
      </QueryClientProvider>,
    );
  }

  it("reads the scoreboard for the race on the page itself", async () => {
    page(async () => ({ ...mockLeagueMembersEnvelope, payload: board }));
    expect(await screen.findByRole("region", { name: COPY.raceTitle })).toBeInTheDocument();
  });

  it("draws no race when the scoreboard is not published", async () => {
    page(() => Promise.reject(new LeagueDataMissing("scoreboard.json")));
    await screen.findAllByRole("table");
    expect(screen.queryByRole("region", { name: COPY.raceTitle })).toBeNull();
  });
});
