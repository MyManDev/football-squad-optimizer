/**
 * The league race card (#1135): one timeline with a rank change, the line brought forward
 * by a tap or by the member list with its gained and lost weeks marked, the gameweeks
 * stepped through with whose place changed, no list of point gaps under the table, fifty members on fixed rows that never meet, and the
 * stylesheet's motion tokens and thumb-sized controls.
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
import { forgetIdentity, stubTree, withLeague } from "../../../testSupport/league";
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

function show(initialEntry: number | null = null, language: Language = "tr") {
  return render(
    <LanguageProvider initialLanguage={language}>
      <LeagueRaceCard race={RACE} members={MEMBERS} initialEntry={initialEntry} />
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
const step = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
/** The selected week's band, drawn inside the plot's clip. */
const bandOf = (container: HTMLElement) =>
  container.querySelector("g[clip-path] rect") as SVGRectElement;

describe("one timeline with a rank change", () => {
  it("keeps the current timeline endpoint when a new checked week has no member rows", () => {
    const board = raceScoreboard([
      raceWeek(1, { 11: 70, 22: 60 }),
      raceWeek(2, { 11: 120, 22: 125 }),
      raceWeek(3, {}),
    ]);
    const race = leagueRace(board, MEMBERS)!;
    render(
      <LanguageProvider initialLanguage="tr">
        <LeagueRaceCard race={race} members={MEMBERS} />
      </LanguageProvider>,
    );
    expect(screen.getByText(COPY.raceWeek(2))).toBeInTheDocument();
    expect(screen.queryByText(COPY.raceWeek(3))).toBeNull();
    expect(screen.getByRole("button", { name: COPY.raceNext })).toBeDisabled();
  });

  it.each(["tr", "en"] as const)(
    "brings the viewer's line forward with the week the place was gained marked (%s)",
    (language) => {
      const copy = MESSAGES[language].leagueMembers;
      const { container } = show(22, language);
      expect(highlightedEntry(container)).toBe(22);
      expect(chart()).toHaveAccessibleName(copy.raceChart("M22"));
      // Second in week 1, first from week 2.
      expect(marks(container)).toEqual([null, "gained", null]);
      expect(container.textContent).not.toMatch(AS_A_CHANCE);
      expect(container.textContent).not.toMatch(AS_A_CAVEAT);
    },
  );

  it("lists whose place changed in the week stepped to, and has no such list for the first week", () => {
    const { container } = show(22);
    expect(screen.getByText(COPY.raceWeek(3))).toBeInTheDocument();
    expect(screen.getByText(COPY.raceNoMoves)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: COPY.raceNext })).toBeDisabled();
    step(COPY.racePrevious);
    expect(screen.getByText(COPY.raceWeek(2))).toBeInTheDocument();
    // The list is headed by the week stepped to, never by "this week".
    expect(screen.getByRole("heading", { name: COPY.raceMoved(2) })).toBeInTheDocument();
    const moved = [...container.querySelectorAll("li[data-move]")].map((row) => [
      row.getAttribute("data-move"),
      row.textContent,
    ]);
    expect(moved).toEqual([
      ["gained", `${COPY.raceMove("M22", 2, 1)}+1`],
      ["lost", `${COPY.raceMove("M11", 1, 2)}−1`],
    ]);
    step(COPY.racePrevious);
    expect(screen.getByText(COPY.raceWeek(1))).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: COPY.raceMoved(1) })).toBeNull();
    expect(screen.queryByText(COPY.raceNoMoves)).toBeNull();
    expect(screen.getByRole("button", { name: COPY.racePrevious })).toBeDisabled();
  });

  it("moves the week's band to the gameweek stepped to", () => {
    const { container } = show();
    const band = () => bandOf(container).style.transform;
    const last = band();
    step(COPY.racePrevious);
    expect(band()).not.toBe(last);
    expect(band()).toBe(`translateX(${32 + RACE_COLUMN}px)`);
  });

  it("names what scrolls sideways and lets the keyboard reach it: the chart and its table", () => {
    const { container } = show(22);
    const scrolling = screen.getByRole("region", { name: COPY.raceChart("M22") });
    expect(scrolling).toContainElement(chart());
    expect(scrolling).toHaveAttribute("tabindex", "0");
    // The place numbers stand beside what scrolls, so they stay in view at any week.
    expect(scrolling).not.toContainElement(
      container.querySelector<SVGTextElement>("text[data-place]"),
    );
    const table = screen.getByRole("region", { name: "M22" });
    expect(table).toContainElement(screen.getByRole("table", { name: "M22" }));
    expect(table).toHaveAttribute("tabindex", "0");
  });
});

describe("bringing a line forward", () => {
  it("takes the line tapped, its marks and its row of places", () => {
    const { container } = show(22);
    fireEvent.click(container.querySelector('[data-entry="11"]')!);
    expect(highlightedEntry(container)).toBe(11);
    expect(marks(container)).toEqual([null, "lost", null]);
    const table = screen.getByRole("table", { name: "M11" });
    expect(
      within(table)
        .getAllByRole("rowheader")
        .map((cell) => cell.textContent),
    ).toEqual([COPY.raceGameweek, COPY.racePlaces, COPY.racePoints]);
    expect(
      within(table)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["1", "2", "2", "70", "120", "180"]);
  });

  it("calls a member with neither a manager nor a team an unknown member, never a number", () => {
    const members = MEMBERS.map((member) =>
      member.entry_id === 33 ? { ...member, manager_name: null, team_name: null } : member,
    );
    render(
      <LanguageProvider initialLanguage="tr">
        <LeagueRaceCard race={RACE} members={members} />
      </LanguageProvider>,
    );
    const list = screen.getByLabelText(COPY.raceMember);
    expect(within(list).getByRole("option", { name: COPY.unknownMember })).toHaveValue("33");
    expect(screen.queryByText("#33", { exact: false })).toBeNull();
  });

  it("takes the member chosen from the list, and opens on the first place without one", () => {
    const { container } = show();
    expect(highlightedEntry(container)).toBe(22);
    fireEvent.change(screen.getByLabelText(COPY.raceMember), { target: { value: "33" } });
    expect(highlightedEntry(container)).toBe(33);
    expect(container.querySelector("svg g:last-of-type")).toHaveAttribute("data-entry", "33");
  });
});

