/**
 * What the played chips brought, on one invented week: fifteen picks of seven clubs whose
 * points the test states, scored by the game's own rules with the chip and without it.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { bundleHolding } from "../../../fixtures/forwarder";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import {
  TEST_SEASON,
  TEST_WEEK,
  testFixtures,
  testPicks,
  testWeek,
  type TestPick,
} from "../../../testSupport/liveWeek";
import { CHIP_NAMES, type ChipName } from "../chipShape";
import type { FplEntryBundle } from "../forwarder/documents";
import { forwarder } from "../forwarder/client";
import type { ChipWindowState, EntrySquad } from "../types";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { chipPoints, playedChips } from "./chipPoints";
import { PlayedChips } from "./PlayedChips";

vi.mock("../data", async (original) => ({
  ...(await original<typeof import("../data")>()),
  loadDevicePlanTable: async () => ({ payload: testWeek().table }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** Every pick played and scored two, but for the ones a test names. */
const scored = (own: Record<number, Partial<TestPick>> = {}) =>
  testPicks().map((pick) => ({ ...pick, points: 2, minutes: 90, ...own[pick.id] }));
const over = testFixtures().map((match) => ({ ...match, finished: true }));
const week = (picks = scored(), fixtures = over) => testWeek({ picks, fixtures });

/** The bundle of the week after: the week's picks with the chip, and the week before's. */
function bundle(
  chip: ChipName | null,
  order = testPicks().map((pick) => pick.id),
  before = order,
): FplEntryBundle {
  const armbands = { bank: 0, value: 1000, captain: 10, vice: 7 };
  const at = (fifteen: number[], event: number, active: string | null) => ({
    ...bundleHolding(101, event + 1, fifteen, armbands).picks.at(-1)!,
    active_chip: active,
  });
  return {
    ...bundleHolding(101, TEST_WEEK + 1, order, armbands),
    picks: [at(before, TEST_WEEK - 1, null), at(order, TEST_WEEK, chip)],
  };
}
const brought = (name: ChipName, from: FplEntryBundle, read = week()) =>
  chipPoints({ name, gameweek: TEST_WEEK }, from, {
    live: read.live,
    table: read.table,
    fixtures: read.fixtures,
  });

describe("what a played chip brought", () => {
  it("is the bench under a Bench Boost, less whoever would have come on without it", () => {
    const bench = { 12: { points: 1 }, 13: { points: 6 }, 14: { points: 3 }, 15: { points: 0 } };
    expect(brought("bboost", bundle("bboost"), week(scored(bench)))).toBe(10);
    // A starter who did not play is replaced by the first reserve in any week.
    const absent = { ...bench, 3: { points: 0, minutes: 0 } };
    expect(brought("bboost", bundle("bboost"), week(scored(absent)))).toBe(4);
  });

  it("is the captain once more under a Triple Captain, the vice where he did not play", () => {
    expect(brought("3xc", bundle("3xc"), week(scored({ 10: { points: 13 } })))).toBe(13);
    const absent = { 10: { points: 0, minutes: 0 }, 7: { points: 8 } };
    expect(brought("3xc", bundle("3xc"), week(scored(absent)))).toBe(8);
  });

  it("is the Free Hit's score less what the week before's fifteen would have scored", () => {
    // Player 21 came in for 11 for the week and scored nine; the one left out scored twelve.
    const visitor: TestPick = { ...testPicks()[10]!, id: 21, points: 9, minutes: 90 };
    const read = testWeek({
      picks: scored({ 11: { points: 12 } }),
      fixtures: over,
      others: [visitor],
    });
    const order = testPicks().map((pick) => (pick.id === 11 ? 21 : pick.id));
    const held = testPicks().map((pick) => pick.id);
    expect(brought("freehit", bundle("freehit", order, held), read)).toBe(-3);
  });

  it("undoes the substitutes the game has already moved into the week's eleven", () => {
    // Before the Free Hit the reserve 13 had come on for 3; in this week both play.
    const order = testPicks().map((pick) => pick.id);
    const moved = order.map((id) => (id === 3 ? 13 : id === 13 ? 3 : id));
    const from = bundle("freehit", order, moved);
    from.picks[0]!.automatic_subs = [
      { entry: 101, event: TEST_WEEK - 1, element_in: 13, element_out: 3 },
    ];
    const read = week(scored({ 3: { points: 7 }, 13: { points: 1 } }));
    expect(brought("freehit", from, read)).toBe(0);
  });

  it("has no number for a Wildcard, a week still played, or a week without the chip", () => {
    expect(brought("wildcard", bundle("wildcard"))).toBeNull();
    expect(brought("bboost", bundle("bboost"), week(scored(), testFixtures()))).toBeNull();
    expect(brought("bboost", bundle(null))).toBeNull();
    expect(brought("freehit", { ...bundle("freehit"), picks: [] })).toBeNull();
  });
});

