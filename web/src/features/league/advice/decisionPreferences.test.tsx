import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { DecisionPreferencesPanel } from "./DecisionPreferencesPanel";
import {
  checkedPreferences,
  holdsOpeningTransfers,
  preferenceScope,
  preferencesFromUrl,
  preferencesKey,
} from "./decisionPreferences";
import { adviceRequestKey } from "./adviceJobStore";
import { checkedAdvice } from "./adviceResponse";
import { sameAdviceRequest } from "./useAdviceJob";
import { resolvePublishedAdvice } from "./adviceSelection";
import { HttpAdviceClient, StaticOnlyAdviceClient, type AdviceRequest } from "./adviceClient";

const entry = 35249001;
const squad = mockEntrySquadEnvelopes[entry]!.payload;
const base: AdviceRequest = { leagueId: 352490, entryId: entry, strategy: "saf-puan", window: 3 };
const p = checkedPreferences({ keep_players: [squad.starting_xi[0]!.player_id], no_hits: true });
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("keeps request, waiting job and board identities distinct and reopens the exact constraints", () => {
  const request = { ...base, preferences: p };
  expect(adviceRequestKey(request)).not.toBe(adviceRequestKey(base));
  expect(sameAdviceRequest(request, base)).toBe(false);
  const url = new URLSearchParams({ preferences: preferencesKey(p) });
  expect(preferencesFromUrl(url).value).toEqual(p);
  expect(preferencesKey(checkedPreferences({ keep_players: [3, 1] }))).toBe(
    preferencesKey(checkedPreferences({ keep_players: [1, 3] })),
  );
});

it("canonicalizes dated rules and keeps a zero penalty limit in the cache identity", () => {
  const dated = checkedPreferences({
    week_rules: [
      { week: 2, rules: { buy_players: [3] } },
      { week: 1, rules: { hold_transfers: true } },
    ],
    max_hit_points: 0,
  });
  expect(dated.week_rules?.map(({ week }) => week)).toEqual([1, 2]);
  expect(
    preferencesFromUrl(new URLSearchParams({ preferences: preferencesKey(dated) })).value,
  ).toEqual(dated);
  expect(preferencesKey(checkedPreferences({ max_hit_points: 0 }))).not.toBe("");
  // A player bought in a week is not held before it, so the service refuses keeping him too.
  expect(() =>
    checkedPreferences({
      keep_players: [3],
      week_rules: [{ week: 2, rules: { buy_players: [3] } }],
    }),
  ).toThrow("Conflicting week rules");
  expect(() =>
    checkedPreferences({
      week_rules: [{ week: 2, rules: { keep_players: [3], buy_players: [3] } }],
    }),
  ).toThrow();
  expect(() =>
    checkedPreferences({ hold_transfers: true, week_rules: dated.week_rules }),
  ).toThrow();
  expect(() =>
    checkedPreferences({ week_rules: [{ week: 2, rules: { week_rules: [] } }] }),
  ).toThrow();
});

it("keeps comparable net points selection distinct from ordinary advice", () => {
  const scoring = checkedPreferences({ net_points_priority: true });
  const key = preferencesKey(scoring);
  expect(key).not.toBe("");
  expect(preferenceScope(scoring)).toBe("all_selected_weeks");
  expect(preferencesFromUrl(new URLSearchParams({ preferences: key })).value).toEqual(scoring);
  expect(preferencesKey(checkedPreferences({ net_points_priority: false }))).toBe("");
  expect(() => checkedPreferences({ net_points_priority: "true" })).toThrow();
});

