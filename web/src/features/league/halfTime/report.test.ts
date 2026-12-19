import { afterEach, describe, expect, it, vi } from "vitest";

import example from "../../../fixtures/half-time.json";
import { LeagueDataError, LeagueDataMissing } from "../dataErrors";
import { isHalfTimeReport, loadHalfTimeReport } from "./report";

const report = example.payload;
const directory = (...leagues: number[]) => ({
  contract_version: "league_directory_v1",
  payload: {
    leagues: leagues.map((league) => ({
      league_id: league,
      league_name: `League ${league}`,
      season: "2026-27",
      gameweek: 20,
      path: `leagues/${league}`,
    })),
  },
});

/** The site's files by the end of their address; anything else is not there. */
function site(files: Record<string, unknown>) {
  const asked: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input instanceof Request ? input.url : input);
      asked.push(url);
      const name = Object.keys(files).find((file) => url.includes(file));
      return name === undefined
        ? new Response("", { status: 404 })
        : Response.json(files[name] as object);
    }),
  );
  return asked;
}

afterEach(() => vi.unstubAllGlobals());

describe("a half-time report", () => {
  it("is what the builder writes", () => {
    expect(isHalfTimeReport(report)).toBe(true);
  });

  it.each<[string, (copy: typeof report) => void]>([
    ["of another contract", (copy) => (copy.contract_version = "half_time_report_v2")],
    ["with a week missing from a member", (copy) => void copy.members[0]!.places.pop()],
    ["with a member twice", (copy) => void copy.members.push(copy.members[0]!)],
    ["with an award for a stranger", (copy) => (copy.awards[0]!.holders[0]!.entry_id = 99)],
    ["with an award nobody holds", (copy) => void (copy.awards[0]!.holders.length = 0)],
    ["without a member", (copy) => void (copy.members.length = 0)],
    ["with a word for a number", (copy) => (copy.members[0]!.bench.points = "x" as never)],
  ])("is refused %s", (_, change) => {
    const copy = structuredClone(report);
    change(copy);
    expect(isHalfTimeReport(copy)).toBe(false);
  });
});

describe("the report's place on the site", () => {
  it("is the tree of the first league that has one", async () => {
    const asked = site({
      "leagues.json": directory(7, 352490),
      "leagues/352490/half-time.json": example,
    });
    await expect(loadHalfTimeReport()).resolves.toEqual(report);
    expect(asked.filter((url) => url.includes("half-time"))).toHaveLength(2);
  });

  it("is missing while no league has one, and unreadable in another league's tree", async () => {
    site({ "leagues.json": directory(352490) });
    await expect(loadHalfTimeReport()).rejects.toBeInstanceOf(LeagueDataMissing);
    site({ "leagues.json": directory(7), "leagues/7/half-time.json": example });
    const wrong = loadHalfTimeReport();
    await expect(wrong).rejects.toBeInstanceOf(LeagueDataError);
    await expect(wrong).rejects.not.toBeInstanceOf(LeagueDataMissing);
  });
});
