import { describe, expect, it } from "vitest";

import { mockEntryAdviceIndex, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import type { EntryAdviceIndex } from "../types";
import { availableWindows, selectedAdviceRequest, resolvePublishedAdvice } from "./adviceSelection";

const MEMBERS = mockLeagueMembersEnvelope.payload.members;
const HUMANS = MEMBERS.filter((member) => member.member_kind === "human");
const ENTRY = HUMANS[0]!.entry_id;
const RIVAL = HUMANS[1]!.entry_id;

describe("advice selection", () => {
  it("removes a rival from pure-points requests and carries the page's season and week", () => {
    const request = selectedAdviceRequest(new URLSearchParams(`rival=${RIVAL}`), 352490, ENTRY, {
      season: "2026-27",
      gameweek: 3,
    });

    expect(request).toEqual({
      leagueId: 352490,
      entryId: ENTRY,
      strategy: "saf-puan",
      window: 1,
      rivalEntryId: null,
      season: "2026-27",
      gameweek: 3,
    });
  });

  it("asks for the most points over the window an older link names, whatever its mode and rival", () => {
    for (const [params, window] of [
      [`mode=garantici&window=3&rival=${RIVAL}`, 3],
      ["mode=agresif", 1],
      ["mode=asiri-agresif&window=5", 5],
      ["mode=ortak-koru", 1],
      [`mode=fark-yarat&rival=${RIVAL}&window=5`, 5],
      ["mode=made-up&rival=999999", 1],
    ] as const) {
      expect(selectedAdviceRequest(new URLSearchParams(params), 352490, ENTRY), params).toEqual({
        leagueId: 352490,
        entryId: ENTRY,
        strategy: "saf-puan",
        window,
        rivalEntryId: null,
      });
    }
  });

  it("asks for pure points at three and five weeks", () => {
    for (const window of [3, 5]) {
      const request = selectedAdviceRequest(new URLSearchParams(`window=${window}`), 352490, ENTRY);
      expect(request).toMatchObject({ strategy: "saf-puan", window, rivalEntryId: null });
    }
  });

  it("offers no windows without an index and honors the explicit legacy index window", () => {
    const index = mockEntryAdviceIndex(ENTRY).payload;
    expect(availableWindows(index, "saf-puan")).toEqual([1, 3, 5]);
    expect(availableWindows(index, "ortak-koru")).toEqual([1]);
    expect(availableWindows(null, "saf-puan")).toEqual([]);
    expect(availableWindows({ ...index, windows: undefined }, "saf-puan")).toEqual([1]);
    expect(availableWindows({ ...index, windows: { "saf-puan": [1, 3] } }, "saf-puan")).toEqual([
      1, 3,
    ]);
  });
});

describe("index-authoritative advice selection", () => {
  const index = mockEntryAdviceIndex(ENTRY).payload;
  const declaredPair = index.unavailable[0]!;
  const resolve = (params: string, publication = index) =>
    resolvePublishedAdvice(
      new URLSearchParams(params),
      index.league_id,
      ENTRY,
      MEMBERS,
      publication,
      { season: index.season, gameweek: index.gameweek },
    );

  it("resolves only listed standard pure-points windows and strips rival", () => {
    for (const window of [1, 3, 5]) {
      expect(resolve(`window=${window}&rival=${RIVAL}`)).toMatchObject({
        status: "ready",
        path: `advice/${ENTRY}/saf-puan/${window}.json`,
        request: { rivalEntryId: null },
      });
    }
  });
  it.each([
    ["mode=garantici", 1],
    ["mode=made-up", 1],
    ["mode=ortak-koru&window=3", 3],
    [`mode=ortak-koru&window=5&rival=${RIVAL}`, 5],
    ["mode=fark-yarat&rival=99999999", 1],
    [`mode=fark-yarat&rival=${ENTRY}`, 1],
    [`mode=${declaredPair.strategy}&rival=${declaredPair.rival_entry_id}`, 1],
  ])("reads the older link %s as the most-points plan for window %i", (params, window) => {
    expect(resolve(params)).toMatchObject({
      status: "ready",
      path: `advice/${ENTRY}/saf-puan/${window}.json`,
      reason: null,
      request: { strategy: "saf-puan", window, rivalEntryId: null },
    });
  });
  it.each(["window=9", "mode=garantici&window=9"])(
    "rejects the unsupported window in %s",
    (params) => {
      expect(resolve(params)).toMatchObject({ status: "not-listed", path: null });
    },
  );
  it("distinguishes no index, empty index, wrong context and a declared failure", () => {
    expect(resolvePublishedAdvice(new URLSearchParams(), 352490, ENTRY, MEMBERS, null).status).toBe(
      "index-missing",
    );
    expect(resolve("", { ...index, strategies: [], computed: [], windows: {} })).toMatchObject({
      status: "not-listed",
      path: null,
    });
    expect(resolve("", { ...index, entry_id: ENTRY + 1 }).status).toBe("index-error");
    const declared: EntryAdviceIndex = {
      ...index,
      unavailable: [
        ...index.unavailable,
        { strategy: "saf-puan", rival_entry_id: null, window: 3, reason: "no plan" },
      ],
    };
    expect(resolve("window=3", declared)).toMatchObject({
      status: "declared-unavailable",
      reason: "no plan",
      path: null,
    });
  });
});