it("separates and validates opening objectives in the wire identity", () => {
  const later = { week_rules: [{ week: 2, rules: { buy_players: [3] } }] };
  const opening = checkedPreferences({
    ...later,
    hold_opening_transfers: true,
    min_opening_bank_tenths: 25,
  });
  expect(preferenceScope(opening)).toBe("selected_weeks");
  for (const raw of [
    { hold_opening_transfers: true },
    { min_opening_bank_tenths: 1 },
    { min_opening_bank_tenths: 10_000 },
  ]) {
    const value = checkedPreferences(raw);
    const key = preferencesKey(value);
    expect(key).not.toBe("");
    expect(preferenceScope(value)).toBe("selected_weeks");
    expect(preferencesFromUrl(new URLSearchParams({ preferences: key })).value).toEqual(value);
  }
  expect(preferencesKey(checkedPreferences({ hold_opening_transfers: false }))).toBe("");
  expect(holdsOpeningTransfers(opening)).toBe(true);
  expect(holdsOpeningTransfers(checkedPreferences({ hold_transfers: true }))).toBe(true);
  expect(
    holdsOpeningTransfers(
      checkedPreferences({ week_rules: [{ week: 1, rules: { hold_transfers: true } }] }),
    ),
  ).toBe(true);
  expect(
    holdsOpeningTransfers(
      checkedPreferences({ week_rules: [{ week: 2, rules: { hold_transfers: true } }] }),
    ),
  ).toBe(false);
  for (const invalid of [
    { hold_opening_transfers: 1 },
    { min_opening_bank_tenths: null },
    { min_opening_bank_tenths: 0 },
    { min_opening_bank_tenths: 1.2 },
    { min_opening_bank_tenths: 10_001 },
    { week_rules: [{ week: 1, rules: { hold_opening_transfers: true } }] },
    { week_rules: [{ week: 2, rules: { min_opening_bank_tenths: 25 } }] },
    { hold_opening_transfers: true, week_rules: [{ week: 1, rules: { buy_players: [3] } }] },
    {
      hold_opening_transfers: true,
      club_counts: [{ club: "Brighton", count: 1, scope: "transfers_in" }],
    },
  ]) {
    expect(() => checkedPreferences(invalid)).toThrow();
  }
});

it("refuses conflicting or malformed URL constraints without displaying the ordinary plan", () => {
  const index = mockEntryAdviceIndex(entry).payload;
  for (const raw of [
    "null",
    "",
    "[]",
    "{",
    '{"no_hits":1}',
    '{"keep_players":[1],"avoid_players":[1]}',
    JSON.stringify(p),
  ]) {
    const params = new URLSearchParams({ preferences: raw, mode: "saf-puan", window: "3" });
    const result = resolvePublishedAdvice(
      params,
      base.leagueId,
      entry,
      mockLeagueMembersEnvelope.payload.members,
      index,
    );
    expect(result.status).toBe("not-listed");
    expect(result.path).toBeNull();
    expect(result.computable?.selection).not.toBe(true);
  }
});

it("rejects a response for different preferences and never uses a static fallback", async () => {
  const envelope = mockEntryAdviceEnvelope(entry, "saf-puan", 3);
  const request = { ...base, preferences: p };
  expect(() => checkedAdvice(envelope, request)).toThrow(/preferences/);
  const withPreferences = {
    ...envelope,
    payload: { ...envelope.payload, preferences: p, preferences_scope: "all_selected_weeks" },
  };
  expect(checkedAdvice(withPreferences, request)).toEqual(withPreferences);
  expect(() => checkedAdvice(withPreferences, base)).toThrow(/preferences/);
  const loader = vi.fn();
  expect(await new StaticOnlyAdviceClient(loader).readAdvice(request)).toEqual({
    kind: "not-computed",
  });
  expect(loader).not.toHaveBeenCalled();
});

it("puts identical preferences on POST and cache GET", async () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  const client = new HttpAdviceClient("https://api.example", async (url, init) => {
    calls.push({ url: String(url), init });
    return new Response(
      JSON.stringify(
        init?.method === "POST"
          ? { job_id: "preference-job" }
          : { error: { code: "NOT_COMPUTED" } },
      ),
      { status: init?.method === "POST" ? 202 : 404 },
    );
  });
  await client.requestAdvice({ ...base, preferences: p });
  await client.readAdvice({ ...base, preferences: p });
  expect(JSON.parse(String(calls[0]!.init!.body)).preferences).toEqual(p);
  expect(JSON.parse(new URL(calls[1]!.url).searchParams.get("preferences")!)).toEqual(p);
});

