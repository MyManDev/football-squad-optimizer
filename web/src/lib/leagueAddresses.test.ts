import { describe, expect, it } from "vitest";

import { isLiveAddress, isMemberTool, isRetiredMemberTool, MEMBER_TOOLS } from "./leagueAddresses";

describe("a LIVE address", () => {
  it("is a member's LIVE page, with or without a closing slash", () => {
    expect(isLiveAddress("/league/352490/members/35249001/live")).toBe(true);
    expect(isLiveAddress("/league/352490/members/35249001/live/")).toBe(true);
    expect(isLiveAddress("/league/members/35249001/live")).toBe(true);
  });

  it("is no other page of the member's", () => {
    expect(isLiveAddress("/league/352490/members/35249001")).toBe(false);
    expect(isLiveAddress("/league/352490/members/35249001/history")).toBe(false);
    expect(isLiveAddress("/league/352490/members/35249001/live/more")).toBe(false);
  });
});

describe("the member's tool pages", () => {
  it("are the what-if squad, the duel and the chips", () => {
    expect([...MEMBER_TOOLS]).toEqual(["what-if", "duel", "chips"]);
  });

  it("no longer hold the current squad or the squad card, which are known as retired", () => {
    for (const retired of ["current-squad", "card"]) {
      expect(isMemberTool(retired)).toBe(false);
      expect(isRetiredMemberTool(retired)).toBe(true);
    }
  });

  it("take no other word for a retired page", () => {
    for (const word of [undefined, "", "chips", "history", "cards", "nothing-here"]) {
      expect(isRetiredMemberTool(word)).toBe(false);
    }
  });
});
