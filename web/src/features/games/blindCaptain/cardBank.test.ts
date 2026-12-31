import { describe, expect, it } from "vitest";

import { sampleCardBank, sampleCardDocument } from "../../../testSupport/captainCards";
import { CardBankError, readCardBank } from "./cardBank";

/** The reader's answer to a document broken in one place. */
function refusal(change: (document: ReturnType<typeof sampleCardDocument>) => void): string {
  const document = sampleCardDocument();
  change(document);
  try {
    readCardBank(document);
  } catch (error) {
    expect(error).toBeInstanceOf(CardBankError);
    return (error as Error).message;
  }
  return "accepted";
}

describe("reading a card bank", () => {
  it("takes a whole bank as it is written", () => {
    expect(readCardBank(sampleCardDocument())).toEqual(sampleCardBank());
  });

  it("takes a bank that states no candidate's minutes", () => {
    const document = sampleCardDocument();
    for (const card of document.cards) for (const one of card.candidates) delete one.minutes;
    const bank = readCardBank(document);
    expect(bank.cards.flatMap((card) => card.candidates).every((one) => !("minutes" in one))).toBe(
      true,
    );
  });

  it("refuses a document that is not a bank at all", () => {
    for (const document of [null, [], "cards", 7]) {
      expect(() => readCardBank(document)).toThrow(CardBankError);
    }
    expect(refusal((document) => void (document.season = " "))).toBe("season is empty");
    expect(refusal((document) => void (document.cards = {} as never))).toBe("cards is not a list");
  });

  it("refuses gameweeks that leave no four before the first card", () => {
    expect(refusal((document) => void (document.from_gameweek = 4))).toMatch(/from_gameweek/);
    expect(refusal((document) => void (document.through_gameweek = 4))).toMatch(/through_gameweek/);
    expect(refusal((document) => void (document.cards[0]!.gw = 11))).toBe(
      "card t1: its gameweek is outside the bank's",
    );
  });

  it("names the first fault of a card", () => {
    expect(refusal((document) => void (document.cards[1]!.id = ""))).toBe("cards[1].id is empty");
    expect(refusal((document) => void document.cards[0]!.candidates.pop())).toBe(
      "card t1: a card has 3 candidates",
    );
    expect(refusal((document) => void (document.cards[2]!.id = "t1"))).toBe(
      "card t1: the id is used twice",
    );
    expect(refusal((document) => void (document.cards[0]!.candidates[1]!.club = "AAA"))).toBe(
      "card t1: two candidates of one club",
    );
    expect(
      refusal((document) => {
        for (const one of document.cards[0]!.candidates) one.points = 4;
      }),
    ).toBe("card t1: every candidate scored the same");
  });

  it("names the first fault of a candidate", () => {
    const at = "card t1.candidates[0]";
    const broken = (field: string, value: unknown) =>
      refusal((document) => void (document.cards[0]!.candidates[0]![field] = value));
    expect(broken("pos", "GKP")).toBe(`${at}: unknown position`);
    expect(broken("home", "yes")).toBe(`${at}: home is not true or false`);
    expect(broken("opp", "fourth")).toBe(`${at}: unknown opponent third`);
    expect(broken("form", [1, 2, 3])).toBe(`${at}: form is not 4 gameweeks of points`);
    expect(broken("form", [1, 2, 3, 4.5])).toBe(`${at}: form is not 4 gameweeks of points`);
    expect(broken("goals", -1)).toBe(`${at}.goals is not a count`);
    expect(broken("assists", "2")).toBe(`${at}.assists is not a count`);
    expect(broken("name", "")).toBe(`${at}: name is empty`);
    expect(broken("club", undefined)).toBe(`${at}: club is empty`);
    expect(broken("points", 2.5)).toBe(`${at}: points is not a whole number`);
    expect(broken("minutes", 101)).toBe(`${at}: minutes is more than the whole`);
  });

  it("refuses minutes stated for some candidates only", () => {
    expect(refusal((document) => void delete document.cards[3]!.candidates[2]!.minutes)).toBe(
      "minutes is stated for some candidates only",
    );
  });

  it("refuses a bank with fewer cards than a round", () => {
    expect(refusal((document) => void document.cards.splice(4))).toBe(
      "the bank holds fewer than 5 cards",
    );
  });
});
