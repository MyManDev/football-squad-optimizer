/**
 * Oyuncular as a page, on the synthetic league (`testSupport/xrayLeague.ts`) with the reads
 * injected: which players it lists and in what order, what stands beside each on a desktop, a
 * tablet and a phone, what a press opens, and what is left out when a figure is not there.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DESKTOP_QUERY, PHONE_QUERY } from "../../../design/shell/layout";
import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageContext } from "../../../i18n/context";
import { MESSAGES } from "../../../i18n/messages";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import {
  XRAY_CAPTURE,
  XRAY_ENTRIES,
  XRAY_LATEST,
  XRAY_NOW,
  xrayCalendar,
  xrayForwarder,
  xrayRankedTable,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { createLeagueTree } from "../data";
import type { DevicePlanDocument } from "../device/types";
import type { PublishedLeague } from "../directory";
import { forwardedKeys } from "../forwarded/reads";
import type { FplPlayer } from "../forwarder/documents";
import { squadFromBundle } from "../forwarder/squadReads";
import { LeagueContext } from "../LeagueContext";
import { leagueKeys } from "../queries";
import type { XrayDependencies } from "../xray/useXrayWeek";
import { PlayersPage } from "./PlayersPage";

const TABLE = { path: `device/${XRAY_CAPTURE}/device-plan.json`, sha256: "0".repeat(64) };
const LEAGUE: PublishedLeague = {
  leagueId: mockLeagueMembersEnvelope.payload.league_id,
  leagueName: mockLeagueMembersEnvelope.payload.league_name,
  season: "2026-27",
  gameweek: 3,
  path: "league",
  devicePlan: TABLE,
};
/** The tablet between the two queries the shell asks: neither holds. */
const TABLET = "(none)";

afterEach(() => {
  cleanup();
  forgetIdentity();
  sessionStorage.clear();
  localStorage.clear();
  delete (window as { matchMedia?: unknown }).matchMedia;
  delete (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView;
});

/**
 * The screen as media queries answer it: `matching` holds and no other query does. Answers
 * with what turns it to another.
 */
function screenWhere(matching: string) {
  let now = matching;
  const listeners = new Set<() => void>();
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      media: query,
      get matches() {
        return query === now;
      },
      addEventListener: (_change: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_change: string, listener: () => void) => listeners.delete(listener),
    }),
  });
  return (next: string) =>
    act(() => {
      now = next;
      listeners.forEach((listener) => listener());
    });
}

function spied(over: Partial<Pick<ReturnType<typeof xrayForwarder>, "entryBundle">> = {}) {
  const base = xrayForwarder();
  const entryBundle = vi.fn(over.entryBundle ?? base.entryBundle);
  return {
    entryBundle,
    weekSquad: vi.fn(squadFromBundle(entryBundle)),
    liveWeek: vi.fn(base.liveWeek),
  };
}

/** FPL's newest rows of some players, by the season's number. */
function newest(rows: Record<number, Partial<FplPlayer>>): XrayDependencies["players"] {
  const document = {
    contract_version: "fpl_players_v1" as const,
    source_time: "2026-08-25T11:00:00Z",
    players: Object.entries(rows).map(([element, row]) => ({
      id: Number(element),
      code: 9000 + Number(element),
      status: "a" as const,
      chance_of_playing_next_round: null,
      news: "",
      news_added: null,
      now_cost: 130 - Number(element),
      cost_change_event: 0,
      ...row,
    })),
  };
  return async () => document;
}

function mount({
  document = xrayRankedTable(),
  forwarder = spied(),
  language = "tr",
  calendar = xrayCalendar(),
  now = () => XRAY_NOW,
  players = async () => null,
}: {
  document?: DevicePlanDocument | null;
  forwarder?: ReturnType<typeof spied>;
  language?: "tr" | "en";
  calendar?: ReturnType<typeof xrayCalendar>;
  now?: () => number;
  players?: XrayDependencies["players"];
} = {}) {
  claimIn(XRAY_ENTRIES[0]!, LEAGUE.leagueId);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(leagueKeys.members(LEAGUE.leagueId), mockLeagueMembersEnvelope);
  client.setQueryData(
    forwardedKeys.table(TABLE),
    document === null ? null : { ...mockLeagueMembersEnvelope, payload: document },
  );
  client.setQueryData(FIXTURES_QUERY.queryKey, calendar);
  const dependencies = { forwarder, now, players, figures: vi.fn(async () => null) };
  const view = render(
    <QueryClientProvider client={client}>
      <LanguageContext.Provider
        value={{
          language,
          locale: language === "tr" ? "tr-TR" : "en-GB",
          messages: MESSAGES[language],
          setLanguage: () => undefined,
        }}
      >
        <MemoryRouter initialEntries={[`/league/${LEAGUE.leagueId}/players`]}>
          <LeagueContext.Provider value={{ league: LEAGUE, tree: createLeagueTree(LEAGUE) }}>
            <PlayersPage dependencies={dependencies} />
          </LeagueContext.Provider>
        </MemoryRouter>
      </LanguageContext.Provider>
    </QueryClientProvider>,
  );
  return { ...view, ...dependencies };
}

