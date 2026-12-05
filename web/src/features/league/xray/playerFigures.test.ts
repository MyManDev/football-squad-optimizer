import { afterEach, describe, expect, it, vi } from "vitest";

import { XRAY_CAPTURE, xrayFigures } from "../../../testSupport/xrayLeague";
import {
  figuresWithWeek,
  loadPlayerFigures,
  ownedShare,
  playerFiguresPath,
  readPlayerFigures,
} from "./playerFigures";

const TABLE = { path: `device/${XRAY_CAPTURE}/device-plan.json`, sha256: "a".repeat(64) };

function envelope(payload: unknown) {
  return {
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-08-24T08:00:00Z",
    source_kind: "live",
    payload,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the capture's player figures", () => {
  it("stand beside the capture's table", () => {
    expect(playerFiguresPath(TABLE)).toBe(`device/${XRAY_CAPTURE}/player-figures.json`);
    expect(playerFiguresPath(null)).toBeNull();
    expect(playerFiguresPath({ ...TABLE, path: "league/device-plan.json" })).toBeNull();
    expect(playerFiguresPath({ ...TABLE, path: "device/cap/other.json" })).toBeNull();
  });

  it("are read by element id", () => {
    const figures = readPlayerFigures(xrayFigures(), XRAY_CAPTURE)!;
    expect(figures.size).toBe(22);
    expect(figures.get(16)).toEqual({ totalPoints: 152, selectedByTenths: 112 });
  });

  it("take a week's points onto each season total, and leave the share alone", () => {
    const figures = readPlayerFigures(xrayFigures(), XRAY_CAPTURE)!;
    const withWeek = figuresWithWeek(figures, new Map([[16, 9]]));
    expect(withWeek.get(16)).toEqual({ totalPoints: 161, selectedByTenths: 112 });
    // A player with no points stated for the week keeps his total.
    expect(withWeek.get(1)).toEqual(figures.get(1));
    expect(figures.get(16)!.totalPoints).toBe(152);
  });

  it("read as nothing where the document is not the capture's own", () => {
    const good = xrayFigures();
    const row = good.players[0]!;
    const withRow = (changed: object) => ({ ...good, players: [{ ...row, ...changed }] });
    for (const payload of [
      null,
      [],
      { ...good, contract_version: "player_figures_v2" },
      { ...good, source_snapshot_id: "another-capture" },
      { ...good, players: "none" },
      { ...good, players: [] },
      { ...good, players: [row, row] },
      { ...good, players: ["row"] },
      withRow({ element_id: 0 }),
      withRow({ element_id: 1.5 }),
      withRow({ total_points: "12" }),
      withRow({ selected_by_tenths: -1 }),
      withRow({ selected_by_tenths: 1001 }),
      withRow({ selected_by_tenths: null }),
    ]) {
      expect(readPlayerFigures(payload, XRAY_CAPTURE)).toBeNull();
    }
    // A player may have lost points over the season.
    expect(readPlayerFigures(withRow({ total_points: -3 }), XRAY_CAPTURE)).not.toBeNull();
  });

  it("write the share of the game's teams as the reader's language does", () => {
    expect(ownedShare(123, "tr-TR")).toBe("%12,3");
    expect(ownedShare(123, "en-GB")).toBe("12.3%");
    expect(ownedShare(0, "en-GB")).toBe("0.0%");
    expect(ownedShare(1000, "tr-TR")).toBe("%100,0");
  });

  it("are fetched at an address the table's digest versions", async () => {
    const fetched = vi.fn(
      async (_address: RequestInfo | URL) => new Response(JSON.stringify(envelope(xrayFigures()))),
    );
    vi.stubGlobal("fetch", fetched);
    const figures = await loadPlayerFigures(TABLE);
    expect(figures?.get(1)).toEqual({ totalPoints: 197, selectedByTenths: 7 });
    expect(String(fetched.mock.calls[0]![0])).toMatch(
      new RegExp(`data/device/${XRAY_CAPTURE}/player-figures\\.json\\?v=a{64}$`),
    );
  });

  it("read as nothing where the site publishes none", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 404 })),
    );
    expect(await loadPlayerFigures(TABLE)).toBeNull();
    // A host that answers a missing file with its page.
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<!doctype html><html></html>")),
    );
    expect(await loadPlayerFigures(TABLE)).toBeNull();
    // Another document at the address, as a table served for every path under the capture.
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(envelope({ contract_version: "other" })))),
    );
    expect(await loadPlayerFigures(TABLE)).toBeNull();
  });

  it("do not turn an aborted read into an absence", async () => {
    const stop = new AbortController();
    stop.abort();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new DOMException("aborted", "AbortError");
      }),
    );
    await expect(loadPlayerFigures(TABLE, { signal: stop.signal })).rejects.toThrow();
  });
});
