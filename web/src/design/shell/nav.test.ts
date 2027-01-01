import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FIND_YOURSELF } from "../../lib/leagueAddresses";
import { memberAt, navItems, NO_IDENTITY, type Place, type ShellIdentity } from "./nav";

const LEAGUE = 352490;
const MEMBERS = `/league/${LEAGUE}/members`;
const OWN = `${MEMBERS}/35249001`;

beforeEach(() => vi.stubEnv("VITE_ADVICE_API_ORIGIN", "https://squadopt-api.example"));
afterEach(() => vi.unstubAllEnvs());

const at = (pathname: string, search = ""): Place => ({ pathname, search });

const CHOSEN: ShellIdentity = { leagueId: LEAGUE, member: null };
const CLAIMED: ShellIdentity = {
  leagueId: LEAGUE,
  member: {
    entryId: 35249001,
    league: "SquadOpt Classic League",
    name: "Deniz Aral",
    team: "North Stand Notes",
  },
};

const hrefs = (place: Place, identity: ShellIdentity, lastSeen = null) =>
  navItems(place, identity, lastSeen).map((item) => [item.key, item.to, item.active]);

describe("the sidebar's navigation with no league entered", () => {
  it("offers 'Ligini bul' to the form, then the fixtures, games and contribute pages", () => {
    expect(hrefs(at("/optimizer"), NO_IDENTITY)).toEqual([
      ["findLeague", "/optimizer", true],
      ["fixtures", "/fixtures", false],
      ["games", "/games", false],
      ["contribute", "/contribute", false],
    ]);
    expect(navItems(at("/fixtures"), NO_IDENTITY)[0]).toEqual({
      key: "findLeague",
      to: "/optimizer",
      active: false,
    });
    // The front door is neither: no item is marked on it.
    expect(hrefs(at("/"), NO_IDENTITY).map(([, , active]) => active)).toEqual([
      false,
      false,
      false,
      false,
    ]);
    expect(navItems(at("/"), NO_IDENTITY).every((item) => item.state === undefined)).toBe(true);
  });

  it("omits Contribute with an empty origin, including on its old address", () => {
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "");
    for (const pathname of ["/", "/contribute", "/contribute/"]) {
      const items = navItems(at(pathname), NO_IDENTITY);
      expect(items.map((item) => item.key)).toEqual(["findLeague", "fixtures", "games"]);
      expect(items.some((item) => item.to === "/contribute")).toBe(false);
    }
  });
});

describe("the sidebar's navigation with a league and nobody claimed", () => {
  it("sends 'Ligini bul' to the league's 'Sen kimsin?' step and renders no league items", () => {
    const items = navItems(at("/"), CHOSEN);
    expect(items[0]).toEqual({
      key: "findLeague",
      to: MEMBERS,
      state: FIND_YOURSELF,
      active: false,
    });
    expect(items.map((item) => item.key)).toEqual([
      "findLeague",
      "fixtures",
      "games",
      "contribute",
    ]);
    for (const key of ["thisWeek", "league"]) {
      expect(items.some((item) => item.key === key)).toBe(false);
    }
  });

  it("marks 'Ligini bul' as the place on that league's pages only", () => {
    for (const place of [at(`/league/${LEAGUE}`), at(MEMBERS), at(`${MEMBERS}/35249002`)]) {
      expect(navItems(place, CHOSEN)[0]!.active).toBe(true);
    }
    expect(navItems(at("/league/7/members"), CHOSEN)[0]!.active).toBe(false);
    expect(navItems(at("/fixtures"), CHOSEN)[0]!.active).toBe(false);
  });
});

