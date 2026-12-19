import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { forwarder } from "../forwarder/client";
import type { FplEntrySeason } from "../forwarder/documents";
import { OLD_COPY_AGAIN_MS, useChipsLeft } from "./useChipsLeft";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const season = (entry: number, chips: FplEntrySeason["chips"]): FplEntrySeason => ({
  contract_version: "fpl_entry_season_v1",
  entry_id: entry,
  source_time: "2026-12-19T10:00:00Z",
  weeks: [],
  chips,
});
const ENTRIES = [101, 102];

function read(deadline: string | null = null) {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(
    ({ gameweek, passed }: { gameweek: number; passed: string | null }) =>
      useChipsLeft(ENTRIES, "2026-27", gameweek, passed),
    { wrapper, initialProps: { gameweek: 16, passed: deadline } },
  );
}

describe("the chips each team of a league has left", () => {
  it("come from each team's own season, and are unknown where that cannot be read", async () => {
    vi.spyOn(forwarder, "entrySeason").mockImplementation(async (entry) =>
      entry === 101
        ? { ok: true, document: season(101, [{ name: "bboost", event: 4 }]), copy: null }
        : { ok: false, reason: "upstream_unavailable" },
    );
    const { result } = read();
    expect(result.current.size).toBe(0);
    await waitFor(() => expect(result.current.size).toBe(2));
    expect(result.current.get(101)).toEqual(["wildcard", "freehit", "3xc"]);
    expect(result.current.get(102)).toBeNull();
  });

  it("are read again once the deadline they were read before has passed", async () => {
    let played: FplEntrySeason["chips"] = [];
    const seasons = vi.spyOn(forwarder, "entrySeason").mockImplementation(async (entry) => ({
      ok: true,
      document: season(entry, played),
      copy: null,
    }));
    const { result, rerender } = read();
    await waitFor(() => expect(result.current.size).toBe(2));
    expect(result.current.get(101)).toHaveLength(4);
    expect(seasons).toHaveBeenCalledTimes(2);

    // Both teams play a chip at the deadline; the page is still open when it passes.
    played = [{ name: "wildcard", event: 16 }];
    const passed = new Date(Date.now() + 1).toISOString();
    await new Promise((resolve) => setTimeout(resolve, 5));
    rerender({ gameweek: 17, passed });
    await waitFor(() => expect(result.current.get(102)).toEqual(["freehit", "bboost", "3xc"]));
    // Once each, not on every draw after it.
    rerender({ gameweek: 17, passed });
    expect(seasons).toHaveBeenCalledTimes(4);
  });

  it("are asked for again while the answer is a copy from before the deadline", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date("2026-12-19T11:05:00Z") });
    const passed = "2026-12-19T11:00:00Z";
    let answer = { ...season(101, []), source_time: "2026-12-19T10:40:00Z" };
    const seasons = vi
      .spyOn(forwarder, "entrySeason")
      .mockImplementation(async () => ({ ok: true, document: answer, copy: "last-good" }));
    const { result } = read(passed);
    await waitFor(() => expect(result.current.size).toBe(2));
    expect(result.current.get(101)).toHaveLength(4);
    await vi.advanceTimersByTimeAsync(OLD_COPY_AGAIN_MS);
    expect(seasons).toHaveBeenCalledTimes(4);

    // The game is open again: what it says now is kept, and nothing more is asked.
    answer = {
      ...season(101, [{ name: "bboost", event: 16 }]),
      source_time: "2026-12-19T12:10:00Z",
    };
    await vi.advanceTimersByTimeAsync(OLD_COPY_AGAIN_MS);
    await waitFor(() => expect(result.current.get(101)).toEqual(["wildcard", "freehit", "3xc"]));
    expect(seasons).toHaveBeenCalledTimes(6);
    await vi.advanceTimersByTimeAsync(3 * OLD_COPY_AGAIN_MS);
    expect(seasons).toHaveBeenCalledTimes(6);
  });
});
