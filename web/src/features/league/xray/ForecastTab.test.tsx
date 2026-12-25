/**
 * Lig Röntgeni's forecast tab as a page, on the synthetic league and its forecast record
 * (`testSupport/xrayLeague.ts`) with the forwarder injected: what the pictures and the list
 * draw, what a press opens, what is read and when, and that the tab says nothing but
 * headings, labels and numbers.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PHONE_QUERY } from "../../../design/shell/layout";
import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageContext } from "../../../i18n/context";
import { MESSAGES } from "../../../i18n/messages";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import {
  XRAY_CAPTURE,
  XRAY_ENTRIES,
  XRAY_NOW,
  xrayCalendar,
  xrayForecastDocument,
  xrayLive,
  xrayForwarderBundle,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { createLeagueTree } from "../data";
import type { PublishedLeague } from "../directory";
import { forwardedKeys } from "../forwarded/reads";
import { squadFromBundle } from "../forwarder/squadReads";
import { LeagueContext } from "../LeagueContext";
import { leagueKeys } from "../queries";
import { forecastRecordKey, readForecastRecord, type ForecastRecord } from "./forecastRecord";
import type { XrayDependencies } from "./useXrayWeek";
import { XrayPage } from "./XrayPage";

const TABLE = { path: `device/${XRAY_CAPTURE}/device-plan.json`, sha256: "0".repeat(64) };
const LEAGUE: PublishedLeague = {
  leagueId: mockLeagueMembersEnvelope.payload.league_id,
  leagueName: mockLeagueMembersEnvelope.payload.league_name,
  season: "2026-27",
  gameweek: 3,
  path: "league",
  devicePlan: TABLE,
};
const VIEWER = XRAY_ENTRIES[0]!;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  forgetIdentity();
  sessionStorage.clear();
  localStorage.clear();
  delete (window as { matchMedia?: unknown }).matchMedia;
});

function screenWhere(matching: string) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      media: query,
      matches: query === matching,
      addEventListener() {},
      removeEventListener() {},
    }),
  });
}

type Forwarder = NonNullable<XrayDependencies["forwarder"]>;

/** The forwarder over the synthetic league, a member's bundle in the shape it serves. */
function spied(over: Partial<Forwarder> = {}) {
  const entryBundle: Forwarder["entryBundle"] = async (entryId, gameweek) => ({
    ok: true,
    copy: null,
    document: xrayForwarderBundle(entryId, gameweek),
  });
  const liveWeek: Forwarder["liveWeek"] = async (gameweek) => ({
    ok: true,
    copy: null,
    document: xrayLive(gameweek),
  });
  const bundles = vi.fn(over.entryBundle ?? entryBundle);
  return {
    entryBundle: bundles,
    weekSquad: vi.fn(over.weekSquad ?? squadFromBundle(bundles)),
    liveWeek: vi.fn(over.liveWeek ?? liveWeek),
  };
}

function mount({
  forwarder = spied(),
  language = "tr",
  calendar = xrayCalendar(),
  now = () => XRAY_NOW,
  record = readForecastRecord(xrayForecastDocument()),
}: {
  forwarder?: ReturnType<typeof spied>;
  language?: "tr" | "en";
  calendar?: ReturnType<typeof xrayCalendar>;
  now?: () => number;
  record?: ForecastRecord | null;
} = {}) {
  claimIn(VIEWER, LEAGUE.leagueId);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(leagueKeys.members(LEAGUE.leagueId), mockLeagueMembersEnvelope);
  client.setQueryData(forwardedKeys.table(TABLE), {
    ...mockLeagueMembersEnvelope,
    payload: xrayTable(),
  });
  client.setQueryData(FIXTURES_QUERY.queryKey, calendar);
  client.setQueryData(forecastRecordKey(LEAGUE.season), record);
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
        <MemoryRouter initialEntries={[`/league/${LEAGUE.leagueId}/xray?tab=forecast`]}>
          <LeagueContext.Provider value={{ league: LEAGUE, tree: createLeagueTree(LEAGUE) }}>
            <XrayPage dependencies={{ forwarder, now, players: async () => null }} />
          </LeagueContext.Provider>
        </MemoryRouter>
      </LanguageContext.Provider>
    </QueryClientProvider>,
  );
  return { ...view, forwarder };
}

/** The list's rows that open, each as the text of its cells. */
function listRows(): string[][] {
  const [, body] = within(
    screen.getByRole("table", { name: "Tahmin, Sezon toplamı" }),
  ).getAllByRole("rowgroup");
  return within(body!)
    .getAllByRole("row")
    .filter((row) => row.querySelector("button[aria-expanded]") !== null)
    .map((row) =>
      within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent ?? ""),
    );
}