const headings = () =>
  screen.getAllByRole("columnheader").map((header) => header.textContent?.replace(/\s+/g, " "));

/** The players listed, each as his row's header names him. */
const listed = () => screen.getAllByRole("rowheader").map((header) => header.textContent ?? "");

/** A player's row. */
const rowOf = (name: RegExp) => screen.getByRole("rowheader", { name }).closest("tr")!;

/** The figures of a player's row, without the matches. */
const figuresOf = (name: RegExp) =>
  within(rowOf(name))
    .getAllByRole("cell")
    .map((cell) => cell.textContent);

/** The squads are read: Player 1 is in every one of the ten teams. */
const squadsRead = () =>
  waitFor(() => expect(figuresOf(/^Player 1\b/)).toContain("10/10"), { timeout: 4000 });

describe("Oyuncular", () => {
  it("lists every player of the table, the most expected points first", async () => {
    mount();
    expect(screen.getByRole("heading", { level: 1, name: "Oyuncular" })).toBeTruthy();
    await squadsRead();
    expect(headings()).toEqual([
      "Oyuncu",
      "Beklenen OH3",
      "Fiyat",
      "£1m başına",
      "Ligde OH2",
      "Top 100 OH2",
      "Maçlar OH3",
    ]);
    // All twenty-two of them, the ones nobody in the league holds as well.
    expect(listed()).toHaveLength(xrayTable().players.length);
    expect(listed()[0]).toContain("Quill");
    expect(listed().at(-1)).toContain("Player 1");
    // Element 16: 2 points of £11.4, held by three of ten; and 17, held by nobody.
    expect(figuresOf(/^Demir/).slice(0, 5)).toEqual(["2,00", "£11,4", "0,18", "3/10", "6"]);
    expect(figuresOf(/^Player 17\b/).slice(0, 5)).toEqual(["2,13", "£11,3", "0,19", "0/10", "7"]);
  });

  it("writes the same list in English", async () => {
    mount({ language: "en" });
    expect(screen.getByRole("heading", { level: 1, name: "Players" })).toBeTruthy();
    await squadsRead();
    expect(headings()).toEqual([
      "Player",
      "Expected GW3",
      "Price",
      "Per £1m",
      "League GW2",
      "Top 100 GW2",
      "Fixtures GW3",
    ]);
    expect(figuresOf(/^Demir/).slice(0, 3)).toEqual(["2.00", "£11.4", "0.18"]);
  });

  it("reads the last locked week's squads once, and neither points nor the game's figures", async () => {
    const { forwarder, figures } = mount();
    await squadsRead();
    // A bundle at gameweek 3 is the squad locked for gameweek 2.
    expect(forwarder.entryBundle.mock.calls.map(([entry, week]) => [entry, week])).toEqual(
      XRAY_ENTRIES.map((entry) => [entry, XRAY_LATEST + 1]),
    );
    expect(forwarder.liveWeek).not.toHaveBeenCalled();
    expect(figures).not.toHaveBeenCalled();
  });

  it("is ordered by the figure whose heading is pressed, and the other way when pressed again", async () => {
    const user = userEvent.setup();
    mount();
    await squadsRead();
    const heading = (name: RegExp) => screen.getByRole("columnheader", { name });
    expect(heading(/Beklenen/)).toHaveAttribute("aria-sort", "descending");
    const press = (name: RegExp) => user.click(screen.getByRole("button", { name }));

    await press(/^Fiyat/);
    expect(listed()[0]).toContain("Player 1");
    expect(heading(/Fiyat/)).toHaveAttribute("aria-sort", "descending");
    expect(heading(/Beklenen/)).not.toHaveAttribute("aria-sort");
    await press(/^Fiyat/);
    expect(listed()[0]).toContain("Quill");
    expect(heading(/Fiyat/)).toHaveAttribute("aria-sort", "ascending");

    // The most held first: of the nine in every squad the one with the most expected points.
    await press(/^Ligde/);
    expect(listed()[0]).toContain("Player 31");
    // The last digit of the season's number.
    await press(/^Top 100/);
    expect(listed()[0]).toContain("Player 27");
    await press(/^£1m başına/);
    expect(listed()[0]).toContain("Quill");
  });

  it("narrows to a position and to a name, and says when nobody is left", async () => {
    const user = userEvent.setup();
    mount();
    await squadsRead();
    await user.click(screen.getByRole("radio", { name: "K" }));
    expect(listed()).toHaveLength(3);
    const search = screen.getByRole("searchbox", { name: "Oyuncu ara" });
    await user.type(search, "isik");
    expect(screen.getByText("Eşleşen oyuncu yok")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Hepsi" }));
    expect(listed()).toHaveLength(1);
    expect(listed()[0]).toContain("Demir");
  });

  it("shows a new order from its first player when its heading is pressed further down", async () => {
    const scrolled = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scrolled,
    });
    const user = userEvent.setup();
    const { container } = mount();
    await squadsRead();
    const price = () => user.click(screen.getByRole("button", { name: /^Fiyat/ }));
    await price();
    expect(scrolled).not.toHaveBeenCalled();
    const list = container.querySelector<HTMLElement>('[data-zone="players-table"]')!;
    vi.spyOn(list, "getBoundingClientRect").mockReturnValue({ top: -400 } as DOMRect);
    await price();
    expect(scrolled.mock.contexts).toEqual([list]);
    // Nothing else moves the page: neither a search nor a position.
    await user.click(screen.getByRole("radio", { name: "K" }));
    expect(scrolled).toHaveBeenCalledTimes(1);
  });

  it("draws fifty players, then fifty more, and starts again with another order", async () => {
    const user = userEvent.setup();
    const plain = xrayRankedTable();
    const [pattern] = plain.players;
    const more = Array.from({ length: 98 }, (_, at) => ({
      ...pattern!,
      id: 9100 + at,
      element_id: 100 + at,
      name: `Extra ${at}`,
      short_name: `Extra ${at}`,
    }));
    mount({ document: { ...plain, players: [...plain.players, ...more] } });
    expect(listed()).toHaveLength(50);
    await user.click(screen.getByRole("button", { name: "Daha fazla" }));
    expect(listed()).toHaveLength(100);
    // The keyboard goes on from the first of the players added, the button gone or not.
    expect(screen.getAllByRole("rowheader")[50]).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Daha fazla" }));
    expect(listed()).toHaveLength(120);
    expect(screen.getAllByRole("rowheader")[100]).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Daha fazla" })).toBeNull();
    await user.click(screen.getByRole("button", { name: /^Fiyat/ }));
    expect(listed()).toHaveLength(50);
  }, 20_000);

  it("marks the players of the viewer's own squad, and says so in words", async () => {
    mount();
    await squadsRead();
    // Element 15 is in the viewer's fifteen, 16 is not.
    expect(rowOf(/^Player 15\b/)).toHaveAttribute("data-mine");
    expect(rowOf(/^Player 15\b/).textContent).toContain("Kadronda OH2");
    expect(rowOf(/^Demir/)).not.toHaveAttribute("data-mine");
    // And the mark's own line above the list, with the gameweek of that squad.
    expect(screen.getByText("Kadronda OH2")).toBeTruthy();
  });

  it("opens who holds a player, and offers nothing to open for one nobody holds", async () => {
    const user = userEvent.setup();
    mount();
    await squadsRead();
    const demir = within(rowOf(/^Demir/)).getByRole("button");
    expect(demir).toHaveAttribute("aria-expanded", "false");
    await user.click(demir);
    expect(demir).toHaveAttribute("aria-expanded", "true");
    const opened = document.getElementById(demir.getAttribute("aria-controls")!)!;
    const [holders, others] = within(opened).getAllByRole("list");
    expect(within(holders!).getAllByRole("listitem")).toHaveLength(3);
    expect(within(others!).getAllByRole("listitem")).toHaveLength(7);
    expect(within(rowOf(/^Player 17\b/)).queryByRole("button")).toBeNull();
  });

  it("names a club's matches: two in a double week, none in a blank one", async () => {
    const calendar = xrayCalendar();
    const clubs = calendar.gameweeks[2]!.fixtures[0]!;
    // Gameweek 3: Arsenal at home to Chelsea, then away to Liverpool.
    const second = {
      ...clubs,
      fixture_id: 999,
      home: { team_id: 3, name: "Liverpool", short_name: "LIV" },
      away: clubs.home,
    };
    calendar.gameweeks[2] = { ...calendar.gameweeks[2]!, fixtures: [clubs, second] };
    mount({ calendar });
    await squadsRead();
    const matches = (name: RegExp) => within(rowOf(name)).getAllByRole("cell").at(-1)!.textContent;
    // Element 12 is Arsenal's, 13 Chelsea's, 11 Everton's.
    expect(matches(/^Player 12\b/)).toMatch(/CHE.*Ev.*LIV.*Deplasman/);
    expect(matches(/^Player 13\b/)).toMatch(/ARS.*Deplasman/);
    expect(matches(/^Player 11\b/)).toBe("maç yok");
  });

  it("lists the next three gameweeks' matches, and starts a week later once the week is played", async () => {
    const calendar = xrayCalendar();
    const third = calendar.gameweeks[2]!;
    calendar.gameweeks.push(
      ...["2026-09-05", "2026-09-12", "2026-09-19"].map((day, at) => ({
        gameweek: 4 + at,
        deadline_utc: `${day}T10:00:00Z`,
        fixtures: third.fixtures.map((match) => ({
          ...match,
          fixture_id: 104 + at,
          kickoff_utc: `${day}T12:00:00Z`,
        })),
      })),
    );
    const { unmount } = mount({ calendar });
    await squadsRead();
    expect(headings().at(-1)).toBe("Maçlar OH3-5");
    unmount();
    // The day after gameweek 3's match: its squads are the league's, and the top hundred's
    // count is still of the week it was taken in.
    mount({ calendar, now: () => Date.parse("2026-08-30T10:00:00Z") });
    await squadsRead();
    expect(headings().slice(4)).toEqual(["Ligde OH3", "Top 100 OH2", "Maçlar OH4-6"]);
  });

  it("carries no caveat, no method sentence and no percentage", async () => {
    for (const language of ["tr", "en"] as const) {
      const { container, unmount } = mount({ language });
      await squadsRead();
      expect(container.textContent).not.toMatch(AS_A_CAVEAT);
      expect(container.textContent).not.toMatch(AS_A_CHANCE);
      expect(container.textContent).not.toContain("%");
      unmount();
    }
  });
});

