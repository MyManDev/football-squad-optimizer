import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { jsonResponse, stubFetchByUrl } from "../../../testSupport/fetchByUrl";
import { XRAY_NOW, xrayCalendar, xrayTable } from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import type { FixturesPayload } from "../../fixtures/types";
import { forwardedKeys } from "../forwarded/reads";
import { useDirectory } from "../forwarded/useForwardedReads";
import type { FplPlayer, FplPlayers } from "../forwarder/documents";
import type { DevicePlanDocument } from "../device/types";
import { usePlayerTable, type PlayerTableDependencies } from "./usePlayerTable";

const REFERENCE = { path: "device/synthetic/device-plan.json", sha256: "0".repeat(64) };
/** Taken before the word below, as a capture's name says it. */
const CAPTURE = "fpl-live-20260825T020000Z-000000000000";

const plan = (over: Partial<DevicePlanDocument> = {}): DevicePlanDocument => ({
  ...xrayTable(),
  source_snapshot_id: CAPTURE,
  ...over,
});

/** FPL's word on element 16 alone: `code` is his number in the table's `id`. */
const word = (row: Partial<FplPlayer>, source_time = "2026-08-25T11:00:00Z"): FplPlayers => ({
  contract_version: "fpl_players_v1",
  source_time,
  players: [
    {
      id: 16,
      code: 9016,
      status: "a",
      chance_of_playing_next_round: null,
      news: "",
      news_added: null,
      now_cost: 114,
      cost_change_event: 0,
      ...row,
    },
  ],
});

function read(
  document: DevicePlanDocument | null,
  dependencies: PlayerTableDependencies,
  /** `calendar` null is one still on its way. */
  {
    printed,
    calendar = xrayCalendar(),
  }: { printed?: boolean; calendar?: FixturesPayload | null } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(
    forwardedKeys.table(REFERENCE),
    document === null ? null : { ...mockLeagueMembersEnvelope, payload: document },
  );
  if (calendar !== null) client.setQueryData(FIXTURES_QUERY.queryKey, calendar);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(() => usePlayerTable(REFERENCE, dependencies, printed), { wrapper }).result;
}

const row = (document: DevicePlanDocument | null) =>
  document!.players.find((player) => player.element_id === 16)!;

