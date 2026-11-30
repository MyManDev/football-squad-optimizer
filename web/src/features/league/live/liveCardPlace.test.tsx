/**
 * The live week card's place while its first read is on its way: kept only where what the
 * page holds says a card is coming (the member's bundle in the app's cache, else a live week
 * that has kicked off) and the capture's table the cache holds, where it does, can score the
 * member's week, with room for the picks whose matches are being played where the cache holds
 * that table, and decided once, as the read begins.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  exampleBundle,
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
} from "../../../fixtures/forwarder";
import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { EXAMPLE_LEAGUE, withLeague } from "../../../testSupport/league";
import type { FixturesPayload } from "../../fixtures/types";
import { DEVICE_PLAN_CONTRACT_VERSION, type DevicePlanDocument } from "../device/types";
import type { DevicePlanTableRef } from "../directory";
import type { ForwarderClient } from "../forwarder/client";
import type { FplEntryBundle } from "../forwarder/documents";
import { forwardedKeys } from "../forwarded/reads";
import { liveCardPlace, NO_PLACE } from "./liveCardPlace";
import { MemberLiveWeek } from "./MemberLiveWeek";
import type { MemberLiveDependencies } from "./useMemberLiveScore";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!.payload;
const WEEK = SQUAD.gameweek;
const SEASON = SQUAD.season;
const CAPTURE = SQUAD.source_snapshot_id!;
const TABLE = exampleTable({ season: SEASON, gameweek: WEEK, capture: CAPTURE });
/** The example's member: picks 1 to 15, whose clubs are 1, 2, 3, 4, 5 in turn. */
const MEMBER = exampleMember(ENTRY, WEEK);
/** A season that is not the squad's. */
const OTHER_SEASON = "2027-28";

/** The table as the cache holds it. */
const envelope = (payload: DevicePlanDocument) =>
  ({
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-08-21T07:00:00Z",
    source_kind: "live",
    payload,
  }) as const;

/** The example's table without the member's first pick. */
const WITHOUT_PICK = {
  ...TABLE,
  players: TABLE.players.filter((player) => player.element_id !== MEMBER.pick_order[0]),
};

/**
 * The example's week with its three fixtures (clubs 1 v 2, 3 v 4 and 5 v 6) kicking off
 * `kickoffs` minutes from `now`, the deadline 90 minutes before the first.
 */
function calendar(now: number, kickoffs: [number, number, number]): FixturesPayload {
  const at = (minutes: number) => new Date(now + minutes * 60_000).toISOString();
  const week = exampleCalendar({
    season: SEASON,
    gameweek: WEEK,
    deadline: at(Math.min(...kickoffs) - 90),
  });
  week.gameweeks[0]!.fixtures.forEach((fixture, index) => {
    fixture.kickoff_utc = at(kickoffs[index]!);
  });
  return week;
}

const bundleOf = (current: FplEntryBundle["current_week"]) =>
  ({
    status: "success",
    data: { ok: true, document: exampleBundle(ENTRY, WEEK, current), copy: "miss" },
  }) as const;

