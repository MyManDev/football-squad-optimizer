/**
 * The forecast record as the page reads it: what counts as a record, and the record the
 * committed site ships, read by the page's own reader.
 */

/// <reference types="node" />
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { PUBLIC_ROOT } from "../../../testSupport/shippedTrees";
import { xrayForecastDocument } from "../../../testSupport/xrayLeague";
import { playerSeasons, weekActuals } from "./forecastModel";
import { readForecastRecord } from "./forecastRecord";

describe("the forecast record's reader", () => {
  it("reads the players and each gameweek's two columns", () => {
    const record = readForecastRecord(xrayForecastDocument())!;
    expect(record.season).toBe("2026-27");
    expect(record.scale).toBe(1000);
    expect(record.players[0]).toEqual({
      id: 9001,
      elementId: 1,
      name: "Player 1",
      team: "Chelsea",
      position: "GK",
    });
    expect(record.gameweeks.map((week) => week.gameweek)).toEqual([1, 2, 3]);
    expect(record.gameweeks[0]!.expectedScaled[0]).toBe(1500);
    expect(record.gameweeks[0]!.actual![0]).toBe(2);
    expect(record.gameweeks[1]!.actual).toBeNull();
  });

  it("reads a player the record names without an element id", () => {
    const document = xrayForecastDocument();
    delete (document.payload.players[0] as { element_id?: number }).element_id;
    expect(readForecastRecord(document)!.players[0]!.elementId).toBeNull();
  });

  it.each([
    ["another contract", (d) => void (d.contract_version = "forecast_record_v2")],
    ["no scale", (d) => void (d.payload.points_scale = 0)],
    [
      "a column shorter than the players",
      (d) => void d.payload.gameweeks[0]!.expected_scaled.pop(),
    ],
    ["a points column shorter than the players", (d) => void d.payload.gameweeks[0]!.actual!.pop()],
    ["a figure that is not a whole number", (d) => void (d.payload.gameweeks[0]!.actual![0] = 1.5)],
    ["gameweeks out of order", (d) => void d.payload.gameweeks.reverse()],
    [
      "a position the game does not have",
      (d) => void (d.payload.players[0]!.position = "AM" as "GK"),
    ],
  ] as [string, (document: ReturnType<typeof xrayForecastDocument>) => void][])(
    "refuses a document with %s",
    (_name, spoil) => {
      const document = xrayForecastDocument();
      spoil(document);
      expect(readForecastRecord(document)).toBeNull();
    },
  );

  it("refuses what is not a document", () => {
    for (const value of [null, "record", 4, [], {}]) expect(readForecastRecord(value)).toBeNull();
  });
});

describe("the forecast record the site ships", () => {
  const seasons = (
    JSON.parse(readFileSync(join(PUBLIC_ROOT, "data", "leagues.json"), "utf-8")) as {
      payload: { leagues: { season: string }[] };
    }
  ).payload.leagues.map((league) => league.season);
  const shipped = [...new Set(seasons)]
    .map((season) => join(PUBLIC_ROOT, "data", season, "forecast-record.json"))
    .filter((path) => existsSync(path));

  it("is there for a season a published league plays", () => {
    expect(shipped.length).toBeGreaterThan(0);
  });

  it.each(shipped)("is a record the page reads: %s", (path) => {
    const record = readForecastRecord(JSON.parse(readFileSync(path, "utf-8")));
    expect(record).not.toBeNull();
    expect(record!.players.length).toBeGreaterThan(500);
    expect(record!.gameweeks.length).toBeGreaterThan(0);
    // Each gameweek of the record expects points of someone.
    for (const week of record!.gameweeks) {
      expect(week.expectedScaled.some((figure) => figure !== null)).toBe(true);
    }
    // The arithmetic takes the record as it is, with or without points.
    expect(() => playerSeasons(record!, weekActuals(record!, new Map()))).not.toThrow();
  });
});