describe("the sidebar's navigation with the member claimed", () => {
  it("leads with 'Bu hafta' and DecisionOPT, then LIVE, the league and the member's pages", () => {
    expect(hrefs(at("/fixtures"), CLAIMED)).toEqual([
      ["thisWeek", OWN, false],
      ["llmopt", `${OWN}/decisionopt`, false],
      ["live", `${OWN}/live`, false],
      ["league", MEMBERS, false],
      ["vsSquadopt", `${OWN}/vs`, false],
      ["history", `${OWN}/history`, false],
      ["duel", `${OWN}/duel`, false],
      ["xray", `/league/${LEAGUE}/xray`, false],
      ["players", `/league/${LEAGUE}/players`, false],
      ["chips", `${OWN}/chips`, false],
      ["fixtures", "/fixtures", true],
      ["games", "/games", false],
      ["contribute", "/contribute", false],
    ]);
    expect(navItems(at("/"), CLAIMED).some((item) => item.key === "findLeague")).toBe(false);
  });

  it("lists no VS SQUADOPT and no history for a league that keeps no suggestions", () => {
    const keys = navItems(at(OWN), { ...CLAIMED, records: false }).map((item) => item.key);
    expect(keys).not.toContain("vsSquadopt");
    expect(keys).not.toContain("history");
    // Every other page of the member's stays, in the same order.
    expect(keys).toEqual(
      navItems(at(OWN), CLAIMED)
        .map((item) => item.key)
        .filter((key) => key !== "vsSquadopt" && key !== "history"),
    );
    // A league that keeps them, stated or not, lists both.
    for (const identity of [CLAIMED, { ...CLAIMED, records: true }]) {
      const listed = navItems(at(OWN), identity).map((item) => item.key);
      expect(listed).toContain("vsSquadopt");
      expect(listed).toContain("history");
    }
  });

  it.each(["xray", "players"] as const)(
    "lists the league's own page %s in whichever league the member is claimed",
    (key) => {
      const page = `/league/${LEAGUE}/${key}`;
      expect(navItems(at(page), CLAIMED).filter((item) => item.active)).toEqual([
        { key, to: page, active: true },
      ]);
      const elsewhere: ShellIdentity = { leagueId: 7, member: CLAIMED.member };
      expect(
        navItems(at("/league/7/members"), elsewhere).find((item) => item.key === key)?.to,
      ).toBe(`/league/7/${key}`);
      // Before the visitor has said who they are, the league's pages are not listed at all.
      expect(navItems(at(page), CHOSEN).some((item) => item.key === key)).toBe(false);
    },
  );

  it("marks 'Bu hafta' on the own page, wherever on it the visitor reads", () => {
    const active = (place: Place) =>
      navItems(place, CLAIMED)
        .filter((item) => item.active)
        .map((item) => item.key);
    expect(active(at(OWN))).toEqual(["thisWeek"]);
    expect(active(at(OWN, "?mode=fark-yarat"))).toEqual(["thisWeek"]);
    expect(active(at(`${OWN}/`))).toEqual(["thisWeek"]);
    expect(active(at(`${OWN}/history`))).toEqual(["history"]);
    expect(active(at(`${OWN}/vs`))).toEqual(["vsSquadopt"]);
    expect(active(at(`${OWN}/live`))).toEqual(["live"]);
  });

  it("lists LIVE only while the live week is played, and on the LIVE page itself", () => {
    const keys = (place: Place, identity: ShellIdentity = CLAIMED) =>
      navItems(place, identity, null, false).map((item) => item.key);
    expect(keys(at(OWN))).not.toContain("live");
    expect(keys(at(OWN)).slice(0, 3)).toEqual(["thisWeek", "llmopt", "league"]);
    expect(keys(at(`${OWN}/live`)).slice(0, 3)).toEqual(["thisWeek", "llmopt", "live"]);
    expect(keys(at("/entry/12"), NO_IDENTITY)).not.toContain("live");
    expect(keys(at("/entry/12/live"), NO_IDENTITY).slice(0, 3)).toEqual([
      "thisWeek",
      "llmopt",
      "live",
    ]);
  });

  it("lists the claimed member's own LIVE even on a rival's live page", () => {
    const items = navItems(at(`${MEMBERS}/35249002/live`), CLAIMED);
    expect(items.find((item) => item.key === "live")).toEqual({
      key: "live",
      to: `${OWN}/live`,
      active: false,
    });
    expect(memberAt(at(`${OWN}/live`, "?duel=35249002"))).toEqual({
      leagueId: LEAGUE,
      entryId: "35249001",
      search: null,
    });
  });

  it("keeps 'Bu hafta' on the visitor's own page while they read a rival's", () => {
    const items = navItems(at(`${MEMBERS}/35249002`, "?mode=agresif"), CLAIMED);
    expect(items.find((item) => item.key === "thisWeek")).toEqual({
      key: "thisWeek",
      to: OWN,
      active: false,
    });
    expect(items.some((item) => item.active)).toBe(false);
  });

  it("marks a tool on its own page only, and keeps the plan in its link", () => {
    const plan = "?mode=fark-yarat&window=3";
    const items = navItems(at(`${OWN}/duel`, plan), CLAIMED, {
      leagueId: LEAGUE,
      entryId: "35249001",
      search: plan,
    });
    expect(items.filter((item) => item.active).map((item) => item.key)).toEqual(["duel"]);
    expect(items.find((item) => item.key === "chips")?.to).toBe(`${OWN}/chips${plan}`);
    expect(memberAt(at(`${OWN}/chips`, plan))).toEqual({
      leagueId: LEAGUE,
      entryId: "35249001",
      search: plan,
    });
    expect(memberAt(at(`${OWN}/nothing-here`))).toBeNull();
    // A retired tool's address is no page of the member's: it only leads to another one.
    expect(memberAt(at(`${OWN}/what-if`, plan))).toBeNull();
  });

  it("marks 'Lig' on the member list only", () => {
    const league = (place: Place) => navItems(place, CLAIMED).find((item) => item.key === "league");
    expect(league(at(MEMBERS))?.active).toBe(true);
    expect(league(at(`/league/${LEAGUE}`))?.active).toBe(false);
    expect(league(at(`${MEMBERS}/35249002`))?.active).toBe(false);
  });

  it("opens LLMOPT for the claimed member without carrying the previous plan", () => {
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "");
    const seen = { leagueId: LEAGUE, entryId: "35249001", search: "?window=3" };
    const llmopt = (pathname: string) =>
      navItems(at(pathname), CLAIMED, seen).find((item) => item.key === "llmopt");
    expect(llmopt(`${MEMBERS}/35249002`)).toEqual({
      key: "llmopt",
      to: `${OWN}/decisionopt`,
      active: false,
    });
    expect(llmopt(`${OWN}/decisionopt/`)?.active).toBe(true);
    expect(memberAt(at(`${OWN}/decisionopt`, "?window=3"))?.search).toBeNull();
  });

  it("lists a standalone team's own pages", () => {
    for (const pathname of [
      "/entry/12",
      "/entry/12/live",
      "/entry/12/decisionopt/",
      "/entry/12/chips",
    ]) {
      expect(hrefs(at(pathname), NO_IDENTITY)).toEqual([
        ["thisWeek", "/entry/12", pathname === "/entry/12"],
        ["llmopt", "/entry/12/decisionopt", pathname === "/entry/12/decisionopt/"],
        ["live", "/entry/12/live", pathname === "/entry/12/live"],
        ["chips", "/entry/12/chips", pathname === "/entry/12/chips"],
        ["findLeague", "/optimizer", false],
        ["fixtures", "/fixtures", false],
        ["games", "/games", false],
        ["contribute", "/contribute", false],
      ]);
    }
  });

  it("keeps the plan last seen on the own page, and only for that member in that league", () => {
    const plan = "?mode=ortak-koru&window=3";
    const own = { leagueId: LEAGUE, entryId: "35249001", search: plan };
    const route = (context: typeof own, key: "vsSquadopt" | "thisWeek" | "chips") =>
      navItems(at("/fixtures"), CLAIMED, context).find((item) => item.key === key)?.to;
    expect(route(own, "vsSquadopt")).toBe(`${OWN}/vs`);
    expect(route(own, "thisWeek")).toBe(`${OWN}${plan}`);
    expect(route(own, "chips")).toBe(`${OWN}/chips${plan}`);
    const rival = { leagueId: LEAGUE, entryId: "35249002", search: plan };
    expect(route(rival, "thisWeek")).toBe(OWN);
    const elsewhere = { leagueId: 7, entryId: "35249001", search: plan };
    expect(route(elsewhere, "thisWeek")).toBe(OWN);
  });
});