describe("the place by what the page holds", () => {
  const now = Date.parse("2026-11-21T15:30:00Z");
  /** After the deadline, before the first kickoff: FPL may still be updating. */
  const beforeKickoff = calendar(now, [60, 60, 60]);
  /** The first match over, the other two half an hour in. */
  const playing = calendar(now, [-150, -30, -30]);
  const place = (overrides: Partial<Parameters<typeof liveCardPlace>[0]>) =>
    liveCardPlace({
      squad: SQUAD,
      fixtures: playing,
      bundle: null,
      table: null,
      now,
      ...overrides,
    });

  it("keeps none before the live week has kicked off, where no bundle is held", () => {
    expect(place({ fixtures: beforeKickoff })).toEqual(NO_PLACE);
  });

  it("keeps the place once the live week has kicked off, with one row of players", () => {
    expect(place({})).toEqual({ expected: true, players: 1 });
  });

  it("keeps the place where the held bundle names the week, even before kickoff", () => {
    expect(place({ fixtures: beforeKickoff, bundle: bundleOf(MEMBER) })).toEqual({
      expected: true,
      players: 0,
    });
    expect(place({ fixtures: beforeKickoff, bundle: bundleOf(MEMBER), table: TABLE })).toEqual({
      expected: true,
      players: 0,
    });
  });

  it("keeps none where the held bundle names no week, or its last read was refused", () => {
    expect(place({ bundle: bundleOf(null) })).toEqual(NO_PLACE);
    expect(place({ bundle: { status: "error", data: undefined } })).toEqual(NO_PLACE);
  });

  it("keeps none in the season's first week, which has no bundle to read", () => {
    expect(place({ squad: { ...SQUAD, gameweek: 1 }, bundle: bundleOf(MEMBER) })).toEqual(NO_PLACE);
  });

  it("makes room for the counted picks whose matches are being played", () => {
    // Clubs 3, 4, 5 and 6 are playing: picks 3, 4, 5, 8, 9 and 10 of the eleven.
    expect(place({ bundle: bundleOf(MEMBER), table: TABLE })).toEqual({
      expected: true,
      players: 6,
    });
    // Under the bench boost the bench counts too: picks 13, 14 and 15.
    expect(place({ bundle: bundleOf({ ...MEMBER, active_chip: "bboost" }), table: TABLE })).toEqual(
      { expected: true, players: 9 },
    );
  });

  describe("keeps none where the scorer cannot take the member's week with the table at hand", () => {
    /** The table with the member's first pick changed by `change`. */
    const changed = (change: Partial<DevicePlanDocument["players"][number]>) => ({
      ...TABLE,
      players: TABLE.players.map((player) =>
        player.element_id === MEMBER.pick_order[0] ? { ...player, ...change } : player,
      ),
    });
    /** Each case: the table, and the calendar's season where it is not the squad's. */
    const cases: [string, DevicePlanDocument, string?][] = [
      ["a pick the table does not name", WITHOUT_PICK],
      [
        "a pick the table names twice",
        { ...TABLE, players: [...TABLE.players, TABLE.players[0]!] },
      ],
      ["a pick with no position", changed({ position: "UNK" })],
      ["a pick whose club the calendar does not name", changed({ team: "Club 9" })],
      ["a table without element ids", { ...TABLE, contract_version: DEVICE_PLAN_CONTRACT_VERSION }],
      ["a table of another season", { ...TABLE, season: OTHER_SEASON }],
      ["a calendar of another season", TABLE, OTHER_SEASON],
    ];

    it.each(cases)("%s, during the week's matches", (_, table, season = SEASON) => {
      expect(place({ bundle: bundleOf(MEMBER), table, fixtures: { ...playing, season } })).toEqual(
        NO_PLACE,
      );
    });

    it.each(cases)("%s, before the first kickoff", (_, table, season = SEASON) => {
      expect(
        place({ bundle: bundleOf(MEMBER), table, fixtures: { ...beforeKickoff, season } }),
      ).toEqual(NO_PLACE);
    });
  });

  it("keeps one row where the calendar does not hold the member's week", () => {
    expect(place({ bundle: bundleOf({ ...MEMBER, gameweek: WEEK + 1 }), table: TABLE })).toEqual({
      expected: true,
      players: 1,
    });
  });
});

