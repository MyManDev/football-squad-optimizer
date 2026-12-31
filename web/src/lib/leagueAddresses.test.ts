import { describe, expect, it } from "vitest";

import {
  BLIND_CAPTAIN_ADDRESS,
  entryAddress,
  formerRulesAddress,
  GAMES_ADDRESS,
  HOW_MANY_POINTS_ADDRESS,
  isGamesAddress,
  isLiveAddress,
  isLLMOptAddress,
  isPlayersAddress,
  isXrayAddress,
  isMemberTool,
  isRetiredMemberTool,
  leagueIdInAddress,
  legacyLeagueAddress,
  llmoptAddress,
  MEMBER_TOOLS,
  memberAddress,
  membersAddress,
  PL_HISTORY_ADDRESS,
  PL_QUIZ_ADDRESS,
  playersAddress,
  retiredMemberToolAddress,
  xrayAddress,
} from "./leagueAddresses";

describe("an address from before the league number", () => {
  it("opens the League page for the old /league, the weekly scoreboard's page then", () => {
    expect(legacyLeagueAddress("/league", 352490)).toBe(membersAddress(352490));
    expect(legacyLeagueAddress("/league/", 352490)).toBe("/league/352490/members");
  });

  it("opens the same page under the league for a member list or a member's page", () => {
    expect(legacyLeagueAddress("/league/members", 352490)).toBe("/league/352490/members");
    expect(legacyLeagueAddress("/league/members/35249001/history", 352490)).toBe(
      "/league/352490/members/35249001/history",
    );
  });

  it("leads nowhere from an address that names a league or is no league page", () => {
    for (const address of ["/league/352490", "/league/352490/members", "/fixtures", "/"]) {
      expect(legacyLeagueAddress(address, 352490)).toBeNull();
    }
  });
});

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
  it("are the duel and the chips", () => {
    expect([...MEMBER_TOOLS]).toEqual(["duel", "chips"]);
  });

  it("no longer hold the current squad, the squad card or the what-if squad, known as retired", () => {
    for (const retired of ["current-squad", "card", "what-if"]) {
      expect(isMemberTool(retired)).toBe(false);
      expect(isRetiredMemberTool(retired)).toBe(true);
    }
  });

  it("take no other word for a retired page", () => {
    for (const word of [undefined, "", "chips", "history", "cards", "whatif", "nothing-here"]) {
      expect(isRetiredMemberTool(word)).toBe(false);
    }
  });
});

describe("the Lig Röntgeni page", () => {
  it("is a page of the league's own, under its number", () => {
    expect(xrayAddress(352490)).toBe("/league/352490/xray");
    expect(leagueIdInAddress(xrayAddress(352490))).toBe(352490);
  });

  it("is told from a member's pages by its address", () => {
    expect(isXrayAddress("/league/352490/xray")).toBe(true);
    expect(isXrayAddress("/league/7/xray/")).toBe(true);
    expect(isXrayAddress("/league/352490/members/35249001")).toBe(false);
    expect(isXrayAddress("/league/352490/members/35249001/xray")).toBe(false);
    expect(isXrayAddress("/league/xray")).toBe(false);
  });
});

describe("the Oyuncular page", () => {
  it("is a page of the league's own, under its number", () => {
    expect(playersAddress(352490)).toBe("/league/352490/players");
    expect(leagueIdInAddress(playersAddress(352490))).toBe(352490);
  });

  it("is told from the league's other pages by its address", () => {
    expect(isPlayersAddress("/league/352490/players")).toBe(true);
    expect(isPlayersAddress("/league/7/players/")).toBe(true);
    expect(isPlayersAddress("/league/352490/xray")).toBe(false);
    expect(isPlayersAddress("/league/352490/members/35249001/players")).toBe(false);
    expect(isPlayersAddress("/league/players")).toBe(false);
  });
});

