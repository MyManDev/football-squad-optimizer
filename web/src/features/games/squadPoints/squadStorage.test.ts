import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { readSeen, SEEN_STORAGE_KEY, writeSeen } from "./squadStorage";

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe("the squads seen on this device", () => {
  it("are kept under the game's own key, beside the other games'", () => {
    expect(SEEN_STORAGE_KEY).toBe("squadopt.squadPoints.seen");
  });

  it("are none before a squad has been shown", () => {
    expect(readSeen()).toEqual([]);
  });

  it("are read back as written, each once", () => {
    writeSeen(["s1", "s2", "s1"]);
    expect(readSeen()).toEqual(["s1", "s2"]);
  });

  it("are none when what is kept is not a list of ids", () => {
    for (const kept of ["{", '"s1"', '{"s1":true}']) {
      window.localStorage.setItem(SEEN_STORAGE_KEY, kept);
      expect(readSeen()).toEqual([]);
    }
    window.localStorage.setItem(SEEN_STORAGE_KEY, '["s1",2,null,"s3"]');
    expect(readSeen()).toEqual(["s1", "s3"]);
  });

  it("are none, and a write is dropped, in a browser that refuses storage", () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    expect(readSeen()).toEqual([]);
    expect(() => writeSeen(["s1"])).not.toThrow();
  });
});
