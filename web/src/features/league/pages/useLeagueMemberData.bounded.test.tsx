import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { EXAMPLE_MEMBER, stubTree, withLeague } from "../../../testSupport/league";
import * as clients from "../advice/adviceClient";
import type { LeagueTree } from "../data";
import { useLeagueMemberData } from "./useLeagueMemberData";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const members = Array.from({ length: 1000 }, (_, rank) => ({
  ...EXAMPLE_MEMBER,
  rank: rank + 1,
  entry_id: 10_000 + rank,
}));
const OWN = 10_500;

it("reads only the member's own squad in a 1000-member league, and one more for a named duel", async () => {
  const base = mockEntrySquadEnvelopes[EXAMPLE_MEMBER.entry_id]!;
  const index = mockEntryAdviceIndex(EXAMPLE_MEMBER.entry_id);
  Object.assign(index.payload, {
    entry_id: OWN,
    default_rival_entry_id: 10_001,
    strategies: ["saf-puan"],
    rival_entry_ids: [],
    computed: [],
    unavailable: [],
    windows: { "saf-puan": [1] },
  });
  const load = vi.fn<LeagueTree["entrySquad"]>().mockImplementation(async (id) => ({
    ...base,
    payload: {
      ...base.payload,
      entry: members.find((member) => member.entry_id === id)!,
      source_snapshot_id: "fpl-live-bounded-reads",
      device_plan: { held: [], bank_tenths: 0, free_transfers: 1, sell_tenths: {} },
    },
  }));
  stubTree({
    entrySquad: load,
    members: vi.fn().mockResolvedValue({
      ...mockLeagueMembersEnvelope,
      payload: { ...mockLeagueMembersEnvelope.payload, members },
    }),
    entryAdviceIndex: vi.fn().mockResolvedValue(index),
  });
  vi.spyOn(clients, "createAdviceClient").mockImplementation(
    (loader) => new clients.StaticOnlyAdviceClient(loader),
  );
  const query = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={query}>{withLeague(children)}</QueryClientProvider>
  );
  // An old link that names a rival reads no rival's squad: the plan is the most-points plan.
  const { result, rerender, unmount } = renderHook(
    ({ search }) => useLeagueMemberData(String(OWN), new URLSearchParams(search)),
    { wrapper, initialProps: { search: "rival=10999" } },
  );
  await waitFor(() => expect(result.current.squad.isSuccess).toBe(true));
  await waitFor(() => expect(query.isFetching()).toBe(0));
  expect(load.mock.calls.map(([id]) => id)).toEqual([OWN]);
  expect(result.current.selection.request).toMatchObject({
    strategy: "saf-puan",
    rivalEntryId: null,
  });
  // The duel compares with another member, so it reads that member's squad.
  rerender({ search: "duel=10998" });
  await waitFor(() => expect(load).toHaveBeenLastCalledWith(10_998));
  await waitFor(() => expect(query.isFetching()).toBe(0));
  expect(load).toHaveBeenCalledTimes(2);
  unmount();
  query.clear();
});