function Location() {
  return <output data-testid="location">{useLocation().search}</output>;
}
it("selects team, position and player; keeps choices in the URL and clears chip conflicts explicitly", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          season: squad.season,
          players: [{ id: 99991, name: "Avoid Me", team: "Test Team", position: "MID" }],
        }),
      ),
    ),
  );
  render(
    <LanguageProvider>
      <MemoryRouter initialEntries={["/?chip=auto"]}>
        <DecisionPreferencesPanel squad={squad} available />
        <Location />
      </MemoryRouter>
    </LanguageProvider>,
  );
  await waitFor(() =>
    expect(screen.getByRole("option", { name: "Test Team" })).toBeInTheDocument(),
  );
  fireEvent.change(screen.getByLabelText(/Avoid player's team|Alınmayacak oyuncunun takımı/), {
    target: { value: "Test Team" },
  });
  fireEvent.change(screen.getByLabelText(/Position|Pozisyon/), { target: { value: "MID" } });
  fireEvent.change(screen.getByLabelText(/^Avoid player$|^Kadroya alma$/), {
    target: { value: "99991" },
  });
  fireEvent.click(screen.getByLabelText(/Save chips throughout|Çipleri pencere boyunca/));
  const params = new URLSearchParams(screen.getByTestId("location").textContent!);
  expect(params.has("chip")).toBe(false);
  expect(preferencesFromUrl(params).value).toMatchObject({
    avoid_players: [99991],
    save_chips: true,
  });
});

it("reads a refused roster's body, so the request ends", async () => {
  const response = new Response("<html>bad gateway</html>", { status: 502 });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
  render(
    <LanguageProvider>
      <MemoryRouter>
        <DecisionPreferencesPanel squad={squad} available />
      </MemoryRouter>
    </LanguageProvider>,
  );
  await waitFor(() => expect(response.bodyUsed).toBe(true));
});

it.each([
  ["tr", "Teknik direktör yorumunu kapatın", "En çok puan"],
  ["en", "Turn manager news off", "most points"],
] as const)(
  "says what to change when preferences conflict in %s, and asks for no strategy",
  (language, instruction, strategy) => {
    // Manager news with preferences conflicts; the plan is always the most points, so the
    // sentence names only the switch the member can change.
    const query = new URLSearchParams({ llm: "on", preferences: preferencesKey(p) });
    render(
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[`/?${query.toString()}`]}>
          <DecisionPreferencesPanel squad={squad} available={false} />
        </MemoryRouter>
      </LanguageProvider>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(instruction);
    expect(screen.getByRole("alert")).not.toHaveTextContent(new RegExp(strategy, "i"));
  },
);

it("reads no conflict from the strategy an older link names", () => {
  // The page plans for the most points only; a `mode` left in a link is not read.
  const query = new URLSearchParams({ mode: "fark-yarat", preferences: preferencesKey(p) });
  render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/?${query.toString()}`]}>
        <DecisionPreferencesPanel squad={squad} available={false} />
      </MemoryRouter>
    </LanguageProvider>,
  );
  expect(screen.queryByText(/çelişiyor/)).toBeNull();
});

it("draws no card without the service's preferences, unless the link has some to clear", () => {
  const panel = (search: string) =>
    render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/${search}`]}>
          <DecisionPreferencesPanel squad={squad} available={false} />
        </MemoryRouter>
      </LanguageProvider>,
    );
  expect(panel("").container).toBeEmptyDOMElement();
  cleanup();
  for (const raw of [preferencesKey(p), "{"]) {
    panel(`?${new URLSearchParams({ preferences: raw }).toString()}`);
    expect(screen.getByRole("button", { name: "Tercihleri temizle" })).toBeEnabled();
    cleanup();
  }
});