const used = (gameweek: number): ChipWindowState => ({
  state: "used",
  gameweek,
  start_event: 1,
  stop_event: 19,
});
function squad(weeks: Partial<Record<ChipName, number>>): EntrySquad {
  const base = mockEntrySquadEnvelopes[35249001]!.payload;
  return {
    ...base,
    season: TEST_SEASON,
    gameweek: TEST_WEEK + 1,
    entry: { ...base.entry, entry_id: 101 },
    chips: {
      known: true,
      gameweek: TEST_WEEK + 1,
      states: Object.fromEntries(
        CHIP_NAMES.map((name) => [
          name,
          {
            first_half:
              weeks[name] === undefined
                ? { ...used(1), state: "available", gameweek: null }
                : used(weeks[name]),
            second_half: null,
          },
        ]),
      ),
    } as EntrySquad["chips"],
  };
}

describe("the list of played chips", () => {
  const table = { path: "device/synthetic-live-capture/device-plan.json", sha256: "0".repeat(64) };
  const list = (own: EntrySquad) =>
    render(
      <QueryClientProvider client={new QueryClient()}>
        <LanguageProvider initialLanguage="tr">
          <PlayedChips squad={own} table={table} fixtures={week().fixtures} />
        </LanguageProvider>
      </QueryClientProvider>,
    );
  const items = () =>
    within(screen.getByRole("region", { name: CHIP_CALENDAR_COPY.tr.playedTitle }))
      .getAllByRole("listitem")
      .map((item) => [...item.children].map((child) => child.textContent));

  it("reads each chip's week once and writes what it brought", async () => {
    const own = squad({ bboost: TEST_WEEK, wildcard: TEST_WEEK - 1 });
    expect(playedChips(own).map((chip) => chip.name)).toEqual(["wildcard", "bboost"]);
    const picks = vi
      .spyOn(forwarder, "entryBundle")
      .mockResolvedValue({ ok: true, document: bundle("bboost"), copy: null });
    const live = vi
      .spyOn(forwarder, "liveWeek")
      .mockResolvedValue({ ok: true, document: week().live, copy: null });
    list(own);
    await waitFor(() =>
      expect(items()).toEqual([
        [`Wildcard, ${TEST_WEEK - 1}. hafta`, "-"],
        [`Bench Boost, ${TEST_WEEK}. hafta`, "+8"],
      ]),
    );
    expect(picks).toHaveBeenCalledExactlyOnceWith(101, TEST_WEEK + 1, expect.anything());
    expect(live).toHaveBeenCalledExactlyOnceWith(TEST_WEEK, expect.anything());
  });

  it("keeps the week of a chip whose read fails", async () => {
    vi.spyOn(forwarder, "entryBundle").mockResolvedValue({
      ok: false,
      reason: "upstream_unavailable",
    });
    vi.spyOn(forwarder, "liveWeek").mockResolvedValue({ ok: false, reason: "network" });
    list(squad({ "3xc": TEST_WEEK }));
    await waitFor(() => expect(items()).toEqual([[`Triple Captain, ${TEST_WEEK}. hafta`, "-"]]));
  });

  it("is not drawn before a chip is played", () => {
    expect(list(squad({})).container).toBeEmptyDOMElement();
  });
});
