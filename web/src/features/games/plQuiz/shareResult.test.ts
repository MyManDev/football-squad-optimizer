import { describe, expect, it, vi } from "vitest";

import { shareResult } from "./shareResult";

const TEXT = "PL QUIZ: 7/10, Kaptan. squadopt.mymandev.com/games/pl-quiz";

const abort = () => Object.assign(new Error("closed"), { name: "AbortError" });

describe("sharing a result", () => {
  it("hands the text to the share sheet where there is one", async () => {
    const share = vi.fn(() => Promise.resolve());
    const writeText = vi.fn(() => Promise.resolve());
    expect(await shareResult(TEXT, { share, clipboard: { writeText } })).toBe("shared");
    expect(share).toHaveBeenCalledWith({ text: TEXT });
    expect(writeText).not.toHaveBeenCalled();
  });

  it("copies the text where there is no share sheet", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    expect(await shareResult(TEXT, { clipboard: { writeText } })).toBe("copied");
    expect(writeText).toHaveBeenCalledWith(TEXT);
  });

  it("leaves a sheet the visitor closed at that", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    const share = vi.fn(() => Promise.reject(abort()));
    expect(await shareResult(TEXT, { share, clipboard: { writeText } })).toBe("none");
    expect(writeText).not.toHaveBeenCalled();
  });

  it("copies when the sheet fails for another reason", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    const share = vi.fn(() => Promise.reject(new Error("not allowed")));
    expect(await shareResult(TEXT, { share, clipboard: { writeText } })).toBe("copied");
  });

  it("never throws: a refused copy, or a browser with neither, is nothing done", async () => {
    const writeText = vi.fn(() => Promise.reject(new Error("refused")));
    expect(await shareResult(TEXT, { clipboard: { writeText } })).toBe("none");
    expect(await shareResult(TEXT, {})).toBe("none");
  });
});
