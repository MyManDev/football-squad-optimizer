/**
 * The live week card's place while its first read is on its way: kept only where what the
 * page holds says a card is coming (the member's bundle in the app's cache, else a live week
 * that has kicked off), with room for the picks whose matches are being played where the cache
 * also holds the capture's table, and decided once, as the read begins.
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

  it("keeps one row where a pick's club cannot be told", () => {
    const table = { ...TABLE, players: TABLE.players.filter((player) => player.element_id !== 3) };
    expect(place({ bundle: bundleOf(MEMBER), table })).toEqual({ expected: true, players: 1 });
  });
});

describe("the place on the page", () => {
  const DEVICE_PLAN: DevicePlanTableRef = {
    path: `device/${CAPTURE}/device-plan.json`,
    sha256: "0".repeat(64),
  };

  /** The member's live week under the example league, its first read held by the test. */
  function show(fixtures: FixturesPayload, client: QueryClient) {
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
      loadTable: async () => ({
        contract_version: "provisional_league_ui_v1",
        generated_at_utc: "2026-08-21T07:00:00Z",
        source_kind: "live",
        payload: TABLE,
      }),
    };
    const draw = () => (
      <QueryClientProvider client={client}>
        <LanguageProvider initialLanguage="tr">
          {withLeague(
            <MemberLiveWeek squad={SQUAD} fixtures={fixtures} dependencies={dependencies} />,
            { ...EXAMPLE_LEAGUE, devicePlan: DEVICE_PLAN },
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
    client.setQueryData(forwardedKeys.table(DEVICE_PLAN), {
      contract_version: "provisional_league_ui_v1",
      generated_at_utc: "2026-08-21T07:00:00Z",
      source_kind: "live",
      payload: TABLE,
    });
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
