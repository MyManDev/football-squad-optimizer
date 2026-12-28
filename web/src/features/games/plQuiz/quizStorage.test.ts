import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  BEST_STORAGE_KEY,
  keepBest,
  readBest,
  readSeen,
  SEEN_STORAGE_KEY,
  writeSeen,
} from "./quizStorage";

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe("what the quiz keeps on the device", () => {
  it("keeps the seen ids under its own key, each once", () => {
    expect(SEEN_STORAGE_KEY).toBe("squadopt.plQuiz.seen");
    expect(readSeen()).toEqual([]);
    writeSeen(["q0001", "q0002", "q0001"]);
    expect(window.localStorage.getItem(SEEN_STORAGE_KEY)).toBe('["q0001","q0002"]');
    expect(readSeen()).toEqual(["q0001", "q0002"]);
  });

  it.each(["not json", "{}", '"q0001"', "null", "7"])("reads %s as nothing seen", (kept) => {
    window.localStorage.setItem(SEEN_STORAGE_KEY, kept);
    expect(readSeen()).toEqual([]);
  });

  it("drops what is not an id from a kept list", () => {
    window.localStorage.setItem(SEEN_STORAGE_KEY, '["q0001", 4, null, "q0002"]');
    expect(readSeen()).toEqual(["q0001", "q0002"]);
  });

  it("keeps the best score under its own key, and only a better one replaces it", () => {
    expect(BEST_STORAGE_KEY).toBe("squadopt.plQuiz.best");
    expect(readBest()).toBeNull();
    expect(keepBest(6)).toBe(6);
    expect(readBest()).toBe(6);
    expect(keepBest(4)).toBe(6);
    expect(readBest()).toBe(6);
    expect(keepBest(9)).toBe(9);
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe("9");
  });

  it("keeps a first score of nothing right", () => {
    expect(keepBest(0)).toBe(0);
    expect(readBest()).toBe(0);
  });

  it.each(["", "abc", "-1", "7.5", "11", "1e1"])("reads a kept %j as no best score", (kept) => {
    window.localStorage.setItem(BEST_STORAGE_KEY, kept);
    expect(readBest()).toBeNull();
  });

  it("answers as if nothing was kept when the store refuses, and drops every write", () => {
    writeSeen(["q0001"]);
    keepBest(5);
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    expect(readSeen()).toEqual([]);
    expect(readBest()).toBeNull();
    expect(() => writeSeen(["q0002"])).not.toThrow();
    expect(keepBest(8)).toBe(8);
  });

  it("answers the same way with no store at all", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    expect(readSeen()).toEqual([]);
    expect(readBest()).toBeNull();
    expect(() => writeSeen(["q0001"])).not.toThrow();
    expect(keepBest(3)).toBe(3);
  });
});
