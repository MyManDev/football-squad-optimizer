import { afterEach, describe, expect, it, vi } from "vitest";

import { jsonResponse, notFound, stubFetchByUrl } from "../../testSupport/fetchByUrl";
import {
  REQUESTED_HISTORY_INDEX_CONTRACT,
  parseRequestedHistoryIndex,
  requestedHistoryEntry,
  requestedHistoryListed,
} from "./requestedHistoryIndex";

const INDEX_ADDRESS = "/data/requested-histories.json";

function index<T>(trees: T) {
  return {
    contract_version: REQUESTED_HISTORY_INDEX_CONTRACT,
    generated_at_utc: "2026-12-23T02:01:05Z",
    payload: { trees },
  };
}

const PUBLISHED = index([
  { path: "leagues/352490", entry_ids: [313686, 2199732] },
  { path: "public/239", entry_ids: [6867575] },
]);

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the requested history a tree path names", () => {
  it("is the member of history/requested/<entry>.json and nothing else", () => {
    expect(requestedHistoryEntry("history/requested/2199732.json")).toBe(2199732);
    for (const relative of [
      "history/2199732.json",
      "history/requested/index.json",
      "history/requested/0101.json",
      "history/requested/101.json.tmp",
      "leagues/352490/history/requested/101.json",
      `history/requested/${"9".repeat(17)}.json`,
    ]) {
      expect(requestedHistoryEntry(relative)).toBeNull();
    }
  });
});

describe("the site's requested-history index", () => {
  it("reads each tree's members", () => {
    const trees = parseRequestedHistoryIndex(PUBLISHED);
    expect([...(trees?.keys() ?? [])]).toEqual(["leagues/352490", "public/239"]);
    expect(trees?.get("leagues/352490")?.has(2199732)).toBe(true);
    expect(trees?.get("public/239")?.has(6867575)).toBe(true);
    expect(parseRequestedHistoryIndex(index([]))?.size).toBe(0);
  });

  it.each([
    ["another contract", { ...PUBLISHED, contract_version: "requested_history_index_v2" }],
    ["no payload", { contract_version: REQUESTED_HISTORY_INDEX_CONTRACT }],
    ["trees that are not a list", index({ "leagues/1": [1] })],
    ["a path that leaves data/", index([{ path: "../leagues/1", entry_ids: [1] }])],
    ["a path with a trailing slash", index([{ path: "leagues/1/", entry_ids: [1] }])],
    ["a tree listed twice", index([...PUBLISHED.payload.trees, PUBLISHED.payload.trees[0]])],
    ["members that are not a list", index([{ path: "leagues/1", entry_ids: 1 }])],
    ["a member number that is text", index([{ path: "leagues/1", entry_ids: ["101"] }])],
    ["a member number that is not positive", index([{ path: "leagues/1", entry_ids: [0] }])],
    ["a member number that is a fraction", index([{ path: "leagues/1", entry_ids: [1.5] }])],
    ["an HTML shell", "<!doctype html>"],
  ])("is unusable with %s", (_, value) => {
    expect(parseRequestedHistoryIndex(value)).toBeNull();
  });

  it("says whether a tree publishes a member's requested history", async () => {
    const fetcher = stubFetchByUrl([[INDEX_ADDRESS, () => jsonResponse(PUBLISHED)]]);
    expect(await requestedHistoryListed("leagues/352490", 2199732)).toBe(true);
    expect(await requestedHistoryListed("leagues/352490", 101)).toBe(false);
    expect(await requestedHistoryListed("public/239", 6867575)).toBe(true);
    // A tree the index does not name publishes nobody's requested history.
    expect(await requestedHistoryListed("public/314", 6867575)).toBe(false);
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual(Array(4).fill(INDEX_ADDRESS));
  });

  it.each([
    ["is not published", () => notFound()],
    ["is the HTML shell", () => new Response("<!doctype html><html></html>", { status: 200 })],
    ["is refused", () => new Response("", { status: 503 })],
    ["is not JSON", () => new Response('{"payload":', { status: 200 })],
    ["is another shape", () => jsonResponse({ ...PUBLISHED, contract_version: "x" })],
  ])("leaves the member's own file to answer when the index %s", async (_, answer) => {
    stubFetchByUrl([[INDEX_ADDRESS, answer]]);
    expect(await requestedHistoryListed("leagues/352490", 2199732)).toBeNull();
  });

  it("stays cancelled when the page cancels the read", async () => {
    stubFetchByUrl([[INDEX_ADDRESS, () => jsonResponse(PUBLISHED)]]);
    const controller = new AbortController();
    controller.abort();
    await expect(
      requestedHistoryListed("leagues/352490", 2199732, { signal: controller.signal }),
    ).rejects.toMatchObject({ name: "AbortError" });
  });
});
