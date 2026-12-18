import { afterEach, describe, expect, it, vi } from "vitest";

import type { FplPlayers } from "../forwarder/documents";
import {
  LIVE_PLAYERS_FRESH_MS,
  forgetLivePlayers,
  livePlayers,
  livePlayersWithin,
} from "./livePlayers";

const WORD: FplPlayers = {
  contract_version: "fpl_players_v1",
  source_time: "2026-12-18T12:00:00Z",
  players: [],
};

afterEach(() => {
  forgetLivePlayers();
  vi.useRealTimers();
});

describe("the players document the whole site shares", () => {
  it("is read once and kept ten minutes, then read again", async () => {
    let now = 1_000;
    const read = vi.fn(async () => WORD);
    expect(await livePlayers(read, () => now)).toBe(WORD);
    now += LIVE_PLAYERS_FRESH_MS - 1;
    expect(await livePlayers(read, () => now)).toBe(WORD);
    expect(read).toHaveBeenCalledTimes(1);
    now += 1;
    await livePlayers(read, () => now);
    expect(read).toHaveBeenCalledTimes(2);
  });

  it("keeps no failed read, so the next asks again", async () => {
    const read = vi.fn<() => Promise<FplPlayers | null>>(async () => null);
    expect(await livePlayers(read)).toBeNull();
    const failing = vi.fn<() => Promise<FplPlayers | null>>(async () => {
      throw new Error("network");
    });
    expect(await livePlayers(failing)).toBeNull();
    const working = vi.fn(async () => WORD);
    expect(await livePlayers(working)).toBe(WORD);
    expect(working).toHaveBeenCalledTimes(1);
  });

  it("gives a plan nothing once its wait is over, and the read still lands for the next", async () => {
    vi.useFakeTimers();
    let answer!: (value: FplPlayers) => void;
    const read = () => new Promise<FplPlayers>((resolve) => (answer = resolve));
    const waited = livePlayersWithin(3000, read);
    await vi.advanceTimersByTimeAsync(3000);
    expect(await waited).toBeNull();
    answer(WORD);
    expect(await livePlayers(read)).toBe(WORD);
  });
});
