import { describe, expect, it } from "vitest";

import { sampleSquadDocument } from "../../../testSupport/squadBank";
import { readSquadBank, SquadBankError } from "./squadBank";

/** The reader's verdict on the test bank after one change to it. */
function fault(change: (bank: ReturnType<typeof sampleSquadDocument>) => void): string {
  const bank = sampleSquadDocument();
  change(bank);
  try {
    readSquadBank(bank);
  } catch (error) {
    expect(error).toBeInstanceOf(SquadBankError);
    return (error as Error).message;
  }
  return "read";
}

describe("reading a squad bank", () => {
  it("reads a whole bank, each player as a named record in the file's order", () => {
    const bank = readSquadBank(sampleSquadDocument());
    expect(bank).toMatchObject({ season: "2026-27", from_gameweek: 2, through_gameweek: 7 });
    expect(bank.squads).toHaveLength(7);
    const first = bank.squads[0]!;
    expect(first).toMatchObject({ id: "t1", gw: 2, formation: "3-5-2", captain: 2 });
    expect(first.players).toHaveLength(11);
    expect(first.players[0]).toEqual({
      name: "Aslan",
      club: "AAA",
      pos: "FWD",
      points: 2,
      opponents: [{ club: "DDD", home: true }],
    });
    expect(first.players[10]).toEqual({
      name: "Güneş",
      club: "CCC",
      pos: "GK",
      points: 3,
      opponents: [{ club: "FFF", home: true }],
    });
    expect(first.players.map((player) => player.pos).join(" ")).toBe(
      "FWD FWD MID MID MID MID MID DEF DEF DEF GK",
    );
  });

  it("refuses what is not a bank at all", () => {
    for (const document of [null, [], "squads", 7]) {
      expect(() => readSquadBank(document)).toThrow(SquadBankError);
    }
    expect(fault((bank) => void (bank.season = ""))).toBe("season is empty");
    expect(fault((bank) => void (bank.from_gameweek = 0))).toBe("from_gameweek is not a gameweek");
    expect(fault((bank) => void (bank.through_gameweek = 1))).toBe(
      "through_gameweek is before from_gameweek",
    );
    expect(fault((bank) => void ((bank as Record<string, unknown>).squads = {}))).toBe(
      "squads is not a list",
    );
  });

  it("refuses a bank with fewer squads than a round takes, or an id used twice", () => {
    expect(fault((bank) => void (bank.squads.length = 4))).toBe(
      "the bank holds fewer than 5 squads",
    );
    expect(fault((bank) => void (bank.squads[1]!.id = "t1"))).toBe(
      "squad t1: the id is used twice",
    );
  });

  it("refuses a squad without an id, or from a gameweek outside the bank's", () => {
    expect(fault((bank) => void (bank.squads[2]!.id = " "))).toBe("squads[2].id is empty");
    expect(fault((bank) => void (bank.squads[0]!.gw = 8))).toBe(
      "squad t1: its gameweek is outside the bank's",
    );
    expect(fault((bank) => void (bank.squads[0]!.gw = 2.5))).toBe(
      "squad t1: its gameweek is outside the bank's",
    );
  });

  it("refuses a formation the game does not know, or one the players do not stand in", () => {
    expect(fault((bank) => void (bank.squads[0]!.formation = "2-5-3"))).toBe(
      "squad t1: unknown formation",
    );
    expect(fault((bank) => void (bank.squads[0]!.formation = "4-4-2"))).toBe(
      "squad t1: its players stand 3-5-2",
    );
  });

  it("refuses a squad that is not eleven whole players, forwards first", () => {
    expect(fault((bank) => void bank.squads[0]!.players.pop())).toBe(
      "squad t1: a squad has 11 players",
    );
    expect(fault((bank) => void bank.squads[0]!.players[3]!.pop())).toBe(
      "squad t1.players[3] is not a name, a club, a position and points",
    );
    expect(fault((bank) => void (bank.squads[0]!.players[3]![0] = ""))).toBe(
      "squad t1.players[3]: name is empty",
    );
    expect(fault((bank) => void (bank.squads[0]!.players[3]![1] = "Ccc"))).toBe(
      "squad t1.players[3]: club is not three letters",
    );
    expect(fault((bank) => void (bank.squads[0]!.players[3]![2] = "WING"))).toBe(
      "squad t1.players[3]: unknown position",
    );
    expect(fault((bank) => void (bank.squads[0]!.players[3]![3] = 2.5))).toBe(
      "squad t1.players[3]: points is not a whole number",
    );
    expect(fault((bank) => void bank.squads[0]!.players.reverse())).toBe(
      "squad t1: players are not listed forwards first",
    );
  });

  it("refuses two goalkeepers, more than three of a club, or a player twice", () => {
    expect(fault((bank) => void (bank.squads[0]!.players[9]![2] = "GK"))).toBe(
      "squad t1: not one goalkeeper",
    );
    expect(
      fault((bank) => {
        bank.squads[0]!.players[1]![1] = "AAA";
        bank.squads[0]!.players[3]![1] = "AAA";
      }),
    ).toBe("squad t1: more than 3 players of one club");
    expect(
      fault((bank) => {
        bank.squads[0]!.players[1]![0] = "Aslan";
        bank.squads[0]!.players[1]![1] = "AAA";
      }),
    ).toBe("squad t1: a player twice");
  });

  it("refuses a captain who is not an outfield player of the squad", () => {
    expect(fault((bank) => void (bank.squads[0]!.captain = 11))).toBe(
      "squad t1: the captain is not one of its players",
    );
    expect(fault((bank) => void (bank.squads[0]!.captain = -1))).toBe(
      "squad t1: the captain is not one of its players",
    );
    expect(fault((bank) => void (bank.squads[0]!.captain = 10))).toBe(
      "squad t1: the goalkeeper is captain",
    );
  });

  it("hands each player the clubs his club met that gameweek, home or away, in the file's order", () => {
    const document = sampleSquadDocument();
    // A gameweek with two matches for one club: at home to DDD, then away to HHH.
    document.fixtures["2"]!.AAA!.push(["HHH", "A"]);
    document.fixtures["2"]!.HHH!.push(["AAA", "H"]);
    const bank = readSquadBank(document);
    const [first, second] = [bank.squads[0]!, bank.squads[1]!];
    expect(first.players[0]!.opponents).toEqual([
      { club: "DDD", home: true },
      { club: "HHH", home: false },
    ]);
    // Polat of EEE was away to BBB in gameweek 2, and at home to FFF in gameweek 3.
    expect(first.players[1]!.opponents).toEqual([{ club: "BBB", home: false }]);
    expect(second.players[1]!.opponents).toEqual([{ club: "FFF", home: true }]);
  });

  it("refuses fixtures that are missing, outside the bank's gameweeks, or not clubs and H or A", () => {
    expect(fault((bank) => void delete (bank as Record<string, unknown>).fixtures)).toBe(
      "fixtures is not a list of gameweeks",
    );
    expect(fault((bank) => void (bank.fixtures["8"] = bank.fixtures["7"]!))).toBe(
      "fixtures.8 is outside the bank's gameweeks",
    );
    expect(fault((bank) => void (bank.fixtures["02"] = bank.fixtures["2"]!))).toBe(
      "fixtures.02 is outside the bank's gameweeks",
    );
    expect(fault((bank) => void ((bank.fixtures as Record<string, unknown>)["2"] = []))).toBe(
      "fixtures.2 is not a list of clubs",
    );
    expect(fault((bank) => void (bank.fixtures["2"]!.Aaa = [["DDD", "H"]]))).toBe(
      "fixtures.2: a club is not three letters",
    );
    expect(fault((bank) => void (bank.fixtures["2"]!.AAA = []))).toBe(
      "fixtures.2.AAA has no match",
    );
    expect(
      fault((bank) => void ((bank.fixtures["2"] as Record<string, unknown>).AAA = [["DDD"]])),
    ).toBe("fixtures.2.AAA: a match is not a club and H or A");
    expect(fault((bank) => void (bank.fixtures["2"]!.AAA = [["AAA", "H"]]))).toBe(
      "fixtures.2.AAA: the other club is not three letters",
    );
    expect(
      fault((bank) => void ((bank.fixtures["2"] as Record<string, unknown>).AAA = [["DDD", "N"]])),
    ).toBe("fixtures.2.AAA: a match is neither H nor A");
  });

  it("refuses a match only one of its two clubs lists, or both list at home", () => {
    expect(fault((bank) => void (bank.fixtures["2"]!.AAA = [["EEE", "H"]]))).toBe(
      "fixtures.2: AAA met EEE, who did not meet AAA",
    );
    expect(fault((bank) => void (bank.fixtures["2"]!.DDD = [["AAA", "H"]]))).toBe(
      "fixtures.2: AAA met DDD, who did not meet AAA",
    );
  });

  it("refuses a player whose club has no match in his squad's gameweek", () => {
    expect(
      fault((bank) => {
        delete bank.fixtures["2"]!.AAA;
        delete bank.fixtures["2"]!.DDD;
      }),
    ).toBe("squad t1.players[0]: his club has no match that gameweek");
    expect(fault((bank) => void delete bank.fixtures["3"])).toBe(
      "squad t2.players[0]: his club has no match that gameweek",
    );
  });

  it("refuses a total no guess can reach", () => {
    // 21 points with the captain's 2 doubled: one point fewer is still a guess, two are not.
    expect(fault((bank) => void (bank.squads[2]!.players[0]![3] = 1))).toBe("read");
    expect(fault((bank) => void (bank.squads[2]!.players[0]![3] = 0))).toBe(
      "squad t3: its 19 points are outside what a guess can be",
    );
    expect(fault((bank) => void (bank.squads[3]!.players[0]![3] = 23))).toBe(
      "squad t4: its 121 points are outside what a guess can be",
    );
  });
});