describe("under the rank table", () => {
  it.each(["tr", "en"] as const)("lists no point gaps to the neighbours (%s)", (language) => {
    const { container } = render(
      <LanguageProvider initialLanguage={language}>
        <LeagueRaceCard race={RACE} members={MEMBERS} initialEntry={11} />
      </LanguageProvider>,
    );
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(container.querySelector("[data-gap]")).toBeNull();
    expect(container.querySelector("ol")).toBeNull();
    expect(container.textContent).not.toMatch(/puan farkları|Öndekine|Arkadakine|Point gaps/);
    expect(document.body.textContent).not.toMatch(AS_A_CHANCE);
    expect(document.body.textContent).not.toMatch(AS_A_CAVEAT);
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

  it("gives every place its own row and every week its own column, unscaled", () => {
    const { container } = render(
      <LanguageProvider initialLanguage="tr">
        <LeagueRaceCard race={race} members={members} />
      </LanguageProvider>,
    );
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
      32 + 37 * RACE_COLUMN + 18,
    );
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

  it("keeps the narrowest column where the weeks do not fit, so a phone scrolls as before", () => {
    expect(raceColumn(12, 358)).toBe(RACE_COLUMN);
    expect(raceColumn(12, null)).toBe(RACE_COLUMN);
    expect(raceColumn(1, 1100)).toBe(RACE_COLUMN);
  });

  it("stretches the weeks to fill a wide page, up to the widest column", () => {
    // Twelve weeks across the members page's 1100 px content column at 1440 px.
    expect(raceColumn(12, 1100)).toBe(95);
    expect(raceColumn(3, 1100)).toBe(RACE_COLUMN_MAX);
  });

  it("draws every row, line, mark and the week's band on the stretched column, unscaled", () => {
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
    // Each week's label, each of the brought-forward line's marks and every point of every
    // line stand on the stretched column.
    const labels = [...container.querySelectorAll("text:not([data-place])")].map((label) =>
      Number(label.getAttribute("x")),
    );
    expect(labels).toEqual(weeks);
    const marks = [...container.querySelectorAll("circle")].map((mark) =>
      Number(mark.getAttribute("cx")),
    );
    expect(marks).toEqual(weeks);
    const lines = [...container.querySelectorAll("path")];
    expect(lines).toHaveLength(6);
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
    // The band keeps the narrowest column's width, centred on the last week, inside a clip
    // that starts right of the place numbers and ends with the chart.
    const band = bandOf(container);
    expect(band.getAttribute("width")).toBe(String(RACE_COLUMN));
    expect(Number(band.getAttribute("x"))).toBe(-RACE_COLUMN / 2);
    expect(band.style.transform).toBe(`translateX(${weeks[2]}px)`);
    const plot = [...container.querySelectorAll("rect")].find((rect) => rect !== band)!;
    expect(band.parentElement!.getAttribute("clip-path")).toBe(`url(#${plot.parentElement!.id})`);
    const placesEnd = Number(container.querySelector("text[data-place]")!.getAttribute("x"));
    expect(Number(plot.getAttribute("x"))).toBeGreaterThan(placesEnd);
    expect(Number(plot.getAttribute("x")) + Number(plot.getAttribute("width"))).toBe(
      weeks[2]! + RACE_RIGHT,
    );
  });

  it("draws a new band for a new column width, and slides the same band through the weeks", () => {
    const resize = laidOut(1100);
    const { container } = show();
    const wide = bandOf(container);
    // A resize redraws the band where it belongs; nothing slides without a step.
    resize(200);
    const column = raceColumn(3, 200);
    expect(column).not.toBe(raceColumn(3, 1100));
    const narrow = bandOf(container);
    expect(narrow).not.toBe(wide);
    expect(narrow.style.transform).toBe(`translateX(${RACE_LEFT + 2 * column}px)`);
    // A step moves the same band, so the browser slides it to the week stepped to.
    step(COPY.racePrevious);
    expect(bandOf(container)).toBe(narrow);
    expect(narrow.style.transform).toBe(`translateX(${RACE_LEFT + column}px)`);
  });
});

describe("the card's stylesheet", () => {
  const css = readFileSync(join(__dirname, "LeagueRaceCard.module.css"), "utf-8");
  const rule = (selector: string) =>
    css.match(
      new RegExp(`(?:^|\\n)${selector.replace(/[.[\]]/g, "\\$&")}\\s*\\{([^}]*)\\}`),
    )?.[1] ?? "";

  it("moves the week's band in the data time and a line's state in the card time", () => {
    expect(rule(".guide")).toMatch(
      /transition: transform var\(--motion-data\) var\(--motion-ease\)/,
    );
    expect(rule(".line")).toMatch(/transition: stroke var\(--motion-ui\) var\(--motion-ease\)/);
  });

  it("scrolls the chart inside itself, never the page, with thumb-sized controls", () => {
    expect(rule(".chart")).toMatch(/overflow-x: auto/);
    expect(rule(".step")).toMatch(/height: 44px/);
    expect(rule(".memberPick select")).toMatch(/min-height: 44px/);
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