const opener = (name: RegExp) => screen.getByRole("button", { name });

describe("Lig Röntgeni's forecast tab", () => {
  it("draws the season's picture and the gameweek totals, with no week stepper", async () => {
    const { forwarder } = mount();
    expect(await screen.findByRole("heading", { level: 2, name: "Sezon toplamı" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Tahmin" })).toHaveProperty("checked", true);
    expect(
      screen.getByRole("img", { name: "Sezon toplamı: Beklenen, Gerçek. 22 oyuncu" }),
    ).toBeTruthy();
    expect(
      screen.getByTestId("forecast-scatter").querySelectorAll("circle[data-player]"),
    ).toHaveLength(22);
    expect(screen.getByRole("heading", { level: 2, name: "Haftalık toplam" })).toBeTruthy();
    expect(
      screen.getByRole("img", {
        name: "Haftalık toplam. OH1: Beklenen 95,0, Gerçek 99; OH2: Beklenen 44,0, Gerçek 121",
      }),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Önceki hafta" })).toBeNull();
    // The record holds gameweek 1's points; gameweek 2's are read live; gameweek 3 is ahead.
    expect(forwarder.liveWeek.mock.calls.map(([week]) => week)).toEqual([2]);
    // No squad of the league is read: only the viewer's own bundle, once for each recorded
    // gameweek that has started.
    expect(forwarder.entryBundle.mock.calls.map(([entry, week]) => [entry, week])).toEqual([
      [VIEWER, 2],
      [VIEWER, 3],
    ]);
  });

  it("lists the viewer's own team first, then every player, the most points first", async () => {
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Oyuncu",
      "Beklenen",
      "Gerçek",
      "Fark",
    ]);
    const rows = listRows();
    expect(rows).toHaveLength(23);
    expect(rows[0]).toEqual(["Kadrom, Hafta hafta", "55,0", "86", "+31,0"]);
    // The club's code where the calendar names one, and the position's Turkish code.
    expect(rows[1]).toEqual(["Player 17 EVE D, Hafta hafta", "9,5", "17", "+7,5"]);
    expect(rows[2]![0]).toBe("Player 27 MCI OS, Hafta hafta");
    expect(rows.at(-1)).toEqual(["Player 31 CHE F, Hafta hafta", "3,5", "5", "+1,5"]);
    expect(rows.some((row) => row[0]!.startsWith("Player 1 CHE K"))).toBe(true);
    expect(screen.queryByRole("button", { name: "Daha fazla" })).toBeNull();
  });

  it("writes a difference as a signed number in the page's good or bad", async () => {
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    const quill = opener(/^Quill/).closest("tr")!;
    const under = within(quill).getByText("−1,5");
    expect(under.getAttribute("data-sign")).toBe("down");
    const over = within(opener(/^Player 17/).closest("tr")!).getByText("+7,5");
    expect(over.getAttribute("data-sign")).toBe("up");
  });

  it("opens a player's gameweeks one by one", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    await user.click(opener(/^Player 17/));
    const weeks = screen.getByRole("table", { name: "Player 17, Hafta hafta" });
    expect(
      within(weeks)
        .getAllByRole("row")
        .map((row) => [...row.children].map((cell) => cell.textContent)),
    ).toEqual([
      ["Hafta", "Beklenen", "Gerçek", "Fark"],
      ["OH1", "7,5", "8", "+0,5"],
      ["OH2", "2,0", "9", "+7,0"],
    ]);
    await user.click(opener(/^Player 17/));
    expect(screen.queryByRole("table", { name: "Player 17, Hafta hafta" })).toBeNull();
  });

  it("opens the viewer's own team's gameweeks, each as the team scored it", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    await user.click(opener(/^Kadrom/));
    const weeks = screen.getByRole("table", { name: "Kadrom, Hafta hafta" });
    expect(
      within(weeks)
        .getAllByRole("row")
        .slice(1)
        .map((row) => [...row.children].map((cell) => cell.textContent)),
    ).toEqual([
      ["OH1", "31,0", "37", "+6,0"],
      ["OH2", "24,0", "49", "+25,0"],
    ]);
  });

  it("takes the mark nearest to a press on the picture, and lets it go on a second press", async () => {
    mount();
    const picture = await screen.findByTestId("forecast-scatter");
    const mark = picture.querySelector('circle[data-player="9035"]')!;
    // A press some way off the small mark still takes it.
    const near = {
      clientX: Number(mark.getAttribute("cx")) + 9,
      clientY: Number(mark.getAttribute("cy")) - 9,
    };
    fireEvent.click(picture, near);
    const chosen = screen.getByTestId("forecast-chosen");
    expect(chosen.textContent).toContain("Quill");
    expect([...chosen.querySelectorAll("dl > div")].map((figure) => figure.textContent)).toEqual([
      "Beklenen14,5",
      "Gerçek13",
      "Fark−1,5",
    ]);
    expect(within(chosen).getByRole("table", { name: "Quill, Hafta hafta" })).toBeTruthy();
    fireEvent.click(picture, near);
    expect(screen.queryByTestId("forecast-chosen")).toBeNull();
    // A press far from every mark takes none.
    fireEvent.click(picture, { clientX: 0, clientY: 0 });
    expect(screen.queryByTestId("forecast-chosen")).toBeNull();
  });

  it("names the mark the pointer is near", async () => {
    mount();
    const picture = await screen.findByTestId("forecast-scatter");
    const mark = picture.querySelector('circle[data-player="9035"]')!;
    fireEvent.pointerMove(picture, {
      clientX: Number(mark.getAttribute("cx")),
      clientY: Number(mark.getAttribute("cy")),
    });
    expect(within(picture).getByText("Quill")).toBeTruthy();
    fireEvent.pointerLeave(picture);
    expect(within(picture).queryByText("Quill")).toBeNull();
  });

  it("filters the list by position and by name, the viewer's team staying on top", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    await user.click(screen.getByRole("radio", { name: "K" }));
    expect(listRows().map((row) => row[0])).toEqual([
      "Kadrom, Hafta hafta",
      "Player 3 MCI K, Hafta hafta",
      "Player 2 LIV K, Hafta hafta",
      "Player 1 CHE K, Hafta hafta",
    ]);
    await user.click(screen.getByRole("radio", { name: "Hepsi" }));
    await user.type(screen.getByRole("searchbox", { name: "Oyuncu ara" }), "DEMIR");
    expect(listRows().map((row) => row[0])).toEqual([
      "Kadrom, Hafta hafta",
      "Demir TOT D, Hafta hafta",
    ]);
  });

  it("orders the list by a figure's heading, the other way on a second press", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    const sorting = () =>
      screen
        .getAllByRole("columnheader")
        .map((header) => [header.textContent, header.getAttribute("aria-sort")]);
    const figures = (column: number) =>
      listRows()
        .slice(1)
        .map((row) => Number(row[column]!.replace("−", "-").replace(",", ".")));
    const highestFirst = (values: number[]) =>
      values.every((value, at) => at === 0 || values[at - 1]! >= value);
    const lowestFirst = (values: number[]) =>
      values.every((value, at) => at === 0 || values[at - 1]! <= value);
    expect(sorting()).toEqual([
      ["Oyuncu", null],
      ["Beklenen", null],
      ["Gerçek", "descending"],
      ["Fark", null],
    ]);
    await user.click(screen.getByRole("button", { name: "Fark" }));
    expect(sorting()[3]).toEqual(["Fark", "descending"]);
    expect(sorting()[2]).toEqual(["Gerçek", null]);
    expect(listRows()[0]![0]).toBe("Kadrom, Hafta hafta");
    expect(highestFirst(figures(3))).toBe(true);
    expect(listRows()[1]![0]).toBe("Player 17 EVE D, Hafta hafta");
    await user.click(screen.getByRole("button", { name: "Fark" }));
    expect(sorting()[3]).toEqual(["Fark", "ascending"]);
    expect(listRows()[0]![0]).toBe("Kadrom, Hafta hafta");
    expect(lowestFirst(figures(3))).toBe(true);
    await user.click(screen.getByRole("button", { name: "Beklenen" }));
    expect(sorting()[1]).toEqual(["Beklenen", "descending"]);
    expect(highestFirst(figures(1))).toBe(true);
    expect(lowestFirst(figures(1))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Gerçek" }));
    expect(highestFirst(figures(2))).toBe(true);
    expect(listRows()).toHaveLength(23);
  });

  it("draws each player as a card on a phone, the viewer's team the first", async () => {
    const user = userEvent.setup();
    screenWhere(PHONE_QUERY);
    mount();
    await screen.findByRole("heading", { level: 2, name: "Sezon toplamı" });
    expect(screen.queryByRole("table", { name: "Tahmin, Sezon toplamı" })).toBeNull();
    const cards = screen
      .getAllByRole("listitem")
      .filter((item) => item.querySelector("button[aria-expanded]") !== null);
    expect(cards).toHaveLength(23);
    expect(cards[0]!.getAttribute("data-squad")).toBe("true");
    expect([...cards[1]!.querySelectorAll("dl > div")].map((figure) => figure.textContent)).toEqual(
      ["Beklenen9,5", "Gerçek17", "Fark+7,5"],
    );
    await user.click(within(cards[1]!).getByRole("button"));
    expect(within(cards[1]!).getByRole("table", { name: "Player 17, Hafta hafta" })).toBeTruthy();
  });

  it("draws cards on a tablet too", async () => {
    screenWhere("(min-width: 600px) and (max-width: 1179.98px)");
    mount();
    await screen.findByRole("heading", { level: 2, name: "Sezon toplamı" });
    expect(screen.queryByRole("table", { name: "Tahmin, Sezon toplamı" })).toBeNull();
    expect(screen.getByRole("button", { name: /^Kadrom/ }).closest("li")).toBeTruthy();
  });

  it("shows fifty players and adds fifty more on request", async () => {
    const user = userEvent.setup();
    const document = xrayForecastDocument();
    const { players, gameweeks } = document.payload;
    for (let extra = 0; extra < 60; extra += 1) {
      players.push({ ...players[0]!, id: 8000 + extra, element_id: 500 + extra });
      for (const week of gameweeks) {
        week.expected_scaled.push(1000);
        week.actual?.push(0);
      }
    }
    mount({ record: readForecastRecord(document) });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(listRows()).toHaveLength(51);
    await user.click(screen.getByRole("button", { name: "Daha fazla" }));
    // The sixty more have gameweek 1 alone: the live read does not name them.
    expect(listRows()).toHaveLength(83);
    expect(screen.queryByRole("button", { name: "Daha fazla" })).toBeNull();
  });

  it("carries no sentence, no caveat and no percentage", async () => {
    const user = userEvent.setup();
    const { container } = mount();
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    await user.click(opener(/^Player 17/));
    const text = container.textContent ?? "";
    expect(text).not.toMatch(AS_A_CAVEAT);
    expect(text).not.toMatch(AS_A_CHANCE);
    expect(text).not.toContain("%");
    expect(container.querySelectorAll("p")).toHaveLength(0);
    // Nothing on the tab ends as a sentence does.
    expect(container.querySelector('[data-zone="xray-forecast"]')!.textContent).not.toMatch(
      /[a-zçğıöşü]{3,}[.!?](\s|$)/,
    );
  });

  it("writes its labels in English in Title Case", async () => {
    mount({ language: "en" });
    await screen.findByRole("table", { name: "Forecast, Season Total" });
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Player",
      "Expected",
      "Actual",
      "Difference",
    ]);
    expect(screen.getByRole("heading", { level: 2, name: "Gameweek Totals" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^My Squad, By Gameweek/ })).toBeTruthy();
    expect(
      screen.getByRole("img", { name: "Season Total: Expected, Actual. 22 Players" }),
    ).toBeTruthy();
    expect(within(opener(/^Player 17/).closest("tr")!).getByText("DEF")).toBeTruthy();
  });

  it("reads the live gameweek's points again each minute while one of its matches is played", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"],
    });
    vi.setSystemTime(XRAY_NOW);
    const calendar = xrayCalendar();
    const playing = calendar.gameweeks[1]!.fixtures[0]!;
    playing.finished = false;
    playing.kickoff_utc = new Date(XRAY_NOW - 30 * 60_000).toISOString();
    let reads = 0;
    const forwarder = spied({
      liveWeek: async (gameweek) => {
        reads += 1;
        const document = xrayLive(gameweek);
        // Player 17 scores a point more by the second read.
        if (reads > 1) document.elements.find((row) => row.element_id === 17)!.points += 1;
        return { ok: true, copy: null, document };
      },
    });
    mount({ forwarder, calendar, now: Date.now });
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(listRows()[1]).toEqual(["Player 17 EVE D, Hafta hafta", "9,5", "17", "+7,5"]);
    expect(forwarder.liveWeek).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(forwarder.liveWeek).toHaveBeenCalledTimes(2);
    expect(listRows()[1]).toEqual(["Player 17 EVE D, Hafta hafta", "9,5", "18", "+8,5"]);
    expect(forwarder.entryBundle).toHaveBeenCalledTimes(2);
  });

  it("reads a finished gameweek's points once", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"],
    });
    vi.setSystemTime(XRAY_NOW);
    const { forwarder } = mount({ now: Date.now });
    await act(() => vi.advanceTimersByTimeAsync(100));
    await act(() => vi.advanceTimersByTimeAsync(5 * 60_000));
    expect(forwarder.liveWeek).toHaveBeenCalledTimes(1);
  });

  it("adds the viewer's team over every recorded gameweek, each from its own read", async () => {
    const user = userEvent.setup();
    // Gameweek 3 is played too: three recorded gameweeks have started.
    const calendar = xrayCalendar();
    calendar.gameweeks[2]!.fixtures[0]!.finished = true;
    const { forwarder } = mount({ calendar, now: () => Date.parse("2026-09-01T12:00:00Z") });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(listRows()[0]).toEqual(["Kadrom, Hafta hafta", "91,0", "147", "+56,0"]);
    expect(forwarder.entryBundle.mock.calls.map(([entry, week]) => [entry, week])).toEqual([
      [VIEWER, 2],
      [VIEWER, 3],
      [VIEWER, 4],
    ]);
    expect(forwarder.liveWeek.mock.calls.map(([week]) => week)).toEqual([2, 3]);
    await user.click(opener(/^Kadrom/));
    expect(
      within(screen.getByRole("table", { name: "Kadrom, Hafta hafta" }))
        .getAllByRole("row")
        .slice(1)
        .map((row) => [...row.children].map((cell) => cell.textContent)),
    ).toEqual([
      ["OH1", "31,0", "37", "+6,0"],
      ["OH2", "24,0", "49", "+25,0"],
      ["OH3", "36,0", "61", "+25,0"],
    ]);
  });

  it("leaves a gameweek whose team is not read out of the viewer's row", async () => {
    const forwarder = spied({
      entryBundle: async (entryId, gameweek) =>
        gameweek === 2
          ? { ok: false, reason: "network" }
          : { ok: true, copy: null, document: xrayForwarderBundle(entryId, gameweek) },
    });
    mount({ forwarder });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(await screen.findByRole("button", { name: /^Kadrom/ })).toBeTruthy();
    expect(listRows()[0]).toEqual(["Kadrom, Hafta hafta", "24,0", "49", "+25,0"]);
  });

  it("draws the viewer's row once every gameweek's team has answered", async () => {
    let release!: () => void;
    const held = new Promise<void>((resolve) => (release = resolve));
    const forwarder = spied({
      entryBundle: async (entryId, gameweek) => {
        if (gameweek === 2) await held;
        return { ok: true, copy: null, document: xrayForwarderBundle(entryId, gameweek) };
      },
    });
    mount({ forwarder });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    await act(async () => {});
    // The list stands; the row waits for gameweek 1's team rather than show one week's total.
    expect(listRows()).toHaveLength(22);
    expect(screen.queryByRole("button", { name: /^Kadrom/ })).toBeNull();
    await act(async () => release());
    expect(await screen.findByRole("button", { name: /^Kadrom/ })).toBeTruthy();
    expect(listRows()[0]).toEqual(["Kadrom, Hafta hafta", "55,0", "86", "+31,0"]);
  });

  it("draws the list without the viewer's team where its bundle is not read", async () => {
    const forwarder = spied({ entryBundle: async () => ({ ok: false, reason: "network" }) });
    mount({ forwarder });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(listRows()).toHaveLength(22);
    expect(screen.queryByRole("button", { name: /^Kadrom/ })).toBeNull();
  });

  it("draws the gameweeks the record holds where the live gameweek is not read", async () => {
    const forwarder = spied({ liveWeek: async () => ({ ok: false, reason: "network" }) });
    mount({ forwarder });
    await screen.findByRole("table", { name: "Tahmin, Sezon toplamı" });
    expect(listRows()[1]).toEqual(["Player 17 EVE D, Hafta hafta", "7,5", "8", "+0,5"]);
    expect(
      screen.getByRole("img", { name: "Haftalık toplam. OH1: Beklenen 95,0, Gerçek 99" }),
    ).toBeTruthy();
  });

  it("says the record could not be read where the tree has none", async () => {
    const { forwarder } = mount({ record: null });
    expect(await screen.findByText("Tahmin kaydı okunamadı")).toBeTruthy();
    expect(screen.queryByTestId("forecast-scatter")).toBeNull();
    expect(forwarder.liveWeek).not.toHaveBeenCalled();
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
  });
});