describe("the place on the page", () => {
  const DEVICE_PLAN: DevicePlanTableRef = {
    path: `device/${CAPTURE}/device-plan.json`,
    sha256: "0".repeat(64),
  };

  /**
   * The member's live week under the example league, whose line names `devicePlan`, its first
   * read held by the test.
   */
  function show(fixtures: FixturesPayload, client: QueryClient, devicePlan = DEVICE_PLAN) {
    let answer!: (value: Awaited<ReturnType<ForwarderClient["entryBundle"]>>) => void;
    const dependencies: MemberLiveDependencies = {
      forwarder: {
        entryBundle: vi.fn<ForwarderClient["entryBundle"]>(
          () =>
            new Promise((resolve) => {
              answer = resolve;
            }),
        ),
        liveWeek: vi.fn<ForwarderClient["liveWeek"]>(async () => ({
          ok: true,
          document: forwardedLive("finished", WEEK),
          copy: "miss",
        })),
      },
      loadTable: async () => envelope(TABLE),
    };
    const draw = () => (
      <QueryClientProvider client={client}>
        <LanguageProvider initialLanguage="tr">
          {withLeague(
            <MemberLiveWeek squad={SQUAD} fixtures={fixtures} dependencies={dependencies} />,
            { ...EXAMPLE_LEAGUE, devicePlan },
          )}
        </LanguageProvider>
      </QueryClientProvider>
    );
    const view = render(draw());
    return {
      container: view.container,
      redraw: () => view.rerender(draw()),
      answer: (value: Awaited<ReturnType<ForwarderClient["entryBundle"]>>) =>
        act(async () => answer(value)),
    };
  }

  const hold = (container: HTMLElement) => container.querySelector("[data-member-live-hold]");

  it("keeps no place for a card nothing at hand says is coming, and moves nothing when none comes", async () => {
    const client = new QueryClient();
    const page = show(calendar(Date.now(), [60, 60, 60]), client);
    expect(hold(page.container)).toBeNull();
    await page.answer({ ok: false, reason: "upstream_unavailable" });
    expect(page.container).toBeEmptyDOMElement();
  });

  it("keeps the place where the app's cache holds the member's bundle, with room for the picks being played", async () => {
    const client = new QueryClient();
    client.setQueryData(forwardedKeys.bundle(ENTRY, WEEK), bundleOf(MEMBER).data);
    client.setQueryData(forwardedKeys.table(DEVICE_PLAN), envelope(TABLE));
    const page = show(calendar(Date.now(), [-150, -30, -30]), client);
    expect(hold(page.container)).toHaveAttribute("aria-hidden", "true");
    expect(page.container.querySelector("[data-hold-players]")).toHaveAttribute(
      "data-hold-players",
      "6",
    );
    await page.answer(bundleOf(MEMBER).data);
    await screen.findByText("Bonus eklendi");
    expect(hold(page.container)).toBeNull();
  });

  it("keeps no place where the cache shows the table the first read takes cannot score the week", () => {
    const client = new QueryClient();
    client.setQueryData(forwardedKeys.bundle(ENTRY, WEEK), bundleOf(MEMBER).data);
    client.setQueryData(forwardedKeys.table(DEVICE_PLAN), envelope(WITHOUT_PICK));
    const page = show(calendar(Date.now(), [-150, -30, -30]), client);
    expect(hold(page.container)).toBeNull();
  });

  it.each([
    ["can score the week", TABLE],
    ["cannot score the week", WITHOUT_PICK],
  ])(
    "takes no table from the cache where the league's line names another capture than the squad's, one that %s",
    (_, table) => {
      const client = new QueryClient();
      const another: DevicePlanTableRef = {
        path: "device/fpl-live-20260101T060000Z-0123456789ab/device-plan.json",
        sha256: "1".repeat(64),
      };
      // The first read reads the squad's own capture's table, not this one: the place is kept
      // as for a bundle held without a table.
      client.setQueryData(forwardedKeys.bundle(ENTRY, WEEK), bundleOf(MEMBER).data);
      client.setQueryData(forwardedKeys.table(another), envelope(table));
      const page = show(calendar(Date.now(), [-150, -30, -30]), client, another);
      expect(hold(page.container)).toHaveAttribute("aria-hidden", "true");
      expect(page.container.querySelector("[data-hold-players]")).toHaveAttribute(
        "data-hold-players",
        "1",
      );
    },
  );

  it("never makes room once the read has begun, whatever comes into the cache", async () => {
    const client = new QueryClient();
    const page = show(calendar(Date.now(), [60, 60, 60]), client);
    expect(hold(page.container)).toBeNull();
    client.setQueryData(forwardedKeys.bundle(ENTRY, WEEK), bundleOf(MEMBER).data);
    page.redraw();
    expect(hold(page.container)).toBeNull();
    await page.answer(bundleOf(MEMBER).data);
    await screen.findByText("Bonus eklendi");
  });
});
