// The live tour and the walk after a deploy print addresses; the walk's log is public.
import { describe, expect, it } from "vitest";

import { safeAddress } from "../e2e/safeAddress.ts";

const SITE = "https://squadopt.mymandev.com";

describe("an address in a live check's log line", () => {
  it.each([
    ["/league/352490/members/2199732/history", "/league/<league>/members/<member>/history"],
    ["/entry/2199732/decisionopt", "/entry/<member>/decisionopt"],
    ["/data/leagues/352490/entries/2199732.json", "/data/leagues/<league>/entries/<member>.json"],
    [
      "/data/leagues/352490/history/requested/2199732.json",
      "/data/leagues/<league>/history/requested/<member>.json",
    ],
    [
      "/data/public/352490/history/requested/2199732.json",
      "/data/public/<league>/history/requested/<member>.json",
    ],
    ["/api/v1/fpl/standings/352490", "/api/v1/fpl/standings/<league>"],
    ["/api/v1/fpl/h2h/352490/standings", "/api/v1/fpl/h2h/<league>/standings"],
    ["/api/v1/fpl/entry/2199732/bundle", "/api/v1/fpl/entry/<member>/bundle"],
    [
      "/data/leagues/352490/advice/2199732/saf-puan/1/vs-1234567.json",
      "/data/leagues/<league>/advice/<member>/saf-puan/1/vs-<member>.json",
    ],
    [
      "/api/v1/leagues/352490/entries/2199732/advice",
      "/api/v1/leagues/<league>/entries/<member>/advice",
    ],
  ])("%s names no league and no member", (path, safe) => {
    expect(safeAddress(`${SITE}${path}`)).toBe(`${SITE}${safe}`);
  });

  it("drops the query, where the batch routes name their entries", () => {
    expect(safeAddress(`${SITE}/api/v1/fpl/seasons?entries=2199732,123456`)).toBe(
      `${SITE}/api/v1/fpl/seasons`,
    );
  });

  it("keeps an address that names nobody as it is", () => {
    expect(safeAddress(`${SITE}/api/v1/fpl/live/17`)).toBe(`${SITE}/api/v1/fpl/live/17`);
    expect(safeAddress(`${SITE}/fixtures`)).toBe(`${SITE}/fixtures`);
  });
});