describe("the member an address is about", () => {
  it("does not treat the system's old address or a member's sub-page as the decision page", () => {
    expect(memberAt(at(`${MEMBERS}/squadopt`))).toBeNull();
    expect(memberAt(at(MEMBERS))).toBeNull();
    // The old shape without the league number names no member.
    expect(memberAt(at("/league/members/12"))).toBeNull();
    expect(memberAt(at(`${MEMBERS}/12/history`))).toEqual({
      leagueId: LEAGUE,
      entryId: "12",
      search: null,
    });
    expect(memberAt(at(`${MEMBERS}/12/`))).toEqual({ leagueId: LEAGUE, entryId: "12", search: "" });
  });

  it("marks the fixtures and contribute pages as the current place", () => {
    expect(navItems(at("/fixtures"), NO_IDENTITY).find((item) => item.active)?.key).toBe(
      "fixtures",
    );
    expect(navItems(at("/contribute/"), NO_IDENTITY).find((item) => item.active)?.key).toBe(
      "contribute",
    );
    expect(navItems(at(`/league/${LEAGUE}`), NO_IDENTITY).some((item) => item.active)).toBe(false);
  });

  it("lists the games after the fixtures for every visitor, marked on the page and in a game", () => {
    for (const identity of [NO_IDENTITY, CHOSEN, CLAIMED, { ...CLAIMED, records: false }]) {
      const keys = navItems(at("/"), identity).map((item) => item.key);
      expect(keys.slice(keys.indexOf("fixtures"))).toEqual(["fixtures", "games", "contribute"]);
    }
    // A team opened on its own, and a build with no contribute page, list them too.
    expect(navItems(at("/entry/12"), NO_IDENTITY).map((item) => item.key)).toContain("games");
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "");
    expect(navItems(at("/"), CLAIMED).at(-1)).toEqual({
      key: "games",
      to: "/games",
      active: false,
    });
    for (const pathname of ["/games", "/games/", "/games/pl-quiz", "/games/pl-quiz/"]) {
      for (const identity of [NO_IDENTITY, CLAIMED]) {
        const active = navItems(at(pathname), identity).filter((item) => item.active);
        expect(active.map((item) => item.key)).toEqual(["games"]);
      }
    }
    expect(navItems(at("/gamesmanship"), NO_IDENTITY).some((item) => item.active)).toBe(false);
  });

  it("never carries the GOL replay's switch into a link", () => {
    expect(memberAt(at(OWN, "?replay=1"))?.search).toBe("");
    expect(memberAt(at(`${OWN}/chips`, "?window=3&replay=1"))?.search).toBe("?window=3");
    expect(memberAt(at(OWN, "?window=3"))?.search).toBe("?window=3");
  });
});
