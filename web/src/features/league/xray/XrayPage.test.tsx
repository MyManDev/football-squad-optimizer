/**
 * Lig Röntgeni as a page, on the synthetic league (`testSupport/xrayLeague.ts`) with the
 * forwarder injected: what each tab draws, what is read and when, and what is left out when a
 * figure is not there.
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
import { stubFetchByUrl } from "../../../testSupport/fetchByUrl";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import {
  XRAY_CAPTURE,
  XRAY_ENTRIES,
  XRAY_LATEST,
  XRAY_NOW,
  xrayCalendar,
  xrayFigures,
  xrayForwarder,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { createLeagueTree } from "../data";
import type { PublishedLeague } from "../directory";
import { forwardedKeys } from "../forwarded/reads";
import { squadFromBundle } from "../forwarder/squadReads";
import { LeagueContext } from "../LeagueContext";
import { leagueKeys } from "../queries";
import { readPlayerFigures } from "./playerFigures";
import type { XrayDependencies } from "./useXrayWeek";
import { XRAY_COPY } from "./xrayCopy";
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
const copy = XRAY_COPY.tr;
const names = new Map(
  mockLeagueMembersEnvelope.payload.members.flatMap((member) =>
    member.member_kind === "human"
      ? [[member.entry_id, (member.manager_name ?? member.team_name)!] as const]
      : [],
  ),
);

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  forgetIdentity();
  sessionStorage.clear();
  localStorage.clear();
  delete (window as { matchMedia?: unknown }).matchMedia;
});

/** The screen as media queries answer it: `matching` holds and no other query does. */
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

/** Squads are read through the bundle spy, one member at a time (`squadFromBundle`). */
function spied(
  forwarder: Pick<ReturnType<typeof xrayForwarder>, "entryBundle" | "liveWeek"> = xrayForwarder(),
) {
  const entryBundle = vi.fn(forwarder.entryBundle);
  return {
    entryBundle,
    weekSquad: vi.fn(squadFromBundle(entryBundle)),
    liveWeek: vi.fn(forwarder.liveWeek),
  };
}

function mount({
  forwarder = spied(),
  league = LEAGUE,
  address = `/league/${LEAGUE.leagueId}/xray`,
  language = "tr",
  calendar = xrayCalendar(),
  now = () => XRAY_NOW,
  figures = async () => null,
  players = async () => null,
  members = mockLeagueMembersEnvelope,
  viewer = XRAY_ENTRIES[0]!,
  table = xrayTable(),
}: {
  forwarder?: NonNullable<XrayDependencies["forwarder"]>;
  league?: PublishedLeague;
  address?: string;
  language?: "tr" | "en";
  calendar?: ReturnType<typeof xrayCalendar>;
  now?: () => number;
  /** The read of the capture's player figures; a site that publishes none unless given. */
  figures?: NonNullable<XrayDependencies["figures"]>;
  /** FPL's newest word on the players; none unless given. */
  players?: NonNullable<XrayDependencies["players"]>;
  /** The league's member list as its tree answers it. */
  members?: typeof mockLeagueMembersEnvelope;
  /** The member the visitor said they are. */
  viewer?: number;
  /** The capture's table, whose gameweek is the week its totals stop before; null: unreadable. */
  table?: ReturnType<typeof xrayTable> | null;
} = {}) {
  claimIn(viewer, league.leagueId);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(leagueKeys.members(league.leagueId), members);
  client.setQueryData(
    forwardedKeys.table(TABLE),
    table === null ? null : { ...mockLeagueMembersEnvelope, payload: table },
  );
  client.setQueryData(FIXTURES_QUERY.queryKey, calendar);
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
        <MemoryRouter initialEntries={[address]}>
          <LeagueContext.Provider value={{ league, tree: createLeagueTree(league) }}>
            <XrayPage dependencies={{ forwarder, now, figures, players }} />
          </LeagueContext.Provider>
        </MemoryRouter>
      </LanguageContext.Provider>
    </QueryClientProvider>,
  );
  return { ...view, forwarder };
}