describe("the capture's player table", () => {
  it("carries FPL's newest price while its gameweek's deadline is ahead", async () => {
    const players = async () => word({ now_cost: 117 });
    const table = read(plan(), { now: () => XRAY_NOW, players });
    // The published table stands until the word is read.
    expect(row(table.current.document).buy_tenths).toBe(114);
    await waitFor(() => expect(row(table.current.document).buy_tenths).toBe(117));
    expect(table.current.newest?.get(9016)?.now_cost).toBe(117);
    expect(table.current).toMatchObject({ closed: false, matchesFrom: 3, pending: false });
  });

  it("carries the points expected of a player FPL has ruled out since the capture", async () => {
    // The gameweek's own rule for turning a status into points, as a capture publishes it.
    const availability = {
      contract_version: "captured_availability_rule_v1",
      gameweek: 3,
      multiplier_floor: 0,
      appearance_return: false,
      players: {},
    };
    const table = read({ ...plan(), availability } as DevicePlanDocument, {
      now: () => XRAY_NOW,
      players: async () => word({ status: "i", chance_of_playing_next_round: 0 }),
    });
    expect(row(table.current.document).expected_points).toBe(2);
    await waitFor(() => expect(row(table.current.document).expected_points).toBe(0));
  });

  it("stands as published once the deadline has passed, and asks FPL nothing", () => {
    const players = vi.fn(async () => word({ now_cost: 117 }));
    // Gameweek 3's deadline is 10:00 on the 29th.
    const table = read(plan(), { now: () => Date.parse("2026-08-29T10:00:00Z"), players });
    expect(table.current).toMatchObject({ closed: true, newest: null, matchesFrom: 3 });
    expect(row(table.current.document).buy_tenths).toBe(114);
    expect(players).not.toHaveBeenCalled();
  });

  it("lets go of FPL's word when the deadline passes with the page open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let now = Date.parse("2026-08-29T09:59:30Z");
      const table = read(plan(), {
        now: () => now,
        players: async () =>
          word(
            { now_cost: 117, status: "i", chance_of_playing_next_round: 0 },
            "2026-08-29T09:00:00Z",
          ),
      });
      await waitFor(() => expect(table.current.newest?.get(9016)?.status).toBe("i"));
      now += 60_000;
      await act(async () => void (await vi.advanceTimersByTimeAsync(60_000)));
      expect(table.current).toMatchObject({ closed: true, newest: null });
      expect(row(table.current.document).buy_tenths).toBe(114);
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks FPL nothing while the calendar is on its way", () => {
    vi.stubGlobal("fetch", () => new Promise(() => undefined));
    const players = vi.fn(async () => word({ now_cost: 117 }));
    const table = read(plan(), { now: () => XRAY_NOW, players }, { calendar: null });
    expect(row(table.current.document).buy_tenths).toBe(114);
    expect(players).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("asks FPL nothing for a page that prints none of its figures", () => {
    const players = vi.fn(async () => word({ now_cost: 117 }));
    const table = read(plan(), { now: () => XRAY_NOW, players }, { printed: false });
    expect(row(table.current.document).buy_tenths).toBe(114);
    expect(players).not.toHaveBeenCalled();
  });

  it("takes no word older than the capture", async () => {
    let asked = 0;
    const players = async () => {
      asked += 1;
      return word({ now_cost: 117 }, "2026-08-24T20:00:00Z");
    };
    const table = read(plan(), { now: () => XRAY_NOW, players });
    await waitFor(() => expect(asked).toBe(1));
    // The answer has been drawn by the time it is looked at.
    await act(async () => undefined);
    expect(table.current.newest).toBeNull();
    expect(row(table.current.document).buy_tenths).toBe(114);
  });

  it("names the week after its own for the matches once its own are over", () => {
    // Gameweek 2's table, its one match kicked off on the 22nd; gameweek 3 is next.
    const table = read(plan({ gameweek: 2 }), { now: () => XRAY_NOW, players: async () => null });
    expect(table.current).toMatchObject({ closed: true, matchesFrom: 3 });
  });

  it("has no document where the capture's table cannot be read", () => {
    const table = read(null, { now: () => XRAY_NOW, players: async () => null });
    expect(table.current).toMatchObject({ document: null, pending: false });
  });

  it("finds the new capture's table when read again in a tab a publication has overtaken", async () => {
    const next = { path: "device/next/device-plan.json", sha256: "1".repeat(64) };
    let named = REFERENCE;
    const { league_id, league_name } = mockLeagueMembersEnvelope.payload;
    // The site after the publication: the table the tab's directory names is no longer there.
    stubFetchByUrl([
      [
        "/data/leagues.json",
        () =>
          jsonResponse({
            ...mockLeagueMembersEnvelope,
            contract_version: "league_directory_v1",
            payload: {
              leagues: [
                {
                  league_id,
                  league_name,
                  season: "2026-27",
                  gameweek: 3,
                  path: "league",
                  device_plan: named.path,
                  device_plan_sha256: named.sha256,
                },
              ],
            },
          }),
      ],
    ]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(FIXTURES_QUERY.queryKey, xrayCalendar());
    client.setQueryData(forwardedKeys.table(next), {
      ...mockLeagueMembersEnvelope,
      payload: plan(),
    });
    const { result: table } = renderHook(
      () =>
        usePlayerTable(useDirectory().data?.leagues[0]?.devicePlan ?? null, {
          now: () => XRAY_NOW,
          players: async () => null,
        }),
      {
        wrapper: ({ children }: { children: ReactNode }) => (
          <QueryClientProvider client={client}>{children}</QueryClientProvider>
        ),
      },
    );
    await waitFor(() =>
      expect(client.getQueryState(forwardedKeys.table(REFERENCE))?.status).toBe("success"),
    );
    expect(table.current.document).toBeNull();
    named = next;
    act(() => table.current.retry());
    await waitFor(() => expect(table.current.document?.gameweek).toBe(3));
    vi.unstubAllGlobals();
  });
});
