import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import { jsonResponse, notFound, stubFetchByUrl } from "../../../testSupport/fetchByUrl";
import { memberAddress, membersAddress } from "../../../lib/leagueAddresses";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import { readMemberClaim } from "../identity/memberClaim";
import * as prefetchModule from "../prefetch";
import { leagueKeys } from "../queries";
import { readChosenLeague, writeChosenLeague } from "../identity/useChosenLeague";
import { LeagueGate } from "./LeagueGate";

const published = { ...mockLeagueMembersEnvelope, source_kind: "live" };
const LEAGUE = published.payload.league_id;
const ENTRY = 35249001;
const OTHER = 123456;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
beforeEach(() => {
  localStorage.clear();
  forgetIdentity();
});

/** A site from before the directory: no `leagues.json`, the one league under `data/league/`. */
function legacySite() {
  return stubFetchByUrl([
    ["/data/leagues.json", notFound],
    ["/data/league/members.json", () => jsonResponse(published)],
  ]);
}

/**
 * Which addresses were asked for: the directory is read, a league's documents are not. The
 * member step reads the member list too, which the loaders serve from the example under
 * test, so it asks the network for nothing here.
 */
const asked = (fetcher: ReturnType<typeof legacySite>) =>
  fetcher.mock.calls.map(([url]) => url.replace(/^.*\/data\//, "data/"));
const DIRECTORY_READS = ["data/leagues.json", "data/league/members.json"];

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{`${location.pathname}${location.search}`}</span>;
}
const location = () => screen.getByTestId("location").textContent;

/** Counts the stored league choice's writes from here on. */
function countLeagueChoices() {
  const heard = vi.fn();
  window.addEventListener("squadopt:league-changed", heard);
  return { heard, stop: () => window.removeEventListener("squadopt:league-changed", heard) };
}

function open(
  language: Language,
  address = `/league/members/${ENTRY}`,
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  const page = (
    <LeagueGate>
      <h1>Member page</h1>
    </LeagueGate>
  );
  return render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[address]}>
          <Routes>
            <Route path="/league/members/:entryId" element={page} />
            <Route path="/league/:leagueId/members/:entryId" element={page} />
            <Route path="/league/:leagueId/members/:entryId/live" element={page} />
            <Route path="/league/:leagueId/members" element={<h1>Members list</h1>} />
            <Route path="/league/:leagueId" element={<LeagueGate>{null}</LeagueGate>} />
          </Routes>
          <LocationProbe />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

describe.each(["tr", "en"] as const)("league gate in %s", (language) => {
  const copy = MESSAGES[language].leagueEntry;
  const picker = MESSAGES[language].memberPicker;

  it("asks for the number, then who you are, at an address from before the number", async () => {
    const fetcher = legacySite();
    open(language);
    expect(screen.getByRole("heading", { name: copy.title })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(location()).toBe(`/league/members/${ENTRY}`);
    expect(fetcher).not.toHaveBeenCalled();

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(copy.label), String(LEAGUE));
    await user.click(screen.getByRole("button", { name: copy.submit }));

    // The address asked for is rewritten under the league, and the picker stands there
    // with focus on its question.
    const heading = await screen.findByRole("heading", { name: picker.title });
    await waitFor(() => expect(heading).toHaveFocus());
    expect(location()).toBe(memberAddress(LEAGUE, ENTRY));
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(readChosenLeague()).toBe(LEAGUE);
    expect(localStorage.getItem("squadopt.league")).toBe(String(LEAGUE));

    // Once the visitor says who they are, the page opens where it was asked for.
    const group = await screen.findByRole("group", { name: picker.legend });
    await user.click(within(group).getByRole("button", { name: /Deniz Aral/ }));
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(location()).toBe(memberAddress(LEAGUE, ENTRY));
    expect(screen.queryByRole("heading", { name: "Members list" })).toBeNull();
  });

  it("keeps the query through both steps at an address from before the number", async () => {
    legacySite();
    open(language, `/league/members/${ENTRY}?mode=garantici`);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(copy.label), String(LEAGUE));
    await user.click(screen.getByRole("button", { name: copy.submit }));
    const group = await screen.findByRole("group", { name: picker.legend });
    expect(location()).toBe(memberAddress(LEAGUE, ENTRY, "?mode=garantici"));
    await user.click(within(group).getByRole("button", { name: /Deniz Aral/ }));
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(location()).toBe(memberAddress(LEAGUE, ENTRY, "?mode=garantici"));
  });

  it("rewrites an address from before the league number to the claimed member's league", async () => {
    legacySite();
    claimIn();
    open(language, `/league/members/${ENTRY}?mode=ortak-koru`);
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(location()).toBe(memberAddress(LEAGUE, ENTRY, "?mode=ortak-koru"));
    expect(screen.queryByRole("heading", { name: copy.title })).toBeNull();
  });

  it("rewrites the old address to the claim's league, not to a league chosen since", async () => {
    legacySite();
    claimIn();
    writeChosenLeague(OTHER);
    open(language, `/league/members/35249002`);
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(location()).toBe(memberAddress(LEAGUE, 35249002));
  });

  it("opens the page at its league address for a claimed visitor, starting the page's own reads with the directory", async () => {
    const fetcher = legacySite();
    claimIn();
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: copy.title })).toBeNull();
    // The gate starts the member's documents as soon as it knows the league (prefetch.ts):
    // the squad and the advice index are served from the example under test; the scoreboard,
    // the history and the fixtures reach the network. The requested history is asked for
    // once the site's index of them is read, and this site, like one from before the index,
    // publishes none.
    await waitFor(() =>
      expect(asked(fetcher)).toContain(`data/league/history/requested/${ENTRY}.json`),
    );
    expect(asked(fetcher)).toEqual([
      ...DIRECTORY_READS,
      "data/league/scoreboard.json",
      `data/league/history/${ENTRY}.json`,
      "data/requested-histories.json",
      "data/fixtures.json",
      `data/league/history/requested/${ENTRY}.json`,
    ]);
    // The league in the address is the one the visitor is in from here on.
    expect(readChosenLeague()).toBe(LEAGUE);
  });

  it("starts LIVE's own reads alone under its address, and nothing more when its rival changes", async () => {
    const fetcher = legacySite();
    claimIn();
    const prefetches = vi.spyOn(prefetchModule, "prefetchMemberReads");
    function Pick() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate("?duel=35249003", { replace: true })}>
          Pick
        </button>
      );
    }
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <LanguageProvider initialLanguage={language}>
          <MemoryRouter initialEntries={[`${memberAddress(LEAGUE, ENTRY)}/live?duel=35249002`]}>
            <Routes>
              <Route
                path="/league/:leagueId/members/:entryId/live"
                element={
                  <LeagueGate>
                    <h1>LIVE</h1>
                    <Pick />
                  </LeagueGate>
                }
              />
            </Routes>
            <LocationProbe />
          </MemoryRouter>
        </LanguageProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "LIVE" })).toBeInTheDocument();
    // The squad and the advice index come from the example under test; of the network, the
    // fixtures alone: no scoreboard and no history.
    await waitFor(() => expect(asked(fetcher)).toEqual([...DIRECTORY_READS, "data/fixtures.json"]));
    expect(prefetches).toHaveBeenLastCalledWith(
      expect.anything(),
      expect.anything(),
      ENTRY,
      [null],
      "live",
    );
    const started = prefetches.mock.calls.length;
    await userEvent.setup().click(screen.getByRole("button", { name: "Pick" }));
    expect(location()).toContain("duel=35249003");
    expect(prefetches).toHaveBeenCalledTimes(started);
    expect(asked(fetcher)).toEqual([...DIRECTORY_READS, "data/fixtures.json"]);
  });

  it("asks who you are at a published league address, keeping the address, and reads nothing of the member", async () => {
    const fetcher = legacySite();
    writeChosenLeague(LEAGUE);
    open(language, memberAddress(LEAGUE, 35249003));
    expect(await screen.findByRole("heading", { name: picker.title })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(location()).toBe(memberAddress(LEAGUE, 35249003));
    // No claim in this league yet: the picker shows names only, and the address's member
    // is not started (the fixtures read would be the one to reach the network).
    expect(asked(fetcher)).toEqual(DIRECTORY_READS);
  });

  it("asks again, and drops the claim, when the address names another league than the claim's", async () => {
    legacySite();
    claimIn(ENTRY, OTHER);
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(await screen.findByRole("heading", { name: picker.title })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(readMemberClaim()).toBeNull();
    expect(readChosenLeague()).toBe(LEAGUE);
  });

  it("chooses the league in the address once when another league is remembered", async () => {
    legacySite();
    writeChosenLeague(OTHER);
    const choices = countLeagueChoices();
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(await screen.findByRole("heading", { name: picker.title })).toBeInTheDocument();
    expect(readChosenLeague()).toBe(LEAGUE);
    expect(choices.heard).toHaveBeenCalledTimes(1);
    choices.stop();
  });

  it("does not choose again when another tab chooses another league", async () => {
    legacySite();
    claimIn();
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    const choices = countLeagueChoices();
    act(() => {
      localStorage.setItem("squadopt.league", String(OTHER));
      window.dispatchEvent(new StorageEvent("storage", { key: "squadopt.league" }));
    });
    expect(choices.heard).not.toHaveBeenCalled();
    expect(localStorage.getItem("squadopt.league")).toBe(String(OTHER));
    expect(screen.getByRole("heading", { name: "Member page" })).toBeInTheDocument();
    choices.stop();
  });

  it("asks again, in place, when the address names a league the site does not publish", async () => {
    // No forwarder answers here: the site's static host has nothing at its routes.
    const fetcher = legacySite();
    writeChosenLeague(LEAGUE);
    open(language, memberAddress(OTHER, ENTRY));
    expect(await screen.findByRole("heading", { name: copy.title })).toBeInTheDocument();
    expect(screen.getByLabelText(copy.label)).toHaveValue(String(OTHER));
    expect(screen.getByRole("status")).toHaveTextContent(copy.cannotOpen(OTHER));
    expect(readChosenLeague()).toBe(LEAGUE);
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(location()).toBe(memberAddress(OTHER, ENTRY));
    // The directory, page 1 of the league's standings from the forwarder, and the calendar
    // the league's own tree reads for its scoreboard and race.
    expect(asked(fetcher)).toEqual([
      ...DIRECTORY_READS,
      `/api/v1/fpl/standings/${OTHER}?page=1`,
      "data/fixtures.json",
    ]);

    // The published league, given here, opens its members list: the address named
    // another league's member, who is not in this one.
    const user = userEvent.setup();
    await user.clear(screen.getByLabelText(copy.label));
    await user.type(screen.getByLabelText(copy.label), String(LEAGUE));
    await user.click(screen.getByRole("button", { name: copy.submit }));
    expect(await screen.findByRole("heading", { name: "Members list" })).toBeInTheDocument();
    expect(location()).toBe(membersAddress(LEAGUE));
    expect(readChosenLeague()).toBe(LEAGUE);
  });

  it("reads the number as the links spell it: digits only", async () => {
    const fetcher = legacySite();
    open(language, `/league/0x${LEAGUE.toString(16)}/members/${ENTRY}`);
    expect(await screen.findByRole("heading", { name: copy.title })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(asked(fetcher)).toEqual([]);
  });

  it("says when the directory could not be read, and reads it again on request", async () => {
    let failures = 1;
    claimIn();
    const fetcher = stubFetchByUrl([
      ["/data/leagues.json", notFound],
      [
        "/data/league/members.json",
        () => (failures-- > 0 ? new Response("", { status: 503 }) : jsonResponse(published)),
      ],
    ]);
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(
      await screen.findByRole("heading", { level: 1, name: copy.directoryUnreadable }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: copy.title })).toBeNull();
    await userEvent.setup().click(screen.getByRole("button", { name: copy.retry }));
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(asked(fetcher).filter((url) => url === "data/league/members.json")).toHaveLength(2);
  });

  it("keeps the page drawn when a later read of the directory fails", async () => {
    let answer = true;
    claimIn();
    stubFetchByUrl([
      ["/data/leagues.json", notFound],
      [
        "/data/league/members.json",
        () => (answer ? jsonResponse(published) : new Response("", { status: 503 })),
      ],
    ]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    open(language, memberAddress(LEAGUE, ENTRY), client);
    expect(await screen.findByRole("heading", { name: "Member page" })).toBeInTheDocument();
    answer = false;
    await act(async () => {
      await client.refetchQueries({ queryKey: leagueKeys.directory() });
    });
    expect(client.getQueryState(leagueKeys.directory())?.status).toBe("error");
    expect(screen.getByRole("heading", { name: "Member page" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: copy.directoryUnreadable })).toBeNull();
  });

  it("says when nothing is published rather than asking for another league", async () => {
    stubFetchByUrl([
      ["/data/leagues.json", notFound],
      ["/data/league/members.json", notFound],
    ]);
    open(language, memberAddress(LEAGUE, ENTRY));
    expect(
      await screen.findByRole("heading", { level: 1, name: copy.directoryMissing }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: copy.title })).toBeNull();
  });

  it("keeps an unpublished number out of the published gate, and never chooses it unanswered", async () => {
    const fetcher = legacySite();
    open(language);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(copy.label), "123");
    await user.click(screen.getByRole("button", { name: copy.submit }));
    // The address from before the number, rewritten with it as for a published league; the
    // gate there reads the league from the forwarder, and none answers here.
    expect(await screen.findByText(copy.cannotOpen(123))).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Member page" })).toBeNull();
    expect(location()).toBe(memberAddress(123, ENTRY));
    expect(readChosenLeague()).toBeNull();
    // Nothing published of league 123 was asked for: the standings and the calendar only.
    expect(asked(fetcher).filter((url) => !DIRECTORY_READS.includes(url))).toEqual([
      "/api/v1/fpl/standings/123?page=1",
      "data/fixtures.json",
    ]);
  });
});
