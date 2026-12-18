import { afterEach, describe, expect, it, vi } from "vitest";

import type { FplPlayers } from "../forwarder/documents";
import {
  LIVE_PLAYERS_FRESH_MS,
  LIVE_PLAYERS_RETRY_MS,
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

  it("lets a read that gave nothing stand a minute, then asks again", async () => {
    let now = 1_000;
    const empty = vi.fn<() => Promise<FplPlayers | null>>(async () => null);
    expect(await livePlayers(empty, () => now)).toBeNull();
    now += LIVE_PLAYERS_RETRY_MS - 1;
    expect(await livePlayers(empty, () => now)).toBeNull();
    expect(empty).toHaveBeenCalledTimes(1);
    now += 1;
    const failing = vi.fn<() => Promise<FplPlayers | null>>(async () => {
      throw new Error("network");
    });
    expect(await livePlayers(failing, () => now)).toBeNull();
    expect(failing).toHaveBeenCalledTimes(1);
    now += LIVE_PLAYERS_RETRY_MS;
    const working = vi.fn(async () => WORD);
    expect(await livePlayers(working, () => now)).toBe(WORD);
    // A good read stands the full ten minutes.
    now += LIVE_PLAYERS_RETRY_MS;
    expect(await livePlayers(working, () => now)).toBe(WORD);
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
