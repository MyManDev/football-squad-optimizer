import { describe, expect, it } from "vitest";

import type { Fixture, FixturesPayload } from "../fixtures/types";
import { clubIdsByName } from "./clubIds";

const team = (id: number, name: string) => ({ team_id: id, name, short_name: name.slice(0, 3) });
function calendar(...matches: [ReturnType<typeof team>, ReturnType<typeof team>][]) {
  return {
    gameweeks: matches.map(([home, away], index) => ({
      gameweek: index + 1,
      fixtures: [{ fixture_id: index, home, away } as unknown as Fixture],
    })),
  } as unknown as FixturesPayload;
}

describe("the calendar's clubs by name", () => {
  it("are every club that plays a match", () => {
    const clubs = clubIdsByName(
      calendar([team(1, "Alpha"), team(2, "Beta")], [team(3, "Gamma"), team(1, "Alpha")]),
    );
    expect([...clubs!]).toEqual([
      ["Alpha", 1],
      ["Beta", 2],
      ["Gamma", 3],
    ]);
  });

  it("are refused where a name is two clubs or a club two names", () => {
    expect(clubIdsByName(calendar([team(1, "Alpha"), team(2, "Alpha")]))).toBeNull();
    expect(
      clubIdsByName(
        calendar([team(1, "Alpha"), team(2, "Beta")], [team(1, "Alfa"), team(2, "Beta")]),
      ),
    ).toBeNull();
    expect(clubIdsByName(null)).toBeNull();
  });
});