describe("FPL's newest word on a player", () => {
  const word = newest({
    16: {
      status: "i",
      news: "Knee injury - Expected back 26 Dec",
      chance_of_playing_next_round: 0,
    },
    17: { status: "d", news: "Knock - 75% chance of playing", chance_of_playing_next_round: 75 },
    1: { now_cost: 131 },
  });

  it("stands beside his name in a word while the deadline is ahead, with his newest price", async () => {
    const { container } = mount({ players: word });
    await waitFor(() => expect(within(rowOf(/^Demir/)).getByText("Sakat")).toBeTruthy());
    expect(within(rowOf(/^Player 17\b/)).getByText("Şüpheli")).toBeTruthy();
    expect(figuresOf(/^Player 1\b/)[1]).toBe("£13,1");
    expect(screen.queryByText("Son karar geçti")).toBeNull();
    // Only the word: neither the chance FPL states nor its phrase.
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
  });

  it("goes with the deadline: the page says it passed, and the table stands as published", async () => {
    // Gameweek 3 is locked: its squads are the league's now, its matches still ahead.
    const afterwards = Date.parse("2026-08-29T11:00:00Z");
    mount({ players: word, now: () => afterwards });
    expect(await screen.findByText("Son karar geçti")).toBeTruthy();
    expect(headings()[1]).toBe("Beklenen OH3");
    expect(screen.queryByText("Sakat")).toBeNull();
    expect(figuresOf(/^Player 1\b/)[1]).toBe("£12,9");
    await squadsRead();
    expect(headings()).toContain("Ligde OH3");
    expect(headings()).toContain("Maçlar OH3");
  });
});

