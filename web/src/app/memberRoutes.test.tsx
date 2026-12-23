import type { ReactElement } from "react";
import { describe, expect, it } from "vitest";

import { LeagueGate } from "../features/league/pages/LeagueGate";
import { MEMBER_PAGES, memberRoutes } from "./memberRoutes";
import { OwnPageAddress } from "./OwnPageAddress";
import { ForwardedMemberGate } from "./pages";

type Element = ReactElement<Record<string, unknown>>;
const routes = MEMBER_PAGES.flatMap(memberRoutes) as ReactElement<{
  path: string;
  element: Element;
}>[];
const at = (path: string): Element => {
  const route = routes.find((candidate) => candidate.props.path === path);
  if (route === undefined) throw new Error(`No route serves ${path}.`);
  return route.props.element;
};

describe("a member's addresses", () => {
  it("are every one the site served before the table, and no other", () => {
    expect(routes.map((route) => route.props.path).sort()).toEqual(
      [
        "/entry/:entryId/:tool?",
        "/entry/:entryId/decisionopt",
        "/entry/:entryId/live",
        "/league/:leagueId/members/:entryId/:tool?",
        "/league/:leagueId/members/:entryId/decisionopt",
        "/league/:leagueId/members/:entryId/history",
        "/league/:leagueId/members/:entryId/live",
        "/league/:leagueId/members/:entryId/vs",
        "/league/members/:entryId/:tool?",
        "/league/members/:entryId/decisionopt",
        "/league/members/:entryId/history",
        "/league/members/:entryId/live",
        "/league/members/:entryId/vs",
      ].sort(),
    );
  });

  it("open the member's own page from the record pages of a league the site does not publish", () => {
    for (const root of ["/league/members/:entryId", "/league/:leagueId/members/:entryId"]) {
      for (const tail of ["/history", "/vs"]) {
        const gate = at(root + tail);
        expect(gate.type).toBe(LeagueGate);
        expect((gate.props.forwarded as Element).type).toBe(OwnPageAddress);
      }
    }
  });

  it("open the same page behind the forwarded member gate elsewhere, and on its own for one team", () => {
    for (const tail of ["/:tool?", "/live", "/decisionopt"]) {
      const gate = at(`/league/:leagueId/members/:entryId${tail}`);
      const inPlace = gate.props.forwarded as Element;
      expect(gate.type).toBe(LeagueGate);
      expect(inPlace.type).toBe(ForwardedMemberGate);
      expect(inPlace.props.children).toBe(gate.props.children);
      const own = at(`/entry/:entryId${tail}`);
      expect(own.type).toBe(ForwardedMemberGate);
      expect(own.props.standalone).toBe(true);
      expect(own.props.children).toBe(gate.props.children);
    }
  });
});