/** A site that publishes the capture's player figures. */
const published = async () => readPlayerFigures(xrayFigures(), XRAY_CAPTURE);

/** The table's body rows that are players, without the rows opened under them. */
function playerRows(): HTMLElement[] {
  const [, body] = within(screen.getByRole("table")).getAllByRole("rowgroup");
  return within(body!)
    .getAllByRole("row")
    .filter((row) => within(row).queryByRole("button") !== null);
}

describe("Lig Röntgeni", () => {
  it("opens on Sahiplik at the latest gameweek, the twenty most held, most teams first", async () => {
    mount();
    expect(screen.getByRole("heading", { level: 1, name: "Lig Röntgeni" })).toBeTruthy();
    await screen.findByRole("table");
    expect(screen.getByText("OH2", { selector: "span" })).toBeTruthy();
    expect((screen.getByRole("radio", { name: "Sahiplik" }) as HTMLInputElement).checked).toBe(
      true,
    );
    const rows = playerRows();
    expect(rows).toHaveLength(20);
    const first = within(rows[0]!);
    expect(first.getByRole("button", { name: /Player 1\b/ })).toBeTruthy();
    expect(first.getByText("CHE")).toBeTruthy();
    expect(first.getByText("10/10")).toBeTruthy();
    expect(first.getByText("£12,9")).toBeTruthy();
    expect(within(rows[19]!).getByText("1/10")).toBeTruthy();
    // What the table expects of him in its own gameweek and his price; the points he scored
    // are not listed (the owner's choice of 2026-12-18).
    expect(first.getByText("2,00")).toBeTruthy();
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Oyuncu",
      "Takım",
      "Değişim",
      "Beklenen OH3",
      "Fiyat",
    ]);
  });

  it("draws each player's own expected points, for the table's week whichever week is shown", async () => {
    const user = userEvent.setup();
    const table = xrayTable();
    mount({
      table: {
        ...table,
        players: table.players.map((player) => ({
          ...player,
          expected_points: player.element_id! / 8,
        })),
      },
    });
    await screen.findByRole("table");
    const expectedOf = (name: string) =>
      within(playerRows().find((row) => within(row).queryByText(name) !== null)!)
        .getAllByRole("cell")
        .map((cell) => cell.textContent);
    // Element 16's 2, and element 11's 1.375 to two decimals.
    expect(expectedOf("Demir")).toContain("2,00");
    expect(expectedOf("Player 11")).toContain("1,38");
    await user.click(screen.getByRole("button", { name: "Önceki hafta" }));
    await screen.findByText("OH1", { selector: "span" });
    await screen.findByRole("columnheader", { name: "Beklenen OH3" });
    expect(expectedOf("Player 11")).toContain("1,38");
  });

  it("takes FPL's newest price while the table's deadline is ahead", async () => {
    const dearer = async () => ({
      contract_version: "fpl_players_v1" as const,
      source_time: "2026-08-25T11:00:00Z",
      players: [
        {
          id: 1,
          code: 9001,
          status: "a" as const,
          chance_of_playing_next_round: null,
          news: "",
          news_added: null,
          now_cost: 131,
          cost_change_event: 2,
        },
      ],
    });
    mount({ players: dearer });
    await screen.findByRole("table");
    await waitFor(() => expect(within(playerRows()[0]!).getByText("£13,1")).toBeTruthy());
    expect(within(playerRows()[0]!).queryByText("£12,9")).toBeNull();
  });

  it("draws the count as a bar as long as the teams holding the player", async () => {
    const { container } = mount();
    await screen.findByRole("table");
    const bars = [...container.querySelectorAll<HTMLElement>("tbody [aria-hidden='true'] > span")];
    expect(bars[0]!.style.getPropertyValue("--filled")).toBe("1");
    // Element 15: seven of ten.
    const row = playerRows().find((one) => within(one).queryByText("7/10") !== null)!;
    const bar = row.querySelector<HTMLElement>("[aria-hidden='true'] > span")!;
    expect(bar.style.getPropertyValue("--filled")).toBe("0.7");
  });

  it("carries no caveat, no method sentence and no percentage on any tab", async () => {
    const user = userEvent.setup();
    const { container } = mount();
    await screen.findByRole("table");
    for (const tab of ["Sahiplik", "Favoriler", "Niş"]) {
      await user.click(screen.getByRole("radio", { name: tab }));
      expect(container.textContent).not.toMatch(AS_A_CAVEAT);
      expect(container.textContent).not.toMatch(AS_A_CHANCE);
      expect(container.textContent).not.toContain("%");
      expect(container.querySelectorAll("p")).toHaveLength(tab === "Sahiplik" ? 1 : 0);
    }
  });

  it("draws no season points, game ownership or unheld players where none are published", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table");
    expect(screen.queryByRole("columnheader", { name: "Sezon" })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Oyun sahipliği" })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Favoriler" }));
    expect(screen.queryByRole("heading", { name: "Kimsede olmayanlar" })).toBeNull();
  });

  it("draws a player's share of the game's teams where published, and not his points", async () => {
    const { container } = mount({ figures: published });
    await screen.findByRole("columnheader", { name: "Oyun sahipliği" });
    expect(screen.queryByRole("columnheader", { name: "Sezon" })).toBeNull();
    const row = within(playerRows()[0]!);
    // Player 1: seven tenths of a per cent of the game's teams; his 197 points are not listed.
    expect(row.getByText(/%0,7/)).toBeTruthy();
    expect(row.queryByText("197")).toBeNull();
    // The one per cent on the page is the game's ownership, and says so beside every sign.
    expect(container.textContent).toContain("%");
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
    expect(container.textContent).not.toMatch(AS_A_CAVEAT);
  });

  it("adds the week being played to the season points of a capture from before it", async () => {
    // The capture's table is for the week shown, so its totals stop before that week.
    const user = userEvent.setup();
    mount({ figures: published, table: { ...xrayTable(), gameweek: XRAY_LATEST } });
    await screen.findByRole("table");
    await user.click(screen.getByRole("radio", { name: "Favoriler" }));
    const heading = await screen.findByRole("heading", { name: "Kimsede olmayanlar" });
    const card = within(within(heading.parentElement!).getAllByRole("listitem")[0]!);
    // Player 17, in no squad of the week: the capture's 149 and the week's nine.
    expect(card.getByText("Player 17")).toBeTruthy();
    await waitFor(() => expect(card.getByText("158")).toBeTruthy());
    expect(card.queryByText("149")).toBeNull();
  });

  it("writes the share as English writes it, under a Title Case label", async () => {
    mount({ figures: published, language: "en" });
    await screen.findByRole("columnheader", { name: "Game Ownership" });
    expect(screen.queryByRole("columnheader", { name: "Season" })).toBeNull();
    expect(within(playerRows()[0]!).getByText(/0\.7%/)).toBeTruthy();
  });

  it("carries the expected points, the price and the game's share on a phone's card", async () => {
    screenWhere(PHONE_QUERY);
    const { container } = mount({ figures: published });
    const opener = await screen.findByRole("button", { name: /Demir/ });
    const card = within(opener.closest("li")!);
    await card.findByText("Oyun sahipliği");
    expect(card.getByText("%11,2")).toBeTruthy();
    expect(card.getAllByRole("term").map((term) => term.textContent)).toEqual([
      "Beklenen OH3",
      "Fiyat",
      "Oyun sahipliği",
    ]);
    expect(card.getByText("2,00")).toBeTruthy();
    // The points he scored stay off the card.
    expect(card.queryByText("Sezon")).toBeNull();
    expect(card.queryByText("152")).toBeNull();
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
  });

  it("lists the players nobody holds by season points, under the favourites", async () => {
    const user = userEvent.setup();
    mount({ figures: published });
    await screen.findByRole("table");
    await user.click(screen.getByRole("radio", { name: "Favoriler" }));
    const heading = await screen.findByRole("heading", { name: "Kimsede olmayanlar" });
    const cards = () => within(heading.parentElement!).getAllByRole("listitem");
    // In gameweek 2 only Player 17 is in no squad.
    expect(cards()).toHaveLength(1);
    expect(within(cards()[0]!).getByText("Player 17")).toBeTruthy();
    expect(within(cards()[0]!).getByText("149")).toBeTruthy();
    // A week back six are, the most season points first.
    await user.click(screen.getByRole("button", { name: "Önceki hafta" }));
    await waitFor(() => expect(cards()).toHaveLength(6));
    expect(cards().map((card) => within(card).getByText(/^\d+$/).textContent)).toEqual([
      "191",
      "152",
      "122",
      "119",
      "98",
      "95",
    ]);
  });

  it("marks the viewer's own players, in words as well as in colour", async () => {
    const { container } = mount();
    await screen.findByRole("table");
    expect(screen.getByText(copy.inYourSquad, { selector: "p" })).toBeTruthy();
    const marked = container.querySelectorAll("tbody [data-mine]");
    // The viewer holds the base fifteen; all of them are among the twenty.
    expect(marked).toHaveLength(15);
    const other = playerRows().find((row) => within(row).queryByText("Demir") !== null)!;
    expect(other.querySelector("[data-mine]")).toBeNull();
    expect(within(other).queryByText(copy.inYourSquad)).toBeNull();
  });

  it("shows the change since the week before as an arrow and the teams", async () => {
    mount();
    await screen.findByRole("table");
    await screen.findByRole("columnheader", { name: "Değişim" });
    const up = playerRows().find((row) => within(row).queryByText("Demir") !== null)!;
    expect(within(up).getByText("3 takım arttı")).toBeTruthy();
    expect(up.querySelector("[data-direction='up']")!.textContent).toBe("3");
    const down = playerRows().find((row) => within(row).queryByText("7/10") !== null)!;
    expect(within(down).getByText("2 takım azaldı")).toBeTruthy();
    expect(within(playerRows()[0]!).getByText("Değişmedi")).toBeTruthy();
    expect(playerRows()[0]!.querySelector("[data-direction='same']")!.textContent).toBe("=");
  });

  it("opens who holds a player and who does not, by manager and team", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table");
    const opener = screen.getByRole("button", { name: /Demir/ });
    expect(opener.getAttribute("aria-expanded")).toBe("false");
    await user.click(opener);
    expect(opener.getAttribute("aria-expanded")).toBe("true");
    const details = document.getElementById(opener.getAttribute("aria-controls")!)!;
    const [holders, others] = within(details).getAllByRole("list");
    expect(within(details).getByRole("heading", { name: "Sahipler" })).toBeTruthy();
    expect(within(details).getByRole("heading", { name: "Olmayanlar" })).toBeTruthy();
    expect(within(holders!).getAllByRole("listitem")).toHaveLength(3);
    expect(within(others!).getAllByRole("listitem")).toHaveLength(7);
    expect(within(holders!).getByText(names.get(XRAY_ENTRIES[9]!)!)).toBeTruthy();
    expect(within(others!).getByText(names.get(XRAY_ENTRIES[0]!)!)).toBeTruthy();
    await user.click(opener);
    expect(opener.getAttribute("aria-expanded")).toBe("false");
  });

  it("filters by position, and finds a held player outside the twenty by name", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table");
    expect(screen.getAllByRole("radio").map((radio) => radio.parentElement!.textContent)).toEqual([
      "Sahiplik",
      "Favoriler",
      "Niş",
      "Tahmin",
      "Hepsi",
      "K",
      "D",
      "OS",
      "F",
    ]);
    expect(screen.queryByRole("button", { name: /Quill/ })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "K" }));
    expect(playerRows()).toHaveLength(3);
    await user.click(screen.getByRole("radio", { name: "Hepsi" }));
    await user.type(screen.getByRole("searchbox", { name: "Oyuncu ara" }), "QUILL");
    expect(playerRows()).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Quill/ })).toBeTruthy();
    await user.clear(screen.getByRole("searchbox"));
    await user.type(screen.getByRole("searchbox"), "isik");
    expect(screen.getByRole("button", { name: /Demir/ })).toBeTruthy();
    expect(playerRows()).toHaveLength(1);
  });

  it("reads each member's squad once for the week shown and once for the week before", async () => {
    const { forwarder } = mount();
    await screen.findByRole("table");
    await screen.findByRole("columnheader", { name: "Değişim" });
    const asked = vi.mocked(forwarder.entryBundle).mock.calls.map(([entry, week]) => [entry, week]);
    expect(asked).toHaveLength(20);
    // The latest week's picks are in the bundle of the week after's table; the week before
    // is asked for only once those have answered.
    expect(asked.slice(0, 10)).toEqual(XRAY_ENTRIES.map((entry) => [entry, 3]));
    expect(asked.slice(10)).toEqual(XRAY_ENTRIES.map((entry) => [entry, 2]));
    expect(vi.mocked(forwarder.liveWeek).mock.calls.map(([week]) => week)).toEqual([2]);
  });

  it("steps back a week with the arrows, and reads nothing again on the way forward", async () => {
    const user = userEvent.setup();
    const { forwarder } = mount();
    await screen.findByRole("table");
    await screen.findByRole("columnheader", { name: "Değişim" });
    const next = screen.getByRole("button", { name: "Sonraki hafta" }) as HTMLButtonElement;
    const previous = screen.getByRole("button", { name: "Önceki hafta" }) as HTMLButtonElement;
    expect(next.disabled).toBe(true);
    await user.click(previous);
    await screen.findByText("OH1", { selector: "span" });
    await screen.findByRole("table");
    // Gameweek 1 has no week before it: no change column, and nothing more to step back to.
    expect(screen.queryByRole("columnheader", { name: "Değişim" })).toBeNull();
    expect(previous.disabled).toBe(true);
    // Its squads were read for the change already; only its points are new.
    expect(vi.mocked(forwarder.entryBundle)).toHaveBeenCalledTimes(20);
    expect(vi.mocked(forwarder.liveWeek).mock.calls.map(([week]) => week)).toEqual([2, 1]);
    await user.click(next);
    await screen.findByText("OH2", { selector: "span" });
    await screen.findByRole("columnheader", { name: "Değişim" });
    expect(vi.mocked(forwarder.entryBundle)).toHaveBeenCalledTimes(20);
    expect(vi.mocked(forwarder.liveWeek)).toHaveBeenCalledTimes(2);
  });

  it("draws each player as a card on a phone", async () => {
    screenWhere(PHONE_QUERY);
    const user = userEvent.setup();
    mount();
    const opener = await screen.findByRole("button", { name: /Demir/ });
    expect(screen.queryByRole("table")).toBeNull();
    const card = opener.closest("li")!;
    expect(within(card).getByText("3/10")).toBeTruthy();
    expect(within(card).getByText("3 takım arttı")).toBeTruthy();
    expect(within(card).getByText("Fiyat")).toBeTruthy();
    expect(within(card).getByText("£11,4")).toBeTruthy();
    expect(within(card).queryByText("OH2")).toBeNull();
    await user.click(opener);
    expect(within(card).getByRole("heading", { name: "Sahipler" })).toBeTruthy();
    expect(opener.closest("ul")!.children).toHaveLength(20);
  });

  it("draws cards on a tablet too, and the table on a desktop", async () => {
    screenWhere("(min-width: 600px) and (max-width: 1179.98px)");
    mount();
    await screen.findByRole("button", { name: /Demir/ });
    expect(screen.queryByRole("table")).toBeNull();
    cleanup();
    screenWhere(DESKTOP_QUERY);
    mount();
    await screen.findByRole("button", { name: /Demir/ });
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("leaves the week's points out where they are not read", async () => {
    const user = userEvent.setup();
    const forwarder = spied();
    forwarder.liveWeek.mockResolvedValue({ ok: false, reason: "upstream_unavailable" });
    mount({ forwarder });
    await screen.findByRole("table");
    await screen.findByRole("columnheader", { name: "Değişim" });
    expect(screen.queryByRole("columnheader", { name: "OH2" })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Favoriler" }));
    expect(screen.queryByText(copy.favouriteEleven)).toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(10);
  });

  it("says the squads could not be read, and reads the failed ones again on request", async () => {
    const user = userEvent.setup();
    const forwarder = spied();
    const real = xrayForwarder().entryBundle;
    let refuse = true;
    forwarder.entryBundle.mockImplementation(async (entry, week, options) =>
      refuse && entry === XRAY_ENTRIES[4]
        ? { ok: false, reason: "upstream_unavailable" }
        : real(entry, week, options),
    );
    mount({ forwarder });
    await screen.findByText(copy.unreadable);
    expect(screen.queryByRole("table")).toBeNull();
    refuse = false;
    await user.click(screen.getByRole("button", { name: "Yeniden oku" }));
    await screen.findByRole("table");
    expect(within(playerRows()[0]!).getByText("10/10")).toBeTruthy();
  });

  it("says so where the capture's table could not be read, and reads it again on request", async () => {
    const fetcher = stubFetchByUrl([]);
    const forwarder = spied();
    mount({ forwarder, table: null });
    await screen.findByText(copy.unreadable);
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Yeniden oku" }));
    expect(fetcher.mock.calls.map(([url]) => url)).toContainEqual(
      expect.stringContaining(TABLE.path),
    );
    vi.unstubAllGlobals();
  });

  it("does not count a member with no squad that week among the league's teams", async () => {
    const forwarder = spied();
    const real = xrayForwarder().entryBundle;
    forwarder.entryBundle.mockImplementation(async (entry, week, options) => {
      const answer = await real(entry, week, options);
      return answer.ok && entry === XRAY_ENTRIES[9]
        ? { ...answer, document: { ...answer.document, picks: [] } }
        : answer;
    });
    mount({ forwarder });
    await screen.findByRole("table");
    expect(within(playerRows()[0]!).getByText("9/9")).toBeTruthy();
  });

  it("shows the ten favourites as shirt cards and the favourite eleven's points", async () => {
    const user = userEvent.setup();
    const { container } = mount({ address: `/league/${LEAGUE.leagueId}/xray?tab=favourites` });
    const cards = await screen.findAllByRole("listitem");
    expect(cards).toHaveLength(10);
    expect(screen.queryByRole("table")).toBeNull();
    expect(container.querySelectorAll("svg[data-shirt]")).toHaveLength(10);
    expect(within(cards[0]!).getByText("Player 1")).toBeTruthy();
    expect(within(cards[0]!).getByText("10/10")).toBeTruthy();
    expect(cards[0]!.querySelector("svg[data-shirt='keeper']")).not.toBeNull();
    expect(screen.getByText(copy.favouriteEleven).parentElement!.textContent).toBe(
      "Favori 1149 puan",
    );
    // The same eleven a week earlier scored one point less a player.
    await user.click(screen.getByRole("button", { name: "Önceki hafta" }));
    await waitFor(() =>
      expect(screen.getByText(copy.favouriteEleven).parentElement!.textContent).toBe(
        "Favori 1138 puan",
      ),
    );
  });

  it("ranks who holds the most niche picks, and shows each pick with its owners", async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByRole("table");
    await user.click(screen.getByRole("radio", { name: "Niş" }));
    const [ranking, picks] = screen
      .getAllByRole("list")
      .filter((list) => list.closest("li") === null);
    expect(screen.getByRole("heading", { level: 2, name: copy.nicheRanking })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: copy.nichePicks })).toBeTruthy();
    const ranks = within(ranking!).getAllByRole("listitem");
    expect(ranks).toHaveLength(10);
    expect(ranks[0]!.textContent).toContain(names.get(XRAY_ENTRIES[9]!)!);
    expect(ranks[0]!.textContent).toContain("2 niş oyuncu");
    expect(ranks[1]!.textContent).toContain("1 niş oyuncu");
    expect(ranks[3]!.textContent).toContain("0 niş oyuncu");
    // The viewer's own row is marked as the league table marks it.
    const own = ranks.find((rank) => rank.getAttribute("aria-current") === "true")!;
    expect(own.textContent).toContain(names.get(XRAY_ENTRIES[0]!)!);
    const cards = [...picks!.children] as HTMLElement[];
    expect(cards).toHaveLength(4);
    // Two of the ten teams hold Player 34: one too many for a niche pick in a league of ten.
    expect(cards.some((card) => within(card).queryByText("Player 34") !== null)).toBe(false);
    const rare = cards.find((card) => within(card).queryByText("Quill") !== null)!;
    expect(within(rare).getByText("1/10")).toBeTruthy();
    expect(within(within(rare).getByRole("list")).getAllByRole("listitem")).toHaveLength(1);
  });

  it("draws the first ten of a large league's ranking and the visitor's own row", async () => {
    const template = mockLeagueMembersEnvelope.payload.members.find(
      (member) => member.member_kind === "human",
    )!;
    const large = {
      ...mockLeagueMembersEnvelope,
      payload: {
        ...mockLeagueMembersEnvelope.payload,
        members: Array.from({ length: 30 }, (_, at) => ({
          ...template,
          entry_id: 70000 + at,
          rank: at + 1,
        })),
      },
    };
    mount({
      members: large,
      viewer: 70025,
      address: `/league/${LEAGUE.leagueId}/xray?tab=niche`,
    });
    await screen.findByRole("heading", { level: 2, name: copy.nicheRanking });
    const [ranking] = screen.getAllByRole("list").filter((list) => list.closest("li") === null);
    const ranks = within(ranking!).getAllByRole("listitem");
    expect(ranks).toHaveLength(11);
    expect(ranks.map((rank) => rank.getAttribute("aria-current"))).toEqual([
      ...Array(10).fill(null),
      "true",
    ]);
    // The own row keeps its place in the whole ranking.
    expect(ranks[10]!.getAttribute("value")).toBe("26");
  });

  it("keeps the tab in the address", async () => {
    const user = userEvent.setup();
    mount({ address: `/league/${LEAGUE.leagueId}/xray?tab=niche` });
    await screen.findByRole("heading", { level: 2, name: copy.nicheRanking });
    expect((screen.getByRole("radio", { name: "Niş" }) as HTMLInputElement).checked).toBe(true);
    await user.click(screen.getByRole("radio", { name: "Sahiplik" }));
    await screen.findByRole("table");
  });

  it("writes its labels in English in Title Case", async () => {
    mount({ language: "en" });
    await screen.findByRole("table");
    expect(screen.getByRole("heading", { level: 1, name: "League X-Ray" })).toBeTruthy();
    await screen.findByRole("columnheader", { name: "Change" });
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Player",
      "Teams",
      "Change",
      "Expected GW3",
      "Price",
    ]);
    expect(screen.getAllByRole("radio").map((radio) => radio.parentElement!.textContent)).toEqual([
      "Ownership",
      "Favourites",
      "Niche",
      "Forecast",
      "All",
      "GK",
      "DEF",
      "MID",
      "FWD",
    ]);
    expect(screen.getByText("In Your Squad", { selector: "p" })).toBeTruthy();
    expect(within(playerRows()[0]!).getByText("£12.9")).toBeTruthy();
  });

  it("stands for a league of any number", async () => {
    mount({ league: { ...LEAGUE, leagueId: 7 }, address: "/league/7/xray" });
    await screen.findByRole("table");
    expect(screen.getByRole("heading", { level: 1, name: "Lig Röntgeni" })).toBeTruthy();
    expect(within(playerRows()[0]!).getByText("10/10")).toBeTruthy();
  });

  it("counts the claimed member with the league where its list does not reach them", async () => {
    // The list a large league's first page gives: every member but the one who is looking.
    const listed = {
      ...mockLeagueMembersEnvelope,
      payload: {
        ...mockLeagueMembersEnvelope.payload,
        members: mockLeagueMembersEnvelope.payload.members.filter(
          (member) => member.entry_id !== XRAY_ENTRIES[0],
        ),
      },
    };
    const { forwarder } = mount({ members: listed });
    await screen.findByRole("table");
    expect(within(playerRows()[0]!).getByText("10/10")).toBeTruthy();
    expect(vi.mocked(forwarder.entryBundle).mock.calls.map(([entry]) => entry)).toContain(
      XRAY_ENTRIES[0],
    );
    expect(screen.getByText("Kadronda", { selector: "p" })).toBeTruthy();
  });

  it("reads a small league's squads as page reads, a large league's week before in the bulk lane", async () => {
    const small = mount();
    await screen.findByRole("table");
    expect(
      vi.mocked(small.forwarder.entryBundle).mock.calls.every(([, , o]) => o?.lane === "page"),
    ).toBe(true);
    cleanup();
    // Thirty teams: two weeks of them are more than a window's page share, and the shown
    // week's are more than one window's bulk share.
    const template = mockLeagueMembersEnvelope.payload.members.find(
      (member) => member.member_kind === "human",
    )!;
    const large = {
      ...mockLeagueMembersEnvelope,
      payload: {
        ...mockLeagueMembersEnvelope.payload,
        members: Array.from({ length: 30 }, (_, at) => ({
          ...template,
          entry_id: 70000 + at,
          rank: at + 1,
        })),
      },
    };
    const { forwarder } = mount({ members: large, viewer: 70000 });
    await screen.findByRole("table");
    expect(within(playerRows()[0]!).getByText("30/30")).toBeTruthy();
    const calls = vi.mocked(forwarder.entryBundle).mock.calls;
    await waitFor(() => expect(calls).toHaveLength(60));
    const lanes = (tableGameweek: number) =>
      calls.filter(([, gameweek]) => gameweek === tableGameweek).map(([, , o]) => o?.lane);
    // The shown week: a window's share as page reads, the teams after it in the bulk lane.
    expect(lanes(3)).toEqual([...Array(25).fill("page"), ...Array(5).fill("bulk")]);
    expect(lanes(2)).toEqual(Array(30).fill("bulk"));
  });

  it("draws the league without a team the game no longer has", async () => {
    const base = xrayForwarder();
    const gone = XRAY_ENTRIES[9]!;
    const forwarder = spied({
      ...base,
      entryBundle: async (entryId, gameweek, options) =>
        entryId === gone
          ? { ok: false, reason: "entry_not_found" }
          : base.entryBundle(entryId, gameweek, options),
    });
    mount({ forwarder });
    await screen.findByRole("table");
    expect(within(playerRows()[0]!).getByText("9/9")).toBeTruthy();
  });

  it("reads the live week's points again each minute while one of its matches is played", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"],
    });
    vi.setSystemTime(XRAY_NOW);
    const calendar = xrayCalendar();
    const playing = calendar.gameweeks[1]!.fixtures[0]!;
    playing.finished = false;
    playing.kickoff_utc = new Date(XRAY_NOW - 30 * 60_000).toISOString();
    const { forwarder } = mount({ calendar, now: Date.now });
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(screen.getByRole("table")).toBeTruthy();
    expect(vi.mocked(forwarder.liveWeek)).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(vi.mocked(forwarder.liveWeek)).toHaveBeenCalledTimes(2);
    expect(vi.mocked(forwarder.entryBundle)).toHaveBeenCalledTimes(20);
  });

  it("reads a finished week's points once", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"],
    });
    vi.setSystemTime(XRAY_NOW);
    const { forwarder } = mount({ now: Date.now });
    await act(() => vi.advanceTimersByTimeAsync(100));
    await act(() => vi.advanceTimersByTimeAsync(5 * 60_000));
    expect(vi.mocked(forwarder.liveWeek)).toHaveBeenCalledTimes(1);
  });
});