describe("the rules page's address", () => {
  it("names the page DecisionOPT, under a league or for a team on its own", () => {
    expect(llmoptAddress(352490, 35249001)).toBe("/league/352490/members/35249001/decisionopt");
    expect(llmoptAddress(0, 123)).toBe("/entry/123/decisionopt");
    for (const address of [
      "/league/352490/members/35249001/decisionopt",
      "/league/members/35249001/decisionopt/",
      "/entry/123/decisionopt",
    ]) {
      expect(isLLMOptAddress(address)).toBe(true);
    }
  });

  it("is not the address the page had before", () => {
    expect(isLLMOptAddress("/league/352490/members/35249001/llmopt")).toBe(false);
    expect(isLLMOptAddress("/league/352490/members/35249001")).toBe(false);
  });

  it("is where the address it had before leads", () => {
    expect(formerRulesAddress("/league/352490/members/35249001/llmopt")).toBe(
      "/league/352490/members/35249001/decisionopt",
    );
    expect(formerRulesAddress("/league/members/35249001/llmopt/")).toBe(
      "/league/members/35249001/decisionopt",
    );
    expect(formerRulesAddress("/entry/123/llmopt")).toBe("/entry/123/decisionopt");
  });

  it("leads nowhere from any other address", () => {
    for (const address of [
      "/league/352490/members/35249001/decisionopt",
      "/league/352490/members/35249001/live",
      "/league/352490/llmopt",
      "/llmopt",
    ]) {
      expect(formerRulesAddress(address)).toBeNull();
    }
  });
});

describe("where a retired tool page's address leads", () => {
  const LEAGUE = 352490;
  const ENTRY = "35249001";

  it("is the member's rules page for the what-if squad, without the plan the address carried", () => {
    expect(retiredMemberToolAddress(LEAGUE, ENTRY, "what-if", "?window=3")).toBe(
      llmoptAddress(LEAGUE, ENTRY),
    );
    expect(llmoptAddress(LEAGUE, ENTRY)).toBe(`/league/${LEAGUE}/members/${ENTRY}/decisionopt`);
  });

  it("is the member's own page for the current squad and the squad card, with the plan", () => {
    for (const retired of ["current-squad", "card"]) {
      expect(retiredMemberToolAddress(LEAGUE, ENTRY, retired, "?window=3")).toBe(
        memberAddress(LEAGUE, ENTRY, "?window=3"),
      );
    }
  });

  it("stays with a team opened on its own, which has no league in its address", () => {
    expect(retiredMemberToolAddress(0, ENTRY, "what-if")).toBe(`/entry/${ENTRY}/decisionopt`);
    expect(retiredMemberToolAddress(0, ENTRY, "card", "?window=3")).toBe(entryAddress(ENTRY));
  });

  it("is nowhere for a page the member still has, or a word that names none", () => {
    for (const word of [undefined, "", "duel", "chips", "history", "nothing-here"]) {
      expect(retiredMemberToolAddress(LEAGUE, ENTRY, word)).toBeNull();
    }
  });
});

describe("the games' addresses", () => {
  it("puts each game under the games page", () => {
    expect(GAMES_ADDRESS).toBe("/games");
    expect(PL_QUIZ_ADDRESS).toBe("/games/pl-quiz");
    expect(BLIND_CAPTAIN_ADDRESS).toBe("/games/blind-captain");
    expect(PL_HISTORY_ADDRESS).toBe("/games/pl-history");
    expect(HOW_MANY_POINTS_ADDRESS).toBe("/games/how-many-points");
  });

  it("knows the games page and its games, with or without a closing slash", () => {
    for (const pathname of [
      "/games",
      "/games/",
      "/games/pl-quiz",
      "/games/pl-quiz/",
      "/games/blind-captain",
      "/games/pl-history",
      "/games/how-many-points",
    ]) {
      expect(isGamesAddress(pathname)).toBe(true);
    }
    for (const pathname of ["/", "/game", "/gamesmanship", "/league/7/games", "/fixtures"]) {
      expect(isGamesAddress(pathname)).toBe(false);
    }
  });
});
