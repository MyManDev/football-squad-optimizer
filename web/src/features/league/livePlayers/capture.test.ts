import { describe, expect, it } from "vitest";

import type { FplPlayers } from "../forwarder/documents";
import { captureTime, newerThanCapture } from "./capture";

const word = (read: string): FplPlayers => ({
  contract_version: "fpl_players_v1",
  source_time: read,
  players: [],
});

describe("the capture's time and a word newer than it", () => {
  it("reads the time a capture's name carries", () => {
    expect(captureTime("fpl-live-20261218T020114Z-4b1780c16139")).toBe(
      Date.UTC(2026, 11, 18, 2, 1, 14),
    );
    expect(captureTime("synthetic-device-plan-fixture")).toBeNull();
    expect(captureTime(null)).toBeNull();
  });

  it("keeps a word read at or after the capture, and drops an older one", () => {
    const capture = "fpl-live-20261218T020114Z-4b1780c16139";
    const after = word("2026-12-18T12:00:00Z");
    expect(newerThanCapture(after, capture)).toBe(after);
    const same = word("2026-12-18T02:01:14.000Z");
    expect(newerThanCapture(same, capture)).toBe(same);
    expect(newerThanCapture(word("2026-12-17T23:30:00Z"), capture)).toBeNull();
    expect(newerThanCapture(null, capture)).toBeNull();
    // A capture whose name carries no time cannot be compared: the word stands.
    expect(newerThanCapture(after, "fpl-live-mock")).toBe(after);
  });
});