describe("a narrow screen", () => {
  it("draws three figures on a phone and folds the others under the row", async () => {
    screenWhere(PHONE_QUERY);
    const user = userEvent.setup();
    mount();
    await squadsRead();
    expect(headings()).toEqual(["Oyuncu", "Beklenen OH3", "Fiyat", "Ligde OH2"]);
    expect(figuresOf(/^Demir/)).toEqual(["2,00", "£11,4", "3/10"]);
    const open = async (name: RegExp) => {
      const opener = within(rowOf(name)).getByRole("button");
      await user.click(opener);
      return within(document.getElementById(opener.getAttribute("aria-controls")!)!);
    };
    const demir = await open(/^Demir/);
    expect(demir.getAllByRole("term").map((term) => term.textContent)).toEqual([
      "£1m başına",
      "Top 100 OH2",
      "Maçlar OH3",
    ]);
    expect(demir.getByText("0,18")).toBeTruthy();
    expect(demir.getByText("Sahipler")).toBeTruthy();
    // A player nobody holds opens too, on his figures alone.
    const unheld = await open(/^Player 17\b/);
    expect(unheld.getAllByRole("term")).toHaveLength(3);
    expect(unheld.queryByText("Sahipler")).toBeNull();
  });

  it("stands in its first order while a phone folds the figure it was ordered by", async () => {
    const turnTo = screenWhere(TABLET);
    const user = userEvent.setup();
    mount();
    await squadsRead();
    await user.click(screen.getByRole("button", { name: /^Top 100/ }));
    expect(listed()[0]).toContain("Player 27");
    turnTo(PHONE_QUERY);
    expect(listed()[0]).toContain("Quill");
    expect(screen.getByRole("columnheader", { name: /Beklenen/ })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    turnTo(TABLET);
    expect(listed()[0]).toContain("Player 27");
  });

  it("folds only the matches on a tablet", async () => {
    screenWhere(TABLET);
    const user = userEvent.setup();
    mount();
    await squadsRead();
    expect(headings()).toHaveLength(6);
    expect(headings()).not.toContain("Maçlar OH3");
    const opener = within(rowOf(/^Player 17\b/)).getByRole("button");
    await user.click(opener);
    const opened = within(document.getElementById(opener.getAttribute("aria-controls")!)!);
    expect(opened.getAllByRole("term").map((term) => term.textContent)).toEqual(["Maçlar OH3"]);
  });

  it("draws every column on a desktop", async () => {
    screenWhere(DESKTOP_QUERY);
    mount();
    await squadsRead();
    expect(headings()).toHaveLength(7);
  });
});

describe("a figure that is not there", () => {
  it("lists the players while the squads are on their way, the league's column still empty", async () => {
    mount({ forwarder: spied({ entryBundle: () => new Promise(() => undefined) }) });
    expect(await screen.findByRole("table")).toBeTruthy();
    expect(headings()).toContain("Ligde OH2");
    expect(figuresOf(/^Demir/).slice(0, 5)).toEqual(["2,00", "£11,4", "0,18", "", "6"]);
    // The mark's line has its place already, so the list does not move when they come.
    expect(screen.getByText("Kadronda OH2")).toBeTruthy();
  });

  it("drops the league's column alone where a squad cannot be read, and reads it again when asked", async () => {
    const user = userEvent.setup();
    const answers = xrayForwarder();
    let open = false;
    mount({
      forwarder: spied({
        entryBundle: async (...asked) =>
          open ? answers.entryBundle(...asked) : { ok: false, reason: "upstream_unavailable" },
      }),
    });
    expect(await screen.findByText("Kadrolar okunamadı")).toBeTruthy();
    expect(headings()).not.toContain("Ligde OH2");
    expect(headings()).toHaveLength(6);
    expect(listed()).toHaveLength(xrayTable().players.length);

    open = true;
    await user.click(screen.getByRole("button", { name: "Yeniden oku" }));
    await squadsRead();
    expect(headings()).toContain("Ligde OH2");
    expect(screen.queryByText("Kadrolar okunamadı")).toBeNull();
  });

  it("drops the league's column where no team had a squad that week", async () => {
    const { forwarder } = mount({
      forwarder: spied({ entryBundle: async () => ({ ok: false, reason: "entry_not_found" }) }),
    });
    await waitFor(() => expect(forwarder.entryBundle).toHaveBeenCalledTimes(XRAY_ENTRIES.length));
    await waitFor(() => expect(headings()).not.toContain("Ligde OH2"));
    expect(headings()).toHaveLength(6);
    expect(screen.queryByText("Kadronda OH2")).toBeNull();
    // Nothing failed, so there is nothing to read again.
    expect(screen.queryByText("Kadrolar okunamadı")).toBeNull();
  });

  it("drops the top hundred's column where the table has no count", async () => {
    mount({ document: xrayTable() });
    await squadsRead();
    expect(headings()).not.toContain("Top 100 OH2");
  });

  it("says so where the table itself cannot be read, and offers to read it again", async () => {
    mount({ document: null });
    expect(await screen.findByText("Oyuncular okunamadı")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Yeniden oku" })).toBeTruthy();
  });
});
