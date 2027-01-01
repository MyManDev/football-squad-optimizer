import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { readSeen, SEEN_STORAGE_KEY, writeSeen } from "./captainStorage";

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe("the cards seen on this device", () => {
  it("are kept under the game's own key, beside the quiz's", () => {
    expect(SEEN_STORAGE_KEY).toBe("squadopt.blindCaptain.seen");
  });

  it("are none before a card has been shown", () => {
    expect(readSeen()).toEqual([]);
  });

  it("are read back as written, each once", () => {
    writeSeen(["k1", "k2", "k1"]);
    expect(readSeen()).toEqual(["k1", "k2"]);
  });

  it("are none when what is kept is not a list of ids", () => {
    for (const kept of ["{", '"k1"', '{"k1":true}']) {
      window.localStorage.setItem(SEEN_STORAGE_KEY, kept);
      expect(readSeen()).toEqual([]);
    }
    window.localStorage.setItem(SEEN_STORAGE_KEY, '["k1",2,null,"k3"]');
    expect(readSeen()).toEqual(["k1", "k3"]);
  });

  it("are none, and a write is dropped, in a browser that refuses storage", () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    expect(readSeen()).toEqual([]);
    expect(() => writeSeen(["k1"])).not.toThrow();
  });
});
